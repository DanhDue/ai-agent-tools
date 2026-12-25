"""Task list checks: Playwright specs need three repeats, `(delete)` bullets, and the files of a new package.

Covers: GPR-HP-04, GPR-EC-04, GPR-ST-04, GPR-AR-04, GPR-FR-04, GPR-FR-10, GPR-FR-13.

Every repository lives in `tmp_path`, and the kit scripts run as subprocesses in it. The sibling test
module is imported inside the test that needs it, so a missing rule fails a test and not the collection.
"""

from __future__ import annotations

import importlib
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

import vint_support as support

REPEAT_FINDING = (
    " is a Playwright spec that no GREEN or TIER-C row repeats; "
    "add --repeat-each=3 to a row that runs it"
)
NO_REPEAT_FINDING = "that no GREEN or TIER-C row repeats"
MISSING_DIRECTORY = " (new) has no parent or grandparent directory"
SPEC = "tests/e2e/a.spec.ts"
PLAYWRIGHT_SPEC = (
    "import { expect, test } from '@playwright/test';\n\n"
    "test('opens', async ({ page }) => {\n  expect(page).toBeTruthy();\n});\n"
)
VITEST_SPEC = "import { expect, it } from 'vitest';\n\nit('adds', () => {\n  expect(1 + 1).toBe(2);\n});\n"
FIXTURES = (
    "import { test as base } from '@playwright/test';\n\nexport const test = base;\n"
)
FIXTURE_SPEC = (
    "import { test } from './fixtures';\n\ntest('opens', async ({ page }) => {});\n"
)
WRAPPER = (
    "import argparse\n\nparser = argparse.ArgumentParser()\n"
    'parser.add_argument("--cwd", default=".")\n'
    'parser.add_argument("--test-cmd", nargs=argparse.REMAINDER, required=True)\n'
)
SMOKE = "print('smoke')\n"
WRAPPER_RUN = "python3 scripts/run_web_e2e.py --cwd . --test-cmd"
HLD = (
    "# Demo\n\n## Integration Test Plan\n\nProtected paths: scripts/verify.sh\n\n"
    "Integration results: python3 tool.py all -> build/all.xml\n\n"
    "## 6. Verification Environment\n\nTests run in temporary directories.\n"
)
TABLE_HEAD = (
    "| ID | Phase | Command | Expect | Needs |\n"
    "|----|-------|---------|--------|-------|\n"
)
FIXED_APP = "def compute() -> int:\n    return 2\n"
APP_BULLET = "- `src/app.py`\n"
DELETE_BULLET = "- `src/old.py` (delete)\n"
Row = tuple[str, str]


@pytest.fixture(autouse=True)
def isolated_host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """HOME, REAL_HOME and the lock and worker folders are folders of `tmp_path`."""
    for name, folder in (
        ("HOME", "_home"),
        ("REAL_HOME", "_home"),
        ("D3NEXUS_LOCK_DIR", "_locks"),
        ("D3NEXUS_WORKER_DIR", "_workers"),
    ):
        path = tmp_path / folder
        path.mkdir(exist_ok=True)
        monkeypatch.setenv(name, str(path))


@pytest.fixture
def tpdr() -> Any:
    """The module that builds the demo task repository."""
    return importlib.import_module("test_tpdr_done_gate_and_scope_integration")


def task_text(name: str, allowed: Sequence[str], rows: Sequence[Row]) -> str:
    """A task file whose `Allowed files` are the given bullets and whose rows are `(phase, command)` pairs."""
    table = "".join(
        f"| V{number} | {phase} | `{command}` | exit 0 | — |\n"
        for number, (phase, command) in enumerate(rows, start=1)
    )
    refs = ", ".join(f"V{number}" for number in range(1, len(rows) + 1))
    return (
        f'---\nid: "{name}"\nstatus: "todo"\nepic: "{name}"\npriority: "high"\n'
        f"completedAt: null\n---\n\n# {name}\n\n"
        "## Files\n\nAllowed files:\n"
        + "".join(f"- {bullet}\n" for bullet in allowed)
        + "\nRead-only context:\n- `README.md`\n\n"
        f"## Verification\n\n{TABLE_HEAD}{table}\n"
        f"## Definition of Done\n\n- [ ] Verified ({refs})\n\n"
        "## Stop and Report If\n\n- Unexpected error.\n\n"
        "## Decisions Already Made\n\n- Grounded architecture choice.\n"
    )


