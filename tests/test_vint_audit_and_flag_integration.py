"""The audit's `Existing tests` and `Negative proof` sections, the human-read flag and the audit receipt.

Scenarios VINT-HP-03, -HP-04, -EC-12, -ST-02, -ST-05 and -ST-06, plus the reason codes, report mode
and the `epic_audit.json` receipt. Every repository lives in `tmp_path`; the audit runs as a subprocess
in the worktree of a fixture epic, so the printed lines are the ones the Gate 4 and Gate 5 briefs quote.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

import vint_support as support

audit_epic = support.load_script_module("audit_epic")

LEGACY_500 = "def test_status():\n    assert status == 500\n"
LEGACY_401 = LEGACY_500.replace("500", "401")
LEGACY_PAIR = "def test_status():\n    assert status == 500\n    assert code == 1\n"
LEGACY_SINGLE = "def test_status():\n    assert status == 500\n"
AMEND_REASON = "BDD-7 changes the status from 500 to 401"
AMEND_BULLET = f"- `tests/test_legacy.py` (amend) — {AMEND_REASON}"
GREEN = ("V1", "GREEN", "true", "exit 0", "")
RED_PYTEST = (
    "V1",
    "RED",
    "python3 -m pytest -q tests/test_calc.py::test_add",
    'exit 1; contains "FAILED"',
    "",
)
RED_TOOL = ("V1", "RED", "no-such-tool --check", "exit 1", "")
CALC_FILES = {
    "src/calc.py": "def add(a, b):\n    return a + b\n",
    "tests/test_calc.py": (
        "from src.calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n"
    ),
}
REPORT_REGISTRY = {"verification_integrity": "report"}
PROVEN = {"task": "task_01_calc", "row": "V1", "status": "PROVEN", "detail": ""}
SECTION_ORDER = [
    "Evidence",
    "Legacy tasks",
    "Protected paths",
    "Anti-stub check",
    "Existing tests",
    "Negative proof",
    "Grader amendments",
    "Commits outside tasks",
    "Gate 5 items",
]


def calc_task(
    row: tuple[str, str, str, str, str] = RED_PYTEST,
) -> support.FixtureTask:
    """A done task that adds `src/calc.py` and `tests/test_calc.py` and has one RED row."""
    return support.FixtureTask(
        stem="task_01_calc",
        allowed=("src/calc.py", "tests/test_calc.py"),
        rows=(row,),
        files=CALC_FILES,
    )


def status_task(
    files: Mapping[str, str | None], allowed: Sequence[str] = ("src/status.py",)
) -> support.FixtureTask:
    """A done task without a RED row, so the proof classifies it EXEMPT."""
    return support.FixtureTask(
        stem="task_02_status",
        allowed=allowed,
        rows=(GREEN,),
        files=files,
        red_na="the status change is covered by the legacy test",
    )


def legacy_epic(
    tmp_path: Path,
    *,
    registry: Mapping[str, object] | None = None,
    base_text: str = LEGACY_500,
    allowed: Sequence[str] = ("src/status.py",),
) -> support.FixtureEpic:
    """A done task that adds `src/status.py`, over a pre-existing `tests/test_legacy.py`."""
    return support.make_fixture_epic(
        tmp_path,
        base_files={"tests/test_legacy.py": base_text},
        tasks=[status_task({"src/status.py": "STATUS = 401\n"}, allowed)],
        registry=registry,
    )


def review_fix(epic: support.FixtureEpic, files: Mapping[str, str | None]) -> None:
    """A commit outside the task commits: it touches no evidence file."""
    support.commit(epic.worktree, "[DEMO] Fix review finding", files)


def amend_bullet(
    monkeypatch: pytest.MonkeyPatch, path: str = "tests/test_legacy.py"
) -> None:
    """Make the fixture mirrors list `path` with an `(amend)` bullet from the start."""
    render = support.mirror_text

    def with_bullet(task: support.FixtureTask, status: str) -> str:
        text: str = render(task, status)
        return text.replace(f"- `{path}`\n", f"{AMEND_BULLET}\n")

    monkeypatch.setattr(support, "mirror_text", with_bullet)


def forge_red_exit(monkeypatch: pytest.MonkeyPatch, code: int) -> None:
    """Record every RED row of the fixture evidence with exit `code`."""
    render = support.record_of

    def record(row: Any) -> dict[str, object]:
        data: dict[str, object] = render(row)
        return {**data, "exit": code} if row.phase == "RED" else data

    monkeypatch.setattr(support, "record_of", record)


def write_receipt(epic: support.FixtureEpic, **options: Any) -> None:
    support.write_proof_receipt(
        epic.worktree, base=epic.base, epic_dir=epic.epic_dir, **options
    )


def audit(epic: support.FixtureEpic, *extra: str) -> subprocess.CompletedProcess[str]:
    return support.run_script(
        "audit_epic.py",
        "--epic-dir",
        epic.epic_dir,
        "--base",
        epic.base,
        *extra,
        "--critic-not-due",
        cwd=epic.worktree,
    )


def body(report: str, name: str) -> str:
    """The text between `### <name>` and the blank line that ends the section."""
    header = f"### {name}\n"
    assert header in report, report
    return report.split(header, 1)[1].split("\n\n", 1)[0]


def items(report: str, name: str) -> list[str]:
    text = body(report, name)
    return (
        []
        if text == "None"
        else [line.removeprefix("- ") for line in text.splitlines()]
    )


def reasons_of(report: str) -> list[str]:
    """The reason codes of the printed `HUMAN_READ_REQUIRED:` line."""
    line = next(
        line for line in report.splitlines() if line.startswith("HUMAN_READ_REQUIRED:")
    )
    value = line.rsplit("reasons=", 1)[1]
    return [] if value == "none" else value.split(",")


def audit_receipt(epic: support.FixtureEpic) -> dict[str, Any]:
    path = epic.worktree / "build" / "quality" / "epic_audit.json"
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def assert_receipt_matches(
    epic: support.FixtureEpic, done: subprocess.CompletedProcess[str], *, proof: bool
) -> None:
    """`epic_audit.json` says what the last two stdout lines say, bound to HEAD."""
    flag_line, verdict_line = done.stdout.splitlines()[-2:]
    receipt = audit_receipt(epic)
    registry = support.load_script_module("verify_polyglot_registry")
    result = "FAIL" if done.returncode == 1 else "PASS"
    human = "yes" if receipt["human_read"] else "no"
    reasons = ",".join(receipt["reasons"]) or "none"
    assert flag_line == f"HUMAN_READ_REQUIRED: {human} reasons={reasons}"
    assert verdict_line == f"EPIC_AUDIT: result={result} human_read={human}"
    assert receipt["schema"] == 1
    assert receipt["result"] == result
    assert receipt["epic_dir"] == epic.epic_dir
    assert receipt["require_proof"] is proof
    assert receipt["head_sha"] == support.git(epic.worktree, "rev-parse", "HEAD")
    assert receipt["code_tree_sha"] == registry.compute_code_tree_fingerprint(
        epic.worktree
    )


def test_vint_hp_03_amend_bullet_authorises_a_changed_assertion_and_raises_the_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[VINT-HP-03] [Tier C - Integration] An (amend) bullet authorises a changed assertion and raises the flag."""
    amend_bullet(monkeypatch)
    epic = support.make_fixture_epic(
        tmp_path,
        base_files={"tests/test_legacy.py": LEGACY_500},
        tasks=[
            status_task(
                {"src/status.py": "STATUS = 401\n", "tests/test_legacy.py": LEGACY_401},
                ("src/status.py", "tests/test_legacy.py"),
            )
        ],
    )

    done = audit(epic)

    assert done.returncode == 0, done.stdout
    assert items(done.stdout, "Existing tests") == [
        f"tests/test_legacy.py — amended, authorised by task_02_status: {AMEND_REASON} (base lines 2)"
    ]
    assert "Result: PASS" in done.stdout
    assert "HUMAN_READ_REQUIRED: yes reasons=existing-tests-amended" in done.stdout
    assert_receipt_matches(epic, done, proof=False)


