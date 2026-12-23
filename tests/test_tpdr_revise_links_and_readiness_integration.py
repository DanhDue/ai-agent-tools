"""Tier C integration tests for Task 03: Stage 3 revise heartbeat, --check-only, links, anchors, and readiness gates.

Covers BDD Scenarios:
- TPDR-HP-03: package_epic --revise preserves Stage 3 heartbeat, --check-only validates without writes,
  and mirror links keep paragraph-scoped inline code intact
- TPDR-EC-03: Done tasks are exempted from check_surgical_anchors and dart analyze whole-package dir
  triggers a gitignored-codegen warning
- TPDR-ST-03: Mid-Stage-3 amendment passes readiness --post-design without rewinding Stage 3,
  while default R1 readiness and packaging reject unowned contract_map and pr_impact triggers
- TPDR-AR-03: package_epic --check-only rejects wrapped errata headings and refuses to mutate handoff.md
- TPDR-FR-03: Mirror link rewriter recovers cleanly from unmatched backticks without failing R2 mirror parity
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
KIT_SCRIPTS_DIR = REPO_ROOT / "scripts"
IMPL_SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
PACKAGE_SCRIPT = IMPL_SCRIPTS_DIR / "package_epic.py"
SYNC_SCRIPT = IMPL_SCRIPTS_DIR / "sync_task_status.py"
CONTRACT_SCRIPT = IMPL_SCRIPTS_DIR / "check_task_contract.py"
READINESS_SCRIPT = IMPL_SCRIPTS_DIR / "check_epic_readiness.py"

for _path in (KIT_SCRIPTS_DIR, IMPL_SCRIPTS_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import _state_envelope  # noqa: E402
import package_epic  # noqa: E402
import sync_task_status  # noqa: E402


def _isolated_env(home: Path, cwd: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["HOME"] = str(home)
    env["REAL_HOME"] = str(home)
    env["XDG_CONFIG_HOME"] = str(home / ".config")
    env["WORKSPACE_ROOT"] = str(cwd)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_AUTHOR_NAME"] = "Test Dev"
    env["GIT_AUTHOR_EMAIL"] = "test@example.com"
    env["GIT_COMMITTER_NAME"] = "Test Dev"
    env["GIT_COMMITTER_EMAIL"] = "test@example.com"
    for key in (
        "AGY_PROFILE",
        "ANTIGRAVITY_PROFILE",
        "AGY_PROGRAMMER_MODEL",
        "AGY_PROGRAMMER_EFFORT",
    ):
        env.pop(key, None)
    return env


def _git(
    cwd: Path, *args: str, home: Path, check: bool = True
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        env=_isolated_env(home, cwd),
        capture_output=True,
        text=True,
        check=check,
    )


def _run_script(
    script: Path, cwd: Path, args: list[str], *, home: Path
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
    home = tmp_path / f"{name}_home"
    home.mkdir(parents=True, exist_ok=True)
    repo = tmp_path / name
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main", home=home)
    _git(repo, "config", "user.name", "Test Dev", home=home)
    _git(repo, "config", "user.email", "test@example.com", home=home)
    (repo / ".gitignore").write_text(
        ".devtool/state/\n.devtool/logs/\n.worktrees/\nbuild/\n*.g.dart\n",
        encoding="utf-8",
    )
    (repo / "README.md").write_text("# Demo Repo\n", encoding="utf-8")
    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "app.py").write_text(
        "def run_app() -> int:\n    return 1\n",
        encoding="utf-8",
    )
    (repo / "src" / "beta.py").write_text(
        "def run_beta() -> int:\n    return 2\n",
        encoding="utf-8",
    )
    (repo / "tests").mkdir(parents=True, exist_ok=True)
    (repo / "tests" / "test_app_integration.py").write_text(
        '"""Integration smoke test."""\n\n\n'
        "def test_demo_hp_01() -> None:\n"
        '    """[DEMO-HP-01] smoke."""\n'
        "    assert True\n",
        encoding="utf-8",
    )
    (repo / "scripts").mkdir(parents=True, exist_ok=True)
    (repo / "scripts" / "verify.sh").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Initial baseline commit", home=home)
    return repo, home


def _render_hld(
    epic_dir: str,
    *,
    status: str = "Planned",
    spec_errata: str = "None.",
    shared_contract_impact: str = "None — self-contained feature.",
    non_goals: str = "- Unrelated repository refactors.",
    tasks: list[tuple[str, str]] | None = None,
) -> str:
    task_items = tasks or [
        ("Task 01", "task_01_alpha.md"),
        ("Task 02", "task_02_beta.md"),
    ]
    task_lines = "\n".join(
        f"{idx}. [{label}]({fname})"
        for idx, (label, fname) in enumerate(task_items, start=1)
    )
    return f"""# Demo Epic High-Level Design

## Table of Contents

