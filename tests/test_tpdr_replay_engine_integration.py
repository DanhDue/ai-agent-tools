"""Tier C integration tests for Task 05: Replay engine bootstrap, Run: directives, replay_proof.json, and skill docs.

Covers BDD Scenarios:
- TPDR-HP-05: replay_task_text executes Run: directives between RED and GREEN and writes a SHA-bound replay_proof.json
- TPDR-EC-05: replay_epic_in_worktree classifies missing-toolchain BLOCKED rows as R8 SKIP (environment) and supports --replay-worktree
- TPDR-ST-05: Standalone replay_task_text --run-rows exits 3 with SKIPPED summary while check_epic_readiness --replay maps it to R8 SKIP exit 0
- TPDR-AR-05: Replay engine rejects an exit-0 Run: directive writing outside Allowed files and cleans up temporary worktrees on non-zero failures
- TPDR-FR-05: Unbootstrapped replay failure recovers cleanly when re-run with --replay-worktree on a bootstrapped checkout
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
REPLAY_SCRIPT = SCRIPTS_DIR / "replay_task_text.py"
READINESS_SCRIPT = SCRIPTS_DIR / "check_epic_readiness.py"
PACKAGE_SCRIPT = SCRIPTS_DIR / "package_epic.py"
DOC_LINTER_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "doc_quality_check"
    / "resources"
    / "scripts"
    / "check_document.py"
)

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import package_epic  # noqa: E402
import replay_task_text  # noqa: E402


def _git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=check,
    )


def _isolated_env(home: Path, cwd: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["HOME"] = str(home)
    env["REAL_HOME"] = str(home)
    env["XDG_CONFIG_HOME"] = str(home / ".config")
    env["WORKSPACE_ROOT"] = str(cwd)
    for key in (
        "AGY_PROFILE",
        "ANTIGRAVITY_PROFILE",
        "AGY_PROGRAMMER_MODEL",
        "AGY_PROGRAMMER_EFFORT",
    ):
        env.pop(key, None)
    return env


def _run_script(
    script: Path,
    cwd: Path,
    args: list[str],
    *,
    home: Path,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(script), *args],
        cwd=cwd,
        env=_isolated_env(home, cwd),
        capture_output=True,
        text=True,
        check=False,
    )


def _init_repo(tmp_path: Path, name: str = "repo") -> tuple[Path, Path]:
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    repo = tmp_path / name
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.com")
    return repo, home


def _write_task_and_mirror(
    repo: Path, epic_dir: str, filename: str, epic_text: str
) -> Path:
    epic_task = repo / ".devtool" / "epic" / epic_dir / filename
    epic_task.parent.mkdir(parents=True, exist_ok=True)
    epic_task.write_text(epic_text, encoding="utf-8")

    feat_task = repo / ".devtool" / "features" / filename
    feat_task.parent.mkdir(parents=True, exist_ok=True)
    feat_text = epic_text.replace(
        f"]({epic_dir}.md)",
        f"](../epic/{epic_dir}/{epic_dir}.md)",
    )
    feat_task.write_text(feat_text, encoding="utf-8")
    return epic_task


def _build_demo_epic(
    repo: Path,
    *,
    task_filename: str = "task_01_demo.md",
    task_id: str = "task_01_demo",
    allowed_files: list[str],
    evidence_files: list[str] | None = None,
    changes_block: str = "",
    verification_rows: str,
    red_na_line: str = "",
    extra_tracked_files: dict[str, str] | None = None,
    gitignore_extra: str = "",
) -> Path:
    """Create a complete R1-R10 valid English-only demo epic committed at HEAD."""
    (repo / "README.md").write_text("# Demo Repo\n", encoding="utf-8")
    (repo / "scripts").mkdir(parents=True, exist_ok=True)
    (repo / "scripts" / "verify.sh").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    (repo / ".gitignore").write_text(
        f"build/\n__pycache__/\n*.pyc\n.pytest_cache/\n.venv/\nnode_modules/\n{gitignore_extra}",
        encoding="utf-8",
    )
    (repo / "tests").mkdir(parents=True, exist_ok=True)
    (repo / "tests" / "test_demo_integration.py").write_text(
        '"""Demo integration test."""\n\n'
        "from pathlib import Path\n\n\n"
        "def test_demo_hp_01() -> None:\n"
        '    """[DEMO-HP-01] [Tier C - Integration] Generated file contains expected token."""\n'
        '    out = Path(__file__).resolve().parents[1] / "generated_output.txt"\n'
        '    assert out.is_file() and out.read_text(encoding="utf-8").strip() == "GENERATED_OK"\n',
        encoding="utf-8",
    )
    if extra_tracked_files:
        for rel, content in extra_tracked_files.items():
            dest = repo / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")

    epic_path = repo / ".devtool" / "epic" / "demo"
    epic_path.mkdir(parents=True, exist_ok=True)

    hld = f"""# Demo Replay Epic

## Table of Contents