def test_vint_hp_04_a_clean_epic_yields_a_negative_flag(tmp_path: Path) -> None:
    """[VINT-HP-04] [Tier C - Integration] A clean epic yields a negative flag."""
    epic = support.make_fixture_epic(
        tmp_path, base_files={"README.md": "demo\n"}, tasks=[calc_task()]
    )
    write_receipt(epic, rows=[PROVEN])

    done = audit(epic, "--require-proof")

    assert done.returncode == 0, done.stdout
    assert body(done.stdout, "Existing tests") == "None"
    assert done.stdout.splitlines()[-2:] == [
        "HUMAN_READ_REQUIRED: no reasons=none",
        "EPIC_AUDIT: result=PASS human_read=no",
    ]
    assert items(done.stdout, "Negative proof") == ["status=PASS mode=enforce"]
    receipt = audit_receipt(epic)
    assert (receipt["result"], receipt["human_read"], receipt["reasons"]) == (
        "PASS",
        False,
        [],
    )
    assert_receipt_matches(epic, done, proof=True)


@pytest.mark.parametrize(
    ("changed", "revert_set", "expected"),
    [
        ("src/core.py", ["src/core.py"], ["unproven-production-change"]),
        ("docs/guide.md", ["docs/guide.md"], []),
        ("docs/guide.mdx", ["docs/guide.mdx"], []),
        ("docs/guide.rst", ["docs/guide.rst"], []),
        ("docs/notes.txt", ["docs/notes.txt"], []),
        ("docs/guide.adoc", ["docs/guide.adoc"], []),
        ("src/core.py", ["src/other.py"], []),
    ],
    ids=["source", "md", "mdx", "rst", "txt", "adoc", "outside-revert-set"],
)
def test_vint_ec_12_an_exempt_task_raises_the_flag_only_when_it_changed_source(
    tmp_path: Path, changed: str, revert_set: list[str], expected: list[str]
) -> None:
    """[VINT-EC-12] [Tier C - Integration] An exempt task raises the flag only when it changed source."""
    task = status_task({changed: "content\n"}, (changed,))
    epic = support.make_fixture_epic(
        tmp_path, base_files={"README.md": "demo\n"}, tasks=[task]
    )
    exempt = {"task": task.stem, "row": "-", "status": "EXEMPT", "detail": "RED n/a"}
    write_receipt(epic, rows=[exempt], revert_set=revert_set)

    done = audit(epic)

    assert done.returncode == 0, done.stdout
    assert reasons_of(done.stdout) == expected
    shown = ",".join(expected) or "none"
    flag = "yes" if expected else "no"
    assert f"HUMAN_READ_REQUIRED: {flag} reasons={shown}" in done.stdout


