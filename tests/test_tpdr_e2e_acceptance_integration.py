"""Tier C E2E acceptance suite for Task 06: scripts/verify.sh Section 60 & cross-track TPDR verification.

Covers: TPDR-HP-06, TPDR-EC-06, TPDR-ST-06, TPDR-AR-06, TPDR-FR-06
"""

from __future__ import annotations

import ast
import builtins
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
KIT_SCRIPTS_DIR = REPO_ROOT / "scripts"
IMPL_SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"

VERIFY_SH = REPO_ROOT / "scripts" / "verify.sh"
AUDIT_EPIC_SCRIPT = IMPL_SCRIPTS_DIR / "audit_epic.py"
CHECK_BDD_TRACEABILITY_SCRIPT = IMPL_SCRIPTS_DIR / "check_bdd_traceability.py"
CHECK_EPIC_READINESS_SCRIPT = IMPL_SCRIPTS_DIR / "check_epic_readiness.py"
PACKAGE_EPIC_SCRIPT = IMPL_SCRIPTS_DIR / "package_epic.py"
RUN_TASK_CHECKS_SCRIPT = IMPL_SCRIPTS_DIR / "run_task_checks.py"
SYNC_TASK_STATUS_SCRIPT = IMPL_SCRIPTS_DIR / "sync_task_status.py"

for _script_dir in (KIT_SCRIPTS_DIR, IMPL_SCRIPTS_DIR):
    if str(_script_dir) not in sys.path:
        sys.path.insert(0, str(_script_dir))

import _epic_docs  # noqa: E402
import _stack_lifecycle_registry as registry  # noqa: E402
import _state_envelope  # noqa: E402
import check_bdd_traceability  # noqa: E402
import check_epic_readiness  # noqa: E402
import manage_worker_pool as mwp  # noqa: E402
import package_epic  # noqa: E402
import sync_task_status  # noqa: E402
import task_contract as tc  # noqa: E402

TPDR_EPIC_DIR = "tierc_provenance_done_gate_and_shift_left_replay"
SECTION_60_HEADER = (
    "# 60. Tier C Provenance, Done-Gate Integrity & Shift-Left Replay Hardening suites"
)
EXPECTED_SECTION_60_SUITES: tuple[tuple[str, bool], ...] = (
    ("tests/test_tpdr_provenance_and_c2_integration.py", False),
    ("tests/test_tpdr_done_gate_and_scope_integration.py", False),
    ("tests/test_tpdr_revise_links_and_readiness_integration.py", False),
    ("tests/test_tpdr_resolver_and_prereview_integration.py", False),
    ("tests/test_tpdr_replay_engine_integration.py", False),
    ("tests/test_tpdr_e2e_acceptance_integration.py", True),
)
SIBLING_SMOKE_TARGETS: tuple[str, ...] = (
    "tests/test_tpdr_provenance_and_c2_integration.py::test_tpdr_st_01_tier_c2_device_needs_across_all_phases",
    "tests/test_tpdr_done_gate_and_scope_integration.py::test_parse_evidence_files_supports_new_and_derived_combinations",
    "tests/test_tpdr_revise_links_and_readiness_integration.py::test_tpdr_ar_03_check_only_rejects_wrapped_errata_headings_without_mutating_handoff",
    "tests/test_tpdr_resolver_and_prereview_integration.py::test_tpdr_ar_04_out_of_wrapper_relpath_roundtrip_and_no_escape",
    "tests/test_tpdr_replay_engine_integration.py::test_skill_docs_frontmatter_lint_and_required_guidance",
)
PROTECTED_KIT_FILES: tuple[str, ...] = (
    ".vscode/settings.json",
    "skills/check-quota/resources/dashboard/quota_dashboard.html",
)
STATE_SNAPSHOT_EXCLUDED_NAMES = frozenset(
    {"quality_active.json", ".quality_active.lock"}
)
TPDR_FILENAME_RE = re.compile(r"^test_tpdr_[a-z0-9_]+_integration\.py$")


def _sha256_or_none(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _snapshot_checkout_state(repo_root: Path) -> dict[str, str]:
    """Snapshot checkout `.devtool/state/` excluding transient lock/active/tmp files."""
    state_dir = repo_root / ".devtool" / "state"
    if not state_dir.is_dir():
        return {}
    snap: dict[str, str] = {}
    for entry in sorted(state_dir.rglob("*")):
        if not entry.is_file():
            continue
        name = entry.name
        if (
            name in STATE_SNAPSHOT_EXCLUDED_NAMES
            or name.endswith((".lock", ".tmp"))
            or name.startswith(".tmp-")
        ):
            continue
        rel = entry.relative_to(state_dir).as_posix()
        snap[rel] = hashlib.sha256(entry.read_bytes()).hexdigest()
    return snap


_BASELINE_PROTECTED_HASHES: dict[str, str | None] = {
    rel: _sha256_or_none(REPO_ROOT / rel) for rel in PROTECTED_KIT_FILES
}
_BASELINE_STATE_SNAPSHOT: dict[str, str] = _snapshot_checkout_state(REPO_ROOT)


def _isolated_env(
    tmp_path: Path, extra: Mapping[str, str] | None = None
) -> dict[str, str]:
    home = tmp_path / "_isolated_home"
    xdg = tmp_path / "_isolated_xdg"
    home.mkdir(parents=True, exist_ok=True)
    xdg.mkdir(parents=True, exist_ok=True)
    env = {
        key: val
        for key, val in os.environ.items()
        if key
        not in (
            "D3NEXUS_SLOT",
            "GIT_DIR",
            "GIT_WORK_TREE",
            "GIT_INDEX_FILE",
            "AGY_PROFILE",
            "ANTIGRAVITY_PROFILE",
            "AGY_PROGRAMMER_MODEL",
            "AGY_PROGRAMMER_EFFORT",
        )
    }
    env.update(
        {
            "HOME": str(home),
            "REAL_HOME": str(home),
            "XDG_CONFIG_HOME": str(xdg),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "TPDR E2E Tester",
            "GIT_AUTHOR_EMAIL": "tpdr-e2e@example.com",
            "GIT_COMMITTER_NAME": "TPDR E2E Tester",
            "GIT_COMMITTER_EMAIL": "tpdr-e2e@example.com",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
    )
    if extra:
        env.update(extra)
    return env


def _git(
    cwd: Path, env: Mapping[str, str], *args: str, check: bool = True
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        env=dict(env),
        capture_output=True,
        text=True,
        check=check,
    )


def _run_py(
    script: Path, cwd: Path, env: Mapping[str, str], *args: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(script), *args],
        cwd=str(cwd),
        env=dict(env),
        capture_output=True,
        text=True,
        check=False,
    )


def _write(repo: Path, rel: str, content: str) -> Path:
    dest = repo / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(content, encoding="utf-8")
    return dest


def _init_repo(tmp_path: Path, name: str) -> tuple[Path, dict[str, str]]:
    env = _isolated_env(tmp_path / f"{name}_env")
    repo = tmp_path / name
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, env, "init", "-q", "-b", "main")
    _git(repo, env, "config", "user.name", "TPDR E2E Tester")
    _git(repo, env, "config", "user.email", "tpdr-e2e@example.com")
    _write(
        repo,
        ".gitignore",
        "build/\n.devtool/state/\n.devtool/logs/\n.worktrees/\n"
        "__pycache__/\n*.pyc\n.pytest_cache/\n",
    )
    _write(repo, "README.md", "# TPDR E2E Demo Repo\n")
    _write(repo, "scripts/verify.sh", "#!/bin/sh\nexit 0\n")
    return repo, env