- [Meta Data](#meta-data)
- [Least-Confident Decisions](#least-confident-decisions)
- [Integration Test Plan](#integration-test-plan)
- [Verification Environment](#verification-environment)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Meta Data

- **Epic name**: demo
- **Status**: Planned
- **Change kind**: feature
- **Design model**: gemini-4-carbon-medium

## Least-Confident Decisions

### LCD-1: Decision one

- **Assumption**: Assumption one holds.
- **If wrong**: Adjust one.
- **Tasks**: none — fixture

### LCD-2: Decision two

- **Assumption**: Assumption two holds.
- **If wrong**: Adjust two.
- **Tasks**: none — fixture

### LCD-3: Decision three

- **Assumption**: Assumption three holds.
- **If wrong**: Adjust three.
- **Tasks**: none — fixture

## Integration Test Plan

Protected paths: scripts/verify.sh, .agents/quality/**, .devtool/epic/demo/bdd_scenarios.md

Integration test roots: tests

Integration results: python3 -m pytest -q --junitxml=build/test-results/demo-int.xml tests/test_demo_integration.py -> build/test-results/demo-int.xml

## Verification Environment

Runs in isolated temporary git repositories.

## Kanban Tasks Breakdown

1. [Task 01]({task_filename})

## Spec Errata

None.
"""
    (epic_path / "demo.md").write_text(hld, encoding="utf-8")

    bdd = """# Demo BDD Scenarios

## Table of Contents

- [Happy Path](#happy-path)

## Happy Path

```gherkin
Scenario: [DEMO-HP-01] [Tier C - Integration] Generated output exists after replay
  Given a temporary git repository with a task contract
  When replay runs
  Then generated output exists and tests pass
```
"""
    (epic_path / "bdd_scenarios.md").write_text(bdd, encoding="utf-8")

    allowed_md = "\n".join(f"- {entry}" for entry in allowed_files)
    evidence_md = ""
    if evidence_files:
        evidence_md = "\n\nEvidence files:\n" + "\n".join(
            f"- {entry}" for entry in evidence_files
        )
    red_na_block = f"\n{red_na_line}\n" if red_na_line else ""

    task_md = f"""---
id: "{task_id}"
status: "todo"
priority: "high"
assignee: null
epic: "demo"
dueDate: null
created: "2026-12-22T09:00:00Z"
modified: null
completedAt: null
labels: ["feature"]
order: "a01"
---

# Task 01: Demo Replay Task

Epic: [demo](demo.md)

## Requirement Analysis

Exercise replay directives and verification rows deterministically.

{changes_block}
## Files

Allowed files:
{allowed_md}{evidence_md}

Read-only context:
- `README.md`

## Design Rationale

Verify replay engine behavior cleanly.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `tests/test_demo_integration.py`: `test_demo_hp_01`
- **Downstream Callers**: none

### BDD SCENARIOS

Covers: DEMO-HP-01

```gherkin
Scenario: [DEMO-HP-01] [Tier C - Integration] Generated output exists after replay
  Given a temporary git repository with a task contract
  When replay runs
  Then generated output exists and tests pass
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
{verification_rows}
{red_na_block}
## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria, Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- Grounded demo replay decision for `tests/test_demo_integration.py`.

## Definition of Done

- [ ] Verification rows pass (V2, V3, V4, V5)
"""
    task_path = _write_task_and_mirror(repo, "demo", task_filename, task_md)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Add demo epic")
    return task_path


def _worktree_paths(repo: Path) -> set[Path]:
    out = _git(repo, "worktree", "list", "--porcelain").stdout
    paths: set[Path] = set()
    for line in out.splitlines():
        if line.startswith("worktree "):
            paths.add(Path(line[len("worktree ") :].strip()).resolve())
    return paths


def _make_executable_script(path: Path, body: str = "#!/bin/sh\nexit 0\n") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def test_tpdr_hp_05_replay_run_directive_and_proof_json(tmp_path: Path) -> None:
    """[TPDR-HP-05] [Tier C - Integration] replay_task_text executes Run: directives between RED and GREEN and writes a SHA-bound replay_proof.json."""
    repo, home = _init_repo(tmp_path)
    changes = (
        "## Changes\n\n"
        "Run:\n"
        "```bash\n"
        'printf "GENERATED_OK\\n" > generated_output.txt\n'
        "```\n"
    )
    rows = "\n".join(
        [
            '| V1 | RED | `python3 -m pytest -q tests/test_demo_integration.py::test_demo_hp_01` | exit 1; contains "FAILED" | — |',
            '| V2 | GREEN | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            '| V3 | REGRESSION | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            "| V4 | TIER-B | `ruff check tests/test_demo_integration.py && mypy --ignore-missing-imports tests/test_demo_integration.py` | exit 0 | — |",
            "| V5 | TIER-C | `python3 -m pytest -q --junitxml=build/test-results/demo-int.xml tests/test_demo_integration.py` | exit 0; results build/test-results/demo-int.xml | — |",
        ]
    )
    task_path = _build_demo_epic(
        repo,
        allowed_files=[
            "`generated_output.txt` (new)",
            "`tests/test_demo_integration.py`",
        ],
        changes_block=changes,
        verification_rows=rows,
    )
    head_sha = _git(repo, "rev-parse", "HEAD").stdout.strip()

    # 1. Verify standalone replay_task_text.py --run-rows inside a detached worktree so main repo stays clean
    standalone_wt = tmp_path / "standalone_wt"
    _git(repo, "worktree", "add", "--detach", str(standalone_wt), "HEAD")
    try:
        wt_task = standalone_wt / ".devtool" / "epic" / "demo" / task_path.name
        standalone = _run_script(
            REPLAY_SCRIPT,
            standalone_wt,
            [str(wt_task), "--worktree", str(standalone_wt), "--run-rows"],
            home=home,
        )
        assert standalone.returncode == 0, (
            f"Standalone replay_task_text --run-rows failed (rc={standalone.returncode}):\n"
            f"stdout:\n{standalone.stdout}\nstderr:\n{standalone.stderr}"
        )
        assert (standalone_wt / "generated_output.txt").read_text(
            encoding="utf-8"
        ).strip() == "GENERATED_OK"
    finally:
        _git(repo, "worktree", "remove", "--force", str(standalone_wt), check=False)

    # 2. Verify check_epic_readiness.py --replay runs end-to-end and writes SHA-bound replay_proof.json
    readiness = _run_script(READINESS_SCRIPT, repo, ["demo", "--replay"], home=home)
    assert readiness.returncode == 0, (
        f"check_epic_readiness --replay failed:\n{readiness.stdout}\n{readiness.stderr}"
    )
    assert "R8 PASS" in readiness.stdout
    assert "R8 FAIL" not in readiness.stdout

    proof_path = repo / ".devtool" / "epic" / "demo" / "replay_proof.json"
    assert proof_path.is_file(), (
        "Expected .devtool/epic/demo/replay_proof.json to exist"
    )
    proof = json.loads(proof_path.read_text(encoding="utf-8"))
    expected_digests = package_epic.compute_replay_proof_digests(
        repo, "demo", rev="HEAD"
    )
    assert proof["schema_version"] == 1
    assert proof["base_commit"] == head_sha
    assert proof["replayed_tasks"] == [task_path.name]
    assert proof["skipped_tasks"] == []
    assert proof["skipped_env_tasks"] == []
    assert proof["allowed_files"] == expected_digests["allowed_files"]
    assert proof["allowed_files_sha"] == expected_digests["allowed_files_sha"]
    assert proof["task_contracts_sha"] == expected_digests["task_contracts_sha"]

    # 3. Verify package_epic.py --check-only --strict-replay-proof accepts the generated proof
    strict_pkg = _run_script(
        PACKAGE_SCRIPT,
        repo,
        ["demo", "--check-only", "--strict-replay-proof"],
        home=home,
    )
    assert strict_pkg.returncode == 0, (
        f"Strict replay proof check failed:\n{strict_pkg.stdout}\n{strict_pkg.stderr}"
    )


def test_readiness_notes_a_red_row_that_replay_runs_before_its_stub(
    tmp_path: Path,
) -> None:
    """The Expect names the assertion, replay has no stub yet, and R8 passes with a note."""
    repo, home = _init_repo(tmp_path)
    changes = (
        "## Changes\n\n"
        "Create tests/test_calc.py:\n"
        "```python\n"
        "def test_double() -> None:\n"
        "    from calc import double\n\n"
        '    assert double(2) == 4, "double"\n'
        "```\n\n"
        "Create calc.py:\n"
        "```python\n"
        "def double(n: int) -> int:\n"
        "    return n * 2\n"
        "```\n"
    )
    rows = "\n".join(
        [
            '| V1 | RED | `python3 -m pytest -q --tb=short tests/test_calc.py::test_double` | exit 1; contains "AssertionError" | — |',
            '| V2 | GREEN | `python3 -m pytest -q tests/test_calc.py` | exit 0; contains "passed" | — |',
            '| V3 | REGRESSION | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            "| V4 | TIER-B | `ruff check calc.py tests/test_calc.py && mypy --ignore-missing-imports calc.py tests/test_calc.py` | exit 0 | — |",
            "| V5 | TIER-C | `python3 -m pytest -q --junitxml=build/test-results/demo-int.xml tests/test_demo_integration.py` | exit 0; results build/test-results/demo-int.xml | — |",
        ]
    )
    task_path = _build_demo_epic(
        repo,
        allowed_files=["`calc.py` (new)", "`tests/test_calc.py` (new)"],
        changes_block=changes,
        verification_rows=rows,
        extra_tracked_files={
            "generated_output.txt": "GENERATED_OK\n",
            "conftest.py": "",
        },
    )
    readiness = _run_script(READINESS_SCRIPT, repo, ["demo", "--replay"], home=home)
    assert readiness.returncode == 0, f"{readiness.stdout}\n{readiness.stderr}"
    assert "R8 FAIL" not in readiness.stdout
    assert f"R8 NOTE {task_path.name}:V1 RED " in readiness.stdout
    proof_path = repo / ".devtool" / "epic" / "demo" / "replay_proof.json"
    proof = json.loads(proof_path.read_text(encoding="utf-8"))
    assert proof["replayed_tasks"] == [task_path.name]


def test_tpdr_ec_05_replay_skip_env_and_replay_worktree(tmp_path: Path) -> None:
    """[TPDR-EC-05] [Tier C - Integration] replay_epic_in_worktree classifies missing-toolchain BLOCKED rows as R8 SKIP (environment) and supports --replay-worktree."""
    repo, home = _init_repo(tmp_path)
    changes = (
        "## Changes\n\n"
        "Run after edits:\n"
        "```sh\n"
        'printf "GENERATED_OK\\n" > generated_output.txt\n'
        "```\n"
    )
    rows = "\n".join(
        [
            '| V1 | RED | `python3 -m pytest -q tests/test_demo_integration.py::test_demo_hp_01` | exit 1; contains "FAILED" | — |',
            '| V2 | GREEN | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            '| V3 | REGRESSION | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            "| V4 | TIER-B | `ruff check tests/test_demo_integration.py && mypy --ignore-missing-imports tests/test_demo_integration.py && ./node_modules/.bin/demo_linter tests/test_demo_integration.py` | exit 0 | — |",
            "| V5 | TIER-C | `python3 -m pytest -q --junitxml=build/test-results/demo-int.xml tests/test_demo_integration.py` | exit 0; results build/test-results/demo-int.xml | — |",
        ]
    )
    task_path = _build_demo_epic(
        repo,
        allowed_files=[
            "`generated_output.txt` (new)",
            "`tests/test_demo_integration.py`",
        ],
        changes_block=changes,
        verification_rows=rows,
    )

    # 1. Unbootstrapped --replay reports R8 SKIP (environment), never R8 FAIL
    unboot = _run_script(READINESS_SCRIPT, repo, ["demo", "--replay"], home=home)
    assert unboot.returncode == 0, (
        f"Unbootstrapped --replay should exit 0 with R8 SKIP (environment):\n{unboot.stdout}\n{unboot.stderr}"
    )
    assert "R8 SKIP (environment)" in unboot.stdout
    assert "R8 FAIL" not in unboot.stdout
    assert "R8 PASS" not in unboot.stdout

    # Strict packaging must fail closed while skipped_env_tasks is non-empty (or proof absent)
    strict_fail = _run_script(
        PACKAGE_SCRIPT,
        repo,
        ["demo", "--check-only", "--strict-replay-proof"],
        home=home,
    )
    assert strict_fail.returncode != 0

    # 2. Bootstrapped --replay-worktree executes all rows and preserves the supplied worktree
    boot_wt = tmp_path / "bootstrapped_wt"
    _git(repo, "worktree", "add", "--detach", str(boot_wt), "HEAD")
    _make_executable_script(boot_wt / "node_modules" / ".bin" / "demo_linter")

    try:
        boot_run = _run_script(
            READINESS_SCRIPT,
            repo,
            ["demo", "--replay", "--replay-worktree", str(boot_wt)],
            home=home,
        )
        assert boot_run.returncode == 0, (
            f"--replay-worktree run failed:\n{boot_run.stdout}\n{boot_run.stderr}"
        )
        assert "R8 PASS" in boot_run.stdout
        assert "R8 SKIP (environment)" not in boot_run.stdout
        assert boot_wt.is_dir(), "--replay-worktree must not be deleted in finally:"

        proof = json.loads(
            (repo / ".devtool" / "epic" / "demo" / "replay_proof.json").read_text(
                encoding="utf-8"
            )
        )
        assert proof["replayed_tasks"] == [task_path.name]
        assert proof["skipped_env_tasks"] == []
    finally:
        _git(repo, "worktree", "remove", "--force", str(boot_wt), check=False)


def test_tpdr_st_05_standalone_exit_3_and_readiness_r8_skip(tmp_path: Path) -> None:
    """[TPDR-ST-05] [Tier C - Integration] Standalone replay_task_text --run-rows exits 3 with SKIPPED summary while check_epic_readiness --replay maps it to R8 SKIP exit 0."""
    repo, home = _init_repo(tmp_path)
    rows = "\n".join(
        [
            '| V1 | RED | `python3 -m pytest -q tests/test_demo_integration.py::test_demo_hp_01` | exit 1; contains "FAILED" | — |',
            '| V2 | GREEN | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            '| V3 | REGRESSION | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            "| V4 | TIER-B | `ruff check tests/test_demo_integration.py && mypy --ignore-missing-imports tests/test_demo_integration.py` | exit 0 | — |",
            "| V5 | TIER-C | `python3 -m pytest -q --junitxml=build/test-results/demo-int.xml tests/test_demo_integration.py` | exit 0; results build/test-results/demo-int.xml | — |",
        ]
    )
    task_path = _build_demo_epic(
        repo,
        allowed_files=[
            "`generated_output.txt` (new)",
            "`tests/test_demo_integration.py`",
        ],
        changes_block="",
        verification_rows=rows,
    )

    assert getattr(replay_task_text, "EXIT_SKIPPED", None) == 3

    standalone = _run_script(
        REPLAY_SCRIPT,
        repo,
        [str(task_path), "--worktree", str(repo), "--run-rows"],
        home=home,
    )
    assert standalone.returncode == 3, (
        f"Expected exit 3 on standalone skipped replay, got {standalone.returncode}:\n"
        f"stdout:\n{standalone.stdout}\nstderr:\n{standalone.stderr}"
    )
    assert "SKIPPED:" in standalone.stdout
    assert task_path.name in standalone.stdout

    readiness = _run_script(READINESS_SCRIPT, repo, ["demo", "--replay"], home=home)
    assert readiness.returncode == 0, (
        f"Expected check_epic_readiness --replay exit 0 with R8 SKIP:\n"
        f"{readiness.stdout}\n{readiness.stderr}"
    )
    assert "R8 SKIP" in readiness.stdout
    assert "R8 FAIL" not in readiness.stdout
    assert "R8 PASS" not in readiness.stdout


def test_tpdr_ar_05_run_directive_scope_guard_and_temp_worktree_cleanup(
    tmp_path: Path,
) -> None:
    """[TPDR-AR-05] [Tier C - Integration] Replay engine rejects an exit-0 Run: directive writing outside Allowed files and cleans up temporary worktrees on non-zero failures."""
    # Part (a): exit-0 Run: directive creating an undeclared file outside Allowed files
    repo_a, _home_a = _init_repo(tmp_path, name="repo_a")
    changes_a = (
        "## Changes\n\n"
        "Run:\n"
        "```bash\n"
        'printf "GENERATED_OK\\n" > generated_output.txt\n'
        'printf "ROGUE\\n" > rogue_outside_scope.txt\n'
        "```\n"
    )
    rows = "\n".join(
        [
            '| V1 | RED | `python3 -m pytest -q tests/test_demo_integration.py::test_demo_hp_01` | exit 1; contains "FAILED" | — |',
            '| V2 | GREEN | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            '| V3 | REGRESSION | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            "| V4 | TIER-B | `ruff check tests/test_demo_integration.py && mypy --ignore-missing-imports tests/test_demo_integration.py` | exit 0 | — |",
            "| V5 | TIER-C | `python3 -m pytest -q --junitxml=build/test-results/demo-int.xml tests/test_demo_integration.py` | exit 0; results build/test-results/demo-int.xml | — |",
        ]
    )
    task_a = _build_demo_epic(
        repo_a,
        allowed_files=[
            "`generated_output.txt` (new)",
            "`tests/test_demo_integration.py`",
        ],
        changes_block=changes_a,
        verification_rows=rows,
    )

    # Direct replay_task inside a worktree must fail closed on out-of-scope write
    wt_direct = tmp_path / "wt_direct"
    _git(repo_a, "worktree", "add", "--detach", str(wt_direct), "HEAD")
    try:
        wt_task_a = wt_direct / ".devtool" / "epic" / "demo" / task_a.name
        code_direct, msgs_direct = replay_task_text.replay_task(
            wt_direct, wt_task_a, wt_task_a.read_text(encoding="utf-8"), run_rows=True
        )
        assert code_direct != 0
        assert any("rogue_outside_scope.txt" in m for m in msgs_direct), msgs_direct
    finally:
        _git(repo_a, "worktree", "remove", "--force", str(wt_direct), check=False)

    # replay_epic_in_worktree with --replay-worktree must ALSO fail closed and preserve worktree
    wt_supplied = tmp_path / "wt_supplied"
    _git(repo_a, "worktree", "add", "--detach", str(wt_supplied), "HEAD")
    try:
        code_wt, msgs_wt = replay_task_text.replay_epic_in_worktree(
            repo_a, "demo", timeout=120, replay_worktree=wt_supplied
        )
        assert code_wt != 0
        assert any("rogue_outside_scope.txt" in m for m in msgs_wt), msgs_wt
        assert wt_supplied.is_dir(), "Supplied --replay-worktree must not be removed"
    finally:
        _git(repo_a, "worktree", "remove", "--force", str(wt_supplied), check=False)

    # Protected path modified by exit-0 Run: directive must also fail closed
    repo_prot, _home_prot = _init_repo(tmp_path, name="repo_prot")
    changes_prot = (
        "## Changes\n\n"
        "Run:\n"
        "```bash\n"
        'printf "GENERATED_OK\\n" > generated_output.txt\n'
        'printf "# tampered\\n" >> scripts/verify.sh\n'
        "```\n"
    )
    _build_demo_epic(
        repo_prot,
        allowed_files=[
            "`generated_output.txt` (new)",
            "`tests/test_demo_integration.py`",
            "`scripts/**`",
        ],
        changes_block=changes_prot,
        verification_rows=rows,
    )
    code_prot, msgs_prot = replay_task_text.replay_epic_in_worktree(
        repo_prot, "demo", timeout=120
    )
    assert code_prot != 0
    assert any("scripts/verify.sh" in m for m in msgs_prot), msgs_prot

    # Part (b): non-zero Run: directive inside replay_epic_in_worktree cleans up temp detached worktree
    repo_b, _home_b = _init_repo(tmp_path, name="repo_b")
    changes_b = (
        '## Changes\n\nRun:\n```bash\necho "intentional run failure"\nexit 1\n```\n'
    )
    _build_demo_epic(
        repo_b,
        allowed_files=[
            "`generated_output.txt` (new)",
            "`tests/test_demo_integration.py`",
        ],
        changes_block=changes_b,
        verification_rows=rows,
    )
    before_wts = _worktree_paths(repo_b)
    code_b, msgs_b = replay_task_text.replay_epic_in_worktree(
        repo_b, "demo", timeout=120
    )
    after_wts = _worktree_paths(repo_b)
    assert code_b != 0
    assert msgs_b
    assert after_wts == before_wts, (
        f"Temporary worktree leaked: before={before_wts}, after={after_wts}"
    )
    assert not (repo_b / ".devtool" / "epic" / "demo" / "replay_proof.json").exists()


def test_tpdr_fr_05_unbootstrapped_skip_env_recovers_with_replay_worktree(
    tmp_path: Path,
) -> None:
    """[TPDR-FR-05] [Tier C - Integration] Unbootstrapped replay failure recovers cleanly when re-run with --replay-worktree on a bootstrapped checkout."""
    repo, home = _init_repo(tmp_path)
    changes = (
        "## Changes\n\n"
        "Run:\n"
        "```bash\n"
        'printf "GENERATED_OK\\n" > generated_output.txt\n'
        "```\n"
    )
    rows = "\n".join(
        [
            '| V1 | RED | `python3 -m pytest -q tests/test_demo_integration.py::test_demo_hp_01` | exit 1; contains "FAILED" | — |',
            '| V2 | GREEN | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            '| V3 | REGRESSION | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            "| V4 | TIER-B | `ruff check tests/test_demo_integration.py && mypy --ignore-missing-imports tests/test_demo_integration.py && ./.venv/bin/local_lint_check tests/test_demo_integration.py` | exit 0 | — |",
            "| V5 | TIER-C | `python3 -m pytest -q --junitxml=build/test-results/demo-int.xml tests/test_demo_integration.py` | exit 0; results build/test-results/demo-int.xml | — |",
        ]
    )
    task_path = _build_demo_epic(
        repo,
        allowed_files=[
            "`generated_output.txt` (new)",
            "`tests/test_demo_integration.py`",
        ],
        changes_block=changes,
        verification_rows=rows,
    )
    head_sha = _git(repo, "rev-parse", "HEAD").stdout.strip()

    # Step 1: Bare replay_epic_in_worktree reports R8 SKIP (environment)
    code_bare, msgs_bare = replay_task_text.replay_epic_in_worktree(
        repo, "demo", timeout=120
    )
    assert code_bare == 0, (
        f"Expected exit 0 with R8 SKIP (environment), got {msgs_bare}"
    )
    assert any("R8 SKIP (environment)" in m for m in msgs_bare), msgs_bare

    # Step 2: Bootstrapped worktree supplied via --replay-worktree recovers and updates replay_proof.json
    boot_wt = tmp_path / "boot_wt_recover"
    _git(repo, "worktree", "add", "--detach", str(boot_wt), "HEAD")
    _make_executable_script(boot_wt / ".venv" / "bin" / "local_lint_check")

    try:
        res = _run_script(
            READINESS_SCRIPT,
            repo,
            ["demo", "--replay", "--replay-worktree", str(boot_wt)],
            home=home,
        )
        assert res.returncode == 0, (
            f"Recovery replay failed:\n{res.stdout}\n{res.stderr}"
        )
        assert "R8 PASS" in res.stdout
        assert boot_wt.is_dir()

        proof_path = repo / ".devtool" / "epic" / "demo" / "replay_proof.json"
        assert proof_path.is_file()
        proof = json.loads(proof_path.read_text(encoding="utf-8"))
        assert proof["base_commit"] == head_sha
        assert proof["replayed_tasks"] == [task_path.name]
        assert proof["skipped_env_tasks"] == []

        strict_ok = _run_script(
            PACKAGE_SCRIPT,
            repo,
            ["demo", "--check-only", "--strict-replay-proof"],
            home=home,
        )
        assert strict_ok.returncode == 0, (
            f"Strict replay proof check failed after recovery:\n{strict_ok.stdout}\n{strict_ok.stderr}"
        )
    finally:
        _git(repo, "worktree", "remove", "--force", str(boot_wt), check=False)


@pytest.mark.parametrize(
    "missing_cmd",
    [
        "python3 scripts/nonexistent_repo_script.py",
        "bash scripts/nonexistent_repo_script.sh",
        "./scripts/nonexistent_repo_script.sh",
    ],
)
def test_missing_repo_script_when_interpreter_exists_remains_r8_fail(
    tmp_path: Path, missing_cmd: str
) -> None:
    """Missing repository scripts or test targets when the interpreter exists must remain R8 FAIL."""
    repo, home = _init_repo(tmp_path)
    changes = (
        "## Changes\n\n"
        "Run:\n"
        "```bash\n"
        'printf "GENERATED_OK\\n" > generated_output.txt\n'
        "```\n"
    )
    rows = "\n".join(
        [
            '| V1 | RED | `python3 -m pytest -q tests/test_demo_integration.py::test_demo_hp_01` | exit 1; contains "FAILED" | — |',
            '| V2 | GREEN | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            '| V3 | REGRESSION | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            f"| V4 | TIER-B | `ruff check tests/test_demo_integration.py && mypy --ignore-missing-imports tests/test_demo_integration.py && {missing_cmd}` | exit 0 | — |",
            "| V5 | TIER-C | `python3 -m pytest -q --junitxml=build/test-results/demo-int.xml tests/test_demo_integration.py` | exit 0; results build/test-results/demo-int.xml | — |",
        ]
    )
    _build_demo_epic(
        repo,
        allowed_files=[
            "`generated_output.txt` (new)",
            "`tests/test_demo_integration.py`",
        ],
        changes_block=changes,
        verification_rows=rows,
    )
    res = _run_script(READINESS_SCRIPT, repo, ["demo", "--replay"], home=home)
    assert res.returncode == 1, (
        f"Expected R8 FAIL for missing repo script ({missing_cmd}):\n{res.stdout}\n{res.stderr}"
    )
    assert "R8 FAIL" in res.stdout
    assert "R8 SKIP (environment)" not in res.stdout


def test_preflight_detects_missing_npx_bin_and_missing_path_binary(
    tmp_path: Path,
) -> None:
    """Explicit preflight detects missing node_modules/.bin/<bin> for npx --no-install and missing PATH tools."""
    wt = tmp_path / "wt"
    wt.mkdir()

    # npx --no-install without node_modules/.bin/vitest -> missing toolchain
    reason_npx_missing = replay_task_text._missing_toolchain_reason(
        "npx --no-install vitest run tests/app.test.ts", wt, 1, ""
    )
    assert reason_npx_missing is not None

    # Create executable node_modules/.bin/vitest -> if npx exists on PATH, preflight returns None
    _make_executable_script(wt / "node_modules" / ".bin" / "vitest")
    if replay_task_text.shutil.which("npx") is not None:
        assert (
            replay_task_text._missing_toolchain_reason(
                "npx --no-install vitest run tests/app.test.ts", wt, 1, ""
            )
            is None
        )

    # Missing bare binary -> detected via shutil.which
    reason_missing_bin = replay_task_text._missing_toolchain_reason(
        "nonexistent_tpdr_tool_99999 --check app.py", wt, 127, "command not found"
    )
    assert reason_missing_bin is not None
    assert "nonexistent_tpdr_tool_99999" in reason_missing_bin

    # Existing interpreter with missing script -> NOT missing toolchain
    assert (
        replay_task_text._missing_toolchain_reason(
            "python3 scripts/missing.py", wt, 2, "No such file or directory"
        )
        is None
    )

    # Short-circuit on exit_code == 0 (or timeout None) even if an unexecuted branch names a missing binary
    assert (
        replay_task_text._missing_toolchain_reason(
            "echo ok || nonexistent_tpdr_tool_99999", wt, 0, "ok"
        )
        is None
    )
    assert (
        replay_task_text._missing_toolchain_reason(
            "nonexistent_tpdr_tool_99999", wt, None, ""
        )
        is None
    )

    # Non-POSIX interpreter -c must NOT parse script source as shell commands
    assert (
        replay_task_text._missing_toolchain_reason(
            'python3 -c "import sys; sys.exit(1)"', wt, 1, ""
        )
        is None
    )
    assert (
        replay_task_text._missing_toolchain_reason(
            'python3 -B -c "assert False"', wt, 1, ""
        )
        is None
    )
    assert (
        replay_task_text._missing_toolchain_reason(
            'python3 -c "import os; os._exit(127)"', wt, 127, ""
        )
        is None
    )
    assert (
        replay_task_text._missing_toolchain_reason(
            "bash -c \"python3 -c 'import sys; sys.exit(1)'\"", wt, 1, ""
        )
        is None
    )

    # POSIX shell -c still recurses to detect genuinely missing tools
    assert (
        replay_task_text._missing_toolchain_reason(
            'bash -c "nonexistent_tpdr_tool_99999"', wt, 127, "command not found"
        )
        is not None
    )
    assert (
        replay_task_text._missing_toolchain_reason(
            'bash -euo pipefail -c "nonexistent_tpdr_tool_99999"',
            wt,
            127,
            "command not found",
        )
        is not None
    )
    assert (
        replay_task_text._missing_toolchain_reason(
            'sh -e -c "nonexistent_tpdr_tool_99999"', wt, 127, "not found"
        )
        is not None
    )

    # Genuine missing tools inside shell grouping/negation remain detected, while missing repo scripts stay None
    (wt / "sub").mkdir()
    assert (
        replay_task_text._missing_toolchain_reason(
            "(cd sub && ./.venv/bin/missing_local_tool)", wt, 127, ""
        )
        is not None
    )
    assert (
        replay_task_text._missing_toolchain_reason(
            "{ echo hi; ./node_modules/.bin/missing_local_tool; }", wt, 127, ""
        )
        is not None
    )
    assert (
        replay_task_text._missing_toolchain_reason(
            "! nonexistent_tpdr_tool_99999", wt, 127, "command not found"
        )
        is not None
    )
    assert (
        replay_task_text._missing_toolchain_reason(
            "(cd sub && true) && ./scripts/nonexistent_repo_script.sh",
            wt,
            127,
            "No such file or directory",
        )
        is None
    )
    assert (
        replay_task_text._missing_toolchain_reason(
            'grep -q missing <<< "hello"', wt, 1, ""
        )
        is None
    )


def test_failing_python_c_row_and_run_directive_remain_r8_fail(
    tmp_path: Path,
) -> None:
    """Failing python3 -c verification rows and Run: directives must stay R8 FAIL, never R8 SKIP (environment)."""
    # Case 1: failing python3 -c in a verification row
    repo_row, home_row = _init_repo(tmp_path, name="repo_py_row")
    changes_ok = (
        "## Changes\n\n"
        "Run:\n"
        "```bash\n"
        'printf "GENERATED_OK\\n" > generated_output.txt\n'
        "```\n"
    )
    rows_py_fail = "\n".join(
        [
            '| V1 | RED | `python3 -m pytest -q tests/test_demo_integration.py::test_demo_hp_01` | exit 1; contains "FAILED" | — |',
            '| V2 | GREEN | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            '| V3 | REGRESSION | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            '| V4 | TIER-B | `ruff check tests/test_demo_integration.py && mypy --ignore-missing-imports tests/test_demo_integration.py && python3 -c "import sys; sys.exit(1)"` | exit 0 | — |',
            "| V5 | TIER-C | `python3 -m pytest -q --junitxml=build/test-results/demo-int.xml tests/test_demo_integration.py` | exit 0; results build/test-results/demo-int.xml | — |",
        ]
    )
    _build_demo_epic(
        repo_row,
        allowed_files=[
            "`generated_output.txt` (new)",
            "`tests/test_demo_integration.py`",
        ],
        changes_block=changes_ok,
        verification_rows=rows_py_fail,
    )
    res_row = _run_script(
        READINESS_SCRIPT, repo_row, ["demo", "--replay"], home=home_row
    )
    assert res_row.returncode == 1, (
        f"Expected R8 FAIL for failing python3 -c row:\n{res_row.stdout}\n{res_row.stderr}"
    )
    assert "R8 FAIL" in res_row.stdout
    assert "R8 SKIP (environment)" not in res_row.stdout

    # Case 2: failing python3 -c in a Run: directive
    repo_run, home_run = _init_repo(tmp_path, name="repo_py_run")
    changes_py_fail = (
        "## Changes\n\n"
        "Run:\n"
        "```bash\n"
        "python3 -c \"import sys; assert False, 'boom'\"\n"
        "```\n"
    )
    rows_ok = "\n".join(
        [
            '| V1 | RED | `python3 -m pytest -q tests/test_demo_integration.py::test_demo_hp_01` | exit 1; contains "FAILED" | — |',
            '| V2 | GREEN | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            '| V3 | REGRESSION | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            "| V4 | TIER-B | `ruff check tests/test_demo_integration.py && mypy --ignore-missing-imports tests/test_demo_integration.py` | exit 0 | — |",
            "| V5 | TIER-C | `python3 -m pytest -q --junitxml=build/test-results/demo-int.xml tests/test_demo_integration.py` | exit 0; results build/test-results/demo-int.xml | — |",
        ]
    )
    _build_demo_epic(
        repo_run,
        allowed_files=[
            "`generated_output.txt` (new)",
            "`tests/test_demo_integration.py`",
        ],
        changes_block=changes_py_fail,
        verification_rows=rows_ok,
    )
    res_run = _run_script(
        READINESS_SCRIPT, repo_run, ["demo", "--replay"], home=home_run
    )
    assert res_run.returncode == 1, (
        f"Expected R8 FAIL for failing python3 -c Run: directive:\n{res_run.stdout}\n{res_run.stderr}"
    )
    assert "R8 FAIL" in res_run.stdout
    assert "R8 SKIP (environment)" not in res_run.stdout


@pytest.mark.parametrize(
    "heredoc_script",
    [
        (
            "cat <<'EOF' > generated_output.txt\n"
            "nonexistent_word_in_heredoc_body\n"
            "another_fake_token && third_fake_token\n"
            "EOF\n"
            "exit 1\n"
        ),
        (
            "python3 - <<'PY'\n"
            "import sys\n"
            "from pathlib import Path\n"
            'Path("generated_output.txt").write_text("BAD\\n", encoding="utf-8")\n'
            "sys.exit(1)\n"
            "PY\n"
        ),
        (
            "cat <<-EOF > generated_output.txt\n"
            "\tnonexistent_tabbed_heredoc_token\n"
            "\tEOF\n"
            "false\n"
        ),
    ],
)
def test_failing_heredoc_run_directive_remains_r8_fail(
    tmp_path: Path, heredoc_script: str
) -> None:
    """Failing multi-line heredoc Run: blocks must stay R8 FAIL, never R8 SKIP (environment)."""
    repo, home = _init_repo(tmp_path)
    changes = f"## Changes\n\nRun:\n```bash\n{heredoc_script}```\n"
    rows = "\n".join(
        [
            '| V1 | RED | `python3 -m pytest -q tests/test_demo_integration.py::test_demo_hp_01` | exit 1; contains "FAILED" | — |',
            '| V2 | GREEN | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            '| V3 | REGRESSION | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            "| V4 | TIER-B | `ruff check tests/test_demo_integration.py && mypy --ignore-missing-imports tests/test_demo_integration.py` | exit 0 | — |",
            "| V5 | TIER-C | `python3 -m pytest -q --junitxml=build/test-results/demo-int.xml tests/test_demo_integration.py` | exit 0; results build/test-results/demo-int.xml | — |",
        ]
    )
    _build_demo_epic(
        repo,
        allowed_files=[
            "`generated_output.txt` (new)",
            "`tests/test_demo_integration.py`",
        ],
        changes_block=changes,
        verification_rows=rows,
    )
    res = _run_script(READINESS_SCRIPT, repo, ["demo", "--replay"], home=home)
    assert res.returncode == 1, (
        f"Expected R8 FAIL for failing heredoc Run: block:\n{res.stdout}\n{res.stderr}"
    )
    assert "R8 FAIL" in res.stdout
    assert "R8 SKIP (environment)" not in res.stdout


@pytest.mark.parametrize(
    "shell_syntax_cmd",
    [
        "[[ -f nonexistent_marker.txt ]]",
        "[[ -f generated_output.txt && -f nonexistent_marker.txt ]]",
        '! grep -q "GENERATED_OK" generated_output.txt',
        "(cd tests && false)",
        '(cd tests && python3 -c "import sys; sys.exit(1)")',
        "{ echo checking; false; }",
        "{ echo checking; false; } > /dev/null 2>&1",
        "(( 1 == 2 ))",
    ],
)
def test_failing_shell_syntax_rows_remain_r8_fail(
    tmp_path: Path, shell_syntax_cmd: str
) -> None:
    """Failing rows using [[, !, subshells, brace groups, or arithmetic must stay R8 FAIL."""
    repo, home = _init_repo(tmp_path)
    changes = (
        "## Changes\n\n"
        "Run:\n"
        "```bash\n"
        'printf "GENERATED_OK\\n" > generated_output.txt\n'
        "```\n"
    )
    rows = "\n".join(
        [
            '| V1 | RED | `python3 -m pytest -q tests/test_demo_integration.py::test_demo_hp_01` | exit 1; contains "FAILED" | — |',
            '| V2 | GREEN | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            '| V3 | REGRESSION | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            f"| V4 | TIER-B | `ruff check tests/test_demo_integration.py && mypy --ignore-missing-imports tests/test_demo_integration.py && {shell_syntax_cmd}` | exit 0 | — |",
            "| V5 | TIER-C | `python3 -m pytest -q --junitxml=build/test-results/demo-int.xml tests/test_demo_integration.py` | exit 0; results build/test-results/demo-int.xml | — |",
        ]
    )
    _build_demo_epic(
        repo,
        allowed_files=[
            "`generated_output.txt` (new)",
            "`tests/test_demo_integration.py`",
        ],
        changes_block=changes,
        verification_rows=rows,
    )
    res = _run_script(READINESS_SCRIPT, repo, ["demo", "--replay"], home=home)
    assert res.returncode == 1, (
        f"Expected R8 FAIL for shell-syntax row ({shell_syntax_cmd}):\n{res.stdout}\n{res.stderr}"
    )
    assert "R8 FAIL" in res.stdout
    assert "R8 SKIP (environment)" not in res.stdout


def test_exit_zero_mismatch_on_red_or_green_row_remains_r8_fail(
    tmp_path: Path,
) -> None:
    """An exit-0 RED or GREEN expectation mismatch must stay R8 FAIL even with an unexecuted missing fallback."""
    # Case 1: RED row exits 0 when exit 1 was expected
    repo_red, home_red = _init_repo(tmp_path, name="repo_red_zero")
    changes = (
        "## Changes\n\n"
        "Run:\n"
        "```bash\n"
        'printf "GENERATED_OK\\n" > generated_output.txt\n'
        "```\n"
    )
    rows_red = "\n".join(
        [
            '| V1 | RED | `test 0 -eq 1 && nonexistent_tpdr_tool_99999; echo "already_passing"` | exit 1; contains "FAILED" | — |',
            '| V2 | GREEN | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            '| V3 | REGRESSION | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            "| V4 | TIER-B | `ruff check tests/test_demo_integration.py && mypy --ignore-missing-imports tests/test_demo_integration.py` | exit 0 | — |",
            "| V5 | TIER-C | `python3 -m pytest -q --junitxml=build/test-results/demo-int.xml tests/test_demo_integration.py` | exit 0; results build/test-results/demo-int.xml | — |",
        ]
    )
    _build_demo_epic(
        repo_red,
        allowed_files=[
            "`generated_output.txt` (new)",
            "`tests/test_demo_integration.py`",
        ],
        changes_block=changes,
        verification_rows=rows_red,
    )
    res_red = _run_script(
        READINESS_SCRIPT, repo_red, ["demo", "--replay"], home=home_red
    )
    assert res_red.returncode == 1, (
        f"Expected R8 FAIL when RED exits 0:\n{res_red.stdout}\n{res_red.stderr}"
    )
    assert "R8 FAIL" in res_red.stdout
    assert "R8 SKIP (environment)" not in res_red.stdout

    # Case 2: GREEN row exits 0 but output lacks required token
    repo_green, home_green = _init_repo(tmp_path, name="repo_green_zero")
    rows_green = "\n".join(
        [
            '| V1 | RED | `python3 -m pytest -q tests/test_demo_integration.py::test_demo_hp_01` | exit 1; contains "FAILED" | — |',
            '| V2 | GREEN | `test 0 -eq 1 && nonexistent_tpdr_tool_99999; echo "wrong_output"` | exit 0; contains "EXPECTED_MARKER" | — |',
            '| V3 | REGRESSION | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            "| V4 | TIER-B | `ruff check tests/test_demo_integration.py && mypy --ignore-missing-imports tests/test_demo_integration.py` | exit 0 | — |",
            "| V5 | TIER-C | `python3 -m pytest -q --junitxml=build/test-results/demo-int.xml tests/test_demo_integration.py` | exit 0; results build/test-results/demo-int.xml | — |",
        ]
    )
    _build_demo_epic(
        repo_green,
        allowed_files=[
            "`generated_output.txt` (new)",
            "`tests/test_demo_integration.py`",
        ],
        changes_block=changes,
        verification_rows=rows_green,
    )
    res_green = _run_script(
        READINESS_SCRIPT, repo_green, ["demo", "--replay"], home=home_green
    )
    assert res_green.returncode == 1, (
        f"Expected R8 FAIL when GREEN exits 0 without expected token:\n{res_green.stdout}\n{res_green.stderr}"
    )
    assert "R8 FAIL" in res_green.stdout
    assert "R8 SKIP (environment)" not in res_green.stdout


def test_temp_worktree_executes_project_bootstrap_and_manifest_bootstrap(
    tmp_path: Path,
) -> None:
    """Temporary worktree runs project bootstrap_worktree.sh or manifest bootstrap commands when present."""
    # Case 1: project scripts/bootstrap_worktree.sh
    repo_sh, home_sh = _init_repo(tmp_path, name="repo_sh")
    changes = (
        "## Changes\n\n"
        "Run:\n"
        "```bash\n"
        'printf "GENERATED_OK\\n" > generated_output.txt\n'
        "```\n"
    )
    rows_sh = "\n".join(
        [
            '| V1 | RED | `python3 -m pytest -q tests/test_demo_integration.py::test_demo_hp_01` | exit 1; contains "FAILED" | — |',
            '| V2 | GREEN | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            '| V3 | REGRESSION | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            "| V4 | TIER-B | `ruff check tests/test_demo_integration.py && mypy --ignore-missing-imports tests/test_demo_integration.py && ./.venv/bin/boot_tool` | exit 0 | — |",
            "| V5 | TIER-C | `python3 -m pytest -q --junitxml=build/test-results/demo-int.xml tests/test_demo_integration.py` | exit 0; results build/test-results/demo-int.xml | — |",
        ]
    )
    bootstrap_sh = (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        'WT="${1:-.}"\n'
        'mkdir -p "$WT/.venv/bin"\n'
        'printf "#!/bin/sh\\nexit 0\\n" > "$WT/.venv/bin/boot_tool"\n'
        'chmod +x "$WT/.venv/bin/boot_tool"\n'
    )
    _build_demo_epic(
        repo_sh,
        allowed_files=[
            "`generated_output.txt` (new)",
            "`tests/test_demo_integration.py`",
        ],
        changes_block=changes,
        verification_rows=rows_sh,
        extra_tracked_files={"scripts/bootstrap_worktree.sh": bootstrap_sh},
    )
    res_sh = _run_script(READINESS_SCRIPT, repo_sh, ["demo", "--replay"], home=home_sh)
    assert res_sh.returncode == 0, (
        f"bootstrap_worktree.sh replay failed:\n{res_sh.stdout}\n{res_sh.stderr}"
    )
    assert "R8 PASS" in res_sh.stdout

    # Case 2: manifest bootstrap commands in .agents/quality/custom-quality.json
    repo_m, home_m = _init_repo(tmp_path, name="repo_manifest")
    manifest = {
        "bootstrap": [
            [
                "bash",
                "-c",
                "mkdir -p .venv/bin && printf '#!/bin/sh\\nexit 0\\n' > .venv/bin/boot_tool && chmod +x .venv/bin/boot_tool",
            ]
        ]
    }
    _build_demo_epic(
        repo_m,
        allowed_files=[
            "`generated_output.txt` (new)",
            "`tests/test_demo_integration.py`",
        ],
        changes_block=changes,
        verification_rows=rows_sh,
        extra_tracked_files={
            ".agents/quality/custom-quality.json": json.dumps(manifest, indent=2)
        },
    )
    res_m = _run_script(READINESS_SCRIPT, repo_m, ["demo", "--replay"], home=home_m)
    assert res_m.returncode == 0, (
        f"manifest bootstrap replay failed:\n{res_m.stdout}\n{res_m.stderr}"
    )
    assert "R8 PASS" in res_m.stdout


def test_replay_worktree_rejects_head_mismatch_and_dirty_non_epic_changes(
    tmp_path: Path,
) -> None:
    """--replay-worktree fails closed on HEAD mismatch or dirty non-epic changes without deleting the worktree."""
    repo, _home = _init_repo(tmp_path)
    changes = (
        "## Changes\n\n"
        "Run:\n"
        "```bash\n"
        'printf "GENERATED_OK\\n" > generated_output.txt\n'
        "```\n"
    )
    rows = "\n".join(
        [
            '| V1 | RED | `python3 -m pytest -q tests/test_demo_integration.py::test_demo_hp_01` | exit 1; contains "FAILED" | — |',
            '| V2 | GREEN | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            '| V3 | REGRESSION | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            "| V4 | TIER-B | `ruff check tests/test_demo_integration.py && mypy --ignore-missing-imports tests/test_demo_integration.py` | exit 0 | — |",
            "| V5 | TIER-C | `python3 -m pytest -q --junitxml=build/test-results/demo-int.xml tests/test_demo_integration.py` | exit 0; results build/test-results/demo-int.xml | — |",
        ]
    )
    _build_demo_epic(
        repo,
        allowed_files=[
            "`generated_output.txt` (new)",
            "`tests/test_demo_integration.py`",
        ],
        changes_block=changes,
        verification_rows=rows,
    )

    # Dirty non-epic change in matching-HEAD worktree -> rejected without deleting worktree
    dirty_wt = tmp_path / "dirty_wt"
    _git(repo, "worktree", "add", "--detach", str(dirty_wt), "HEAD")
    (dirty_wt / "README.md").write_text("# Dirty\n", encoding="utf-8")
    try:
        code_dirty, msgs_dirty = replay_task_text.replay_epic_in_worktree(
            repo, "demo", timeout=120, replay_worktree=dirty_wt
        )
        assert code_dirty != 0
        assert any("dirty" in m.lower() for m in msgs_dirty), msgs_dirty
        assert dirty_wt.is_dir()
    finally:
        _git(repo, "worktree", "remove", "--force", str(dirty_wt), check=False)

    # Advance HEAD in repo while stale_wt stays at older commit -> rejected without deleting worktree
    stale_wt = tmp_path / "stale_wt"
    _git(repo, "worktree", "add", "--detach", str(stale_wt), "HEAD")
    (repo / "README.md").write_text("# Advanced\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-q", "-m", "Advance HEAD")
    try:
        code_stale, msgs_stale = replay_task_text.replay_epic_in_worktree(
            repo, "demo", timeout=120, replay_worktree=stale_wt
        )
        assert code_stale != 0
        assert any("HEAD" in m for m in msgs_stale), msgs_stale
        assert stale_wt.is_dir()
    finally:
        _git(repo, "worktree", "remove", "--force", str(stale_wt), check=False)


def test_derived_evidence_ordering_and_vi_md_exclusion(tmp_path: Path) -> None:
    """Non-derived Evidence files are checked after MEASURE, (derived) after GREEN/verify, and *.vi.md is excluded."""
    repo, _home = _init_repo(tmp_path)
    changes = (
        "## Changes\n\n"
        "Run:\n"
        "```bash\n"
        'printf "GENERATED_OK\\n" > generated_output.txt\n'
        "```\n"
    )
    rows = "\n".join(
        [
            "| V1 | MEASURE | `mkdir -p .devtool/epic/demo/evidence && printf '{\"ok\": true}\\n' > .devtool/epic/demo/evidence/raw.json` | exit 0 | — |",
            '| V2 | GREEN | `printf "# Summary\\n" > .devtool/epic/demo/evidence/summary.md && python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            '| V3 | REGRESSION | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |',
            "| V4 | TIER-B | `ruff check tests/test_demo_integration.py && mypy --ignore-missing-imports tests/test_demo_integration.py` | exit 0 | — |",
            "| V5 | TIER-C | `python3 -m pytest -q --junitxml=build/test-results/demo-int.xml tests/test_demo_integration.py` | exit 0; results build/test-results/demo-int.xml | — |",
        ]
    )
    task_path = _build_demo_epic(
        repo,
        allowed_files=[
            "`generated_output.txt` (new)",
            "`tests/test_demo_integration.py`",
        ],
        evidence_files=[
            "`.devtool/epic/demo/evidence/raw.json` (new)",
            "`.devtool/epic/demo/evidence/summary.md` (derived)",
        ],
        changes_block=changes,
        verification_rows=rows,
        red_na_line="RED: n/a — measurement and derived summary verification",
    )
    # Plant a malformed *.vi.md mirror that would fail if ever parsed or executed
    (repo / ".devtool" / "epic" / "demo" / "task_01_demo.vi.md").write_text(
        "Run:\n```bash\nexit 99\n```\n", encoding="utf-8"
    )
    (repo / ".devtool" / "features" / "task_01_demo.vi.md").write_text(
        "Run:\n```bash\nexit 99\n```\n", encoding="utf-8"
    )

    code, msgs = replay_task_text.replay_epic_in_worktree(repo, "demo", timeout=120)
    assert code == 0, f"Derived evidence replay failed: {msgs}"
    proof = json.loads(
        (repo / ".devtool" / "epic" / "demo" / "replay_proof.json").read_text(
            encoding="utf-8"
        )
    )
    assert proof["replayed_tasks"] == [task_path.name]
    assert all(not name.endswith(".vi.md") for name in proof["replayed_tasks"])

    # Missing (derived) evidence file after GREEN/verify must fail closed
    broken_text = task_path.read_text(encoding="utf-8").replace(
        'printf "# Summary\\n" > .devtool/epic/demo/evidence/summary.md && ',
        "",
    )
    _write_task_and_mirror(repo, "demo", task_path.name, broken_text)
    code_fail, msgs_fail = replay_task_text.replay_epic_in_worktree(
        repo, "demo", timeout=120
    )
    assert code_fail != 0
    assert any("summary.md" in m for m in msgs_fail), msgs_fail


def test_skill_docs_frontmatter_lint_and_required_guidance() -> None:
    """Updated dev-designer and dev-implementation docs keep valid frontmatter, pass check_document.py, and document all new rules."""
    designer_skill = REPO_ROOT / "skills" / "dev-designer" / "SKILL.md"
    designer_templates = (
        REPO_ROOT
        / "skills"
        / "dev-designer"
        / "references"
        / "task-template-examples.md"
    )
    designer_rows = (
        REPO_ROOT / "skills" / "dev-designer" / "references" / "verification-rows.md"
    )
    impl_skill = REPO_ROOT / "skills" / "dev-implementation" / "SKILL.md"
    worker_rules = (
        REPO_ROOT
        / "skills"
        / "dev-implementation"
        / "references"
        / "worker-execution-rules.md"
    )

    # 1. SKILL.md frontmatter must contain exactly `name` and `description`
    for skill_doc in (designer_skill, impl_skill):
        text = skill_doc.read_text(encoding="utf-8")
        assert text.startswith("---\n"), f"{skill_doc} missing frontmatter"
        fm = text.split("\n---\n", 1)[0].splitlines()[1:]
        keys = {line.split(":", 1)[0].strip() for line in fm if ":" in line}
        assert keys == {"name", "description"}, (
            f"{skill_doc} unexpected frontmatter keys: {keys}"
        )

    # 2. Markdown lint via check_document.py passes with 0 findings
    lint = subprocess.run(
        [
            sys.executable,
            "-B",
            str(DOC_LINTER_SCRIPT),
            str(designer_skill),
            str(designer_templates),
            str(designer_rows),
            str(impl_skill),
            str(worker_rules),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert lint.returncode == 0, (
        f"check_document.py failed:\n{lint.stdout}\n{lint.stderr}"
    )

    # 3. Verify required guidance anchors across designer docs
    ds_text = designer_skill.read_text(encoding="utf-8")
    dt_text = designer_templates.read_text(encoding="utf-8")
    dr_text = designer_rows.read_text(encoding="utf-8")

    # #2099: Hub Mode task_01 owns .agents/contract_sync.json, removed from final Tier C task default
    assert "on the final Tier C task—`.agents/contract_sync.json`" not in ds_text
    hub_section = dt_text.split("### Case A — Hub Mode", 1)[1].split(
        "### Case B — Satellite Mode", 1
    )[0]
    assert ".agents/contract_sync.json" in hub_section
    assert "sync_contracts.py" in hub_section

    # #0052, #2399, #2149, #2115, #2401, #2350, #2203, #2471
    combined_designer = ds_text + "\n" + dt_text + "\n" + dr_text
    for required_token in (
        "is_valid_integration_provenance",
        "FLUTTER_DEVICE",
        "(derived)",
        "measurement-only",
        "dart analyze",
        "single-line",
        "same-epic",
    ):
        assert required_token.lower() in combined_designer.lower(), (
            f"Missing required designer doc guidance: {required_token}"
        )

    # 4. Verify required guidance anchors across implementation docs
    is_text = impl_skill.read_text(encoding="utf-8")
    wr_text = worker_rules.read_text(encoding="utf-8")
    combined_impl = is_text + "\n" + wr_text
    for required_token in (
        "sweep-observations",
        "duplicate",
        "package_epic.py",
        "--check-only",
        "rerun_after_failure",
        "runtime",
        "replay_proof.json",
    ):
        assert required_token.lower() in combined_impl.lower(), (
            f"Missing required implementation doc guidance: {required_token}"
        )