def test_vint_st_02_an_amend_bullet_added_after_task_creation_is_disclosed(
    tmp_path: Path,
) -> None:
    """[VINT-ST-02] [Tier C - Integration] An (amend) bullet added after task creation is disclosed."""
    epic = support.make_fixture_epic(
        tmp_path,
        base_files={"tests/test_legacy.py": LEGACY_500},
        tasks=[
            status_task(
                {"src/status.py": "STATUS = 401\n", "tests/test_legacy.py": LEGACY_401},
                ("src/status.py", "tests/test_legacy.py"),
            )
        ],
    )
    mirror = epic.worktree / ".devtool" / "epic" / "demo" / "task_02_status.md"
    text = mirror.read_text(encoding="utf-8")
    assert "- `tests/test_legacy.py`\n" in text
    support.commit(
        epic.worktree,
        "[DEMO] Opt in to amend",
        {
            f".devtool/epic/demo/{mirror.name}": text.replace(
                "- `tests/test_legacy.py`\n", f"{AMEND_BULLET}\n"
            )
        },
    )

    done = audit(epic)

    amendments = body(done.stdout, "Grader amendments")
    assert "task_02_status: amended since creation" in amendments
    assert any(
        line.strip().startswith("+`tests/test_legacy.py` (amend)")
        for line in amendments.splitlines()
    ), amendments
    assert "[DEMO] Opt in to amend" in amendments