def _commit_all(repo: Path, env: Mapping[str, str], message: str) -> str:
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", message)
    return _git(repo, env, "rev-parse", "HEAD").stdout.strip()


def _commit_paths(
    repo: Path, env: Mapping[str, str], message: str, paths: Sequence[str]
) -> str:
    _git(repo, env, "add", "--", *paths)
    _git(repo, env, "commit", "-q", "-m", message)
    return _git(repo, env, "rev-parse", "HEAD").stdout.strip()


def _parse_verify_sh_suites(verify_sh: Path) -> list[tuple[str, str, str, int, bool]]:
    """Extract and AST-parse the `SUITES = [...]` list from `scripts/verify.sh`."""
    text = verify_sh.read_text(encoding="utf-8")
    start_match = re.search(r"^SUITES\s*=\s*\[", text, re.MULTILINE)
    assert start_match is not None, "SUITES list not found in scripts/verify.sh"
    tail = text[start_match.start() :]
    end_match = re.search(r"^\]\s*$", tail, re.MULTILINE)
    assert end_match is not None, "Closing bracket for SUITES not found in verify.sh"
    snippet = tail[: end_match.end()]
    module = ast.parse(snippet, filename=str(verify_sh))
    assert len(module.body) == 1 and isinstance(module.body[0], ast.Assign)
    raw_value = ast.literal_eval(module.body[0].value)
    assert isinstance(raw_value, list)
    parsed: list[tuple[str, str, str, int, bool]] = []
    for item in raw_value:
        assert isinstance(item, tuple) and len(item) == 5, f"Malformed entry: {item!r}"
        sec, mode, path, prio, smoke = item
        assert isinstance(sec, str)
        assert isinstance(mode, str)
        assert isinstance(path, str)
        assert isinstance(prio, int)
        assert isinstance(smoke, bool)
        parsed.append((sec, mode, path, prio, smoke))
    return parsed


def _render_hld(
    epic_dir: str,
    *,
    results_lines: Sequence[str],
    tasks: Sequence[tuple[str, str]],
    env_vars: str = "None.",
) -> str:
    results_md = "\n".join(f"Integration results: {line}" for line in results_lines)
    task_md = "\n".join(
        f"{idx}. [{label}]({filename})"
        for idx, (label, filename) in enumerate(tasks, start=1)
    )
    return f"""# {epic_dir} High-Level Design

## Table of Contents

- [Meta Data](#meta-data)
- [Least-Confident Decisions](#least-confident-decisions)
- [Integration Test Plan](#integration-test-plan)
- [Verification Environment](#verification-environment)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Meta Data

- **Epic Slug**: `{epic_dir}`
- **Status**: Planned
- **Change kind**: `feature`
- **Design model**: `gemini-4-carbon-medium`

## Least-Confident Decisions

### LCD-1: Decision one

- **Assumption**: Fixture assumption 1 holds.
- **If wrong**: Update fixture 1.
- **Tasks**: none — fixture

### LCD-2: Decision two

- **Assumption**: Fixture assumption 2 holds.
- **If wrong**: Update fixture 2.
- **Tasks**: none — fixture

### LCD-3: Decision three

- **Assumption**: Fixture assumption 3 holds.
- **If wrong**: Update fixture 3.
- **Tasks**: none — fixture

## Integration Test Plan

Protected paths: scripts/verify.sh, .devtool/epic/{epic_dir}/bdd_scenarios.md

Integration test roots: tests

{results_md}

## Verification Environment

Runs in isolated temporary git repositories. Variables: {env_vars}

## Kanban Tasks Breakdown

{task_md}

## Spec Errata

None.
"""


def _render_bdd(scenarios: Sequence[tuple[str, str, str]]) -> str:
    blocks = "\n\n".join(
        f"```gherkin\n"
        f"Scenario: [{sid}] [{tier}] {desc}\n"
        f"  Given an isolated temporary git repository\n"
        f"  When the lifecycle verification executes\n"
        f"  Then all contract assertions pass cleanly\n"
        f"```"
        for sid, tier, desc in scenarios
    )
    return f"""# Demo BDD Scenarios

## Table of Contents

- [Happy Path](#happy-path)

## Happy Path

{blocks}
"""