def make_repo(tmp_path: Path, name: str, files: dict[str, str]) -> Path:
    """A git repository `<tmp_path>/<name>` with the given files committed."""
    folder = tmp_path / name
    folder.mkdir()
    return support.make_repo(folder, {"README.md": "demo\n", **files})


def design(
    repo: Path,
    name: str,
    allowed: Sequence[str],
    rows: Sequence[Row],
    *flags: str,
    untracked: dict[str, str] | None = None,
) -> str:
    """Commit task `name` in an epic folder of its own and return the output of `check_task_contract.py` on it.

    `untracked` files are written after the commit, so git does not track them.
    """
    epic = f".devtool/epic/{name}"
    task = f"{epic}/task_01_{name}.md"
    support.commit(
        repo,
        f"[DEMO] Task {name}",
        {f"{epic}/{name}.md": HLD, task: task_text(name, allowed, rows)},
    )
    support.write_files(repo, untracked or {})
    done = support.run_script(
        "check_task_contract.py",
        *flags,
        "--hld",
        f"{epic}/{name}.md",
        "--tasks",
        task,
        cwd=repo,
    )
    assert "Result:" in done.stdout, done.stdout + done.stderr
    return done.stdout + done.stderr


def playwright_repo(tmp_path: Path, name: str, **files: str) -> Path:
    """A repository with the Playwright spec `tests/e2e/a.spec.ts`, the wrapper and a script that is none."""
    return make_repo(
        tmp_path,
        name,
        {
            SPEC: PLAYWRIGHT_SPEC,
            "scripts/run_web_e2e.py": WRAPPER,
            "scripts/smoke.py": SMOKE,
            "src/app.py": "def compute() -> int:\n    return 1\n",
            **files,
        },
    )


def test_gpr_hp_04_a_playwright_spec_that_a_row_repeats_three_times_passes_the_design_check(
    tmp_path: Path,
) -> None:
    """[GPR-HP-04] [Tier C - Integration] a Playwright spec that a row repeats three times passes the design check."""
    repo = playwright_repo(tmp_path, "repeats")
    run = f"playwright test {SPEC} --repeat-each=3"
    variants = (
        ("GREEN", run),
        ("GREEN", f"npx --no-install {run}"),
        ("GREEN", f"npm --prefix apps/web exec -- {run}"),
        (
            "GREEN",
            f"node node_modules/@playwright/test/cli.js test {SPEC} --repeat-each=3",
        ),
        ("TIER-C", f"playwright test {SPEC} --repeat-each 3"),
        ("GREEN", f"{WRAPPER_RUN} npx --no-install {run}"),
        ("GREEN", "playwright test --repeat-each=3"),
    )
    for number, (phase, command) in enumerate(variants):
        output = design(
            repo, f"variant_{number}", (f"`{SPEC}`",), [(phase, command)], "--design"
        )

        assert NO_REPEAT_FINDING not in output, (command, output)


def test_gpr_ec_04_a_new_package_grounds_its_own_files_and_nothing_else_does(
    tmp_path: Path,
) -> None:
    """[GPR-EC-04] [Tier C - Integration] a new package grounds its own files and nothing else does."""
    repo = make_repo(
        tmp_path,
        "packages",
        {"crates/core/Cargo.toml": "[package]\n", "src/app.py": "APP = 1\n"},
    )
    deep = "crates/api/src/http/routes/users.rs"
    lists = {
        "package": (("crates/api/Cargo.toml", deep), ()),
        "deep_alone": ((deep,), (deep,)),
        "existing_folder": (("src/new.py", "src/x/y/z.py"), ("src/x/y/z.py",)),
        "repository_root": (("new.py", "x/y/z/w.py"), ("x/y/z/w.py",)),
    }
    for name, (paths, refused) in lists.items():
        bullets = [f"`{path}` (new)" for path in paths]

        output = design(repo, name, bullets, [("GREEN", "true")], "--design")

        found = {path for path in paths if f"{path}{MISSING_DIRECTORY}" in output}
        assert found == set(refused), (name, output)