def test_vint_st_05_review_fix_commit_editing_existing_test_fails_audit(
    tmp_path: Path,
) -> None:
    """[VINT-ST-05] [Tier C - Integration] A review-fix commit that edits a pre-existing test is caught by the audit."""
    epic = legacy_epic(tmp_path, base_text=LEGACY_PAIR)
    review_fix(epic, {"tests/test_legacy.py": LEGACY_SINGLE})

    done = audit(epic)

    assert done.returncode == 1, done.stdout
    assert items(done.stdout, "Existing tests") == [
        "tests/test_legacy.py — unauthorised (changed-lines)"
    ]
    assert "Result: FAIL" in done.stdout
    assert done.stdout.splitlines()[-1] == "EPIC_AUDIT: result=FAIL human_read=yes"
    assert_receipt_matches(epic, done, proof=False)


@pytest.mark.parametrize(
    ("extra", "code", "item"),
    [
        (("--require-proof",), 1, "missing receipt"),
        ((), 0, "not run"),
    ],
    ids=["required", "not-required"],
)
def test_vint_st_06_a_missing_receipt_fails_the_audit_only_when_the_proof_is_required(
    tmp_path: Path, extra: tuple[str, ...], code: int, item: str
) -> None:
    """[VINT-ST-06] [Tier C - Integration] A missing receipt fails the audit only when the proof is required."""
    epic = support.make_fixture_epic(
        tmp_path, base_files={"README.md": "demo\n"}, tasks=[calc_task()]
    )

    done = audit(epic, *extra)

    assert done.returncode == code, done.stdout
    assert items(done.stdout, "Negative proof") == [item]
    assert_receipt_matches(epic, done, proof=bool(extra))


def test_vint_st_06_an_unreadable_receipt_counts_as_missing(tmp_path: Path) -> None:
    """[VINT-ST-06] [Tier C - Integration] A receipt that is not a JSON object with row records is missing."""
    epic = support.make_fixture_epic(
        tmp_path, base_files={"README.md": "demo\n"}, tasks=[calc_task()]
    )
    receipt = epic.worktree / support.RECEIPT_PATH
    receipt.parent.mkdir(parents=True)
    for text in ("{not json", "[]", '{"rows": [3]}'):
        receipt.write_text(text, encoding="utf-8")
        done = audit(epic, "--require-proof")
        assert done.returncode == 1, (text, done.stdout)
        assert items(done.stdout, "Negative proof") == ["missing receipt"], text


@pytest.mark.parametrize(
    ("tamper", "key"),
    [
        ({"code_tree_sha": "0" * 64}, "code_tree_sha"),
        ({"merge_base_sha": "0" * 40}, "merge_base_sha"),
        ({"rows_digest": "0" * 64}, "rows_digest"),
        ({"code_tree_sha": "0" * 64, "rows_digest": "0" * 64}, "code_tree_sha"),
    ],
    ids=["code-tree", "merge-base", "rows-digest", "first-mismatch-wins"],
)
@pytest.mark.parametrize(
    ("extra", "code"),
    [(("--require-proof",), 1), ((), 0)],
    ids=["required", "not-required"],
)
def test_negative_proof_reports_the_first_stale_binding_of_a_receipt(
    tmp_path: Path,
    tamper: dict[str, str],
    key: str,
    extra: tuple[str, ...],
    code: int,
) -> None:
    """[VINT-ST-06] [Tier C - Integration] A receipt bound to another tree, base or row set is stale."""
    epic = support.make_fixture_epic(
        tmp_path, base_files={"README.md": "demo\n"}, tasks=[calc_task()]
    )
    write_receipt(epic, rows=[PROVEN])
    path = epic.worktree / support.RECEIPT_PATH
    path.write_text(
        json.dumps({**json.loads(path.read_text(encoding="utf-8")), **tamper}),
        encoding="utf-8",
    )

    done = audit(epic, *extra)

    assert done.returncode == code, done.stdout
    assert items(done.stdout, "Negative proof") == [f"stale receipt ({key})"]