def _render_task(
    task_id: str,
    epic_dir: str,
    *,
    order: str,
    title: str,
    allowed: Sequence[str],
    covers: Sequence[str],
    scenarios: Sequence[tuple[str, str, str]],
    rows: Sequence[tuple[str, str, str, str, str]],
    changes_block: str = "",
    blocked_by: str = "None",
    rationale_note: str = "Verify end-to-end TPDR contract enforcement.",
) -> str:
    allowed_md = "\n".join(f"- {item}" for item in allowed)
    covers_csv = ", ".join(covers)
    scenario_md = "\n\n".join(
        f"Scenario: [{sid}] [{tier}] {desc}\n"
        f"  Given an isolated temporary git repository\n"
        f"  When the lifecycle verification executes\n"
        f"  Then all contract assertions pass cleanly"
        for sid, tier, desc in scenarios
    )
    rows_md = "\n".join(
        f"| {rid} | {phase} | `{cmd}` | {exp} | {needs} |"
        for rid, phase, cmd, exp, needs in rows
    )
    non_red_ids = ", ".join(rid for rid, phase, _, _, _ in rows if phase != "RED")
    changes_section = f"\n{changes_block}\n" if changes_block else "\n"
    return f"""---
id: "{task_id}"
status: "todo"
priority: "high"
assignee: null
epic: "{epic_dir}"
dueDate: null
created: "2026-12-22T09:00:00Z"
modified: null
completedAt: null
labels: ["feature", "integration"]
order: "{order}"
review_tier: "standard"
---

# {title}

Epic: [{epic_dir}]({epic_dir}.md)

## Requirement Analysis

Implement `{task_id}` cleanly under strict TDD.
{changes_section}## Files

Allowed files:
{allowed_md}

Read-only context:
- `README.md`

## Design Rationale

- {rationale_note}

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `README.md`: fixture anchor
- **Downstream Callers**: none

### BDD SCENARIOS

Covers: {covers_csv}

```gherkin
{scenario_md}
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
{rows_md}

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.

## Decisions Already Made

- Execute real scripts end-to-end with zero mocked verification paths.

## Definition of Done

- [ ] All verification rows pass ({non_red_ids})

## Dependencies & Blockers

- Blocked by: {blocked_by}
"""


def _write_task_and_mirror(
    repo: Path, epic_dir: str, filename: str, epic_text: str
) -> tuple[Path, Path]:
    epic_task = _write(repo, f".devtool/epic/{epic_dir}/{filename}", epic_text)
    feat_text = epic_text.replace(
        f"]({epic_dir}.md)",
        f"](../epic/{epic_dir}/{epic_dir}.md)",
    ).replace(
        "](task_",
        f"](../epic/{epic_dir}/task_",
    )
    feat_task = _write(repo, f".devtool/features/{filename}", feat_text)
    return epic_task, feat_task


def _tick_task_dod(epic_task: Path, feat_task: Path) -> None:
    for path in (epic_task, feat_task):
        text = path.read_text(encoding="utf-8")
        updated = text.replace("- [ ] ", "- [x] ").replace(")\n", ") — exit 0\n", 1)
        path.write_text(updated, encoding="utf-8")


def _build_single_task_replay_epic(
    tmp_path: Path, name: str, epic_dir: str
) -> tuple[Path, dict[str, str], str]:
    repo, env = _init_repo(tmp_path, name)
    _write(repo, "src/__init__.py", "")
    _write(repo, "src/engine.py", "def compute() -> int:\n    return 1\n")
    _write(
        repo,
        "tests/test_engine_integration.py",
        '"""Engine integration test."""\n\n'
        "from src.engine import compute\n\n\n"
        "def test_demo_hp_01_engine() -> None:\n"
        '    """[DEMO-HP-01] [Tier C - Integration] Engine returns expected value."""\n'
        "    assert compute() == 2\n",
    )
    _write(
        repo,
        f".devtool/epic/{epic_dir}/{epic_dir}.md",
        _render_hld(
            epic_dir,
            results_lines=[
                "python3 -m pytest -q --junitxml=build/test-results/engine-int.xml "
                "tests/test_engine_integration.py -> build/test-results/engine-int.xml"
            ],
            tasks=[("Task 01", "task_01_engine.md")],
        ),
    )
    scenario = ("DEMO-HP-01", "Tier C - Integration", "Engine returns expected value")
    _write(repo, f".devtool/epic/{epic_dir}/bdd_scenarios.md", _render_bdd([scenario]))
    changes_block = (
        "## Changes\n\n"
        "Run:\n"
        "```bash\n"
        "printf 'def compute() -> int:\\n    return 2\\n' > src/engine.py\n"
        "```"
    )
    task_md = _render_task(
        "task_01_engine",
        epic_dir,
        order="a01",
        title="Task 01: Update Engine Output",
        allowed=["`src/engine.py`", "`tests/test_engine_integration.py`"],
        covers=["DEMO-HP-01"],
        scenarios=[scenario],
        changes_block=changes_block,
        rows=[
            (
                "V1",
                "RED",
                "python3 -m pytest -q tests/test_engine_integration.py::test_demo_hp_01_engine",
                'exit 1; contains "FAILED"',
                "—",
            ),
            (
                "V2",
                "GREEN",
                "python3 -m pytest -q tests/test_engine_integration.py",
                'exit 0; contains "passed"',
                "—",
            ),
            (
                "V3",
                "REGRESSION",
                "python3 -m pytest -q tests/test_engine_integration.py",
                'exit 0; contains "passed"',
                "—",
            ),
            (
                "V4",
                "TIER-B",
                "ruff check src/engine.py tests/test_engine_integration.py "
                "&& mypy --ignore-missing-imports src/engine.py tests/test_engine_integration.py",
                "exit 0",
                "—",
            ),
            (
                "V5",
                "TIER-C",
                "python3 -m pytest -q --junitxml=build/test-results/engine-int.xml "
                "tests/test_engine_integration.py",
                "exit 0; results build/test-results/engine-int.xml",
                "—",
            ),
        ],
    )
    _write_task_and_mirror(repo, epic_dir, "task_01_engine.md", task_md)
    c1 = _commit_all(repo, env, "Initial packaged epic baseline C1")
    return repo, env, c1


