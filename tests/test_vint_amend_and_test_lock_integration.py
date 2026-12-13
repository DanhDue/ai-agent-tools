"""The `(amend)` grammar, the existing-test modification detector and the design check.

Scenarios VINT-EC-07, -08, -09, -10 and -15, plus the contract helpers the lock callers use.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

import vint_support as support

tc = support.load_script_module("task_contract")

LEGACY_PY = (
    "def test_one():\n    assert 1 == 1\n\n\ndef test_two():\n    assert 2 == 2\n"
)
LEGACY_RS = (
    "#[test]\nfn first() {\n    assert_eq!(1, 1);\n}\n\n"
    "#[test]\nfn second() {\n    assert_eq!(2, 2);\n}\n"
)
LEGACY_TS = (
    'test("first", () => {\n  expect(1).toBe(1);\n});\n\n'
    'test("second", () => {\n  expect(2).toBe(2);\n});\n'
)
CART_PROD = "pub fn total(items: &[u32]) -> u32 {\n    items.iter().sum()\n}\n"
CART_TESTS = (
    "\n#[cfg(test)]\nmod tests {\n    use super::*;\n\n    #[test]\n"
    "    fn total_sums() {\n        assert_eq!(total(&[1, 2]), 3);\n    }\n}\n"
)
CART = CART_PROD + CART_TESTS
TOTAL_EMPTY = (
    "\n    #[test]\n    fn total_empty() {\n        assert_eq!(total(&[]), 0);\n    }\n"
)
TOTAL_AGAIN_ASSERT = "fn total_again() {\n        assert_eq!(total(&[1, 2]), 3);\n"
CART_TWICE = (
    CART.removesuffix("}\n")
    + "\n    #[test]\n    fn total_again() {\n        assert_eq!(total(&[1, 2]), 3);\n    }\n}\n"
)
TWICE_SWAPPED = (
    "\n#[cfg(test)]\nmod tests {\n    use super::*;\n\n    #[test]\n    fn total_again() {\n"
    "        assert_eq!(total(&[1, 2]), 3);\n    }\n\n    #[test]\n    fn total_sums() {\n"
    "        assert_eq!(total(&[1, 2]), 3);\n    }\n}\n"
)
PRICING = (
    "pub fn base_price() -> u32 {\n    100\n}\n\n"
    "#[test]\nfn price_is_positive() {\n    assert!(base_price() > 0);\n}\n\n"
    "pub fn final_price() -> u32 {\n    base_price() + 5\n}\n"
)
CASE_MATH = "def check_add():\n    assert add(1, 2) == 3\n"
ROUTING = json.dumps({"test_routing": {"canonical_test_globs": ["checks/**/*.py"]}})


def changes(repo: Path, base: str, head: str | None = None) -> list[tuple[str, str]]:
    found = tc.existing_test_modifications(repo, base, head)
    return [(change.path, change.kind) for change in found]


def head_of(
    repo: Path, files: dict[str, str | None], *, committed: bool = True
) -> str | None:
    """Apply `files` and commit them (the SHA), or stage them and compare the working tree (None)."""
    if committed:
        return support.commit(repo, "Change tests", files)
    support.write_files(repo, files)
    support.git(repo, "add", "-A")
    return None


def base_of(repo: Path) -> str:
    return support.git(repo, "rev-parse", "HEAD")


MODES = pytest.mark.parametrize(
    "committed", [True, False], ids=["committed", "working-tree"]
)


@MODES
@pytest.mark.parametrize(
    "base_text",
    [LEGACY_PY, LEGACY_PY.rstrip("\n")],
    ids=["newline-at-eof", "no-newline-at-eof"],
)
def test_vint_ec_07_appending_to_a_pre_existing_test_file_is_not_a_modification(
    tmp_path: Path, base_text: str, committed: bool
) -> None:
    """[VINT-EC-07] [Tier A - Unit] An appended test function changes no existing line."""
    repo = support.make_repo(tmp_path, {"tests/test_legacy.py": base_text})
    base = base_of(repo)
    appended = base_text.rstrip("\n") + "\n\n\ndef test_three():\n    assert 3 == 3\n"
    head = head_of(repo, {"tests/test_legacy.py": appended}, committed=committed)
    assert changes(repo, base, head) == []


def test_vint_ec_07_an_appended_test_may_replace_a_trailing_blank_line(
    tmp_path: Path,
) -> None:
    """[VINT-EC-07] [Tier A - Unit] A blank line git reports as removed beside an addition is not a modification."""
    repo = support.make_repo(tmp_path, {"tests/test_legacy.py": LEGACY_PY + "\n"})
    base = base_of(repo)
    appended = LEGACY_PY + "def test_three():\n    assert 3 == 3\n"
    head = head_of(repo, {"tests/test_legacy.py": appended})
    assert changes(repo, base, head) == []


@pytest.mark.parametrize(
    ("path", "text", "anchor", "inserted"),
    [
        ("tests/test_legacy.py", LEGACY_PY, "def test_two", "@pytest.mark.skip\n"),
        ("tests/legacy.rs", LEGACY_RS, "fn second", "#[ignore]\n"),
        (
            "tests/legacy.test.ts",
            LEGACY_TS,
            'test("second"',
            'test.skip("third", () => {});\n',
        ),
    ],
    ids=["python", "rust", "web"],
)
def test_vint_ec_08_an_added_skip_marker_counts_as_a_modification(
    tmp_path: Path, path: str, text: str, anchor: str, inserted: str
) -> None:
    """[VINT-EC-08] [Tier A - Unit] A line that disables a test is a modification though no line is deleted."""
    repo = support.make_repo(tmp_path, {path: text})
    base = base_of(repo)
    head = head_of(repo, {path: text.replace(anchor, inserted + anchor, 1)})
    assert changes(repo, base, head) == [(path, "skip-marker")]


def test_vint_ec_08_a_changed_line_outranks_a_skip_marker(tmp_path: Path) -> None:
    """[VINT-EC-08] [Tier A - Unit] A file with a changed line and a skip marker reports changed-lines."""
    repo = support.make_repo(tmp_path, {"tests/test_legacy.py": LEGACY_PY})
    base = base_of(repo)
    edited = LEGACY_PY.replace("2 == 2", "2 >= 0").replace(
        "def test_two", "@pytest.mark.skip\ndef test_two"
    )
    head = head_of(repo, {"tests/test_legacy.py": edited})
    assert changes(repo, base, head) == [("tests/test_legacy.py", "changed-lines")]


@MODES
def test_vint_ec_09_deletions_renames_and_changed_lines_are_modifications(
    tmp_path: Path, committed: bool
) -> None:
    """[VINT-EC-09] [Tier A - Unit] Changed, deleted and renamed tests are reported and whitespace is not."""
    files = {
        "tests/test_a.py": "def test_a():\n    assert add(1, 2) == 3\n",
        "tests/test_b.py": "def test_b():\n    assert sub(5, 2) == 3\n    assert sub(0, 1) == -1\n",
        "tests/test_c.py": "def test_c():\n    assert mul(2, 3) == 6\n    assert mul(0, 9) == 0\n",
        "tests/test_d.py": "def test_d():\n    assert div(6, 3) == 2\n\n\ndef test_e():\n    assert div(1, 1) == 1\n",
    }
    repo = support.make_repo(tmp_path, files)
    base = base_of(repo)
    head = head_of(
        repo,
        {
            "tests/test_a.py": "def test_a():\n    assert add(1, 2) >= 0\n",
            "tests/test_b.py": None,
            "tests/test_c.py": None,
            "tests/test_c2.py": files["tests/test_c.py"],
            "tests/test_d.py": files["tests/test_d.py"].replace(
                "\n\n\ndef test_e", "\n    \n\ndef test_e"
            ),
        },
        committed=committed,
    )
    assert changes(repo, base, head) == [
        ("tests/test_a.py", "changed-lines"),
        ("tests/test_b.py", "deleted"),
        ("tests/test_c.py", "renamed"),
    ]


@pytest.mark.parametrize(
    "edit",
    [
        lambda text: text.replace("\n\n\ndef test_two", "\n\ndef test_two"),
        lambda text: text.replace("\n\n\ndef test_two", "\n\n\n\n\ndef test_two"),
        lambda text: text.replace("    assert", "\tassert"),
        lambda text: text.replace("== 1\n", "== 1   \n"),
        lambda text: text.replace("assert 2 == 2", "assert  2  ==  2"),
    ],
    ids=[
        "blank-removed",
        "blank-added",
        "tab-indent",
        "trailing-spaces",
        "inner-spaces",
    ],
)
def test_vint_ec_09_whitespace_only_edits_are_not_modifications(
    tmp_path: Path, edit: Callable[[str], str]
) -> None:
    """[VINT-EC-09] [Tier A - Unit] Blank lines and spacing never count, in any combination with the kept lines."""
    repo = support.make_repo(tmp_path, {"tests/test_legacy.py": LEGACY_PY})
    base = base_of(repo)
    head = head_of(repo, {"tests/test_legacy.py": edit(LEGACY_PY)})
    assert edit(LEGACY_PY) != LEGACY_PY
    assert changes(repo, base, head) == []


def test_vint_ec_09_results_are_sorted_by_the_reported_path(tmp_path: Path) -> None:
    """[VINT-EC-09] [Tier A - Unit] A rename is listed under its old path, in path order."""
    files = {
        "tests/test_m.py": "def test_m():\n    assert 1 + 1 == 2\n",
        "tests/test_z.py": "def test_z():\n    assert 'zebra'.upper() == 'ZEBRA'\n",
    }
    repo = support.make_repo(tmp_path, files)
    base = base_of(repo)
    head = head_of(
        repo,
        {
            "tests/test_m.py": None,
            "tests/test_z.py": None,
            "tests/test_a2.py": files["tests/test_z.py"],
        },
    )
    assert changes(repo, base, head) == [
        ("tests/test_m.py", "deleted"),
        ("tests/test_z.py", "renamed"),
    ]


@pytest.mark.parametrize(
    ("files", "head_files"),
    [
        (
            {".devtool/epic/demo/tests/test_helper.py": LEGACY_PY},
            {".devtool/epic/demo/tests/test_helper.py": "def test_one():\n    pass\n"},
        ),
        ({"src/calc.py": "def add(a, b):\n    return a + b\n"}, {"src/calc.py": None}),
        (
            {"src/calc.py": "def add(a, b):\n    return a + b\n"},
            {"src/calc.py": "def add(a, b):\n    return b + a\n"},
        ),
    ],
    ids=["devtool-path", "deleted-production-file", "edited-production-file"],
)
def test_vint_ec_09_paths_outside_the_lock_are_never_reported(
    tmp_path: Path, files: dict[str, str], head_files: dict[str, str | None]
) -> None:
    """[VINT-EC-09] [Tier A - Unit] `.devtool/` paths and production files are not existing tests."""
    repo = support.make_repo(tmp_path, files)
    base = base_of(repo)
    assert changes(repo, base, head_of(repo, head_files)) == []


def test_vint_ec_09_untracked_files_are_ignored_in_the_working_tree(
    tmp_path: Path,
) -> None:
    """[VINT-EC-09] [Tier A - Unit] A comparison with the working tree skips untracked files."""
    repo = support.make_repo(tmp_path, {"tests/test_legacy.py": LEGACY_PY})
    base = base_of(repo)
    support.write_files(repo, {"tests/test_new.py": "def test_new():\n    pass\n"})
    assert changes(repo, base) == []


@pytest.mark.parametrize("configured", [True, False], ids=["configured", "default"])
def test_vint_ec_15_the_lock_covers_configured_globs_and_unsplittable_rust_files(
    tmp_path: Path, configured: bool
) -> None:
    """[VINT-EC-15] [Tier A - Unit] A routing glob and a pre-existing unsplittable .rs file are locked."""
    files = {
        "checks/case_math.py": CASE_MATH,
        "src/pricing.rs": PRICING,
        "src/cart.rs": CART,
    }
    if configured:
        files[".agents/quality/python-quality.json"] = ROUTING
    repo = support.make_repo(tmp_path, files)
    base = base_of(repo)
    head = head_of(
        repo,
        {
            "checks/case_math.py": CASE_MATH.replace("== 3", ">= 0"),
            "src/pricing.rs": PRICING.replace("+ 5", "+ 6"),
            "src/cart.rs": CART.replace(
                "items.iter().sum()", "items.iter().copied().sum()"
            ),
        },
    )
    expected = [("src/pricing.rs", "changed-lines")]
    if configured:
        expected.insert(0, ("checks/case_math.py", "changed-lines"))
    assert changes(repo, base, head) == expected


@pytest.mark.parametrize(
    ("base_text", "head_text", "expected"),
    [
        (CART, CART.replace("items.iter().sum()", "items.iter().copied().sum()"), None),
        (CART, CART.replace("[1, 2]), 3)", "[1, 2]), 4)"), "changed-lines"),
        (CART, CART.removesuffix("}\n") + TOTAL_EMPTY + "}\n", None),
        (
            CART,
            CART.replace(
                "    #[test]\n    fn total_sums",
                "    #[test]\n    #[ignore]\n    fn total_sums",
            ),
            "skip-marker",
        ),
        (CART, CART.replace("    use super::*;", "        use super::*;"), None),
        (CART, CART_PROD, "changed-lines"),
        (CART, CART_PROD + "#[test]\nfn stray() {}\n" + CART_TESTS, "changed-lines"),
        (CART, None, "changed-lines"),
        (
            CART_TWICE,
            CART_TWICE.replace(TOTAL_AGAIN_ASSERT, "fn total_again() {\n"),
            "changed-lines",
        ),
        (CART_TWICE, CART_PROD + TWICE_SWAPPED, "changed-lines"),
    ],
    ids=[
        "production-edit",
        "assertion-edit",
        "test-appended",
        "ignore-added",
        "module-reindented",
        "module-removed",
        "file-became-unsplittable",
        "file-deleted",
        "duplicate-line-removed",
        "tests-reordered",
    ],
)
def test_vint_ec_15_only_the_trailing_test_module_of_a_rust_file_is_locked(
    tmp_path: Path, base_text: str, head_text: str | None, expected: str | None
) -> None:
    """[VINT-EC-15] [Tier A - Unit] The production part of a trailing file is free; its test module is not."""
    repo = support.make_repo(tmp_path, {"src/cart.rs": base_text})
    base = base_of(repo)
    head = head_of(repo, {"src/cart.rs": head_text})
    assert changes(repo, base, head) == (
        [("src/cart.rs", expected)] if expected else []
    )


@pytest.mark.parametrize(
    ("head_files", "expected"),
    [
        (
            {"src/pricing.rs": PRICING.replace("+ 5", "+ 6")},
            [("src/pricing.rs", "changed-lines")],
        ),
        ({"src/pricing.rs": PRICING + "\npub fn extra() -> u32 {\n    1\n}\n"}, []),
        (
            {"src/pricing.rs": PRICING.replace("#[test]\n", "#[test]\n#[ignore]\n")},
            [("src/pricing.rs", "skip-marker")],
        ),
        ({"src/pricing.rs": None}, [("src/pricing.rs", "deleted")]),
        (
            {"src/pricing.rs": None, "src/prices.rs": PRICING},
            [("src/pricing.rs", "renamed")],
        ),
    ],
    ids=["production-edit", "append-only", "ignore-added", "deleted", "renamed"],
)
def test_vint_ec_15_an_unsplittable_rust_file_is_locked_like_a_test_file(
    tmp_path: Path,
    head_files: dict[str, str | None],
    expected: list[tuple[str, str]],
) -> None:
    """[VINT-EC-15] [Tier A - Unit] Every kind applies to a file whose test lines cannot be told apart."""
    repo = support.make_repo(tmp_path, {"src/pricing.rs": PRICING})
    base = base_of(repo)
    assert changes(repo, base, head_of(repo, head_files)) == expected


def allowed_text(*bullets: str) -> str:
    return "## Files\n\nAllowed files:\n" + "".join(f"{b}\n" for b in bullets)


@pytest.mark.parametrize(
    ("bullet", "expected"),
    [
        ("- `src/a.py`", ("src/a.py", False, False, "")),
        ("- `src/a.py` (new)", ("src/a.py", True, False, "")),
        ("- `src/a.py` (L10-L20)", ("src/a.py", False, False, "")),
        ("- `src/a.py` (L10 - 20) :: run", ("src/a.py", False, False, "")),
        ("- `src/a.py` — plain reason", ("src/a.py", False, False, "plain reason")),
        (
            "- `src/a.py` — notes the (new) flow",
            ("src/a.py", False, False, "notes the (new) flow"),
        ),
        ("- `tests/t.py` (amend)", ("tests/t.py", False, True, "")),
        ("- `tests/t.py` (amend) — because", ("tests/t.py", False, True, "because")),
        ("- `tests/t.py` (amend) - hyphen", ("tests/t.py", False, True, "hyphen")),
        ("- `tests/t.py` (new) (amend) — why", ("tests/t.py", True, True, "why")),
        (
            "- `tests/t.py` (amend) (L3-L9) :: test_x — an (amend) mention",
            ("tests/t.py", False, True, "an (amend) mention"),
        ),
    ],
)
def test_vint_ec_10_amend_bullets_parse_with_the_reason_and_old_forms_are_unchanged(
    bullet: str, expected: tuple[str, bool, bool, str]
) -> None:
    """[VINT-EC-10] [Tier A - Unit] Annotation tokens set the flags; the text after the dash is the reason."""
    parsed = tc.parse_allowed_files(allowed_text(bullet))
    assert [(a.pattern, a.new, a.amend, a.reason) for a in parsed] == [expected]


def test_vint_ec_10_an_amend_bullet_does_not_truncate_the_list() -> None:
    """[VINT-EC-10] [Tier A - Unit] The bullets after an (amend) bullet are still read."""
    text = allowed_text(
        "- `src/a.py`", "- `tests/t.py` (amend) — because", "- `src/b.py` (new)"
    )
    assert [a.pattern for a in tc.parse_allowed_files(text)] == [
        "src/a.py",
        "tests/t.py",
        "src/b.py",
    ]


def task_text(
    stem: str, bullets: Sequence[str], rows: Sequence[tuple[str, str, str]]
) -> str:
    table = "".join(
        f"| V{n} | {phase} | `{command}` | {expect} | — |\n"
        for n, (phase, command, expect) in enumerate(rows, 1)
    )
    return (
        f'---\nid: "{stem}"\nstatus: "todo"\n---\n\n# {stem}\n\n'
        f"{allowed_text(*bullets)}\n## Verification\n\n{support.TABLE_HEAD}{table}\n"
        "## Definition of Done\n\n- [ ] The task works (V1)\n\n"
        "## Stop and Report If\n\n- A path is missing.\n\n"
        "## Decisions Already Made\n\n- Use the existing helper.\n"
    )


GREEN_ROW = (
    "GREEN",
    "python3 -m pytest -q tests/test_x.py",
    'exit 0; contains "passed"',
)
DESIGN_FILES = {
    "tests/test_x.py": "def test_x():\n    assert True\n",
    "src/calc.py": "def add(a, b):\n    return a + b\n",
    "src/plain.rs": "pub fn one() -> u32 {\n    1\n}\n",
    "src/cart.rs": CART,
    "src/pricing.rs": PRICING,
    "checks/case_math.py": CASE_MATH,
    ".agents/quality/python-quality.json": ROUTING,
}


def run_check(
    tmp_path: Path, tasks: dict[str, str], *flags: str
) -> subprocess.CompletedProcess[str]:
    """Run `check_task_contract.py` on the epic `demo` holding `tasks` in a fresh repository."""
    repo = support.make_repo(tmp_path, DESIGN_FILES)
    epic = ".devtool/epic/demo"
    support.write_files(
        repo,
        {
            f"{epic}/demo.md": support.hld_text("demo"),
            **{f"{epic}/{stem}.md": text for stem, text in tasks.items()},
        },
    )
    paths = [str(repo / epic / f"{stem}.md") for stem in tasks]
    hld = str(repo / epic / "demo.md")
    return support.run_script(
        "check_task_contract.py", *flags, "--hld", hld, "--tasks", *paths, cwd=repo
    )


def check_json(
    tmp_path: Path, tasks: dict[str, str], *flags: str
) -> dict[str, list[str]]:
    """The `--json` payload of a run; `problems` and `warnings` are lists of lines."""
    payload: dict[str, list[str]] = json.loads(
        run_check(tmp_path, tasks, "--json", *flags).stdout
    )
    return payload


AMEND_PROBLEMS = [
    ("- `tests/test_x.py` (amend)", "(amend) requires a reason: tests/test_x.py"),
    (
        "- `tests/test_new.py` (new) (amend) — reason",
        "(amend) cannot be combined with (new): tests/test_new.py",
    ),
    (
        "- `tests/missing.py` (amend) — reason",
        "(amend) path does not exist: tests/missing.py",
    ),
    ("- `src/calc.py` (amend) — reason", "(amend) path is not a test: src/calc.py"),
    ("- `tests/*.py` (amend) — reason", "(amend) requires an exact path: tests/*.py"),
    ("- `src/plain.rs` (amend) — reason", "(amend) path is not a test: src/plain.rs"),
]


@pytest.mark.parametrize(
    ("bullet", "message"),
    AMEND_PROBLEMS,
    ids=[
        "no-reason",
        "with-new",
        "missing",
        "not-a-test",
        "glob",
        "rust-without-tests",
    ],
)
def test_vint_ec_10_the_designer_check_rejects_a_malformed_amend_bullet(
    tmp_path: Path, bullet: str, message: str
) -> None:
    """[VINT-EC-10] [Tier C - Integration] Each malformed (amend) bullet fails the run with its own problem."""
    tasks = {"task_01_demo": task_text("task_01_demo", [bullet], [GREEN_ROW])}
    done = run_check(tmp_path, tasks, "--design")
    assert done.returncode == 1
    assert f"task_01_demo:Files: {message}" in done.stdout.splitlines()


@pytest.mark.parametrize(
    "bullet",
    [
        "- `tests/test_x.py` (amend) — BDD-7 changes the status",
        "- `src/cart.rs` (amend) — the trailing test module changes",
        "- `src/pricing.rs` (amend) — the inline test changes",
        "- `checks/case_math.py` (amend) — a configured routing glob covers it",
        "- `tests/test_later.py` (amend) — written by task 02 first",
    ],
    ids=[
        "test-file",
        "rust-trailing",
        "rust-unsplittable",
        "routing-glob",
        "planned-new",
    ],
)
def test_vint_ec_10_a_well_formed_amend_bullet_raises_no_amend_problem(
    tmp_path: Path, bullet: str
) -> None:
    """[VINT-EC-10] [Tier C - Integration] A reasoned (amend) of a test path, or of a path another task creates, passes."""
    tasks = {
        "task_01_demo": task_text(
            "task_01_demo", ["- `tests/test_later.py` (new)"], [GREEN_ROW]
        ),
        "task_02_demo": task_text("task_02_demo", [bullet], [GREEN_ROW]),
    }
    payload = check_json(tmp_path, tasks, "--design")
    assert [p for p in payload["problems"] if "(amend)" in p] == []


def test_vint_ec_10_amend_problems_are_reported_by_the_design_check_only(
    tmp_path: Path,
) -> None:
    """[VINT-EC-10] [Tier C - Integration] Without --design the bullet is not judged."""
    bullet = "- `src/calc.py` (amend)"
    tasks = {"task_01_demo": task_text("task_01_demo", [bullet], [GREEN_ROW])}
    payload = check_json(tmp_path, tasks)
    assert [p for p in payload["problems"] if "(amend)" in p] == []


def test_vint_ec_10_a_red_row_with_another_green_command_raises_no_warning(
    tmp_path: Path,
) -> None:
    """[VINT-EC-10] [Tier C - Integration] The design check does not compare the RED and GREEN commands (SE-22)."""
    red = (
        "RED",
        "python3 -m pytest -q tests/test_x.py::test_x",
        'exit 1; contains "FAILED"',
    )
    tasks = {
        "task_01_demo": task_text(
            "task_01_demo", ["- `tests/test_x.py`"], [red, GREEN_ROW]
        )
    }
    payload = check_json(tmp_path, tasks, "--design")
    assert [w for w in payload["warnings"] if "GREEN" in w] == []
    assert [p for p in payload["problems"] if "GREEN" in p] == []


@pytest.mark.parametrize(
    ("exit_code", "expected"),
    [
        (126, True),
        (127, True),
        (0, False),
        (1, False),
        (2, False),
        (125, False),
        (128, False),
        (None, False),
    ],
)
def test_vint_helper_red_command_could_not_run_is_true_for_126_and_127_only(
    exit_code: int | None, expected: bool
) -> None:
    """[Tier A - Unit] Only a shell that could not start the command qualifies."""
    assert tc.red_command_could_not_run(exit_code) is expected


@pytest.mark.parametrize(
    ("registry", "expected"),
    [
        ('{"verification_integrity": "report"}', "report"),
        ('{"verification_integrity": "enforce"}', "enforce"),
        ('{"verification_integrity": "Report"}', "enforce"),
        ('{"verification_integrity": ["report"]}', "enforce"),
        ('{"verification_integrity": null}', "enforce"),
        ('{"other": "report"}', "enforce"),
        ('["report"]', "enforce"),
        ("{not json", "enforce"),
        (None, "enforce"),
    ],
    ids=[
        "report",
        "enforce",
        "wrong-case",
        "list",
        "null",
        "missing-key",
        "not-an-object",
        "unreadable",
        "missing-file",
    ],
)
def test_vint_helper_integrity_mode_is_report_only_for_the_exact_value(
    tmp_path: Path, registry: str | None, expected: str
) -> None:
    """[Tier A - Unit] Anything but the exact string report, including a broken file, enforces."""
    if registry is not None:
        support.write_files(tmp_path, {support.REGISTRY_PATH: registry})
    assert tc.integrity_mode(tmp_path) == expected