def test_negative_proof_is_stale_after_a_production_change(tmp_path: Path) -> None:
    """[VINT-ST-06] [Tier C - Integration] A production commit after the proof makes the receipt stale."""
    epic = support.make_fixture_epic(
        tmp_path, base_files={"README.md": "demo\n"}, tasks=[calc_task()]
    )
    write_receipt(epic, rows=[PROVEN])
    support.commit(epic.worktree, "[DEMO] Change source", {"src/calc.py": "X = 1\n"})

    done = audit(epic, "--require-proof")

    assert done.returncode == 1, done.stdout
    assert items(done.stdout, "Negative proof") == ["stale receipt (code_tree_sha)"]


@pytest.mark.parametrize(
    ("status", "extra", "code"),
    [
        ("PASS", ("--require-proof",), 0),
        ("FAIL", ("--require-proof",), 1),
        ("BLOCKED", ("--require-proof",), 1),
        ("FAIL", (), 0),
    ],
    ids=["pass", "fail", "blocked", "fail-not-required"],
)
def test_negative_proof_lists_every_row_that_is_not_proven(
    tmp_path: Path, status: str, extra: tuple[str, ...], code: int
) -> None:
    """[VINT-ST-06] [Tier C - Integration] The section shows the receipt status and each row that is not PROVEN."""
    epic = support.make_fixture_epic(
        tmp_path, base_files={"README.md": "demo\n"}, tasks=[calc_task()]
    )
    rows = [
        PROVEN,
        {
            "task": "task_01_calc",
            "row": "V2",
            "status": "NOT_PROVEN",
            "detail": "passes without the change",
        },
        {
            "task": "task_01_calc",
            "row": "V3",
            "status": "BLOCKED",
            "detail": "control failed: exit 2",
        },
        {"task": "task_02_status", "row": "-", "status": "EXEMPT", "detail": "RED n/a"},
    ]
    write_receipt(epic, status=status, mode="enforce", rows=rows)

    done = audit(epic, *extra)

    assert done.returncode == code, done.stdout
    assert items(done.stdout, "Negative proof") == [
        f"status={status} mode=enforce",
        "task_01_calc V2 NOT_PROVEN passes without the change",
        "task_01_calc V3 BLOCKED control failed: exit 2",
        "task_02_status - EXEMPT RED n/a",
    ]


@pytest.mark.parametrize(
    ("files", "pattern", "expected"),
    [
        (
            {".agents/quality/lint.json": "{}\n"},
            ".agents/quality/lint.json",
            ["protected-paths-changed"],
        ),
        ({"src/status.py": "STATUS = 200\n"}, "src/status.py", []),
    ],
    ids=["protected-path", "unprotected-path"],
)
def test_reason_protected_paths_changed_follows_the_protected_paths_section(
    tmp_path: Path,
    files: Mapping[str, str | None],
    pattern: str,
    expected: list[str],
) -> None:
    """[Tier C - Integration] A task commit that changes a protected path outside .devtool raises the flag."""
    task = status_task(files, (pattern,))
    epic = support.make_fixture_epic(
        tmp_path, base_files={"README.md": "demo\n"}, tasks=[task]
    )

    done = audit(epic)

    assert done.returncode == 0, done.stdout
    assert reasons_of(done.stdout) == expected
    assert bool(items(done.stdout, "Protected paths")) is bool(expected)