- [Meta Data](#meta-data)
- [Non-Goals](#non-goals)
- [Shared Contract Impact](#shared-contract-impact)
- [Least-Confident Decisions](#least-confident-decisions)
- [Integration Test Plan](#integration-test-plan)
- [Verification Environment](#verification-environment)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Meta Data

- **Epic Slug**: `{epic_dir}`
- **Status**: {status}
- **Change kind**: `feature`
- **Design model**: `gemini-4-carbon-medium`

## Non-Goals

{non_goals}

## Shared Contract Impact

{shared_contract_impact}

## Least-Confident Decisions

### LCD-1: Decision one

- **Assumption**: Fixture assumption 1.
- **If wrong**: Adjust fixture 1.
- **Tasks**: none — fixture

### LCD-2: Decision two

- **Assumption**: Fixture assumption 2.
- **If wrong**: Adjust fixture 2.
- **Tasks**: none — fixture

### LCD-3: Decision three

- **Assumption**: Fixture assumption 3.
- **If wrong**: Adjust fixture 3.
- **Tasks**: none — fixture

## Integration Test Plan

Protected paths: scripts/verify.sh

Integration test roots: tests/

Integration results: python3 -m pytest -q --junitxml=build/test-results/int.xml tests/test_app_integration.py -> build/test-results/int.xml

## Verification Environment

Tests execute inside isolated temporary directories.

## Kanban Tasks Breakdown

{task_lines}

## Spec Errata

{spec_errata}
"""


def _render_bdd(scenarios: list[tuple[str, str, str]]) -> str:
    rows = "\n".join(
        f"| `[{sid}]` | Happy Path | `src/app.py` | {desc} |"
        for sid, _tier, desc in scenarios
    )
    blocks = "\n\n".join(
        f"### {sid}: {desc}\n\n"
        f"```gherkin\n"
        f"Scenario: [{sid}] [{tier}] {desc}\n"
        f"  Given an isolated test repository\n"
        f"  When the workflow runs\n"
        f"  Then expectations pass\n"
        f"```"
        for sid, tier, desc in scenarios
    )
    return f"""# Demo Epic BDD Scenarios

## Table of Contents

- [Coverage Matrix](#coverage-matrix)
- [Scenarios](#scenarios)

## Coverage Matrix

| Scenario ID | Dimension | Target Component | Description |
|---|---|---|---|
{rows}

## Scenarios

{blocks}
"""


def _render_task(
    task_id: str,
    epic_dir: str,
    *,
    status: str = "todo",
    order: str = "a01",
    covers: list[str],
    scenario_blocks: list[tuple[str, str, str]],
    allowed_lines: list[str],
    verification_rows: list[tuple[str, str, str, str, str]],
    extra_req: str = "Implement the assigned module behavior.",
    evidence_lines: list[str] | None = None,
    red_na: str | None = None,
    completed_at: str | None = None,
) -> str:
    covers_csv = ", ".join(covers)
    allowed_block = "\n".join(f"- {item}" for item in allowed_lines)
    evidence_section = ""
    if evidence_lines:
        evidence_section = "\n\nEvidence files:\n" + "\n".join(
            f"- {item}" for item in evidence_lines
        )
    red_na_block = f"\n{red_na}\n" if red_na else ""
    table_rows = "\n".join(
        f"| {rid} | {phase} | `{cmd}` | {exp} | {needs} |"
        for rid, phase, cmd, exp, needs in verification_rows
    )
    gherkin = "\n\n".join(
        f"Scenario: [{sid}] [{tier}] {desc}\n"
        f"  Given an isolated test repository\n"
        f"  When the workflow runs\n"
        f"  Then expectations pass"
        for sid, tier, desc in scenario_blocks
    )
    dod_ids = ", ".join(
        rid for rid, phase, _, _, _ in verification_rows if phase != "RED"
    )
    completed_val = f'"{completed_at}"' if completed_at else "null"
    dod_box = "[x]" if status == "done" else "[ ]"
    dod_note = " — exit 0, 1 passed" if status == "done" else ""
    return f"""---
id: "{task_id}"
status: "{status}"
priority: "high"
assignee: null
epic: "{epic_dir}"
dueDate: null
created: "2026-12-22T09:00:00Z"
modified: "2026-12-22T09:00:00Z"
completedAt: {completed_val}
labels: ["feature"]
order: "{order}"
review_tier: "standard"
---

# {task_id}

Epic: [{epic_dir}]({epic_dir}.md)

## Requirement Analysis

{extra_req}

## Files

Allowed files:
{allowed_block}{evidence_section}

Read-only context:
- `README.md` — baseline context

## Design Rationale

Follow strict TDD and repository guidelines.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `src/app.py`: `run_app`

### BDD SCENARIOS

Covers: {covers_csv}

```gherkin
{gherkin}
```

## Verification
{red_na_block}
| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
{table_rows}

## Stop and Report If

- Any contract path or symbol diverges.

## Decisions Already Made

- Use `src/app.py` (`run_app`) as the grounded entry point.

## Definition of Done

- {dod_box} All checks pass ({dod_ids}){dod_note}
"""


def _build_english_epic(
    repo: Path,
    home: Path,
    epic_dir: str = "demo_epic",
    *,
    task_1_status: str = "todo",
    task_1_extra_req: str = "Implement task 1 behavior.",
    task_1_allowed: list[str] | None = None,
    task_2_allowed: list[str] | None = None,
    spec_errata: str = "None.",
    shared_contract_impact: str = "None — self-contained feature.",
    non_goals: str = "- Unrelated repository refactors.",
    commit: bool = True,
) -> Path:
    epic_path = repo / ".devtool" / "epic" / epic_dir
    epic_path.mkdir(parents=True, exist_ok=True)
    (repo / ".devtool" / "features").mkdir(parents=True, exist_ok=True)

    spec_text = """# Demo Epic Design Spec

## Table of Contents

- [Meta Data](#meta-data)
- [Overview](#overview)

## Meta Data

- **Status**: Approved (Gate 1)

## Overview

Approved design specification.
"""
    (epic_path / f"2026-12-22-{epic_dir.replace('_', '-')}-design.md").write_text(
        spec_text, encoding="utf-8"
    )
    (epic_path / f"{epic_dir}.md").write_text(
        _render_hld(
            epic_dir,
            spec_errata=spec_errata,
            shared_contract_impact=shared_contract_impact,
            non_goals=non_goals,
        ),
        encoding="utf-8",
    )
    scenarios = [
        ("DEMO-HP-01", "Tier C - Integration", "Integration scenario one"),
        ("DEMO-HP-02", "Tier C - Integration", "Integration scenario two"),
    ]
    (epic_path / "bdd_scenarios.md").write_text(
        _render_bdd(scenarios), encoding="utf-8"
    )

    t1_allowed = task_1_allowed or ["`src/app.py`"]
    t2_allowed = task_2_allowed or ["`src/beta.py`"]
    t1_rows = [
        (
            "V1",
            "RED",
            "python3 -m pytest -q tests/test_app_integration.py",
            'exit 1; contains "FAILED"',
            "—",
        ),
        (
            "V2",
            "GREEN",
            "python3 -m pytest -q tests/test_app_integration.py",
            'exit 0; contains "passed"',
            "—",
        ),
        ("V3", "TIER-B", "ruff check src/app.py", "exit 0", "—"),
        ("V4", "TIER-B", "mypy src/app.py", "exit 0", "—"),
        (
            "V5",
            "TIER-C",
            "python3 -m pytest -q --junitxml=build/test-results/int.xml tests/test_app_integration.py",
            "exit 0; results build/test-results/int.xml",
            "—",
        ),
    ]
    t2_rows = [
        (
            "V1",
            "RED",
            "python3 -m pytest -q tests/test_app_integration.py",
            'exit 1; contains "FAILED"',
            "—",
        ),
        (
            "V2",
            "GREEN",
            "python3 -m pytest -q tests/test_app_integration.py",
            'exit 0; contains "passed"',
            "—",
        ),
        ("V3", "TIER-B", "ruff check src/beta.py", "exit 0", "—"),
        ("V4", "TIER-B", "mypy src/beta.py", "exit 0", "—"),
        (
            "V5",
            "TIER-C",
            "python3 -m pytest -q --junitxml=build/test-results/int.xml tests/test_app_integration.py",
            "exit 0; results build/test-results/int.xml",
            "—",
        ),
    ]

    (epic_path / "task_01_alpha.md").write_text(
        _render_task(
            "task_01_alpha",
            epic_dir,
            status=task_1_status,
            order="a01",
            covers=["DEMO-HP-01"],
            scenario_blocks=[scenarios[0]],
            allowed_lines=t1_allowed,
            verification_rows=t1_rows,
            extra_req=task_1_extra_req,
            completed_at="2026-12-22T10:00:00Z" if task_1_status == "done" else None,
        ),
        encoding="utf-8",
    )
    (epic_path / "task_02_beta.md").write_text(
        _render_task(
            "task_02_beta",
            epic_dir,
            status="todo",
            order="a02",
            covers=["DEMO-HP-02"],
            scenario_blocks=[scenarios[1]],
            allowed_lines=t2_allowed,
            verification_rows=t2_rows,
            extra_req="Implement task 2 behavior.",
        ),
        encoding="utf-8",
    )
    render_res = _run_script(SYNC_SCRIPT, repo, ["render", epic_dir], home=home)
    assert render_res.returncode == 0, render_res.stdout + render_res.stderr
    if commit:
        _git(repo, "add", "-A", home=home)
        _git(repo, "commit", "-q", "-m", f"Add {epic_dir} design", home=home)
    return epic_path


def _seed_stage3_heartbeat(
    repo: Path,
    epic_slug: str,
    *,
    stage: str = "Stage 3: Executing Wave 1",
    slots: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return _state_envelope.update_epic_heartbeat(
        repo,
        epic_slug,
        stage=stage,
        sub_step="executing",
        sub_step_detail="Wave 1 in progress",
        active_wave=1,
        active_tasks=["task_02_beta"],
        slots=slots
        or {
            "1": {
                "task_id": "task_02_beta",
                "status": "working",
                "wave": 1,
            }
        },
        last_event="Dispatched Wave 1",
    )


def test_tpdr_hp_03_revise_preserves_stage3_check_only_and_links(
    tmp_path: Path,
) -> None:
    """[TPDR-HP-03] [Tier C - Integration] package_epic --revise preserves Stage 3 heartbeat, --check-only validates without writes, and mirror links keep paragraph-scoped inline code intact."""
    repo, home = _init_repo(tmp_path, "hp03")
    epic_path = _build_english_epic(
        repo,
        home,
        "demo_epic",
        task_1_status="todo",
    )
    # Seed a sibling markdown file named `call.md` so an unguarded `[action](call)` outside inline code would be rewritten.
    (epic_path / "call.md").write_text("# Call helper doc\n", encoding="utf-8")
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Add sibling doc", home=home)

    # Package initially at Stage 2.
    pkg = _run_script(PACKAGE_SCRIPT, repo, ["demo_epic"], home=home)
    assert pkg.returncode == 0, pkg.stdout + pkg.stderr
    handoff_path = epic_path / "handoff.md"
    handoff_before = handoff_path.read_text(encoding="utf-8")

    # Transition task_01_alpha to done with an unmatched backtick in paragraph 1 and inline code in paragraph 2.
    t1_path = epic_path / "task_01_alpha.md"
    t1_text = t1_path.read_text(encoding="utf-8")
    t1_text = t1_text.replace('status: "todo"', 'status: "done"', 1)
    t1_text = t1_text.replace(
        "completedAt: null", 'completedAt: "2026-12-22T10:05:00Z"', 1
    )
    t1_text = t1_text.replace(
        "- [ ] All checks pass (V2, V3, V4, V5)",
        "- [x] All checks pass (V2, V3, V4, V5) — exit 0, 1 passed",
    )
    t1_text = t1_text.replace(
        "Implement task 1 behavior.",
        (
            "Paragraph 1 mentions an `unmatched backtick from upstream prose.\n\n"
            "Paragraph 2 invokes `routers[action](call)` alongside [Task 2](task_02_beta.md) and `ok()`."
        ),
    )
    t1_path.write_text(t1_text, encoding="utf-8")
    render_res = _run_script(SYNC_SCRIPT, repo, ["render", "demo_epic"], home=home)
    assert render_res.returncode == 0, render_res.stdout + render_res.stderr

    # Verify mirror preserved `routers[action](call)` verbatim while rewriting the real markdown link.
    done_mirror = repo / ".devtool" / "features" / "done" / "task_01_alpha.md"
    assert done_mirror.is_file()
    mirror_text = done_mirror.read_text(encoding="utf-8")
    assert "`routers[action](call)`" in mirror_text, mirror_text
    assert "[Task 2](../../epic/demo_epic/task_02_beta.md)" in mirror_text, mirror_text

    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Complete task 1 and amend docs", home=home)

    # Seed active Stage 3 heartbeat with slot lease.
    _seed_stage3_heartbeat(repo, "demo_epic", stage="Stage 3: Executing Wave 1")
    hb_before = _state_envelope.read_epic_heartbeat(repo, "demo_epic")
    assert hb_before["stage"] == "Stage 3: Executing Wave 1"

    # 1. --check-only must exit 0 and leave handoff.md and heartbeat untouched.
    check_only = _run_script(
        PACKAGE_SCRIPT, repo, ["demo_epic", "--check-only"], home=home
    )
    assert check_only.returncode == 0, check_only.stdout + check_only.stderr
    assert handoff_path.read_text(encoding="utf-8") == handoff_before
    hb_after_check = _state_envelope.read_epic_heartbeat(repo, "demo_epic")
    assert hb_after_check["generation"] == hb_before["generation"]

    # 2. --revise must re-anchor handoff.md while preserving Stage 3 heartbeat stage & slot lease.
    revise = _run_script(
        PACKAGE_SCRIPT,
        repo,
        ["demo_epic", "--revise", "--reason", "SE-01"],
        home=home,
    )
    assert revise.returncode == 0, revise.stdout + revise.stderr
    assert "SE-01" in handoff_path.read_text(encoding="utf-8")
    hb_after_revise = _state_envelope.read_epic_heartbeat(repo, "demo_epic")
    assert hb_after_revise["stage"] == "Stage 3: Executing Wave 1"
    assert hb_after_revise["sub_step"] == "executing"
    assert hb_after_revise["slots"]["1"]["task_id"] == "task_02_beta"
    assert hb_after_revise["slots"]["1"]["status"] == "working"


def test_tpdr_ec_03_done_anchor_exemption_and_dart_analyze_dir_warning(
    tmp_path: Path,
) -> None:
    """[TPDR-EC-03] [Tier C - Integration] Done tasks are exempted from check_surgical_anchors and dart analyze whole-package dir triggers a gitignored-codegen warning."""
    repo, home = _init_repo(tmp_path, "ec03")
    # Track a 250-line file for task (a) with NO anchors in task (a).
    big_file = repo / "src" / "legacy_big.py"
    big_file.write_text(
        "\n".join(f"VAL_{i} = {i}" for i in range(250)) + "\n", encoding="utf-8"
    )
    # Track Flutter package files + gitignored generated codegen file for task (b).
    core_lib = repo / "packages" / "core" / "lib"
    (core_lib / "generated").mkdir(parents=True, exist_ok=True)
    (repo / "packages" / "core" / "pubspec.yaml").write_text(
        "name: core\n", encoding="utf-8"
    )
    (core_lib / "alpha.dart").write_text("int alpha() => 1;\n", encoding="utf-8")
    (core_lib / "beta.dart").write_text("int beta() => 2;\n", encoding="utf-8")
    (repo / "test" / "integration").mkdir(parents=True, exist_ok=True)
    (repo / "test" / "integration" / "core_integration_test.dart").write_text(
        "void main() {}\n", encoding="utf-8"
    )
    _git(repo, "add", "-A", home=home)
    _git(
        repo,
        "commit",
        "-q",
        "-m",
        "Add 250-line file and Flutter core package",
        home=home,
    )

    # Create gitignored codegen file on disk after commit (ignored via *.g.dart in .gitignore).
    (core_lib / "generated" / "translations.g.dart").write_text(
        "// GENERATED CODE\nclass Translations {}\n", encoding="utf-8"
    )
    chk_ign = _git(
        repo,
        "check-ignore",
        "-q",
        "packages/core/lib/generated/translations.g.dart",
        home=home,
        check=False,
    )
    assert chk_ign.returncode == 0

    epic_path = repo / ".devtool" / "epic" / "ec_epic"
    epic_path.mkdir(parents=True, exist_ok=True)
    hld_text = (
        _render_hld(
            "ec_epic",
            tasks=[
                ("Task 01 Done", "task_01_done.md"),
                ("Task 02 Flutter", "task_02_flutter.md"),
            ],
        )
        .replace(
            "Integration test roots: tests/",
            "Integration test roots: tests/, test/integration/",
        )
        .replace(
            "Integration results: python3 -m pytest -q --junitxml=build/test-results/int.xml tests/test_app_integration.py -> build/test-results/int.xml",
            "Integration results: python3 -m pytest -q --junitxml=build/test-results/int.xml tests/test_app_integration.py -> build/test-results/int.xml\n"
            "Integration results: fvm flutter test --machine test/integration/core_integration_test.dart > build/test-results/flutter.json -> build/test-results/flutter.json",
        )
    )
    (epic_path / "ec_epic.md").write_text(hld_text, encoding="utf-8")
    scenarios = [
        ("EC-HP-01", "Tier C - Integration", "Done task scenario"),
        ("EC-HP-02", "Tier C - Integration", "Flutter analyze warning scenario"),
    ]
    (epic_path / "bdd_scenarios.md").write_text(
        _render_bdd(scenarios), encoding="utf-8"
    )

    # Task (a): status: done, touches 250-line src/legacy_big.py with NO line/symbol anchors.
    task_a_text = _render_task(
        "task_01_done",
        "ec_epic",
        status="done",
        order="a01",
        covers=["EC-HP-01"],
        scenario_blocks=[scenarios[0]],
        allowed_lines=["`src/legacy_big.py`"],
        verification_rows=[
            (
                "V1",
                "RED",
                "python3 -m pytest -q tests/test_app_integration.py",
                'exit 1; contains "FAILED"',
                "—",
            ),
            (
                "V2",
                "GREEN",
                "python3 -m pytest -q tests/test_app_integration.py",
                'exit 0; contains "passed"',
                "—",
            ),
            ("V3", "TIER-B", "ruff check src/legacy_big.py", "exit 0", "—"),
            ("V4", "TIER-B", "mypy src/legacy_big.py", "exit 0", "—"),
            (
                "V5",
                "TIER-C",
                "python3 -m pytest -q --junitxml=build/test-results/int.xml tests/test_app_integration.py",
                "exit 0; results build/test-results/int.xml",
                "—",
            ),
        ],
        completed_at="2026-12-22T10:00:00Z",
    )
    (epic_path / "task_01_done.md").write_text(task_a_text, encoding="utf-8")

    # Task (b): active todo Flutter task touching 2 files under packages/core/lib/ while analyzing whole dir.
    task_b_text = _render_task(
        "task_02_flutter",
        "ec_epic",
        status="todo",
        order="a02",
        covers=["EC-HP-02"],
        scenario_blocks=[scenarios[1]],
        allowed_lines=[
            "`packages/core/lib/alpha.dart`",
            "`packages/core/lib/beta.dart`",
        ],
        verification_rows=[
            (
                "V1",
                "RED",
                "fvm flutter test test/integration/core_integration_test.dart",
                "exit 1",
                "—",
            ),
            (
                "V2",
                "GREEN",
                "fvm flutter test test/integration/core_integration_test.dart",
                "exit 0",
                "—",
            ),
            (
                "V3",
                "TIER-B",
                "fvm dart format --output=none --set-exit-if-changed packages/core/lib/alpha.dart packages/core/lib/beta.dart",
                "exit 0",
                "—",
            ),
            ("V4", "TIER-B", "fvm dart analyze packages/core/lib", "exit 0", "—"),
            (
                "V5",
                "TIER-C",
                "fvm flutter test --machine test/integration/core_integration_test.dart > build/test-results/flutter.json",
                "exit 0; results build/test-results/flutter.json",
                "—",
            ),
        ],
    )
    (epic_path / "task_02_flutter.md").write_text(task_b_text, encoding="utf-8")

    res = _run_script(
        CONTRACT_SCRIPT,
        repo,
        [
            "--design",
            "--allow-existing-done-new",
            "--hld",
            str(epic_path / "ec_epic.md"),
            "--tasks",
            str(epic_path / "task_01_done.md"),
            str(epic_path / "task_02_flutter.md"),
        ],
        home=home,
    )
    assert res.returncode == 0, f"stdout:\n{res.stdout}\nstderr:\n{res.stderr}"
    assert "0 problems — PASS" in res.stdout
    assert "lacks a target symbol or (L<start>-L<end>)" not in res.stdout
    assert "dart analyze" in res.stderr
    assert "packages/core/lib" in res.stderr
    assert "translations.g.dart" in res.stderr
    assert "file-scoped" in res.stderr.lower()


def test_done_only_anchor_exemption_keeps_in_progress_and_review_strict(
    tmp_path: Path,
) -> None:
    """Only status: done is exempted from check_surgical_anchors; in-progress and review tasks still require anchors."""
    repo, home = _init_repo(tmp_path, "anchor_strict")
    (repo / "src" / "legacy_big.py").write_text(
        "\n".join(f"ITEM_{i} = {i}" for i in range(250)) + "\n", encoding="utf-8"
    )
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Add large tracked file", home=home)

    for status in ("in-progress", "review"):
        epic_dir = f"strict_{status.replace('-', '_')}"
        epic_path = _build_english_epic(
            repo,
            home,
            epic_dir,
            task_1_status=status,
            task_1_allowed=["`src/legacy_big.py`"],
            commit=False,
        )
        t1 = epic_path / "task_01_alpha.md"
        t1.write_text(
            t1.read_text(encoding="utf-8")
            .replace("ruff check src/app.py", "ruff check src/legacy_big.py")
            .replace("mypy src/app.py", "mypy src/legacy_big.py"),
            encoding="utf-8",
        )
        res = _run_script(
            CONTRACT_SCRIPT,
            repo,
            [
                "--design",
                "--allow-existing-done-new",
                "--hld",
                str(epic_path / f"{epic_dir}.md"),
                "--tasks",
                str(t1),
            ],
            home=home,
        )
        assert res.returncode == 1, (
            f"Expected anchor failure for status={status}: {res.stdout}"
        )
        assert "lacks a target symbol or (L<start>-L<end>)" in res.stdout


def test_tpdr_st_03_mid_stage3_amendment_and_unconditional_r1_contract_map_pr_impact(
    tmp_path: Path,
) -> None:
    """[TPDR-ST-03] [Tier C - Integration] Mid-Stage-3 amendment passes readiness --post-design without rewinding Stage 3, while default R1 readiness and packaging reject unowned contract_map and pr_impact triggers."""
    # Part (a): Mid-Stage-3 amendment passes --post-design and preserves Stage 3 heartbeat atomically.
    repo_a, home_a = _init_repo(tmp_path, "st03_a")
    epic_a = _build_english_epic(repo_a, home_a, "demo_epic")
    assert (
        _run_script(PACKAGE_SCRIPT, repo_a, ["demo_epic"], home=home_a).returncode == 0
    )

    # Task 01 is done with an already-existing (new) file; Task 02 is amended with a new scenario.
    (repo_a / "src" / "done_new.py").write_text("X = 1\n", encoding="utf-8")
    t1_path = epic_a / "task_01_alpha.md"
    t1_text = (
        t1_path.read_text(encoding="utf-8")
        .replace('status: "todo"', 'status: "done"', 1)
        .replace("completedAt: null", 'completedAt: "2026-12-22T10:15:00Z"', 1)
        .replace(
            "- [ ] All checks pass (V2, V3, V4, V5)",
            "- [x] All checks pass (V2, V3, V4, V5) — exit 0, 1 passed",
        )
        .replace(
            "Allowed files:\n- `src/app.py`",
            "Allowed files:\n- `src/app.py`\n- `src/done_new.py` (new)",
        )
        .replace("ruff check src/app.py", "ruff check src/app.py src/done_new.py")
        .replace("mypy src/app.py", "mypy src/app.py src/done_new.py")
    )
    t1_path.write_text(t1_text, encoding="utf-8")

    # Add a third scenario DEMO-HP-03 to BDD and amend Task 02 to cover it.
    bdd_path = epic_a / "bdd_scenarios.md"
    scenarios_amended = [
        ("DEMO-HP-01", "Tier C - Integration", "Integration scenario one"),
        ("DEMO-HP-02", "Tier C - Integration", "Integration scenario two"),
        ("DEMO-HP-03", "Tier C - Integration", "Amended scenario three"),
    ]
    bdd_path.write_text(_render_bdd(scenarios_amended), encoding="utf-8")
    t2_path = epic_a / "task_02_beta.md"
    t2_text = t2_path.read_text(encoding="utf-8")
    t2_text = t2_text.replace("Covers: DEMO-HP-02", "Covers: DEMO-HP-02, DEMO-HP-03")
    t2_text = t2_text.replace(
        "  Then expectations pass\n```",
        "  Then expectations pass\n\n"
        "Scenario: [DEMO-HP-03] [Tier C - Integration] Amended scenario three\n"
        "  Given an isolated test repository\n"
        "  When the workflow runs\n"
        "  Then expectations pass\n```",
    )
    t2_path.write_text(t2_text, encoding="utf-8")
    assert (
        _run_script(
            SYNC_SCRIPT, repo_a, ["render", "demo_epic"], home=home_a
        ).returncode
        == 0
    )
    _git(repo_a, "add", "-A", home=home_a)
    _git(repo_a, "commit", "-q", "-m", "Mid-Stage-3 amendment", home=home_a)

    _seed_stage3_heartbeat(
        repo_a,
        "demo_epic",
        stage="Stage 3: Executing Wave 2",
        slots={
            "1": {"task_id": "task_02_beta", "status": "working", "wave": 2},
            "2": {"task_id": "task_03_peer", "status": "review", "wave": 2},
        },
    )

    revise_a = _run_script(
        PACKAGE_SCRIPT,
        repo_a,
        ["demo_epic", "--revise", "--reason", "Mid-Stage-3 amendment"],
        home=home_a,
    )
    assert revise_a.returncode == 0, revise_a.stdout + revise_a.stderr
    hb_a = _state_envelope.read_epic_heartbeat(repo_a, "demo_epic")
    assert hb_a["stage"] == "Stage 3: Executing Wave 2"
    assert hb_a["slots"]["1"]["task_id"] == "task_02_beta"
    assert hb_a["slots"]["2"]["task_id"] == "task_03_peer"
    assert hb_a["slots"]["2"]["status"] == "review"

    # Part (b): Second repo with .agents/contract_map.json and pr_impact lockstep triggers.
    repo_b, home_b = _init_repo(tmp_path, "st03_b")
    (repo_b / "src" / "api").mkdir(parents=True, exist_ok=True)
    (repo_b / "src" / "api" / "routes.py").write_text(
        "def routes() -> list[str]:\n    return []\n", encoding="utf-8"
    )
    (repo_b / "apps" / "bindings-wasm" / "src").mkdir(parents=True, exist_ok=True)
    (repo_b / "apps" / "bindings-wasm" / "src" / "bridge.py").write_text(
        "def bridge() -> int:\n    return 1\n", encoding="utf-8"
    )
    (repo_b / ".agents" / "quality").mkdir(parents=True, exist_ok=True)
    (repo_b / ".agents" / "contract_map.json").write_text(
        json.dumps(
            {
                "domains": {
                    "api_wire": {
                        "patterns": ["src/api/**"],
                        "ack_file": ".agents/contract_sync.json",
                    }
                }
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (repo_b / ".agents" / "quality" / "standards_catalog.json").write_text(
        json.dumps(
            {
                "pr_impact": [
                    {
                        "id": "wasm_web_lockstep",
                        "trigger": "apps/bindings-wasm/src/**",
                        "counterpart": "apps/web-app/src/wasm/**",
                    }
                ]
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    _git(repo_b, "add", "-A", home=home_b)
    _git(
        repo_b,
        "commit",
        "-q",
        "-m",
        "Add contract_map and pr_impact rules",
        home=home_b,
    )

    epic_b = _build_english_epic(
        repo_b,
        home_b,
        "gated_epic",
        task_1_allowed=["`src/api/routes.py`"],
        task_2_allowed=["`apps/bindings-wasm/src/bridge.py`"],
        non_goals="- Modifying `apps/web-app/src/wasm/**` wrappers.",
        commit=False,
    )
    # Adjust TIER-B targets to match each task's Allowed files so only R1 contract_map/pr_impact fail.
    t1_b = epic_b / "task_01_alpha.md"
    t1_b.write_text(
        t1_b.read_text(encoding="utf-8")
        .replace("ruff check src/app.py", "ruff check src/api/routes.py")
        .replace("mypy src/app.py", "mypy src/api/routes.py"),
        encoding="utf-8",
    )
    t2_b = epic_b / "task_02_beta.md"
    t2_b.write_text(
        t2_b.read_text(encoding="utf-8")
        .replace(
            "ruff check src/beta.py", "ruff check apps/bindings-wasm/src/bridge.py"
        )
        .replace("mypy src/beta.py", "mypy apps/bindings-wasm/src/bridge.py"),
        encoding="utf-8",
    )
    assert (
        _run_script(
            SYNC_SCRIPT, repo_b, ["render", "gated_epic"], home=home_b
        ).returncode
        == 0
    )
    _git(repo_b, "add", "-A", home=home_b)
    _git(repo_b, "commit", "-q", "-m", "Add gated epic", home=home_b)

    # Default readiness (NO --baseline) MUST fail unconditional R1 on both contract_map and pr_impact.
    r_res = _run_script(READINESS_SCRIPT, repo_b, ["gated_epic"], home=home_b)
    assert r_res.returncode == 1, r_res.stdout + r_res.stderr
    assert "R1 FAIL" in r_res.stdout
    assert "contract_map.json" in r_res.stdout
    assert "api_wire" in r_res.stdout
    assert "pr_impact" in r_res.stdout
    assert "apps/web-app/src/wasm/**" in r_res.stdout

    # package_epic --check-only MUST also fail without --baseline.
    p_res = _run_script(
        PACKAGE_SCRIPT, repo_b, ["gated_epic", "--check-only"], home=home_b
    )
    assert p_res.returncode != 0
    assert "contract_map.json" in (p_res.stdout + p_res.stderr)
    assert "pr_impact" in (p_res.stdout + p_res.stderr)


def test_tpdr_ar_03_check_only_rejects_wrapped_errata_headings_without_mutating_handoff(
    tmp_path: Path,
) -> None:
    """[TPDR-AR-03] [Tier C - Integration] package_epic --check-only rejects wrapped errata headings and refuses to mutate handoff.md."""
    repo, home = _init_repo(tmp_path, "ar03")
    epic_path = _build_english_epic(repo, home, "demo_epic")
    assert _run_script(PACKAGE_SCRIPT, repo, ["demo_epic"], home=home).returncode == 0
    handoff_path = epic_path / "handoff.md"
    handoff_before = handoff_path.read_text(encoding="utf-8")

    # Inject a malformed multi-line wrapped bold Spec Errata heading (non-bullet and bullet variants).
    hld_path = epic_path / "demo_epic.md"
    original_hld = hld_path.read_text(encoding="utf-8")

    for variant_name, bad_errata in (
        (
            "wrapped_bullet_bold",
            "- **[SE-01] Verification Environment\n  Wrapped Line**: Updated env wording.",
        ),
        (
            "wrapped_standalone_bold",
            "**[SE-02] Standalone Wrapped Heading\nContinued On Line Two**: Must fail.",
        ),
    ):
        hld_path.write_text(
            original_hld.replace(
                "## Spec Errata\n\nNone.", f"## Spec Errata\n\n{bad_errata}"
            ),
            encoding="utf-8",
        )
        res = _run_script(
            PACKAGE_SCRIPT, repo, ["demo_epic", "--check-only"], home=home
        )
        assert res.returncode != 0, f"{variant_name}: expected failure, got 0"
        combined = (res.stdout + res.stderr).lower()
        assert "errata" in combined, f"{variant_name}: {combined}"
        assert handoff_path.read_text(encoding="utf-8") == handoff_before


def test_tpdr_fr_03_mirror_link_rewriter_recovers_from_unmatched_backticks_and_r2_passes(
    tmp_path: Path,
) -> None:
    """[TPDR-FR-03] [Tier C - Integration] Mirror link rewriter recovers cleanly from unmatched backticks without failing R2 mirror parity."""
    repo, home = _init_repo(tmp_path, "fr03")
    epic_path = _build_english_epic(
        repo,
        home,
        "demo_epic",
        task_1_extra_req=(
            "Odd `backtick in paragraph 1 without a closing marker.\n\n"
            "Paragraph 2 references `routers[action](call)` and `dispatch[x](task_02_beta.md)` "
            "plus real links [HLD](demo_epic.md) and [Task 2](task_02_beta.md)."
        ),
        commit=False,
    )
    (epic_path / "call.md").write_text("# Call doc\n", encoding="utf-8")

    render_res = _run_script(SYNC_SCRIPT, repo, ["render", "demo_epic"], home=home)
    assert render_res.returncode == 0, render_res.stdout + render_res.stderr
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Commit unmatched backtick task", home=home)

    mirror_path = repo / ".devtool" / "features" / "task_01_alpha.md"
    mirror_text = mirror_path.read_text(encoding="utf-8")
    epic_text = (epic_path / "task_01_alpha.md").read_text(encoding="utf-8")
    assert "`routers[action](call)`" in mirror_text
    assert "`dispatch[x](task_02_beta.md)`" in mirror_text
    assert "[HLD](../epic/demo_epic/demo_epic.md)" in mirror_text
    assert "[Task 2](../epic/demo_epic/task_02_beta.md)" in mirror_text
    assert mirror_text.replace("](../epic/demo_epic/", "](") == epic_text

    # Direct unit verification of paragraph isolation + intra-paragraph multi-line inline span preservation.
    sample = (
        "Para 1 has an `unmatched backtick.\n\n"
        "Para 2 keeps `routers[action](call)` and `multi\nline[a](b)` safe while touching [HLD](demo_epic.md)."
    )
    rewritten = sync_task_status.rewrite_mirror_links(
        sample, "demo_epic", is_done=False, epic_path=epic_path
    )
    assert "`routers[action](call)`" in rewritten
    assert "`multi\nline[a](b)`" in rewritten
    assert "[HLD](../epic/demo_epic/demo_epic.md)" in rewritten

    # R2 mirror parity in check_epic_readiness.py must pass with 0 findings.
    ready = _run_script(READINESS_SCRIPT, repo, ["demo_epic"], home=home)
    assert ready.returncode == 0, ready.stdout + ready.stderr
    assert "R2 PASS" in ready.stdout
    assert "R2 FAIL" not in ready.stdout


def test_replay_proof_digests_and_staleness_warning_and_strict_mode(
    tmp_path: Path,
) -> None:
    """compute_replay_proof_digests hashes Allowed blobs with MISSING sentinels and package_epic detects staleness."""
    repo, home = _init_repo(tmp_path, "replay_proof")
    epic_path = _build_english_epic(
        repo,
        home,
        "demo_epic",
        task_1_allowed=[
            "`src/app.py`",
            "`src/future_new.py` (new)",
            "`src/unmatched/*.py` (new)",
        ],
    )
    c1 = _git(repo, "rev-parse", "HEAD", home=home).stdout.strip()
    digests_c1 = package_epic.compute_replay_proof_digests(
        repo, "demo_epic", rev="HEAD"
    )
    assert digests_c1["allowed_files"]["src/future_new.py"] == "MISSING"
    assert any(
        k.endswith("src/unmatched/*.py") and v == "MISSING"
        for k, v in digests_c1["allowed_files"].items()
    )
    assert digests_c1["allowed_files"]["src/app.py"] != "MISSING"

    # Package initially and write a fresh replay_proof.json matching C1.
    assert _run_script(PACKAGE_SCRIPT, repo, ["demo_epic"], home=home).returncode == 0
    proof_path = epic_path / "replay_proof.json"
    proof_payload = {
        "base_commit": c1,
        "allowed_files_sha": digests_c1["allowed_files_sha"],
        "task_contracts_sha": digests_c1["task_contracts_sha"],
        "replayed_tasks": ["task_01_alpha", "task_02_beta"],
        "skipped_tasks": [],
        "skipped_env_tasks": [],
    }
    proof_path.write_text(json.dumps(proof_payload, indent=2) + "\n", encoding="utf-8")
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Record fresh replay_proof.json", home=home)

    # Fresh proof passes --check-only --strict-replay-proof cleanly with no staleness warning.
    fresh = _run_script(
        PACKAGE_SCRIPT,
        repo,
        ["demo_epic", "--check-only", "--strict-replay-proof"],
        home=home,
    )
    assert fresh.returncode == 0, fresh.stdout + fresh.stderr
    assert "stale" not in fresh.stderr.lower()

    # Non-empty skipped_env_tasks must fail under --strict-replay-proof.
    proof_payload_env = dict(proof_payload, skipped_env_tasks=["task_01_alpha"])
    proof_path.write_text(
        json.dumps(proof_payload_env, indent=2) + "\n", encoding="utf-8"
    )
    strict_env = _run_script(
        PACKAGE_SCRIPT,
        repo,
        ["demo_epic", "--check-only", "--strict-replay-proof"],
        home=home,
    )
    assert strict_env.returncode != 0
    assert "skipped_env_tasks" in (strict_env.stdout + strict_env.stderr)

    # Restore empty skipped_env_tasks, then commit C2 modifying an Allowed file (`src/app.py`).
    proof_path.write_text(json.dumps(proof_payload, indent=2) + "\n", encoding="utf-8")
    (repo / "src" / "app.py").write_text(
        "def run_app() -> int:\n    return 2\n", encoding="utf-8"
    )
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Modify Allowed file at C2", home=home)

    # Default --check-only warns naming replay_proof.json and src/app.py and exits 0.
    warn_res = _run_script(
        PACKAGE_SCRIPT, repo, ["demo_epic", "--check-only"], home=home
    )
    assert warn_res.returncode == 0, warn_res.stdout + warn_res.stderr
    assert "replay_proof.json" in warn_res.stderr
    assert "stale" in warn_res.stderr.lower()
    assert "src/app.py" in warn_res.stderr

    # --strict-replay-proof fails on stale Allowed file digest.
    strict_stale = _run_script(
        PACKAGE_SCRIPT,
        repo,
        ["demo_epic", "--check-only", "--strict-replay-proof"],
        home=home,
    )
    assert strict_stale.returncode != 0
    assert "replay_proof.json" in (strict_stale.stdout + strict_stale.stderr)


def test_measure_unwritten_evidence_design_check(tmp_path: Path) -> None:
    """check_task_contract --design flags MEASURE rows reading unwritten Evidence files while allowing writers and ordered pipelines."""
    repo, home = _init_repo(tmp_path, "measure_order")
    (repo / "scripts" / "measure.py").write_text(
        "import sys\nfrom pathlib import Path\nPath(sys.argv[1]).write_text('{}')\n",
        encoding="utf-8",
    )
    (repo / "scripts" / "summarize.py").write_text(
        "import sys\nprint(sys.argv[1])\n",
        encoding="utf-8",
    )
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Add measure scripts", home=home)

    epic_path = repo / ".devtool" / "epic" / "m_epic"
    epic_path.mkdir(parents=True, exist_ok=True)
    hld_path = epic_path / "m_epic.md"
    hld_path.write_text(
        _render_hld("m_epic", tasks=[("Task 01 Measure", "task_01_measure.md")]),
        encoding="utf-8",
    )
    scenarios = [("M-HP-01", "Tier C - Integration", "Measure ordering scenario")]
    (epic_path / "bdd_scenarios.md").write_text(
        _render_bdd(scenarios), encoding="utf-8"
    )

    raw_ev = ".devtool/epic/m_epic/evidence/raw.json"
    summary_ev = ".devtool/epic/m_epic/evidence/summary.md"

    # Bad: V1 MEASURE reads raw.json (declared (new), not written by any earlier row, not tracked at HEAD).
    bad_task = epic_path / "task_01_measure.md"
    bad_task.write_text(
        _render_task(
            "task_01_measure",
            "m_epic",
            covers=["M-HP-01"],
            scenario_blocks=scenarios,
            allowed_lines=["`scripts/summarize.py`"],
            evidence_lines=[f"`{raw_ev}` (new)", f"`{summary_ev}` (derived)"],
            red_na="RED: n/a — measurement-only task",
            verification_rows=[
                (
                    "V1",
                    "MEASURE",
                    f"python3 scripts/summarize.py --input {raw_ev} > {summary_ev}",
                    "exit 0",
                    "—",
                ),
                (
                    "V2",
                    "GREEN",
                    "python3 -m pytest -q tests/test_app_integration.py",
                    'exit 0; contains "passed"',
                    "—",
                ),
                ("V3", "TIER-B", "ruff check scripts/summarize.py", "exit 0", "—"),
                ("V4", "TIER-B", "mypy scripts/summarize.py", "exit 0", "—"),
                (
                    "V5",
                    "TIER-C",
                    "python3 -m pytest -q --junitxml=build/test-results/int.xml tests/test_app_integration.py",
                    "exit 0; results build/test-results/int.xml",
                    "—",
                ),
            ],
        ),
        encoding="utf-8",
    )
    bad_res = _run_script(
        CONTRACT_SCRIPT,
        repo,
        ["--design", "--hld", str(hld_path), "--tasks", str(bad_task)],
        home=home,
    )
    assert bad_res.returncode == 1, bad_res.stdout + bad_res.stderr
    assert raw_ev in bad_res.stdout

    # Good: V1 MEASURE writes raw.json, V2 MEASURE reads raw.json and writes summary.md.
    good_task_text = _render_task(
        "task_01_measure",
        "m_epic",
        covers=["M-HP-01"],
        scenario_blocks=scenarios,
        allowed_lines=["`scripts/measure.py`", "`scripts/summarize.py`"],
        evidence_lines=[f"`{raw_ev}` (new)", f"`{summary_ev}` (derived)"],
        red_na="RED: n/a — measurement-only task",
        verification_rows=[
            ("V1", "MEASURE", f"python3 scripts/measure.py {raw_ev}", "exit 0", "—"),
            (
                "V2",
                "MEASURE",
                f"python3 scripts/summarize.py --input {raw_ev} > {summary_ev}",
                "exit 0",
                "—",
            ),
            (
                "V3",
                "GREEN",
                "python3 -m pytest -q tests/test_app_integration.py",
                'exit 0; contains "passed"',
                "—",
            ),
            (
                "V4",
                "TIER-B",
                "ruff check scripts/measure.py scripts/summarize.py",
                "exit 0",
                "—",
            ),
            (
                "V5",
                "TIER-B",
                "mypy scripts/measure.py scripts/summarize.py",
                "exit 0",
                "—",
            ),
            (
                "V6",
                "TIER-C",
                "python3 -m pytest -q --junitxml=build/test-results/int.xml tests/test_app_integration.py",
                "exit 0; results build/test-results/int.xml",
                "—",
            ),
        ],
    )
    bad_task.write_text(good_task_text, encoding="utf-8")
    good_res = _run_script(
        CONTRACT_SCRIPT,
        repo,
        ["--design", "--hld", str(hld_path), "--tasks", str(bad_task)],
        home=home,
    )
    assert good_res.returncode == 0, good_res.stdout + good_res.stderr
    assert "0 problems — PASS" in good_res.stdout


def test_r1_contract_map_exemption_and_pr_impact_counterpart_pass(
    tmp_path: Path,
) -> None:
    """R1 passes when an epic includes the contract_map ack carrier or HLD exemption and satisfies pr_impact counterparts."""
    repo, home = _init_repo(tmp_path, "r1_pass")
    (repo / "src" / "api").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "api" / "routes.py").write_text(
        "def routes() -> int:\n    return 1\n", encoding="utf-8"
    )
    (repo / "apps" / "bindings-wasm" / "src").mkdir(parents=True, exist_ok=True)
    (repo / "apps" / "bindings-wasm" / "src" / "bridge.py").write_text(
        "def bridge() -> int:\n    return 1\n", encoding="utf-8"
    )
    (repo / "apps" / "web-app" / "src" / "wasm").mkdir(parents=True, exist_ok=True)
    (repo / "apps" / "web-app" / "src" / "wasm" / "client.py").write_text(
        "def client() -> int:\n    return 1\n", encoding="utf-8"
    )
    (repo / ".agents" / "quality").mkdir(parents=True, exist_ok=True)
    (repo / ".agents" / "contract_map.json").write_text(
        json.dumps({"domains": {"api_wire": ["src/api/**"]}}, indent=2) + "\n",
        encoding="utf-8",
    )
    (repo / ".agents" / "contract_sync.json").write_text("{}\n", encoding="utf-8")
    (repo / ".agents" / "quality" / "python-quality.json").write_text(
        json.dumps(
            {
                "capabilities": {
                    "lint": ["ruff", "check"],
                    "type_check": ["mypy"],
                },
                "pr_impact": [
                    {
                        "id": "wasm_web_lockstep",
                        "trigger": "apps/bindings-wasm/src/**",
                        "counterpart": "apps/web-app/src/wasm/**",
                    }
                ],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    _git(repo, "add", "-A", home=home)
    _git(
        repo,
        "commit",
        "-q",
        "-m",
        "Add contract_map and python pr_impact manifest",
        home=home,
    )

    # Case 1: Ack carrier `.agents/contract_sync.json` owned + counterpart included -> R1 PASS.
    epic_ok = _build_english_epic(
        repo,
        home,
        "ok_epic",
        task_1_allowed=["`src/api/routes.py`", "`.agents/contract_sync.json`"],
        task_2_allowed=[
            "`apps/bindings-wasm/src/bridge.py`",
            "`apps/web-app/src/wasm/client.py`",
        ],
        commit=False,
    )
    t1 = epic_ok / "task_01_alpha.md"
    t1.write_text(
        t1.read_text(encoding="utf-8")
        .replace("ruff check src/app.py", "ruff check src/api/routes.py")
        .replace("mypy src/app.py", "mypy src/api/routes.py"),
        encoding="utf-8",
    )
    t2 = epic_ok / "task_02_beta.md"
    t2.write_text(
        t2.read_text(encoding="utf-8")
        .replace(
            "ruff check src/beta.py",
            "ruff check apps/bindings-wasm/src/bridge.py apps/web-app/src/wasm/client.py",
        )
        .replace(
            "mypy src/beta.py",
            "mypy apps/bindings-wasm/src/bridge.py apps/web-app/src/wasm/client.py",
        ),
        encoding="utf-8",
    )
    assert (
        _run_script(SYNC_SCRIPT, repo, ["render", "ok_epic"], home=home).returncode == 0
    )
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Add satisfied epic", home=home)

    ok_res = _run_script(READINESS_SCRIPT, repo, ["ok_epic"], home=home)
    assert ok_res.returncode == 0, ok_res.stdout + ok_res.stderr
    assert "R1 PASS" in ok_res.stdout

    # Case 2: Remove `.agents/contract_sync.json` from Allowed files but declare explicit HLD contract_map exemption -> R1 PASS.
    t1.write_text(
        t1.read_text(encoding="utf-8").replace("\n- `.agents/contract_sync.json`", ""),
        encoding="utf-8",
    )
    hld_ok = epic_ok / "ok_epic.md"
    hld_ok.write_text(
        hld_ok.read_text(encoding="utf-8").replace(
            "None — self-contained feature.",
            "Contract map exemption: `api_wire` — internal comment refactor only, no wire schema change.",
        ),
        encoding="utf-8",
    )
    assert (
        _run_script(SYNC_SCRIPT, repo, ["render", "ok_epic"], home=home).returncode == 0
    )
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Use HLD contract_map exemption", home=home)

    exempt_res = _run_script(READINESS_SCRIPT, repo, ["ok_epic"], home=home)
    assert exempt_res.returncode == 0, exempt_res.stdout + exempt_res.stderr
    assert "R1 PASS" in exempt_res.stdout


def test_revise_stage3_heartbeat_concurrent_slot_lease_preservation(
    tmp_path: Path,
) -> None:
    """Interleaving package_epic --revise with a worker slot lease update preserves both Stage 3 stage and slots."""
    repo, home = _init_repo(tmp_path, "slot_interleave")
    _build_english_epic(repo, home, "demo_epic")
    assert _run_script(PACKAGE_SCRIPT, repo, ["demo_epic"], home=home).returncode == 0

    # Mark task_01_alpha in-progress and commit so Stage 3 is active.
    t1 = repo / ".devtool" / "epic" / "demo_epic" / "task_01_alpha.md"
    t1.write_text(
        t1.read_text(encoding="utf-8").replace(
            'status: "todo"', 'status: "in-progress"', 1
        ),
        encoding="utf-8",
    )
    assert (
        _run_script(SYNC_SCRIPT, repo, ["render", "demo_epic"], home=home).returncode
        == 0
    )
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Start task 1 in Stage 3", home=home)

    _seed_stage3_heartbeat(
        repo,
        "demo_epic",
        stage="Stage 3: Executing Wave 1",
        slots={"1": {"task_id": "task_01_alpha", "status": "working", "wave": 1}},
    )

    # Interleave a concurrent slot-2 worker lease update right before --revise.
    _state_envelope.update_epic_heartbeat(
        repo,
        "demo_epic",
        slot_updates={"2": {"task_id": "task_02_beta", "status": "working", "wave": 1}},
        last_event="Slot 2 acquired",
    )
    revise = _run_script(
        PACKAGE_SCRIPT,
        repo,
        ["demo_epic", "--revise", "--reason", "Interleaved Stage 3 revise"],
        home=home,
    )
    assert revise.returncode == 0, revise.stdout + revise.stderr
    hb = _state_envelope.read_epic_heartbeat(repo, "demo_epic")
    assert hb["stage"] == "Stage 3: Executing Wave 1"
    assert hb["slots"]["1"]["task_id"] == "task_01_alpha"
    assert hb["slots"]["2"]["task_id"] == "task_02_beta"
    assert "package_epic demo_epic (revise)" in hb["last_event"]


def test_tier_b_dir_scope_warning_silent_on_file_scoped_and_warns_for_python_dir(
    tmp_path: Path,
) -> None:
    """File-scoped dart analyze emits no dir warning, whereas ruff check on a dir holding gitignored files warns."""
    repo, home = _init_repo(tmp_path, "dir_scope_extra")
    (repo / ".gitignore").write_text(
        ".devtool/state/\n.devtool/logs/\n.worktrees/\nbuild/\n*.g.dart\nsrc/generated/\n",
        encoding="utf-8",
    )
    (repo / "src" / "generated").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "generated" / "schema_pb2.py").write_text(
        "X = 1\n", encoding="utf-8"
    )
    _git(repo, "add", ".gitignore", home=home)
    _git(repo, "commit", "-q", "-m", "Ignore src/generated", home=home)

    epic_path = _build_english_epic(repo, home, "py_dir_epic", commit=False)
    t1 = epic_path / "task_01_alpha.md"
    t1.write_text(
        t1.read_text(encoding="utf-8").replace(
            "ruff check src/app.py", "ruff check src"
        ),
        encoding="utf-8",
    )
    assert (
        _run_script(SYNC_SCRIPT, repo, ["render", "py_dir_epic"], home=home).returncode
        == 0
    )
    res = _run_script(
        CONTRACT_SCRIPT,
        repo,
        [
            "--design",
            "--hld",
            str(epic_path / "py_dir_epic.md"),
            "--tasks",
            str(t1),
        ],
        home=home,
    )
    assert res.returncode == 0, res.stdout + res.stderr
    assert "ruff check" in res.stderr
    assert "schema_pb2.py" in res.stderr

    # File-scoped ruff check must emit 0 dir-scope warnings.
    t1.write_text(
        t1.read_text(encoding="utf-8").replace(
            "ruff check src", "ruff check src/app.py"
        ),
        encoding="utf-8",
    )
    assert (
        _run_script(SYNC_SCRIPT, repo, ["render", "py_dir_epic"], home=home).returncode
        == 0
    )
    clean_res = _run_script(
        CONTRACT_SCRIPT,
        repo,
        [
            "--design",
            "--hld",
            str(epic_path / "py_dir_epic.md"),
            "--tasks",
            str(t1),
        ],
        home=home,
    )
    assert clean_res.returncode == 0, clean_res.stdout + clean_res.stderr
    assert "gitignored generated file" not in clean_res.stderr


def test_replay_proof_digests_expands_matching_allowed_glob_and_detects_staleness(
    tmp_path: Path,
) -> None:
    """compute_replay_proof_digests expands matching Allowed-files globs to real blobs and detects staleness on edits."""
    repo, home = _init_repo(tmp_path, "replay_glob")
    (repo / "src" / "pkg").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "pkg" / "mod_a.py").write_text("VAL = 1\n", encoding="utf-8")
    (repo / "src" / "pkg" / "mod_b.py").write_text("VAL = 2\n", encoding="utf-8")
    (repo / "src" / "nested" / "deep").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "nested" / "deep" / "sub.py").write_text(
        "SUB = 1\n", encoding="utf-8"
    )
    (repo / "src" / "unrelated.py").write_text("OTHER = 0\n", encoding="utf-8")
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Add glob target modules", home=home)

    epic_path = _build_english_epic(
        repo,
        home,
        "demo_epic",
        task_1_allowed=[
            "`src/pkg/*.py`",
            "`src/nested/**/*.py`",
            "`src/unmatched/*.py` (new)",
        ],
    )
    c1 = _git(repo, "rev-parse", "HEAD", home=home).stdout.strip()
    expected_mod_a_oid = _git(
        repo, "rev-parse", "HEAD:src/pkg/mod_a.py", home=home
    ).stdout.strip()

    digests_c1 = package_epic.compute_replay_proof_digests(
        repo, "demo_epic", rev="HEAD"
    )
    allowed_c1 = digests_c1["allowed_files"]
    assert allowed_c1.get("src/pkg/mod_a.py") == expected_mod_a_oid
    assert "src/pkg/mod_b.py" in allowed_c1
    assert allowed_c1["src/pkg/mod_b.py"] != "MISSING"
    assert "src/nested/deep/sub.py" in allowed_c1
    assert allowed_c1["src/nested/deep/sub.py"] != "MISSING"
    assert "GLOB:src/pkg/*.py" not in allowed_c1
    assert "GLOB:src/nested/**/*.py" not in allowed_c1
    assert "src/unrelated.py" not in allowed_c1
    assert allowed_c1.get("GLOB:src/unmatched/*.py") == "MISSING"

    assert _run_script(PACKAGE_SCRIPT, repo, ["demo_epic"], home=home).returncode == 0
    proof_path = epic_path / "replay_proof.json"
    proof_payload = {
        "base_commit": c1,
        "allowed_files": allowed_c1,
        "allowed_files_sha": digests_c1["allowed_files_sha"],
        "task_contracts_sha": digests_c1["task_contracts_sha"],
        "replayed_tasks": ["task_01_alpha", "task_02_beta"],
        "skipped_tasks": [],
        "skipped_env_tasks": [],
    }
    proof_path.write_text(json.dumps(proof_payload, indent=2) + "\n", encoding="utf-8")
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Record fresh glob replay_proof.json", home=home)

    fresh = _run_script(
        PACKAGE_SCRIPT,
        repo,
        ["demo_epic", "--check-only", "--strict-replay-proof"],
        home=home,
    )
    assert fresh.returncode == 0, fresh.stdout + fresh.stderr
    assert "stale" not in fresh.stderr.lower()

    # Modify a file matched by the Allowed-files glob and verify staleness detection.
    (repo / "src" / "pkg" / "mod_a.py").write_text("VAL = 99\n", encoding="utf-8")
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Modify glob-matched src/pkg/mod_a.py", home=home)

    digests_c2 = package_epic.compute_replay_proof_digests(
        repo, "demo_epic", rev="HEAD"
    )
    assert digests_c2["allowed_files_sha"] != digests_c1["allowed_files_sha"]
    assert (
        digests_c2["allowed_files"]["src/pkg/mod_a.py"]
        != digests_c1["allowed_files"]["src/pkg/mod_a.py"]
    )

    warn_res = _run_script(
        PACKAGE_SCRIPT, repo, ["demo_epic", "--check-only"], home=home
    )
    assert warn_res.returncode == 0, warn_res.stdout + warn_res.stderr
    assert "stale" in warn_res.stderr.lower()
    assert "src/pkg/mod_a.py" in warn_res.stderr

    strict_res = _run_script(
        PACKAGE_SCRIPT,
        repo,
        ["demo_epic", "--check-only", "--strict-replay-proof"],
        home=home,
    )
    assert strict_res.returncode != 0
    assert "src/pkg/mod_a.py" in (strict_res.stdout + strict_res.stderr)


def test_replay_proof_digests_head_sha_parity_and_historical_rev_isolation(
    tmp_path: Path,
) -> None:
    """rev='HEAD' and rev=<HEAD_SHA> hash working-tree tasks identically; historical revs read git show strictly."""
    repo, home = _init_repo(tmp_path, "replay_rev_isolation")
    epic_path = _build_english_epic(repo, home, "demo_epic")
    c1 = _git(repo, "rev-parse", "HEAD", home=home).stdout.strip()

    digests_c1_when_head = package_epic.compute_replay_proof_digests(
        repo, "demo_epic", rev="HEAD"
    )
    assert (
        package_epic.compute_replay_proof_digests(repo, "demo_epic", rev=c1)
        == digests_c1_when_head
    )

    # Commit C2 editing task_01_alpha.md and src/app.py so C1 becomes a historical revision.
    t1 = epic_path / "task_01_alpha.md"
    t1.write_text(
        t1.read_text(encoding="utf-8") + "\n<!-- committed edit at C2 -->\n",
        encoding="utf-8",
    )
    (repo / "src" / "app.py").write_text(
        "def run_app() -> int:\n    return 42\n", encoding="utf-8"
    )
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Commit C2 task and source edits", home=home)
    c2 = _git(repo, "rev-parse", "HEAD", home=home).stdout.strip()
    assert c2 != c1

    digests_c2_clean = package_epic.compute_replay_proof_digests(
        repo, "demo_epic", rev="HEAD"
    )
    assert (
        digests_c2_clean["task_contracts_sha"]
        != digests_c1_when_head["task_contracts_sha"]
    )
    assert (
        digests_c2_clean["allowed_files_sha"]
        != digests_c1_when_head["allowed_files_sha"]
    )

    # Make uncommitted edits on top of C2: edit task_01_alpha.md, add untracked task_03_gamma.md,
    # and add a Vietnamese mirror task_01_alpha.vi.md (which must remain excluded).
    t1.write_text(
        t1.read_text(encoding="utf-8") + "\n<!-- uncommitted working-tree edit -->\n",
        encoding="utf-8",
    )
    t3 = epic_path / "task_03_gamma.md"
    t3.write_text(
        _render_task(
            "task_03_gamma",
            "demo_epic",
            order="a03",
            covers=["DEMO-HP-03"],
            scenario_blocks=[
                ("DEMO-HP-03", "Tier C - Integration", "Uncommitted third task")
            ],
            allowed_lines=["`src/gamma_only.py` (new)"],
            verification_rows=[
                (
                    "V1",
                    "RED",
                    "python3 -m pytest -q tests/test_app_integration.py",
                    'exit 1; contains "FAILED"',
                    "—",
                ),
                (
                    "V2",
                    "GREEN",
                    "python3 -m pytest -q tests/test_app_integration.py",
                    'exit 0; contains "passed"',
                    "—",
                ),
            ],
        ),
        encoding="utf-8",
    )
    (epic_path / "task_01_alpha.vi.md").write_text(
        "# Vietnamese mirror must be excluded\n", encoding="utf-8"
    )

    # rev='HEAD', rev=<HEAD_SHA>, and short <HEAD_SHA[:8]> must agree identically on working-tree tasks.
    d_head = package_epic.compute_replay_proof_digests(repo, "demo_epic", rev="HEAD")
    d_head_sha = package_epic.compute_replay_proof_digests(repo, "demo_epic", rev=c2)
    d_head_short = package_epic.compute_replay_proof_digests(
        repo, "demo_epic", rev=c2[:8]
    )
    assert d_head == d_head_sha
    assert d_head == d_head_short
    assert d_head["task_contracts_sha"] != digests_c2_clean["task_contracts_sha"]
    assert "task_03_gamma.md" in d_head["task_files"]
    assert "task_01_alpha.vi.md" not in d_head["task_files"]
    assert d_head["allowed_files"].get("src/gamma_only.py") == "MISSING"

    # Historical rev=C1 must read strictly from git show C1:<rel> without disk fallback
    # and must ignore newly added working-tree task_03_gamma.md.
    d_hist_c1 = package_epic.compute_replay_proof_digests(repo, "demo_epic", rev=c1)
    assert d_hist_c1 == digests_c1_when_head
    assert "task_03_gamma.md" not in d_hist_c1["task_files"]
    assert "src/gamma_only.py" not in d_hist_c1["allowed_files"]

    # Even after committing task_03_gamma.md at C3, historical rev=C1 must still match C1 exactly.
    _git(repo, "add", str(t1), str(t3), home=home)
    _git(repo, "commit", "-q", "-m", "Commit C3 adding task_03_gamma", home=home)
    d_hist_c1_after_c3 = package_epic.compute_replay_proof_digests(
        repo, "demo_epic", rev=c1
    )
    assert d_hist_c1_after_c3 == digests_c1_when_head


def test_hld_contract_map_exemption_is_domain_scoped(tmp_path: Path) -> None:
    """An HLD contract_map exemption naming one domain must not exempt a second domain unless 'all domains' is declared."""
    repo, home = _init_repo(tmp_path, "domain_scoped_exempt")
    (repo / "src" / "api").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "api" / "routes.py").write_text(
        "def routes() -> int:\n    return 1\n", encoding="utf-8"
    )
    (repo / "src" / "billing").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "billing" / "charge.py").write_text(
        "def charge() -> int:\n    return 2\n", encoding="utf-8"
    )
    (repo / ".agents").mkdir(parents=True, exist_ok=True)
    (repo / ".agents" / "contract_map.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "base_ref": "main",
                "domains": {
                    "api_wire": {"paths": ["src/api/**"]},
                    "billing_wire": {"paths": ["src/billing/**"]},
                },
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Add two-domain contract_map", home=home)

    epic_path = _build_english_epic(
        repo,
        home,
        "two_domain_epic",
        task_1_allowed=["`src/api/routes.py`"],
        task_2_allowed=["`src/billing/charge.py`"],
        shared_contract_impact=(
            "Contract map exemption: `api_wire` — internal comment refactor only."
        ),
        commit=False,
    )
    t1 = epic_path / "task_01_alpha.md"
    t1.write_text(
        t1.read_text(encoding="utf-8")
        .replace("ruff check src/app.py", "ruff check src/api/routes.py")
        .replace("mypy src/app.py", "mypy src/api/routes.py"),
        encoding="utf-8",
    )
    t2 = epic_path / "task_02_beta.md"
    t2.write_text(
        t2.read_text(encoding="utf-8")
        .replace("ruff check src/beta.py", "ruff check src/billing/charge.py")
        .replace("mypy src/beta.py", "mypy src/billing/charge.py"),
        encoding="utf-8",
    )
    assert (
        _run_script(
            SYNC_SCRIPT, repo, ["render", "two_domain_epic"], home=home
        ).returncode
        == 0
    )
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Add epic exempting only api_wire", home=home)

    # Exempting `api_wire` alone must still FAIL R1 for `billing_wire` (and not blame `api_wire`).
    res_partial = _run_script(READINESS_SCRIPT, repo, ["two_domain_epic"], home=home)
    assert res_partial.returncode == 1, res_partial.stdout + res_partial.stderr
    assert "billing_wire" in res_partial.stdout
    assert "domain 'api_wire'" not in res_partial.stdout

    # Exempting both domains on the exemption line passes R1.
    hld_path = epic_path / "two_domain_epic.md"
    hld_path.write_text(
        hld_path.read_text(encoding="utf-8").replace(
            "Contract map exemption: `api_wire` — internal comment refactor only.",
            "Contract map exemption: `api_wire`, `billing_wire` — comment-only refactors.",
        ),
        encoding="utf-8",
    )
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Exempt both domains explicitly", home=home)
    res_both = _run_script(READINESS_SCRIPT, repo, ["two_domain_epic"], home=home)
    assert res_both.returncode == 0, res_both.stdout + res_both.stderr
    assert "R1 PASS" in res_both.stdout

    # Exempting "all domains" also passes R1.
    hld_path.write_text(
        hld_path.read_text(encoding="utf-8").replace(
            "Contract map exemption: `api_wire`, `billing_wire` — comment-only refactors.",
            "Contract map exemption: all domains — docs and comments only.",
        ),
        encoding="utf-8",
    )
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Exempt all domains", home=home)
    res_all = _run_script(READINESS_SCRIPT, repo, ["two_domain_epic"], home=home)
    assert res_all.returncode == 0, res_all.stdout + res_all.stderr
    assert "R1 PASS" in res_all.stdout

    # Boundary check: exempting `api_wire` must not match a prefix domain `api`.
    import check_epic_readiness as cer

    assert cer._hld_declares_contract_map_exemption(
        "Contract map exemption: `api_wire` — comment refactor.", "api_wire"
    )
    assert not cer._hld_declares_contract_map_exemption(
        "Contract map exemption: `api_wire` — comment refactor.", "api"
    )

    # Trigger prefix words (`contract`, `map`, `sync`) and pre-colon "all domains" must NOT
    # falsely exempt domains that are not listed after the colon.
    for trigger_line in (
        "Contract map exemption: `api_wire` — internal comment refactor only.",
        "Contract sync waiver: `api_wire` — internal comment refactor only.",
        "All domains contract map exemption: `api_wire` — comment refactor only.",
        "Contract map exemption for `api_wire`",
        "Contract sync waiver for `api_wire`",
    ):
        assert cer._hld_declares_contract_map_exemption(trigger_line, "api_wire"), (
            trigger_line
        )
        for reserved_name in ("contract", "map", "sync", "billing_wire"):
            assert not cer._hld_declares_contract_map_exemption(
                trigger_line, reserved_name
            ), f"False positive for domain {reserved_name!r} on {trigger_line!r}"

    # Domains named `contract`, `map`, or `sync` ARE exempted only when explicitly listed after the colon
    # (or when `all domains` appears after the colon).
    assert cer._hld_declares_contract_map_exemption(
        "Contract map exemption: `contract` — docs only.", "contract"
    )
    assert not cer._hld_declares_contract_map_exemption(
        "Contract map exemption: `contract` — docs only.", "map"
    )
    assert cer._hld_declares_contract_map_exemption(
        "Contract map exemption: `map`, `sync` — docs only.", "map"
    )
    assert cer._hld_declares_contract_map_exemption(
        "Contract map exemption: `map`, `sync` — docs only.", "sync"
    )
    assert not cer._hld_declares_contract_map_exemption(
        "Contract map exemption: `map`, `sync` — docs only.", "contract"
    )
    for reserved_name in ("contract", "map", "sync"):
        assert cer._hld_declares_contract_map_exemption(
            "Contract map exemption: all domains — docs only.", reserved_name
        )