def test_gpr_st_04_a_task_that_promises_to_delete_a_file_is_done_only_when_the_file_is_gone(
    tmp_path: Path, tpdr: Any
) -> None:
    """[GPR-ST-04] [Tier C - Integration] a task that promises to delete a file is done only when the file is gone."""
    repo, mirror, features = tpdr._build_code_task_repo(tmp_path, "delete")
    edits = {
        path.relative_to(repo).as_posix(): path.read_text(encoding="utf-8").replace(
            APP_BULLET, APP_BULLET + DELETE_BULLET
        )
        for path in (mirror, features)
    }
    tpdr._commit_only(
        repo, "[DEMO] Plan the deletion", {**edits, "src/old.py": "OLD = 1\n"}
    )

    def run(kind: str) -> subprocess.CompletedProcess[str]:
        return tpdr._run_script(
            tmp_path, "run_task_checks", kind, str(mirror), cwd=repo
        )

    red = run("red")
    support.write_files(repo, {"src/app.py": FIXED_APP})
    first_verify = run("verify")
    first_status = run("status")
    support.write_files(repo, {"src/old.py": None})
    second_verify = run("verify")
    tpdr._tick_dod(mirror, features)
    second_status = run("status")

    for done in (red, first_verify, second_verify):
        assert done.returncode == 0, done.stdout + done.stderr
    assert first_status.returncode != 0, first_status.stdout
    assert (
        "condition 10: (delete) path still exists: src/old.py" in first_status.stdout
    ), first_status.stdout
    assert "done gate: PASS" in second_status.stdout, (
        second_status.stdout + second_status.stderr
    )


def test_gpr_ar_04_the_repeat_rule_covers_playwright_specs_of_new_designs_only(
    tmp_path: Path,
) -> None:
    """[GPR-AR-04] [Tier C - Integration] the repeat rule covers Playwright specs of new designs only."""
    repo = playwright_repo(tmp_path, "scope", **{"src/a.test.ts": VITEST_SPEC})
    run = f"npx --no-install playwright test {SPEC}"
    vitest = design(
        repo,
        "vitest",
        ("`src/a.test.ts`",),
        [("GREEN", "npx --no-install vitest run src/a.test.ts")],
        "--design",
    )
    deleted = design(
        repo,
        "deleted",
        (f"`{SPEC}` (delete) (amend) — replaced",),
        [("GREEN", "true")],
        "--design",
    )
    plain = design(repo, "plain", (f"`{SPEC}`",), [("GREEN", run)])
    past_gate_2 = design(
        repo,
        "past_gate_2",
        (f"`{SPEC}`",),
        [("GREEN", run)],
        "--design",
        "--allow-existing-done-new",
    )
    control = design(repo, "control", (f"`{SPEC}`",), [("GREEN", run)], "--design")

    for output in (vitest, deleted, plain, past_gate_2):
        assert NO_REPEAT_FINDING not in output, output
    assert f"{SPEC}{REPEAT_FINDING}" in control, control


def test_gpr_fr_04_a_playwright_spec_that_is_not_repeated_is_refused(
    tmp_path: Path,
) -> None:
    """[GPR-FR-04] [Tier C - Integration] a Playwright spec that is not repeated three times is refused."""
    repo = playwright_repo(
        tmp_path,
        "refused",
        **{
            "tests/fixtures/fixtures.ts": FIXTURES,
            "tests/fixtures/b.spec.ts": FIXTURE_SPEC,
        },
    )
    plain = f"npx --no-install playwright test {SPEC}"
    cases = (
        ("no_option", SPEC, [("GREEN", plain)], f"`{SPEC}`"),
        ("two", SPEC, [("GREEN", f"{plain} --repeat-each=2")], f"`{SPEC}`"),
        (
            "regression",
            SPEC,
            [("GREEN", plain), ("REGRESSION", f"{plain} --repeat-each=3")],
            f"`{SPEC}`",
        ),
        (
            "fixture",
            "tests/fixtures/b.spec.ts",
            [("GREEN", "npx --no-install playwright test tests/fixtures/b.spec.ts")],
            "`tests/fixtures/b.spec.ts`",
        ),
        (
            "new_beside",
            "tests/e2e/new.spec.ts",
            [("GREEN", f"{WRAPPER_RUN} npx --no-install playwright test")],
            "`tests/e2e/new.spec.ts` (new)",
        ),
    )
    for name, spec, rows, bullet in cases:
        output = design(repo, name, (bullet,), rows, "--design")

        assert f"{spec}{REPEAT_FINDING}" in output, (name, output)