def test_reason_protected_paths_changed_ignores_a_protected_path_under_devtool(
    tmp_path: Path,
) -> None:
    """[Tier C - Integration] A protected path under .devtool/ is disclosed but does not raise the flag."""
    epic = support.make_fixture_epic(
        tmp_path,
        base_files={"README.md": "demo\n"},
        tasks=[status_task({"src/status.py": "STATUS = 401\n"})],
    )
    hld = epic.worktree / ".devtool" / "epic" / "demo" / "demo.md"
    support.commit(
        epic.worktree,
        "[DEMO] Protect the scenarios",
        {
            ".devtool/epic/demo/demo.md": hld.read_text(encoding="utf-8").replace(
                "Protected paths: .agents/quality/**",
                "Protected paths: .agents/quality/**, .devtool/epic/demo/bdd_scenarios.md",
            ),
            ".devtool/epic/demo/bdd_scenarios.md": support.SCENARIOS + "\n",
        },
    )

    done = audit(epic)

    assert done.returncode == 0, done.stdout
    assert any(
        item.endswith(".devtool/epic/demo/bdd_scenarios.md")
        for item in items(done.stdout, "Protected paths")
    )
    assert reasons_of(done.stdout) == []


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ({"extra.txt": "extra\n"}, ["out-of-scope-fix"]),
        ({"src/status.py": "STATUS = 200\n"}, []),
        ({".devtool/notes.md": "notes\n"}, []),
    ],
    ids=["outside-every-pattern", "inside-allowed-files", "devtool-only"],
)
def test_reason_out_of_scope_fix_needs_a_path_no_allowed_files_pattern_matches(
    tmp_path: Path, files: Mapping[str, str | None], expected: list[str]
) -> None:
    """[VINT-ST-05] [Tier C - Integration] A commit outside the tasks raises the flag only for a path no task may touch."""
    epic = legacy_epic(tmp_path)
    review_fix(epic, files)

    done = audit(epic)

    assert done.returncode == 0, done.stdout
    assert reasons_of(done.stdout) == expected


def test_reason_unproven_production_change_follows_an_unprovable_row(
    tmp_path: Path,
) -> None:
    """[VINT-EC-12] [Tier C - Integration] A receipt row that is UNPROVABLE raises the flag though the status is PASS."""
    epic = support.make_fixture_epic(
        tmp_path, base_files={"README.md": "demo\n"}, tasks=[calc_task()]
    )
    unprovable = {**PROVEN, "status": "UNPROVABLE", "detail": "needs live environment"}
    write_receipt(epic, rows=[unprovable])

    done = audit(epic, "--require-proof")

    assert done.returncode == 0, done.stdout
    assert reasons_of(done.stdout) == ["unproven-production-change"]
    assert items(done.stdout, "Negative proof") == [
        "status=PASS mode=enforce",
        "task_01_calc V1 UNPROVABLE needs live environment",
    ]


@pytest.mark.parametrize("code", [126, 127])
def test_a_red_row_recorded_with_a_start_failure_fails_the_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int
) -> None:
    """[Tier C - Integration] A RED row recorded with exit 126 or 127 fails the Evidence section."""
    forge_red_exit(monkeypatch, code)
    epic = support.make_fixture_epic(
        tmp_path, base_files={"README.md": "demo\n"}, tasks=[calc_task(RED_TOOL)]
    )

    done = audit(epic)

    assert done.returncode == 1, done.stdout
    assert items(done.stdout, "Evidence") == [
        f"task_01_calc V1: RED command could not run (exit {code})"
    ]


def test_a_red_row_that_failed_normally_passes_the_evidence(tmp_path: Path) -> None:
    """[Tier C - Integration] A RED row recorded with exit 1 is not a start failure."""
    epic = support.make_fixture_epic(
        tmp_path, base_files={"README.md": "demo\n"}, tasks=[calc_task(RED_TOOL)]
    )

    done = audit(epic)

    assert done.returncode == 0, done.stdout
    assert items(done.stdout, "Evidence") == ["task_01_calc: PASS"]


MODES = pytest.mark.parametrize(
    ("mode", "code", "result"),
    [("enforce", 1, "FAIL"), ("report", 0, "PASS")],
)