def test_tpdr_hp_06_verify_sh_section_60_registered() -> None:
    """[TPDR-HP-06] [Tier C - Integration] scripts/verify.sh Section 60 registers all six TPDR integration suites and runs E2E acceptance cleanly."""
    verify_text = VERIFY_SH.read_text(encoding="utf-8")
    assert SECTION_60_HEADER in verify_text, (
        f"Expected Section 60 header comment in scripts/verify.sh: {SECTION_60_HEADER}"
    )

    suites = _parse_verify_sh_suites(VERIFY_SH)
    sec59_indices = [idx for idx, row in enumerate(suites) if row[0] == "59"]
    sec60_indexed = [(idx, row) for idx, row in enumerate(suites) if row[0] == "60"]

    assert sec59_indices, "Expected Section 59 entries in scripts/verify.sh SUITES"
    assert sec60_indexed, "Section 60 is not registered in scripts/verify.sh SUITES"
    assert sec60_indexed[0][0] == sec59_indices[-1] + 1, (
        "Section 60 must appear immediately after Section 59 in SUITES"
    )

    sec60_rows = [row for _, row in sec60_indexed]
    registered_pairs = [(row[2], row[4]) for row in sec60_rows]
    assert registered_pairs == list(EXPECTED_SECTION_60_SUITES), (
        f"Unexpected Section 60 suites: {registered_pairs!r}"
    )

    paths = [row[2] for row in sec60_rows]
    assert len(paths) == len(set(paths)) == 6
    for sec, mode, rel_path, _prio, _smoke in sec60_rows:
        assert sec == "60"
        assert mode == "pytest", f"Expected pytest runner for {rel_path}, got {mode}"
        filename = Path(rel_path).name
        assert TPDR_FILENAME_RE.match(filename), (
            f"Section 60 entry does not carry a TPDR integration filename: {rel_path}"
        )
        assert (REPO_ROOT / rel_path).is_file(), (
            f"Registered Section 60 suite missing on disk: {rel_path}"
        )

    bash_check = subprocess.run(
        ["bash", "-n", str(VERIFY_SH)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert bash_check.returncode == 0, bash_check.stdout + bash_check.stderr

    collect = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", *paths],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert collect.returncode == 0, collect.stdout + collect.stderr
    for rel_path in paths:
        assert rel_path in collect.stdout, (
            f"pytest --collect-only did not collect tests from {rel_path}:\n{collect.stdout}"
        )

    sibling_smoke = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", *SIBLING_SMOKE_TARGETS],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert sibling_smoke.returncode == 0, sibling_smoke.stdout + sibling_smoke.stderr
    assert f"{len(SIBLING_SMOKE_TARGETS)} passed" in sibling_smoke.stdout


def test_tpdr_ec_06_replay_proof_staleness_warning_on_allowed_file_commit(
    tmp_path: Path,
) -> None:
    """[TPDR-EC-06] [Tier C - Integration] E2E cross-track check verifies replay_proof.json staleness warning when base commit advances on an Allowed file."""
    epic_dir = "demo_stale"
    repo, env, c1 = _build_single_task_replay_epic(tmp_path, "ec06_repo", epic_dir)

    replay_c1 = _run_py(CHECK_EPIC_READINESS_SCRIPT, repo, env, epic_dir, "--replay")
    assert replay_c1.returncode == 0, replay_c1.stdout + replay_c1.stderr
    assert "R8 PASS" in replay_c1.stdout

    proof_path = repo / ".devtool" / "epic" / epic_dir / "replay_proof.json"
    assert proof_path.is_file(), "Expected replay_proof.json written at C1"
    proof_c1 = json.loads(proof_path.read_text(encoding="utf-8"))
    assert proof_c1["base_commit"] == c1

    pkg = _run_py(PACKAGE_EPIC_SCRIPT, repo, env, epic_dir)
    assert pkg.returncode == 0, pkg.stdout + pkg.stderr
    _commit_all(repo, env, "Package epic and record replay_proof.json at C1")

    fresh_strict = _run_py(
        PACKAGE_EPIC_SCRIPT,
        repo,
        env,
        epic_dir,
        "--check-only",
        "--strict-replay-proof",
    )
    assert fresh_strict.returncode == 0, fresh_strict.stdout + fresh_strict.stderr
    assert "stale" not in fresh_strict.stderr.lower()

    # Advance commit to C2 modifying Task 01's Allowed file (`src/engine.py`).
    _write(
        repo,
        "src/engine.py",
        "# C2 baseline adjustment\ndef compute() -> int:\n    return 1\n",
    )
    c2 = _commit_all(repo, env, "Advance C2 modifying Allowed file src/engine.py")
    c2_short = c2[:8]

    handoff_path = repo / ".devtool" / "epic" / epic_dir / "handoff.md"
    handoff_before = handoff_path.read_bytes()

    check_c2 = _run_py(PACKAGE_EPIC_SCRIPT, repo, env, epic_dir, "--check-only")
    assert check_c2.returncode == 0, check_c2.stdout + check_c2.stderr
    assert "replay_proof.json" in check_c2.stderr
    assert "stale" in check_c2.stderr.lower()
    assert "src/engine.py" in check_c2.stderr
    assert c2_short in check_c2.stderr
    assert "--replay" in check_c2.stderr
    assert handoff_path.read_bytes() == handoff_before

    strict_c2 = _run_py(
        PACKAGE_EPIC_SCRIPT,
        repo,
        env,
        epic_dir,
        "--check-only",
        "--strict-replay-proof",
    )
    assert strict_c2.returncode != 0
    combined_strict = strict_c2.stdout + strict_c2.stderr
    assert "replay_proof.json" in combined_strict
    assert "src/engine.py" in combined_strict

    # Fresh replay on C2 clears the staleness warning under --strict-replay-proof.
    replay_c2 = _run_py(CHECK_EPIC_READINESS_SCRIPT, repo, env, epic_dir, "--replay")
    assert replay_c2.returncode == 0, replay_c2.stdout + replay_c2.stderr
    recovered = _run_py(
        PACKAGE_EPIC_SCRIPT,
        repo,
        env,
        epic_dir,
        "--check-only",
        "--strict-replay-proof",
    )
    assert recovered.returncode == 0, recovered.stdout + recovered.stderr
    assert "stale" not in recovered.stderr.lower()


def test_tpdr_st_06_e2e_stage2_to_stage3_provenance_c2_cond5_and_replay_proof(
    tmp_path: Path,
) -> None:
    """[TPDR-ST-06] [Tier C - Integration] End-to-end Stage 2-to-Stage-3 transition verifies provenance, C2 Needs, Condition 5 amendment, and replay proof together."""
    epic_dir = "demo_flow"
    repo, base_env = _init_repo(tmp_path, "st06_repo")
    env = dict(base_env)
    env["DOCKER_LIVE"] = "1"

    _write(repo, "src/__init__.py", "")
    _write(repo, "src/alpha.py", "def alpha() -> int:\n    return 1\n")
    _write(repo, "src/beta.py", "def beta() -> int:\n    return 10\n")
    _write(
        repo,
        "tests/test_alpha_integration.py",
        '"""Alpha integration test."""\n\n'
        "from src.alpha import alpha\n\n\n"
        "def test_demo_hp_01_alpha() -> None:\n"
        '    """[DEMO-HP-01] [Tier C - Integration] Alpha returns 2."""\n'
        "    assert alpha() == 2\n",
    )
    _write(
        repo,
        "tests/test_beta_integration.py",
        '"""Beta integration test."""\n\n'
        "from src.beta import beta\n\n\n"
        "def test_demo_hp_02_beta() -> None:\n"
        '    """[DEMO-HP-02] [Tier C - Integration] Beta returns 20."""\n'
        "    assert beta() == 20\n",
    )

    s1 = ("DEMO-HP-01", "Tier C - Integration", "Alpha integration passes cleanly")
    s2 = ("DEMO-HP-02", "Tier C - Integration", "Beta integration passes with C2 Needs")
    _write(
        repo,
        f".devtool/epic/{epic_dir}/{epic_dir}.md",
        _render_hld(
            epic_dir,
            results_lines=[
                "python3 -m pytest -q --junitxml=build/test-results/demo-alpha.xml "
                "tests/test_alpha_integration.py -> build/test-results/demo-alpha.xml",
                "python3 -m pytest -q --junitxml=build/test-results/demo-beta.xml "
                "tests/test_beta_integration.py -> build/test-results/demo-beta.xml",
            ],
            tasks=[
                ("Task 01", "task_01_alpha.md"),
                ("Task 02", "task_02_beta.md"),
            ],
            env_vars="DOCKER_LIVE.",
        ),
    )
    _write(repo, f".devtool/epic/{epic_dir}/bdd_scenarios.md", _render_bdd([s1, s2]))

    t1_changes = (
        "## Changes\n\n"
        "Run:\n"
        "```bash\n"
        "printf 'def alpha() -> int:\\n    return 2\\n' > src/alpha.py\n"
        "printf 'def test_shared_ok() -> None:\\n    assert True\\n' > tests/test_shared_e2e_integration.py\n"
        "```"
    )
    t1_md = _render_task(
        "task_01_alpha",
        epic_dir,
        order="a01",
        title="Task 01: Implement Alpha",
        allowed=[
            "`src/alpha.py`",
            "`tests/test_shared_e2e_integration.py` (new)",
        ],
        covers=["DEMO-HP-01"],
        scenarios=[s1],
        changes_block=t1_changes,
        rows=[
            (
                "V1",
                "RED",
                "python3 -m pytest -q tests/test_alpha_integration.py::test_demo_hp_01_alpha",
                'exit 1; contains "FAILED"',
                "—",
            ),
            (
                "V2",
                "GREEN",
                "python3 -m pytest -q tests/test_alpha_integration.py tests/test_shared_e2e_integration.py",
                'exit 0; contains "passed"',
                "—",
            ),
            (
                "V3",
                "TIER-B",
                "ruff check src/alpha.py tests/test_shared_e2e_integration.py "
                "&& mypy --ignore-missing-imports src/alpha.py tests/test_shared_e2e_integration.py",
                "exit 0",
                "—",
            ),
            (
                "V4",
                "TIER-C",
                "python3 -m pytest -q --junitxml=build/test-results/demo-alpha.xml "
                "tests/test_alpha_integration.py",
                "exit 0; results build/test-results/demo-alpha.xml",
                "—",
            ),
        ],
    )
    t2_changes = (
        "## Changes\n\n"
        "Run:\n"
        "```bash\n"
        "printf 'def beta() -> int:\\n    return 20\\n' > src/beta.py\n"
        "printf 'from src.beta import beta\\n\\n\\n"
        "def test_shared_ok() -> None:\\n    assert True\\n\\n\\n"
        "def test_shared_beta() -> None:\\n    assert beta() == 20\\n' > tests/test_shared_e2e_integration.py\n"
        "```"
    )
    t2_md = _render_task(
        "task_02_beta",
        epic_dir,
        order="a02",
        title="Task 02: Implement Beta with C2 Needs",
        allowed=[
            "`src/beta.py`",
            "`tests/test_shared_e2e_integration.py`",
        ],
        covers=["DEMO-HP-02"],
        scenarios=[s2],
        changes_block=t2_changes,
        blocked_by="[Task 01](task_01_alpha.md)",
        rows=[
            (
                "V1",
                "RED",
                "python3 -m pytest -q tests/test_beta_integration.py::test_demo_hp_02_beta",
                'exit 1; contains "FAILED"',
                "—",
            ),
            (
                "V2",
                "GREEN",
                "python3 -m pytest -q tests/test_beta_integration.py tests/test_shared_e2e_integration.py",
                'exit 0; contains "passed"',
                "—",
            ),
            (
                "V3",
                "TIER-B",
                "ruff check src/beta.py tests/test_shared_e2e_integration.py "
                "&& mypy --ignore-missing-imports src/beta.py tests/test_shared_e2e_integration.py",
                "exit 0",
                "—",
            ),
            (
                "V4",
                "TIER-C",
                "python3 -m pytest -q --junitxml=build/test-results/demo-beta.xml "
                "tests/test_beta_integration.py # tier: C2",
                "exit 0; results build/test-results/demo-beta.xml",
                "DOCKER_LIVE",
            ),
        ],
    )
    t1_epic, t1_feat = _write_task_and_mirror(repo, epic_dir, "task_01_alpha.md", t1_md)
    t2_epic, t2_feat = _write_task_and_mirror(repo, epic_dir, "task_02_beta.md", t2_md)
    _commit_all(repo, env, "Initial two-task epic for Stage 2 to Stage 3 E2E")

    # Validate C2 Needs taxonomy directly on Task 02 rows.
    t2_rows, _ = tc.parse_verification(t2_epic.read_text(encoding="utf-8"))
    c2_problems, c2_warnings = registry.TierCTaxonomy.check_tier_c_rows(
        "task_02_beta", t2_rows
    )
    assert c2_problems == []
    assert c2_warnings == []

    # 1. Stage 2 readiness + replay -> writes SHA-bound replay_proof.json.
    readiness = _run_py(CHECK_EPIC_READINESS_SCRIPT, repo, env, epic_dir, "--replay")
    assert readiness.returncode == 0, readiness.stdout + readiness.stderr
    assert "R1 PASS" in readiness.stdout
    assert "R8 PASS" in readiness.stdout
    assert "0 FAIL" in readiness.stdout
    proof = json.loads(
        (repo / ".devtool" / "epic" / epic_dir / "replay_proof.json").read_text(
            encoding="utf-8"
        )
    )
    assert proof["replayed_tasks"] == ["task_01_alpha.md", "task_02_beta.md"]

    # 2. Stage 2 packaging + strict replay proof validation.
    pkg = _run_py(PACKAGE_EPIC_SCRIPT, repo, env, epic_dir)
    assert pkg.returncode == 0, pkg.stdout + pkg.stderr
    base_sha = _commit_all(repo, env, "Package epic and commit replay_proof.json")
    strict_check = _run_py(
        PACKAGE_EPIC_SCRIPT,
        repo,
        env,
        epic_dir,
        "--check-only",
        "--strict-replay-proof",
    )
    assert strict_check.returncode == 0, strict_check.stdout + strict_check.stderr

    # 3. Stage 3 Task 01: active heartbeat -> RED -> .devtool/-only amendment & --revise -> verify -> finalize-slot.
    _state_envelope.update_epic_heartbeat(
        repo,
        epic_dir,
        stage="Stage 3: Executing Wave 1",
        active_tasks=["task_01_alpha"],
        slots={
            "1": {"task_id": "task_01_alpha", "status": "working", "path": str(repo)}
        },
    )
    red1 = _run_py(RUN_TASK_CHECKS_SCRIPT, repo, env, "red", str(t1_feat))
    assert red1.returncode == 0, red1.stdout + red1.stderr

    # Mid-Stage-3 .devtool/-only contract amendment commit (Condition 5 + Stage 3 heartbeat preservation).
    _write(
        repo,
        f".devtool/epic/{epic_dir}/amendment_note.md",
        "# Mid-Stage-3 Amendment\n\nClarified Task 02 rationale without altering RED.\n",
    )
    t2_updated = t2_epic.read_text(encoding="utf-8").replace(
        "Verify end-to-end TPDR contract enforcement.",
        "Verify end-to-end TPDR contract enforcement with clarified mid-Stage-3 note.",
    )
    t2_epic.write_text(t2_updated, encoding="utf-8")
    render_res = _run_py(SYNC_TASK_STATUS_SCRIPT, repo, env, "render", epic_dir)
    assert render_res.returncode == 0, render_res.stdout + render_res.stderr

    revise_res = _run_py(
        PACKAGE_EPIC_SCRIPT,
        repo,
        env,
        epic_dir,
        "--revise",
        "--reason",
        "Mid-Stage-3 clarification",
    )
    assert revise_res.returncode == 0, revise_res.stdout + revise_res.stderr
    hb_after_revise = _state_envelope.read_epic_heartbeat(repo, epic_dir)
    assert hb_after_revise is not None
    assert hb_after_revise.get("stage") == "Stage 3: Executing Wave 1"

    _commit_paths(
        repo,
        env,
        "Mid-Stage-3 .devtool-only amendment",
        [
            f".devtool/epic/{epic_dir}/amendment_note.md",
            f".devtool/epic/{epic_dir}/task_02_beta.md",
            f".devtool/epic/{epic_dir}/handoff.md",
            ".devtool/features/task_02_beta.md",
        ],
    )

    # Implement Task 01 code & (new) shared test, then verify + status + finalize-slot.
    _write(repo, "src/alpha.py", "def alpha() -> int:\n    return 2\n")
    _write(
        repo,
        "tests/test_shared_e2e_integration.py",
        "def test_shared_ok() -> None:\n    assert True\n",
    )
    ver1 = _run_py(RUN_TASK_CHECKS_SCRIPT, repo, env, "verify", str(t1_feat))
    assert ver1.returncode == 0, ver1.stdout + ver1.stderr
    assert "SCOPE PASS" in ver1.stdout
    _tick_task_dod(t1_epic, t1_feat)

    st1 = _run_py(RUN_TASK_CHECKS_SCRIPT, repo, env, "status", str(t1_feat))
    assert st1.returncode == 0, st1.stdout + st1.stderr
    assert "done gate: PASS" in st1.stdout

    gate_err_1 = mwp._run_finalize_mechanical_gates(
        repo, repo, epic_dir, epic_dir, "task_01_alpha"
    )
    assert gate_err_1 is None, (
        f"Unexpected finalize-slot failure for Task 01: {gate_err_1}"
    )

    done1 = _run_py(SYNC_TASK_STATUS_SCRIPT, repo, env, "task", "task_01_alpha", "done")
    assert done1.returncode == 0, done1.stdout + done1.stderr
    _commit_all(repo, env, "Complete Task 01 with provenance and evidence")

    # 4. Stage 3 Task 02: RED -> edit beta + same-epic (new) shared test -> verify (DOCKER_LIVE) -> finalize-slot.
    red2 = _run_py(RUN_TASK_CHECKS_SCRIPT, repo, env, "red", str(t2_feat))
    assert red2.returncode == 0, red2.stdout + red2.stderr

    _write(repo, "src/beta.py", "def beta() -> int:\n    return 20\n")
    _write(
        repo,
        "tests/test_shared_e2e_integration.py",
        "from src.beta import beta\n\n\n"
        "def test_shared_ok() -> None:\n    assert True\n\n\n"
        "def test_shared_beta() -> None:\n    assert beta() == 20\n",
    )
    ver2 = _run_py(RUN_TASK_CHECKS_SCRIPT, repo, env, "verify", str(t2_feat))
    assert ver2.returncode == 0, ver2.stdout + ver2.stderr
    assert "SCOPE PASS" in ver2.stdout
    _tick_task_dod(t2_epic, t2_feat)

    st2 = _run_py(RUN_TASK_CHECKS_SCRIPT, repo, env, "status", str(t2_feat))
    assert st2.returncode == 0, st2.stdout + st2.stderr
    assert "done gate: PASS" in st2.stdout

    gate_err_2 = mwp._run_finalize_mechanical_gates(
        repo, repo, epic_dir, epic_dir, "task_02_beta"
    )
    assert gate_err_2 is None, (
        f"Unexpected finalize-slot failure for Task 02: {gate_err_2}"
    )

    done2 = _run_py(SYNC_TASK_STATUS_SCRIPT, repo, env, "task", "task_02_beta", "done")
    assert done2.returncode == 0, done2.stdout + done2.stderr
    _commit_all(repo, env, "Complete Task 02 with C2 Needs and same-epic SCOPE")

    # 5. Final epic audit passes across both completed tasks.
    audit = _run_py(
        AUDIT_EPIC_SCRIPT,
        repo,
        env,
        "--epic-dir",
        epic_dir,
        "--base",
        base_sha,
        "--critic-not-due",
    )
    assert audit.returncode == 0, audit.stdout + audit.stderr
    assert "task_01_alpha: PASS" in audit.stdout
    assert "task_02_beta: PASS" in audit.stdout


def test_tpdr_ar_06_protected_kit_files_and_vi_md_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[TPDR-AR-06] [Tier C - Integration] Protected kit files (.vscode/settings.json and quota_dashboard.html) remain untouched across all TPDR verification suites."""
    pre_hashes = {rel: _sha256_or_none(REPO_ROOT / rel) for rel in PROTECTED_KIT_FILES}
    assert pre_hashes == _BASELINE_PROTECTED_HASHES, (
        "Protected kit files changed before TPDR-AR-06 executed: "
        f"{pre_hashes!r} != {_BASELINE_PROTECTED_HASHES!r}"
    )
    pre_state_snap = _snapshot_checkout_state(REPO_ROOT)
    assert pre_state_snap == _BASELINE_STATE_SNAPSHOT, (
        "Checkout .devtool/state/ mutated during earlier TPDR E2E tests"
    )

    # Active TPDR epic directory must never contain *.vi.md mirrors.
    tpdr_epic_path = REPO_ROOT / ".devtool" / "epic" / TPDR_EPIC_DIR
    assert list(tpdr_epic_path.rglob("*.vi.md")) == []

    # Plant trap *.vi.md files in an isolated repo and assert TPDR helpers neither read nor create *.vi.md.
    epic_dir = "demo_vi_guard"
    repo, env, _c1 = _build_single_task_replay_epic(tmp_path, "ar06_repo", epic_dir)
    trap_files = [
        _write(
            repo, f".devtool/epic/{epic_dir}/{epic_dir}.vi.md", "# Vietnamese trap\n"
        ),
        _write(
            repo, f".devtool/epic/{epic_dir}/bdd_scenarios.vi.md", "# Vietnamese BDD\n"
        ),
        _write(
            repo,
            f".devtool/epic/{epic_dir}/task_01_engine.vi.md",
            "Run:\n```bash\nexit 99\n```\n",
        ),
        _write(
            repo,
            ".devtool/features/task_01_engine.vi.md",
            "Run:\n```bash\nexit 99\n```\n",
        ),
    ]
    before_vi_set = sorted(
        p.relative_to(repo).as_posix() for p in repo.rglob("*.vi.md")
    )
    assert len(before_vi_set) == len(trap_files)

    opened_vi: list[str] = []
    real_open = builtins.open

    def _guarded_open(file: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(file, (str, os.PathLike)):
            text_path = os.fspath(file)
            if isinstance(text_path, str) and text_path.endswith(".vi.md"):
                opened_vi.append(text_path)
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", _guarded_open)
    epic_root = repo / ".devtool" / "epic" / epic_dir
    discovered_tasks = _epic_docs.iter_task_files(epic_root)
    assert all(not p.name.endswith(".vi.md") for p in discovered_tasks)
    assert (
        _epic_docs.resolve_epic_doc(epic_root, epic_dir) == epic_root / f"{epic_dir}.md"
    )
    assert (
        _epic_docs.resolve_epic_doc(epic_root, "bdd_scenarios")
        == epic_root / "bdd_scenarios.md"
    )
    digests = package_epic.compute_replay_proof_digests(repo, epic_dir, rev="HEAD")
    assert digests["task_contracts_sha"]
    ctx = check_epic_readiness.load_context(repo, epic_dir)
    assert all(not p.name.endswith(".vi.md") for p in ctx.tasks)
    scen_ids, scen_problems = check_bdd_traceability.load_scenarios(
        epic_root / "bdd_scenarios.md"
    )
    assert scen_problems == []
    _cov, plan_problems = check_bdd_traceability.check_plan(
        scen_ids, list(ctx.tasks.keys())
    )
    assert plan_problems == []
    assert opened_vi == [], f"Unexpected *.vi.md file reads: {opened_vi}"
    monkeypatch.undo()

    # Subprocess replay & packaging also ignore trap *.vi.md and create zero new *.vi.md files.
    replay_res = _run_py(CHECK_EPIC_READINESS_SCRIPT, repo, env, epic_dir, "--replay")
    assert replay_res.returncode == 0, replay_res.stdout + replay_res.stderr
    pkg_check = _run_py(PACKAGE_EPIC_SCRIPT, repo, env, epic_dir, "--check-only")
    assert pkg_check.returncode == 0, pkg_check.stdout + pkg_check.stderr
    proof = json.loads((epic_root / "replay_proof.json").read_text(encoding="utf-8"))
    assert all(not name.endswith(".vi.md") for name in proof["replayed_tasks"])
    after_vi_set = sorted(p.relative_to(repo).as_posix() for p in repo.rglob("*.vi.md"))
    assert after_vi_set == before_vi_set

    # Verify protected checkout files & state remain byte-for-byte unchanged.
    post_hashes = {rel: _sha256_or_none(REPO_ROOT / rel) for rel in PROTECTED_KIT_FILES}
    assert post_hashes == pre_hashes == _BASELINE_PROTECTED_HASHES
    assert (
        _snapshot_checkout_state(REPO_ROOT)
        == pre_state_snap
        == _BASELINE_STATE_SNAPSHOT
    )
    assert list(tpdr_epic_path.rglob("*.vi.md")) == []


def _repo_has_finalized_tpdr_mirrors(repo_root: Path) -> bool:
    """Return True only when all 6 TPDR tasks are `done` and have parity mirrors present."""
    epic_path = repo_root / ".devtool" / "epic" / TPDR_EPIC_DIR
    task_files = _epic_docs.iter_task_files(epic_path)
    if len(task_files) != 6:
        return False
    features_dir = repo_root / ".devtool" / "features"
    done_dir = features_dir / "done"
    for tf in task_files:
        text = tf.read_text(encoding="utf-8")
        fm_match = re.search(r'^status:\s*"?([^"\n]+)"?', text, re.MULTILINE)
        if not fm_match or fm_match.group(1).strip().lower() != "done":
            return False
        mirror = done_dir / tf.name
        if not mirror.is_file():
            mirror = features_dir / tf.name
        if not mirror.is_file():
            return False
        prefix = (
            f"](../../epic/{TPDR_EPIC_DIR}/"
            if mirror.parent == done_dir
            else f"](../epic/{TPDR_EPIC_DIR}/"
        )
        if mirror.read_text(encoding="utf-8").replace(prefix, "](") != text:
            return False
    return True


def test_tpdr_fr_06_full_tpdr_readiness_and_bdd_traceability_pass(
    tmp_path: Path,
) -> None:
    """[TPDR-FR-06] [Tier C - Integration] Full TPDR readiness gate passes with 0 FAIL and 30/30 BDD scenarios covered across all 6 tasks."""
    env = _isolated_env(tmp_path)
    epic_path = REPO_ROOT / ".devtool" / "epic" / TPDR_EPIC_DIR
    bdd_path = epic_path / "bdd_scenarios.md"
    task_files = _epic_docs.iter_task_files(epic_path)
    assert len(task_files) == 6, f"Expected 6 TPDR task files, found {len(task_files)}"

    # 1. check_bdd_traceability.py plan directly on the real TPDR epic directory.
    trace = _run_py(
        CHECK_BDD_TRACEABILITY_SCRIPT,
        REPO_ROOT,
        env,
        "plan",
        "--scenarios",
        str(bdd_path),
        "--tasks",
        *(str(p) for p in task_files),
    )
    assert trace.returncode == 0, trace.stdout + trace.stderr
    assert "30/30 covered — PASS" in trace.stdout
    for tf in task_files:
        assert tf.name in trace.stdout

    # 2. check_epic_readiness.py on the complete TPDR epic (direct when mirrors are finalized,
    #    or in an isolated read-only shared clone when task_06 is still in-flight or mirrors are archived).
    if _repo_has_finalized_tpdr_mirrors(REPO_ROOT):
        readiness = _run_py(
            CHECK_EPIC_READINESS_SCRIPT,
            REPO_ROOT,
            env,
            TPDR_EPIC_DIR,
            "--post-design",
        )
    else:
        head_sha = _git(REPO_ROOT, env, "rev-parse", "HEAD").stdout.strip()
        clone_dir = tmp_path / "tpdr_readiness_clone"
        _git(
            REPO_ROOT,
            env,
            "clone",
            "--quiet",
            "--local",
            "--shared",
            "--no-checkout",
            str(REPO_ROOT),
            str(clone_dir),
        )
        _git(clone_dir, env, "checkout", "--quiet", head_sha)

        # Mirror current working-tree Task 06 files into the disposable clone so uncommitted edits are verified.
        for rel in (
            "scripts/verify.sh",
            "tests/test_tpdr_e2e_acceptance_integration.py",
        ):
            src_file = REPO_ROOT / rel
            if src_file.is_file():
                dst_file = clone_dir / rel
                dst_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, dst_file)

        clone_epic_path = clone_dir / ".devtool" / "epic" / TPDR_EPIC_DIR
        for tf in _epic_docs.iter_task_files(clone_epic_path):
            raw_text = tf.read_text(encoding="utf-8")
            fm_match = re.search(r'^status:\s*"?([^"\n]+)"?', raw_text, re.MULTILINE)
            if fm_match and fm_match.group(1).strip().lower() == "todo":
                updated = sync_task_status.set_frontmatter_field(
                    raw_text, "status", "in-progress"
                )
                tf.write_text(updated, encoding="utf-8")

        render = _run_py(
            SYNC_TASK_STATUS_SCRIPT, clone_dir, env, "render", TPDR_EPIC_DIR
        )
        assert render.returncode == 0, render.stdout + render.stderr

        readiness = _run_py(
            CHECK_EPIC_READINESS_SCRIPT,
            clone_dir,
            env,
            TPDR_EPIC_DIR,
            "--post-design",
        )

    assert readiness.returncode == 0, readiness.stdout + readiness.stderr
    assert "0 FAIL" in readiness.stdout
    for gate_line in (
        "R1 PASS",
        "R2 PASS",
        "R3 PASS",
        "R4 PASS",
        "R5 PASS",
        "R6 PASS",
        "R7 PASS",
        "R9 PASS",
        "R10 PASS",
    ):
        assert gate_line in readiness.stdout, (
            f"Expected {gate_line!r} in readiness output:\n{readiness.stdout}"
        )