def test_gpr_fr_10_a_delete_bullet_that_names_no_single_existing_file_is_refused(
    tmp_path: Path,
) -> None:
    """[GPR-FR-10] [Tier C - Integration] a (delete) bullet that names no single existing file is refused."""
    repo = make_repo(tmp_path, "deletions", {"src/b.py": "B = 1\n"})
    cases = (
        (
            "`src/a.py` (delete) (new)",
            "(delete) cannot be combined with (new): src/a.py",
        ),
        ("`src/*.py` (delete)", "(delete) requires an exact path: src/*.py"),
        ("`src` (delete)", "(delete) requires an exact path: src"),
        ("`src/gone.py` (delete)", "(delete) path does not exist: src/gone.py"),
    )
    for number, (bullet, finding) in enumerate(cases):
        output = design(
            repo, f"bullet_{number}", (bullet,), [("GREEN", "true")], "--design"
        )

        assert finding in output, (bullet, output)


@pytest.mark.parametrize("kind", ("absolute", "parent", "symlink", "untracked"))
def test_a_delete_path_that_git_does_not_track_does_not_exist(
    tmp_path: Path, kind: str
) -> None:
    """A (delete) path that exists on disk but that git does not track is refused, as it is without (delete)."""
    repo = make_repo(tmp_path, "tracked", {"src/b.py": "B = 1\n"})
    outside = repo.parent / "outside"
    outside.mkdir()
    (outside / "old.py").write_text("OLD = 1\n", encoding="utf-8")
    if kind == "symlink":
        (repo / "shared-contracts").symlink_to(outside)
    path = {
        "absolute": str(outside / "old.py"),
        "parent": "../outside/old.py",
        "symlink": "shared-contracts/old.py",
        "untracked": "src/draft.py",
    }[kind]

    output = design(
        repo,
        "untracked_delete",
        (f"`{path}` (delete)",),
        [("GREEN", "true")],
        "--design",
        untracked={"src/draft.py": "DRAFT = 1\n"} if kind == "untracked" else None,
    )

    assert f"(delete) path does not exist: {path}" in output, (kind, output)


def test_gpr_fr_13_a_command_that_does_not_run_playwright_on_the_spec_repeats_nothing(
    tmp_path: Path,
) -> None:
    """[GPR-FR-13] [Tier C - Integration] a command that does not run Playwright on the spec repeats nothing."""
    repo = playwright_repo(tmp_path, "commands")
    tail = f"playwright test {SPEC} --repeat-each=3"
    commands = (
        f"echo {tail}",
        f"python3 scripts/smoke.py --label {tail}",
        f"python3 scripts/smoke.py --test-cmd {tail}",
        f"python3 -c 'print(1)' {tail}",
        f"bash -c 'echo 1' {tail}",
        f"npm run {tail}",
        f"npm --userconfig {tail}",
        f"npm exec {tail}",
        f"npx -c 'echo 1' {tail}",
        f"npx --no-install vitest run {SPEC} --repeat-each=3",
        f"python3 scripts/run_web_e2e.py --cwd . {tail}",
        f"{WRAPPER_RUN} npx --no-install playwright test tests/e2e/other.spec.ts --repeat-each=3",
        f"npx --no-install playwright test {SPEC} --list --repeat-each=3",
    )
    assert len(commands) == 13
    for number, command in enumerate(commands):
        output = design(
            repo, f"command_{number}", (f"`{SPEC}`",), [("GREEN", command)], "--design"
        )

        assert f"{SPEC}{REPEAT_FINDING}" in output, (command, output)