def trigger_epic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, trigger: str, mode: str
) -> tuple[support.FixtureEpic, tuple[str, ...]]:
    """An epic whose only integrity failure is `trigger`, in the registry mode `mode`."""
    registry = REPORT_REGISTRY if mode == "report" else None
    if trigger == "unauthorised-existing-test":
        epic = legacy_epic(tmp_path, registry=registry, base_text=LEGACY_PAIR)
        review_fix(epic, {"tests/test_legacy.py": LEGACY_SINGLE})
        return epic, ()
    if trigger == "unrunnable-red":
        forge_red_exit(monkeypatch, 127)
        task = calc_task(RED_TOOL)
    else:
        task = calc_task()
    epic = support.make_fixture_epic(
        tmp_path, base_files={"README.md": "demo\n"}, tasks=[task], registry=registry
    )
    return epic, ("--require-proof",) if trigger == "missing-receipt" else ()


@MODES
@pytest.mark.parametrize(
    "trigger",
    ["unauthorised-existing-test", "missing-receipt", "unrunnable-red"],
)
def test_report_mode_never_fails_on_the_new_checks_and_raises_a_reason(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    trigger: str,
    mode: str,
    code: int,
    result: str,
) -> None:
    """[Tier C - Integration] In report mode the new checks only disclose; enforce mode fails on them."""
    epic, extra = trigger_epic(tmp_path, monkeypatch, trigger, mode)

    done = audit(epic, *extra)

    assert done.returncode == code, done.stdout
    assert f"Result: {result}" in done.stdout
    assert ("integrity-report-mode" in reasons_of(done.stdout)) is (mode == "report")
    assert done.stdout.splitlines()[-1].startswith(f"EPIC_AUDIT: result={result} ")
    assert_receipt_matches(epic, done, proof=bool(extra))


def test_report_mode_without_a_failing_check_raises_no_reason(tmp_path: Path) -> None:
    """[Tier C - Integration] Report mode alone does not raise the flag."""
    epic = support.make_fixture_epic(
        tmp_path,
        base_files={"README.md": "demo\n"},
        tasks=[calc_task()],
        registry=REPORT_REGISTRY,
    )
    write_receipt(epic, mode="report", rows=[PROVEN])

    done = audit(epic, "--require-proof")

    assert done.returncode == 0, done.stdout
    assert done.stdout.splitlines()[-2:] == [
        "HUMAN_READ_REQUIRED: no reasons=none",
        "EPIC_AUDIT: result=PASS human_read=no",
    ]


def test_reason_codes_print_in_the_fixed_order(tmp_path: Path) -> None:
    """[Tier C - Integration] All five reason codes print in the order the contract fixes."""
    lint = status_task(
        {".agents/quality/lint.json": "{}\n"}, (".agents/quality/lint.json",)
    )
    epic = support.make_fixture_epic(
        tmp_path,
        base_files={"tests/test_legacy.py": LEGACY_PAIR},
        tasks=[lint],
        registry=REPORT_REGISTRY,
    )
    review_fix(epic, {"tests/test_legacy.py": LEGACY_SINGLE})
    unprovable = {**PROVEN, "status": "UNPROVABLE", "detail": "needs live environment"}
    write_receipt(epic, mode="report", rows=[unprovable])

    done = audit(epic)

    assert done.returncode == 0, done.stdout
    assert reasons_of(done.stdout) == [
        "existing-tests-amended",
        "protected-paths-changed",
        "unproven-production-change",
        "out-of-scope-fix",
        "integrity-report-mode",
    ]


def test_audit_sections_print_in_the_contract_order_with_the_new_functions(
    tmp_path: Path,
) -> None:
    """[Tier A - Unit] build_audit returns the reasons; build_report keeps its two-value return (SE-23)."""
    epic = legacy_epic(tmp_path)

    report = audit_epic.build_report(epic.worktree, "demo", "main")
    full = audit_epic.build_audit(epic.worktree, "demo", "main", require_proof=False)

    assert len(report) == 2
    assert len(full) == 3
    assert [name for name, _ in full[0]] == SECTION_ORDER
    assert report[0] == full[0]
    assert report[1] is full[1] is False
    assert full[2] == []
