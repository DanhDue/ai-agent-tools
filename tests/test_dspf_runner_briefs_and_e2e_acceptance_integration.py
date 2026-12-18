"""Integration tests for Task 05: Emitted role briefs, lifecycle_runner parity, docs, and Section 54.

Covers BDD Scenarios:
- DSPF-HP-05: resume_context --emit-prompt brief adapts agy plan-mode reviews, Hub vs Satellite shared-contracts permissions, 3-section fix-planner rules, and write-mode worker hygiene
- DSPF-EC-05: lifecycle_runner omits --effort on suffixed agy models while keeping gemini-3.8-flash --effort, enforces full task-contract prompt parity, carries Pass 1 observations, and deduplicates Full Auto pivot increments
- DSPF-ST-05: ModelDispatcher.dispatch routes empty-pool agy calls through agy_dispatch host serialization, persists ctx log_path across all CLIs, and reaps detached-session trees
- DSPF-AR-05: scripts/verify.sh Section 54 registers all 5 DSPF suites and updated SKILL.md and reference docs stay within word limits and pass check_document.py
- DSPF-FR-05: lifecycle_runner emits failed slot status and preserves specific last_error diagnostics across direct CLI sync and runner resume
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from types import ModuleType, SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
LIFECYCLE_SCRIPTS = REPO_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"
DOC_QC_SCRIPTS = REPO_ROOT / "skills" / "doc_quality_check" / "resources" / "scripts"
RESUME_SCRIPT = SCRIPTS_DIR / "resume_context.py"
POOL_SCRIPT = DEV_IMPL_SCRIPTS / "manage_worker_pool.py"
CHECK_DOC_SCRIPT = DOC_QC_SCRIPTS / "check_document.py"

for _p in (str(LIFECYCLE_SCRIPTS), str(DEV_IMPL_SCRIPTS), str(SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _load_module(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None, f"Cannot load {path}"
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception:
        sys.modules.pop(name, None)
        raise
    return mod


agy_dispatch = _load_module("agy_dispatch", SCRIPTS_DIR / "agy_dispatch.py")
full_auto_mode = _load_module("full_auto_mode", SCRIPTS_DIR / "full_auto_mode.py")
persona_config = _load_module("persona_config", SCRIPTS_DIR / "persona_config.py")
lifecycle_runner = _load_module(
    "lifecycle_runner", LIFECYCLE_SCRIPTS / "lifecycle_runner.py"
)
manage_worker_pool = _load_module(
    "manage_worker_pool", DEV_IMPL_SCRIPTS / "manage_worker_pool.py"
)


@pytest.fixture(autouse=True)
def _isolate_host_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolate HOME, REAL_HOME, and persona env vars from host state."""
    fake_home = tmp_path / "_isolated_home"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("REAL_HOME", str(fake_home))
    monkeypatch.setenv("USER", "trananh")
    for var in (
        "AGY_PROFILE",
        "ANTIGRAVITY_PROFILE",
        "AGY_PROGRAMMER_MODEL",
        "AGY_PROGRAMMER_EFFORT",
        "AGY_ASSISTANT_MODEL",
        "D3NEXUS_AGY_DIRECT_LOCK_HELD",
    ):
        monkeypatch.delenv(var, raising=False)
    return fake_home


@pytest.fixture
def default_signal_dispositions() -> Iterator[None]:
    """Run with the default SIGHUP and SIGINT, which `nohup` and a shell `&` hand pytest as ignored."""
    saved = {sig: signal.getsignal(sig) for sig in (signal.SIGHUP, signal.SIGINT)}
    signal.signal(signal.SIGHUP, signal.SIG_DFL)
    signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        yield
    finally:
        for sig, handler in saved.items():
            signal.signal(sig, handler)


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise AssertionError(
            f"git {' '.join(args)} failed in {cwd}: {res.stderr.strip() or res.stdout.strip()}"
        )
    return res.stdout.strip()


def _init_git_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "DSPF Tester")
    _git(repo, "config", "user.email", "dspf@example.invalid")
    (repo / ".gitignore").write_text(
        ".devtool/state/\n.devtool/logs/\n.devtool/.memory.lock\n.devtool/.state.lock\n"
        ".worktrees/\nbuild/\n__pycache__/\n*.pyc\n",
        encoding="utf-8",
    )
    (repo / "README.md").write_text("# Test Repo\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Initial commit")


def _copy_dev_impl_scripts(repo: Path) -> None:
    dst = repo / "skills" / "dev-implementation" / "resources" / "scripts"
    dst.mkdir(parents=True, exist_ok=True)
    for name in (
        "_epic_docs.py",
        "_stack_lifecycle_registry.py",
        "check_bdd_traceability.py",
        "compute_execution_order.py",
        "manage_worker_pool.py",
        "result_reports.py",
        "slug_utils.py",
        "sync_task_status.py",
        "task_contract.py",
    ):
        shutil.copy2(DEV_IMPL_SCRIPTS / name, dst / name)


def _run_resume_cli(
    cwd: Path,
    args: list[str],
    *,
    home_dir: Path,
) -> subprocess.CompletedProcess[str]:
    home_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    for var in (
        "AGY_PROFILE",
        "ANTIGRAVITY_PROFILE",
        "AGY_PROGRAMMER_MODEL",
        "AGY_PROGRAMMER_EFFORT",
        "AGY_ASSISTANT_MODEL",
    ):
        env.pop(var, None)
    env["HOME"] = str(home_dir)
    env["REAL_HOME"] = str(home_dir)
    env["WORKSPACE_ROOT"] = str(cwd)
    env["USER"] = "trananh"
    return subprocess.run(
        [sys.executable, str(RESUME_SCRIPT), *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _seed_hub_and_satellite(tmp_path: Path) -> tuple[Path, Path]:
    hub = tmp_path / "hub_repo"
    sat = tmp_path / "sat_repo"
    _init_git_repo(hub)
    _init_git_repo(sat)

    sc_dir = hub / "shared-contracts"
    sc_dir.mkdir(parents=True, exist_ok=True)
    (sc_dir / "api_contract.md").write_text("# API Contract\n", encoding="utf-8")
    os.symlink(str(sc_dir), str(sat / "shared-contracts"))

    task_md = (
        '---\nid: "task_01_hub"\nstatus: "todo"\npriority: "high"\n'
        'epic: "hub_epic"\nreview_tier: "full"\n---\n\n'
        "# Task 01: Hub Contract\n\n"
        "## Files\n\n"
        "Allowed files:\n"
        "- `shared-contracts/api_contract.md`\n"
        "- `src/app.py`\n\n"
        "## Definition of Done\n\n"
        "- [ ] Contract updated (V2)\n"
    )
    for repo in (hub, sat):
        epic_dir = repo / ".devtool" / "epic" / "hub_epic"
        features = repo / ".devtool" / "features"
        evidence_dir = epic_dir / "evidence"
        evidence_dir.mkdir(parents=True, exist_ok=True)
        features.mkdir(parents=True, exist_ok=True)
        (epic_dir / "hub_epic.md").write_text("# Hub Epic HLD\n", encoding="utf-8")
        (epic_dir / "bdd_scenarios.md").write_text(
            "# BDD Scenarios\n", encoding="utf-8"
        )
        (evidence_dir / "task_01_hub.json").write_text("{}\n", encoding="utf-8")
        (features / "task_01_hub.md").write_text(task_md, encoding="utf-8")
        (epic_dir / "task_01_hub.md").write_text(task_md, encoding="utf-8")
    return hub, sat


def _parse_verify_suites(verify_text: str) -> list[tuple[str, str, str, int, bool]]:
    search_from = 0
    marker = "<<'PY'"
    while True:
        marker_idx = verify_text.find(marker, search_from)
        if marker_idx == -1:
            break
        start = verify_text.find("\n", marker_idx)
        end = verify_text.find("\nPY\n", start)
        if start == -1 or end == -1:
            break
        py_src = verify_text[start + 1 : end]
        search_from = end + 4
        tree = ast.parse(py_src)
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "SUITES":
                        raw = ast.literal_eval(node.value)
                        return [
                            (str(sec), str(mode), str(path), int(prio), bool(doc))
                            for sec, mode, path, prio, doc in raw
                        ]
    raise AssertionError("SUITES assignment not found in scripts/verify.sh")


def test_dspf_hp_05_emitted_briefs_agy_plan_mode_hub_contracts_and_hygiene(
    tmp_path: Path,
) -> None:
    """[DSPF-HP-05] [Tier C - Integration] resume_context --emit-prompt brief adapts agy plan-mode reviews, Hub vs Satellite shared-contracts permissions, 3-section fix-planner rules, and write-mode worker hygiene."""
    home_dir = tmp_path / "home_hp05"
    hub_repo, sat_repo = _seed_hub_and_satellite(tmp_path)

    for label, repo in (("hub", hub_repo), ("sat", sat_repo)):
        rev = _run_resume_cli(
            repo,
            [
                "--emit-prompt",
                "brief",
                "--brief-role",
                "task-reviewer",
                "--epic",
                "hub_epic",
                "--task",
                "task_01_hub",
            ],
            home_dir=home_dir,
        )
        assert rev.returncode == 0, f"{label} task-reviewer stderr={rev.stderr}"
        assert "evidence/task_01_hub.json" in rev.stdout
        assert "bdd_scenarios.md" in rev.stdout
        assert "Definition of Done" in rev.stdout
        assert "agy --sandbox --mode plan" in rev.stdout
        for forbidden_shell in (
            "run_task_checks.py",
            "check_bdd_traceability.py",
            "export D3NEXUS_KIT=",
            "python3 scripts/resume_context.py",
            "d3nexus resume-context",
        ):
            assert forbidden_shell not in rev.stdout, (
                f"{label} agy task-reviewer brief leaked shell command {forbidden_shell!r}"
            )

        fp = _run_resume_cli(
            repo,
            [
                "--emit-prompt",
                "brief",
                "--brief-role",
                "fix-planner",
                "--epic",
                "hub_epic",
                "--task",
                "task_01_hub",
            ],
            home_dir=home_dir,
        )
        assert fp.returncode == 0, f"{label} fix-planner stderr={fp.stderr}"
        assert "evidence/task_01_hub.json" in fp.stdout
        assert "bdd_scenarios.md" in fp.stdout
        assert "Definition of Done" in fp.stdout
        assert "## Same-Family Enumeration" in fp.stdout
        assert "## Before/After Trace" in fp.stdout
        assert "## Convergence Options" in fp.stdout
        for forbidden_shell in (
            "run_task_checks.py",
            "check_bdd_traceability.py",
            "export D3NEXUS_KIT=",
            "python3 scripts/resume_context.py",
            "d3nexus resume-context",
        ):
            assert forbidden_shell not in fp.stdout, (
                f"{label} agy fix-planner brief leaked shell command {forbidden_shell!r}"
            )

    hub_impl = _run_resume_cli(
        hub_repo,
        [
            "--emit-prompt",
            "brief",
            "--brief-role",
            "task-implementer",
            "--epic",
            "hub_epic",
            "--task",
            "task_01_hub",
        ],
        home_dir=home_dir,
    )
    assert hub_impl.returncode == 0, hub_impl.stderr
    assert "shared-contracts/api_contract.md" in hub_impl.stdout
    assert "Hub Mode" in hub_impl.stdout
    assert "permitted" in hub_impl.stdout.lower()
    assert (
        "Never edit task Verification tables, DoD, `Allowed files`, or `shared-contracts/`"
        not in hub_impl.stdout
    )
    assert "NO PATTERN-KILL" in hub_impl.stdout
    assert ".vscode/settings.json" in hub_impl.stdout
    assert "git checkout -- .vscode/settings.json" in hub_impl.stdout

    sat_impl = _run_resume_cli(
        sat_repo,
        [
            "--emit-prompt",
            "brief",
            "--brief-role",
            "task-implementer",
            "--epic",
            "hub_epic",
            "--task",
            "task_01_hub",
        ],
        home_dir=home_dir,
    )
    assert sat_impl.returncode == 0, sat_impl.stderr
    assert "Satellite Mode" in sat_impl.stdout
    assert "shared-contracts/" in sat_impl.stdout
    assert (
        "forbid" in sat_impl.stdout.lower() or "never edit" in sat_impl.stdout.lower()
    )
    assert "NO PATTERN-KILL" in sat_impl.stdout
    assert ".vscode/settings.json" in sat_impl.stdout

    # Armed Full Auto fix-planner must emit post-Round-2 (never post-Round-3)
    full_auto_mode.arm_full_auto(
        hub_repo,
        epics=["hub_epic"],
        base_branch="main",
        ttl_hours=2.0,
    )
    armed_fp = _run_resume_cli(
        hub_repo,
        [
            "--emit-prompt",
            "brief",
            "--brief-role",
            "fix-planner",
            "--epic",
            "hub_epic",
            "--task",
            "task_01_hub",
        ],
        home_dir=home_dir,
    )
    assert armed_fp.returncode == 0, armed_fp.stderr
    assert "post-Round-2" in armed_fp.stdout
    assert "post-Round-3" not in armed_fp.stdout

    # Hub task without shared-contracts in Allowed files keeps shared-contracts read-only
    no_sc_task = (
        '---\nid: "task_02_plain"\nstatus: "todo"\nepic: "hub_epic"\n---\n'
        "## Files\n\nAllowed files:\n- `src/app.py`\n"
    )
    (hub_repo / ".devtool" / "features" / "task_02_plain.md").write_text(
        no_sc_task, encoding="utf-8"
    )
    hub_plain = _run_resume_cli(
        hub_repo,
        [
            "--emit-prompt",
            "brief",
            "--brief-role",
            "task-implementer",
            "--epic",
            "hub_epic",
            "--task",
            "task_02_plain",
        ],
        home_dir=home_dir,
    )
    assert hub_plain.returncode == 0, hub_plain.stderr
    assert "Hub Mode" in hub_plain.stdout
    assert "otherwise strictly read-only" in hub_plain.stdout

    # Pass 2 agy task-reviewer omits run_task_checks.py while non-agy claude retains shell checks
    agy_p2 = _run_resume_cli(
        hub_repo,
        [
            "--emit-prompt",
            "brief",
            "--brief-role",
            "task-reviewer",
            "--epic",
            "hub_epic",
            "--task",
            "task_01_hub",
            "--review-pass",
            "2",
            "--pass1-tree-sha",
            "abc123def456",
        ],
        home_dir=home_dir,
    )
    assert agy_p2.returncode == 0, agy_p2.stderr
    assert "evidence/task_01_hub.json" in agy_p2.stdout
    assert "run_task_checks.py" not in agy_p2.stdout
    assert "check_bdd_traceability.py" not in agy_p2.stdout

    claude_cfg = hub_repo / ".agents" / "config" / "personas.json"
    claude_cfg.parent.mkdir(parents=True, exist_ok=True)
    claude_cfg.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "overrides": {
                    "ai_architect_reviewer": {
                        "model": "claude-opus",
                        "effort": "high",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    claude_rev = _run_resume_cli(
        hub_repo,
        [
            "--emit-prompt",
            "brief",
            "--brief-role",
            "task-reviewer",
            "--epic",
            "hub_epic",
            "--task",
            "task_01_hub",
        ],
        home_dir=home_dir,
    )
    assert claude_rev.returncode == 0, claude_rev.stderr
    assert "run_task_checks.py status" in claude_rev.stdout
    assert "check_bdd_traceability.py" in claude_rev.stdout


def test_dspf_ec_05_lifecycle_runner_effort_prompt_parity_observations_and_pivot_dedup(
    tmp_path: Path,
) -> None:
    """[DSPF-EC-05] [Tier C - Integration] lifecycle_runner omits --effort on suffixed agy models while keeping gemini-3.8-flash --effort, enforces full task-contract prompt parity, carries Pass 1 observations, and deduplicates Full Auto pivot increments."""
    # 1. build_agy_command effort handling
    cmd_suffixed = lifecycle_runner.build_agy_command(
        "gemini-4-hydrogen-xhigh", "xhigh"
    )
    assert cmd_suffixed == [
        "agy",
        "--model",
        "gemini-4-hydrogen-xhigh",
        "--mode",
        "auto",
    ]
    assert "--effort" not in cmd_suffixed

    cmd_flash = lifecycle_runner.build_agy_command("gemini-3.8-flash", "high")
    assert cmd_flash == [
        "agy",
        "--model",
        "gemini-3.8-flash",
        "--effort",
        "high",
        "--mode",
        "auto",
    ]

    # 2. Seed temp repo with task and HLD
    epic = "demo_ec05"
    repo = tmp_path / "repo_ec05"
    _init_git_repo(repo)
    _copy_dev_impl_scripts(repo)
    epic_dir = repo / ".devtool" / "epic" / epic
    features = repo / ".devtool" / "features"
    epic_dir.mkdir(parents=True, exist_ok=True)
    features.mkdir(parents=True, exist_ok=True)
    (epic_dir / f"{epic}.md").write_text("# Demo HLD\n", encoding="utf-8")
    (epic_dir / "bdd_scenarios.md").write_text("# BDD\n", encoding="utf-8")
    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "mod.py").write_text("VAL = 0\n", encoding="utf-8")
    task_md = (
        f'---\nid: "task_01_demo"\nstatus: "todo"\npriority: "high"\n'
        f'epic: "{epic}"\nlabels: []\nreview_tier: "full"\n---\n\n'
        "# Task 01\n\n"
        "## Files\n\nAllowed files:\n- `src/mod.py`\n\n"
        "## Definition of Done\n\n- [ ] Implemented (V2)\n"
    )
    task_file = features / "task_01_demo.md"
    task_file.write_text(task_md, encoding="utf-8")
    (epic_dir / "task_01_demo.md").write_text(task_md, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[DEMO_EC05] Seed epic")

    runner = lifecycle_runner.LifecycleRunner(root=repo, epic_slug=epic)

    # 3. _build_task_prompt enforces full task-contract rules (and inline fallback works)
    prompt = runner._build_task_prompt("task_01_demo", task_file, repo)
    assert "run_task_checks.py red" in prompt
    assert "run_task_checks.py verify" in prompt
    assert "[x]" in prompt
    assert "json" in prompt.lower()

    with patch.object(
        lifecycle_runner, "_resume_context", side_effect=RuntimeError("boom")
    ):
        fallback_brief = runner._render_role_contract_brief(
            "task-implementer", repo, task_id="task_01_demo"
        )
    assert "run_task_checks.py red" in fallback_brief
    assert "run_task_checks.py verify" in fallback_brief
    assert "- [x]" in fallback_brief

    # 4. _execute_single_task carries Pass 1 observations into review_audit_notes.jsonl
    rev_calls = 0

    def stub_dispatch(cli: str, args: list[str], prompt: str) -> tuple[int, str, str]:
        nonlocal rev_calls
        _ = (cli, prompt)
        is_ro = "--sandbox" in args or "plan" in args
        if not is_ro:
            val = rev_calls + 1
            (repo / "src" / "mod.py").write_text(f"VAL = {val}\n", encoding="utf-8")
            for tpath in (task_file, epic_dir / "task_01_demo.md"):
                tpath.write_text(
                    tpath.read_text(encoding="utf-8").replace(
                        "- [ ] Implemented (V2)",
                        "- [x] Implemented (V2) — exit 0, 1 passed",
                    ),
                    encoding="utf-8",
                )
            _git(
                repo,
                "add",
                "src/mod.py",
                str(task_file),
                str(epic_dir / "task_01_demo.md"),
            )
            _git(repo, "commit", "-q", "-m", f"[DEMO_EC05] Impl pass {val}")
            head = _git(repo, "rev-parse", "HEAD")
            payload = {
                "task_id": "task_01_demo",
                "slot": 1,
                "status": "DONE",
                "head_sha": head,
                "verify": "PASS",
                "changed_files": ["src/mod.py"],
                "non_test_modules_changed": 1,
                "review_tier": "full",
                "labels": [],
                "deviations_from_task": [],
                "finalized": False,
            }
            return 0, f"```json\n{json.dumps(payload)}\n```\n", ""

        rev_calls += 1
        head = _git(repo, "rev-parse", "HEAD")
        if rev_calls == 1:
            rev_payload: dict[str, Any] = {
                "task_id": "task_01_demo",
                "pass": 1,
                "verdict": "CHANGES_REQUESTED",
                "head_sha": head,
                "done_gate": "PASS",
                "blockers": [
                    {
                        "id": "b-1",
                        "category": "BDD_VIOLATION",
                        "file": "src/mod.py",
                        "summary": "Fix b-1",
                    }
                ],
                "observations": ["nit-1"],
            }
        else:
            rev_payload = {
                "task_id": "task_01_demo",
                "pass": 2,
                "verdict": "APPROVED",
                "head_sha": head,
                "done_gate": "PASS",
                "blockers": [],
                "observations": [],
            }
        return 0, f"```json\n{json.dumps(rev_payload)}\n```\n", ""

    with patch.object(runner.dispatcher, "dispatch", side_effect=stub_dispatch):
        assert runner._execute_single_task("task_01_demo"), runner.state.last_error

    audit_path = repo / ".devtool" / "epic" / epic / "review_audit_notes.jsonl"
    assert audit_path.is_file(), "Expected review_audit_notes.jsonl to be created"
    audit_text = audit_path.read_text(encoding="utf-8")
    assert "nit-1" in audit_text, f"Pass 1 observation nit-1 dropped: {audit_text}"

    # 5. _draft_fix_plan logs armed FIX_LOOP with pivot_counts[pkey] == 1 (never 2) & post-Round-2
    full_auto_mode.arm_full_auto(repo, epics=[epic], base_branch="main", ttl_hours=2.0)
    captured_fp_prompts: list[str] = []

    def stub_fix_planner(
        cli: str, args: list[str], prompt: str
    ) -> tuple[int, str, str]:
        _ = (cli, args)
        captured_fp_prompts.append(prompt)
        resp = {
            "round": 1,
            "status": "PLANNED",
            "halt_criteria": [],
            "autonomous_decisions": [
                {
                    "trigger": "FIX_LOOP",
                    "reported_location": "src/mod.py:42",
                    "symbol": "run_sync",
                    "category": "STATE_SYNC",
                    "options": [
                        {"id": "A", "summary": "Patch", "tradeoffs": "Narrow"},
                        {"id": "B", "summary": "Redesign", "tradeoffs": "Root cause"},
                    ],
                    "selected_option": "B",
                    "rationale": "Fixes root cause across sibling callers.",
                    "contract_gap_note": None,
                }
            ],
            "plan_markdown": (
                "## Same-Family Enumeration\n- src/mod.py::run_sync\n\n"
                "## Before/After Trace\n- Before -> After\n\n"
                "## Convergence Options\n- Option B selected\n"
            ),
        }
        return 0, f"```json\n{json.dumps(resp)}\n```\n", ""

    with patch.object(runner.dispatcher, "dispatch", side_effect=stub_fix_planner):
        fp_status, fp_criteria, _ = runner._draft_fix_plan(
            1,
            "Repeated finding in src/mod.py:42",
            full_auto_arbiter=True,
            circuit_breaker_trigger="FIX_LOOP",
            stage_name="cross_model_review",
        )
    assert fp_status == "PLANNED", f"status={fp_status} criteria={fp_criteria}"
    assert len(captured_fp_prompts) == 1
    assert "post-Round-2" in captured_fp_prompts[0]
    assert "post-Round-3" not in captured_fp_prompts[0]
    assert "## Same-Family Enumeration" in captured_fp_prompts[0]
    assert "## Before/After Trace" in captured_fp_prompts[0]
    assert "## Convergence Options" in captured_fp_prompts[0]

    fam_state = json.loads(
        (repo / ".devtool" / "state" / "full_auto_mode.json").read_text(
            encoding="utf-8"
        )
    )
    assert fam_state["pivot_counts"]["src/mod.py::run_sync"] == 1


def test_dspf_st_05_model_dispatcher_empty_pool_agy_lock_log_path_and_tree_reap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[DSPF-ST-05] [Tier C - Integration] ModelDispatcher.dispatch routes empty-pool agy calls through agy_dispatch host serialization, persists ctx log_path across all CLIs, and reaps detached-session trees."""
    fake_home = tmp_path / "home_st05"
    (fake_home / ".d3nexus").mkdir(parents=True, exist_ok=True)
    (fake_home / ".d3nexus" / "agy_profiles.json").write_text(
        json.dumps({"schema_version": 1, "pool": []}), encoding="utf-8"
    )
    repo = tmp_path / "repo_st05"
    _init_git_repo(repo)

    bin_dir = tmp_path / "bin_st05"
    bin_dir.mkdir(parents=True, exist_ok=True)
    events_file = tmp_path / "agy_overlap.jsonl"
    gc_pid_file = tmp_path / "detached_gc.pid"

    fake_agy = bin_dir / "agy"
    fake_agy.write_text(
        f"""#!{sys.executable}
import json, os, sys, time
if "--warmup" in sys.argv:
    raise SystemExit(0)
ev = {str(events_file)!r}
with open(ev, "a", encoding="utf-8") as fh:
    fh.write(json.dumps({{"event": "enter", "pid": os.getpid(), "t": time.monotonic()}}) + "\\n")
print("agy-stdout-ok")
print("agy-stderr-note", file=sys.stderr)
time.sleep(0.35)
with open(ev, "a", encoding="utf-8") as fh:
    fh.write(json.dumps({{"event": "exit", "pid": os.getpid(), "t": time.monotonic()}}) + "\\n")
""",
        encoding="utf-8",
    )
    fake_agy.chmod(0o755)

    fake_claude = bin_dir / "claude"
    fake_claude.write_text(
        f"""#!{sys.executable}
import subprocess, sys, time
if "--warmup" in sys.argv:
    raise SystemExit(0)
if "--hang" in sys.argv:
    gc_code = (
        "import os, signal, time\\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\\n"
        f"open({str(gc_pid_file)!r}, 'w').write(str(os.getpid()))\\n"
        "time.sleep(30)\\n"
    )
    subprocess.Popen([sys.executable, "-c", gc_code], start_new_session=True)
    time.sleep(30)
print("claude-stdout-ok")
print("claude-stderr-note", file=sys.stderr)
""",
        encoding="utf-8",
    )
    fake_claude.chmod(0o755)

    # Warm up newly created executables before timing-sensitive assertions
    subprocess.run([str(fake_agy), "--warmup"], check=True, capture_output=True)
    subprocess.run([str(fake_claude), "--warmup"], check=True, capture_output=True)

    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setattr(
        agy_dispatch._pool, "detect_host_profile", lambda *_a, **_kw: "trananh"
    )

    runner_agy_log = tmp_path / "runner_agy.log"
    cli_agy_log = tmp_path / "cli_agy.log"
    cli_prompt = tmp_path / "cli_prompt.txt"
    cli_prompt.write_text("cli prompt\n", encoding="utf-8")

    binding_agy = persona_config.PersonaBinding(
        persona="programmer",
        alias="hydrogen",
        cli="agy",
        model_id="gemini-4-hydrogen-xhigh",
        effort="xhigh",
        quota_pool="gemini5h",
        fallback_alias=None,
        sources={"model": "test", "effort": "test"},
    )

    disp = lifecycle_runner.ModelDispatcher(
        worktree_dir=repo,
        timeout_seconds=10,
        idle_timeout_seconds=None,
        real_home=fake_home,
    )

    def _run_runner_agy() -> tuple[int, str, str]:
        disp.set_dispatch_context(
            binding=binding_agy,
            mode="write",
            owner={
                "repo": repo.name,
                "epic": "st05",
                "task": "t1",
                "slot": 1,
                "role": "runner",
            },
            log_path=runner_agy_log,
        )
        try:
            return disp.dispatch(
                "agy",
                ["--model", "gemini-4-hydrogen-xhigh", "--mode", "auto"],
                "runner prompt",
            )
        finally:
            disp.clear_dispatch_context()

    def _run_cli_agy() -> Any:
        return agy_dispatch.run_on_pool(
            binding_agy,
            "write",
            prompt_file=cli_prompt,
            cwd=repo,
            log=cli_agy_log,
            owner={
                "repo": repo.name,
                "epic": "st05",
                "task": "t2",
                "slot": 2,
                "role": "orchestrator",
            },
            real_home=fake_home,
            host_profile="trananh",
            wait_seconds=10,
            timeout_seconds=10,
            idle_timeout_seconds=None,
        )

    with ThreadPoolExecutor(max_workers=2) as ex:
        f_runner = ex.submit(_run_runner_agy)
        f_cli = ex.submit(_run_cli_agy)
        r_rc, r_out, r_err = f_runner.result()
        cli_res = f_cli.result()

    assert r_rc == 0, f"runner agy failed: out={r_out!r} err={r_err!r}"
    assert cli_res.status == "ok", f"cli agy failed: {cli_res}"

    # Verify strict serialization via agy-direct-trananh.lock (peak_concurrency == 1)
    lock_file = (
        persona_config.resolve_persona_lock_dir(fake_home) / "agy-direct-trananh.lock"
    )
    assert lock_file.exists(), f"Expected direct host lock at {lock_file}"

    evs = [
        json.loads(line)
        for line in events_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(evs) == 4
    active = 0
    peak = 0
    for ev in sorted(evs, key=lambda item: item["t"]):
        active += 1 if ev["event"] == "enter" else -1
        peak = max(peak, active)
    assert peak == 1, f"Expected peak_concurrency == 1, got {peak} ({evs})"

    assert runner_agy_log.is_file()
    runner_log_txt = runner_agy_log.read_text(encoding="utf-8")
    assert "agy-stdout-ok" in runner_log_txt
    assert "agy-stderr-note" in runner_log_txt
    assert "agy-exit=0" in runner_log_txt

    # 2. Direct non-agy claude persists ctx['log_path']
    claude_log = tmp_path / "subagent.log"
    binding_claude = persona_config.PersonaBinding(
        persona="programmer",
        alias="claude-sonnet",
        cli="claude",
        model_id="sonnet",
        effort="high",
        quota_pool="provider",
        fallback_alias=None,
        sources={"model": "test", "effort": "test"},
    )
    disp.set_dispatch_context(
        binding=binding_claude,
        mode="write",
        owner={
            "repo": repo.name,
            "epic": "st05",
            "task": "t3",
            "slot": 1,
            "role": "runner",
        },
        log_path=claude_log,
    )
    try:
        c_rc, c_out, c_err = disp.dispatch("claude", ["-p"], "hello claude")
    finally:
        disp.clear_dispatch_context()
    assert c_rc == 0
    assert "claude-stdout-ok" in c_out
    assert "claude-stderr-note" in c_err
    assert claude_log.is_file(), "Direct claude branch did not populate ctx['log_path']"
    claude_log_txt = claude_log.read_text(encoding="utf-8")
    assert "claude-stdout-ok" in claude_log_txt
    assert "claude-stderr-note" in claude_log_txt
    assert "exit_code=0" in claude_log_txt

    # 3. Non-agy timeout reaps start_new_session=True SIG_IGN grandchild
    hang_log = tmp_path / "claude_hang.log"
    disp_hang = lifecycle_runner.ModelDispatcher(
        worktree_dir=repo,
        timeout_seconds=1,
        idle_timeout_seconds=None,
        real_home=fake_home,
    )
    disp_hang.set_dispatch_context(
        binding=binding_claude,
        mode="write",
        owner={
            "repo": repo.name,
            "epic": "st05",
            "task": "t4",
            "slot": 1,
            "role": "runner",
        },
        log_path=hang_log,
    )
    try:
        h_rc, _h_out, h_err = disp_hang.dispatch("claude", ["--hang"], "hang")
    finally:
        disp_hang.clear_dispatch_context()
    assert h_rc == 124
    assert "timeout" in h_err.lower()
    assert hang_log.is_file()
    assert "exit_code=124" in hang_log.read_text(encoding="utf-8")
    assert gc_pid_file.is_file(), "Expected detached grandchild to have started"
    gc_pid = int(gc_pid_file.read_text(encoding="utf-8").strip())
    deadline = time.monotonic() + 1.5
    while time.monotonic() < deadline:
        try:
            os.kill(gc_pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    else:
        os.kill(gc_pid, 9)
        pytest.fail(f"Detached-session grandchild {gc_pid} survived timeout teardown")


def test_dspf_ar_05_verify_section54_and_docs_word_caps_and_lint() -> None:
    """[DSPF-AR-05] [Tier C - Integration] scripts/verify.sh Section 54 registers all 5 DSPF suites and updated SKILL.md and reference docs stay within word limits and pass check_document.py."""
    verify_text = (REPO_ROOT / "scripts" / "verify.sh").read_text(encoding="utf-8")
    suites = _parse_verify_suites(verify_text)
    sec54 = [s for s in suites if s[0] == "54"]
    expected_sec54 = [
        (
            "54",
            "pytest",
            "tests/test_dspf_argv_tree_and_worktree_gc_integration.py",
            False,
        ),
        ("54", "pytest", "tests/test_dspf_full_auto_safety_integration.py", False),
        (
            "54",
            "pytest",
            "tests/test_dspf_dispatch_supervision_and_telemetry_integration.py",
            False,
        ),
        (
            "54",
            "pytest",
            "tests/test_dspf_pool_slug_and_observations_integration.py",
            False,
        ),
        (
            "54",
            "pytest",
            "tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py",
            True,
        ),
    ]
    actual_sec54 = [
        (sec, mode, path, doc_only) for sec, mode, path, _prio, doc_only in sec54
    ]
    assert actual_sec54 == expected_sec54, (
        f"Section 54 mismatch: expected {expected_sec54}, got {actual_sec54}"
    )
    for _, _, rel_path, _ in expected_sec54:
        assert (REPO_ROOT / rel_path).is_file(), f"Missing DSPF suite: {rel_path}"

    dev_impl_words = len(
        (REPO_ROOT / "skills" / "dev-implementation" / "SKILL.md")
        .read_text(encoding="utf-8")
        .split()
    )
    assert dev_impl_words <= 4500, (
        f"skills/dev-implementation/SKILL.md exceeds 4500 words: {dev_impl_words}"
    )

    updated_docs = [
        "skills/full-auto-on/SKILL.md",
        "skills/full-auto-on/arbiter-and-queue-protocol.md",
        "skills/dev-config/SKILL.md",
        "skills/dev-implementation/SKILL.md",
        "skills/dev-implementation/references/worker-execution-rules.md",
        "skills/dev-lifecycle/references/orchestration-roles.md",
        "skills/cross-model-review/references/review-triage.md",
        "skills/dev-implementation/references/external-review-prompt.md",
    ]
    doc_proc = subprocess.run(
        [sys.executable, str(CHECK_DOC_SCRIPT), *updated_docs],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert doc_proc.returncode == 0, doc_proc.stdout + doc_proc.stderr
    assert "0 findings" in doc_proc.stdout

    # Verify documented contracts appear across the updated docs
    dev_cfg = (REPO_ROOT / "skills/dev-config/SKILL.md").read_text(encoding="utf-8")
    assert "--min-free-disk" in dev_cfg
    assert "--wait" in dev_cfg

    worker_rules = (
        REPO_ROOT / "skills/dev-implementation/references/worker-execution-rules.md"
    ).read_text(encoding="utf-8")
    assert "NO PATTERN-KILL" in worker_rules
    assert "--resume-merge" in worker_rules
    assert "sweep-observations" in worker_rules

    roles_doc = (
        REPO_ROOT / "skills/dev-lifecycle/references/orchestration-roles.md"
    ).read_text(encoding="utf-8")
    assert "Hub" in roles_doc and "shared-contracts/" in roles_doc

    triage_doc = (
        REPO_ROOT / "skills/cross-model-review/references/review-triage.md"
    ).read_text(encoding="utf-8")
    assert "## Same-Family Enumeration" in triage_doc
    assert "## Before/After Trace" in triage_doc
    assert "## Convergence Options" in triage_doc

    ext_prompt = (
        REPO_ROOT / "skills/dev-implementation/references/external-review-prompt.md"
    ).read_text(encoding="utf-8")
    assert "Same-Family Enumeration" in ext_prompt
    assert "Before/After Trace" in ext_prompt
    assert "Convergence Options" in ext_prompt

    # Static verify.sh gate passes
    env = dict(os.environ)
    env["VERIFY_SH_ACTIVE"] = "1"
    v_proc = subprocess.run(
        ["bash", "scripts/verify.sh", "--static-only", "--quiet"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert v_proc.returncode == 0, v_proc.stdout + v_proc.stderr


def test_dspf_fr_05_failed_slot_status_preserves_last_error_and_dirty_worktree(
    tmp_path: Path,
) -> None:
    """[DSPF-FR-05] [Tier C - Integration] lifecycle_runner emits failed slot status and preserves specific last_error diagnostics across direct CLI sync and runner resume."""
    epic = "demo_fr05"
    repo = tmp_path / "repo_fr05"
    _init_git_repo(repo)
    _copy_dev_impl_scripts(repo)

    epic_dir = repo / ".devtool" / "epic" / epic
    features = repo / ".devtool" / "features"
    epic_dir.mkdir(parents=True, exist_ok=True)
    features.mkdir(parents=True, exist_ok=True)
    (epic_dir / f"{epic}.md").write_text("# FR05 HLD\n", encoding="utf-8")
    (epic_dir / "bdd_scenarios.md").write_text("# BDD\n", encoding="utf-8")
    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "uncommitted.py").write_text("BASE = 0\n", encoding="utf-8")
    task_md = (
        f'---\nid: "task_01_fail"\nstatus: "todo"\npriority: "high"\n'
        f'epic: "{epic}"\nlabels: []\nreview_tier: "skip"\n---\n\n'
        "# Task 01 Fail\n\n"
        "## Dependencies & Blockers\n\nNone.\n\n"
        "## Files\n\nAllowed files:\n- `src/uncommitted.py`\n"
    )
    (features / "task_01_fail.md").write_text(task_md, encoding="utf-8")
    (epic_dir / "task_01_fail.md").write_text(task_md, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[DEMO_FR05] Seed epic")

    epic_wt = repo / ".worktrees" / epic
    _git(repo, "worktree", "add", "-b", f"epic/{epic}", str(epic_wt), "main")

    runner = lifecycle_runner.LifecycleRunner(root=epic_wt, epic_slug=epic)
    runner.quota_gate = lambda *_a, **_kw: 0
    specific_err = "Verification row V2 failed (exit 1)"

    def fail_after_dirty_edit(
        self_disp: Any, cli: str, args: list[str], prompt: str
    ) -> tuple[int, str, str]:
        _ = (cli, args, prompt)
        wt = Path(self_disp.worktree_dir)
        (wt / "src" / "uncommitted.py").write_text(
            "UNCOMMITTED_WORK = 42\n", encoding="utf-8"
        )
        return 1, "", specific_err

    with patch.object(
        lifecycle_runner.ModelDispatcher,
        "dispatch",
        autospec=True,
        side_effect=fail_after_dirty_edit,
    ):
        ok = runner.step_implementation()

    assert not ok
    slot1 = manage_worker_pool.get_slot_path(repo, epic, 1)
    assert slot1.is_dir(), f"Expected failed dirty slot1 preserved at {slot1}"
    assert (slot1 / "src" / "uncommitted.py").read_text(encoding="utf-8") == (
        "UNCOMMITTED_WORK = 42\n"
    )

    assert runner.state.last_error is not None
    assert specific_err in runner.state.last_error, (
        f"Specific error overwritten: {runner.state.last_error!r}"
    )
    assert str(slot1) in runner.state.last_error, (
        f"Preserved slot path missing from last_error: {runner.state.last_error!r}"
    )

    # Heartbeat must record slot-1 as failed + preserved_failed
    hb = json.loads(
        (repo / ".devtool" / "state" / f"{epic}.heartbeat.json").read_text(
            encoding="utf-8"
        )
    )
    slot1_meta = hb["slots"]["slot-1"]
    assert slot1_meta["status"] == "failed"
    assert slot1_meta["preserved_failed"] is True

    # Direct CLI sync without --force-reset must refuse with SLOT_PRESERVED_FAILED and preserve file
    cli_sync = subprocess.run(
        [
            sys.executable,
            str(POOL_SCRIPT),
            "sync",
            "--epic-dir",
            epic,
            "--epic-slug",
            epic,
            "--slot",
            "1",
            "--task",
            "task_01_fail",
            "--status",
            "working",
        ],
        cwd=str(epic_wt),
        capture_output=True,
        text=True,
        check=False,
    )
    assert cli_sync.returncode != 0
    assert "SLOT_PRESERVED_FAILED" in (cli_sync.stderr + cli_sync.stdout)
    assert (slot1 / "src" / "uncommitted.py").read_text(encoding="utf-8") == (
        "UNCOMMITTED_WORK = 42\n"
    )

    # Runner resume must also preserve slot1 and retain specific error
    resumed = lifecycle_runner.LifecycleRunner(root=epic_wt, epic_slug=epic)
    resumed.quota_gate = lambda *_a, **_kw: 0
    ok_resumed = resumed.step_implementation()
    assert not ok_resumed
    assert resumed.state.last_error is not None
    assert specific_err in resumed.state.last_error
    assert str(slot1) in resumed.state.last_error
    assert (slot1 / "src" / "uncommitted.py").read_text(encoding="utf-8") == (
        "UNCOMMITTED_WORK = 42\n"
    )


def test_task_reviewer_pass2_scope_omits_shell_checks_for_agy_reviewer(
    tmp_path: Path,
) -> None:
    """Pass 2 Delta-Only scope names shell checks only when the reviewer is not agy plan mode."""
    repo = tmp_path / "repo_p2_scope"
    _init_git_repo(repo)
    runner = lifecycle_runner.LifecycleRunner(root=repo, epic_slug="demo_p2_scope")

    def _scope_line(cli: str) -> str:
        with patch.object(
            type(runner.config),
            "resolve_binding",
            return_value=SimpleNamespace(cli=cli),
        ):
            prompt = runner._build_task_reviewer_prompt(
                "task_01_demo",
                None,
                repo,
                "deadbeef",
                review_pass=2,
                pass1_tree_sha="abc123",
                pass1_blockers=[],
            )
        return next(ln for ln in prompt.splitlines() if ln.startswith("- Scope:"))

    agy_scope = _scope_line("agy")
    assert "git diff abc123" in agy_scope
    assert "Pass 1 blockers" in agy_scope
    assert "run_task_checks.py" not in agy_scope
    assert "check_bdd_traceability.py" not in agy_scope

    claude_scope = _scope_line("claude")
    assert "run_task_checks.py status" in claude_scope
    assert "check_bdd_traceability.py" in claude_scope


def _seed_runner_epic(
    tmp_path: Path, epic: str, task_ids: list[str]
) -> tuple[Path, Path]:
    """Seed a repo whose epic worktree holds one `review_tier: skip` task per id."""
    repo = tmp_path / f"repo_{epic}"
    _init_git_repo(repo)
    _copy_dev_impl_scripts(repo)
    epic_dir = repo / ".devtool" / "epic" / epic
    features = repo / ".devtool" / "features"
    epic_dir.mkdir(parents=True, exist_ok=True)
    features.mkdir(parents=True, exist_ok=True)
    (epic_dir / f"{epic}.md").write_text(f"# {epic} HLD\n", encoding="utf-8")
    (epic_dir / "bdd_scenarios.md").write_text("# BDD\n", encoding="utf-8")
    (repo / "src").mkdir(parents=True, exist_ok=True)
    for tid in task_ids:
        (repo / "src" / f"{tid}.py").write_text("BASE = 0\n", encoding="utf-8")
        task_md = (
            f'---\nid: "{tid}"\nstatus: "todo"\npriority: "high"\n'
            f'epic: "{epic}"\nlabels: []\nreview_tier: "skip"\n---\n\n'
            f"# {tid}\n\n"
            "## Dependencies & Blockers\n\nNone.\n\n"
            f"## Files\n\nAllowed files:\n- `src/{tid}.py`\n"
        )
        (features / f"{tid}.md").write_text(task_md, encoding="utf-8")
        (epic_dir / f"{tid}.md").write_text(task_md, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", f"[{epic.upper()}] Seed epic")
    epic_wt = repo / ".worktrees" / epic
    _git(repo, "worktree", "add", "-b", f"epic/{epic}", str(epic_wt), "main")
    return repo, epic_wt


def _add_slot(repo: Path, epic: str, n: int = 1) -> Path:
    slot = repo / ".worktrees" / f"{epic}-slot-{n}"
    _git(
        repo,
        "worktree",
        "add",
        "-q",
        "-b",
        f"epic/{epic}-slot-{n}",
        str(slot),
        f"epic/{epic}",
    )
    return slot


def _raw_diff(cwd: Path, base: str, head: str) -> str:
    return subprocess.run(
        [
            "git",
            "-c",
            "core.quotePath=false",
            "diff",
            "--no-ext-diff",
            "--no-color",
            "--no-renames",
            base,
            head,
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def _new_runner(epic_wt: Path, epic: str) -> Any:
    runner = lifecycle_runner.LifecycleRunner(root=epic_wt, epic_slug=epic)
    runner.quota_gate = lambda *_a, **_kw: 0
    return runner


def _failing_dispatch(calls: list[Path]) -> Any:
    """Return a `ModelDispatcher.dispatch` stub that leaves uncommitted work and fails."""

    def dispatch(
        self_disp: Any, cli: str, args: list[str], prompt: str
    ) -> tuple[int, str, str]:
        _ = (cli, args, prompt)
        wt = Path(self_disp.worktree_dir)
        calls.append(wt)
        (wt / "src" / "slot_work.py").write_text(
            f"WORK = {wt.name!r}\n", encoding="utf-8"
        )
        return 1, "", f"Verification row V2 failed in {wt.name} (exit 1)"

    return dispatch


def _slot_heartbeat(repo: Path, epic: str) -> dict[str, Any]:
    hb_path = repo / ".devtool" / "state" / f"{epic}.heartbeat.json"
    return dict(json.loads(hb_path.read_text(encoding="utf-8"))["slots"])


def test_runner_resume_halts_before_init_when_failed_slot_heartbeat_is_unreadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed slot's work survives a resume whose heartbeat read raises or whose heartbeat file is corrupt."""
    epic = "demo_unreadable_hb"
    repo, epic_wt = _seed_runner_epic(tmp_path, epic, ["task_01_fail"])
    slot1 = manage_worker_pool.get_slot_path(repo, epic, 1)
    work_file = slot1 / "src" / "slot_work.py"
    work_text = f"WORK = {slot1.name!r}\n"
    # A metadata-only ghost in a dirty checkout is not work: a new epic must still start.
    (slot1 / ".devtool" / "features" / "done").mkdir(parents=True)
    (repo / "local_notes.txt").write_text("untracked\n", encoding="utf-8")

    first_calls: list[Path] = []
    with patch.object(
        lifecycle_runner.ModelDispatcher,
        "dispatch",
        autospec=True,
        side_effect=_failing_dispatch(first_calls),
    ):
        assert not _new_runner(epic_wt, epic).step_implementation()
    assert first_calls
    assert work_file.read_text(encoding="utf-8") == work_text
    assert _slot_heartbeat(repo, epic)["slot-1"]["status"] == "failed"

    # Phase 1: the heartbeat reader raises.
    resumed = _new_runner(epic_wt, epic)
    load_real = resumed._load_pool_module
    init_calls: list[bool] = []

    def loader() -> Any:
        mod = load_real()

        def unreadable(*_a: Any, **_kw: Any) -> Any:
            raise OSError("simulated heartbeat read failure")

        real_init = mod.init_slots

        def recording_init(*args: Any, **kwargs: Any) -> Any:
            init_calls.append(True)
            return real_init(*args, **kwargs)

        mod._active_tasks_from_heartbeat = unreadable
        mod.init_slots = recording_init
        return mod

    monkeypatch.setattr(resumed, "_load_pool_module", loader)
    resumed_calls: list[Path] = []
    with patch.object(
        lifecycle_runner.ModelDispatcher,
        "dispatch",
        autospec=True,
        side_effect=_failing_dispatch(resumed_calls),
    ):
        assert not resumed.step_implementation()
    assert init_calls == []
    assert resumed_calls == []
    assert resumed.state.last_error is not None
    assert "SLOT_PRESERVED_FAILED" in resumed.state.last_error
    assert "simulated heartbeat read failure" in resumed.state.last_error
    assert str(slot1) in resumed.state.last_error
    assert _slot_heartbeat(repo, epic)["slot-1"]["status"] == "failed"
    assert work_file.read_text(encoding="utf-8") == work_text

    # Phase 2: the heartbeat file itself is corrupt.
    for hb_file in repo.rglob("*.heartbeat.json"):
        hb_file.write_text("{not json", encoding="utf-8")
    corrupt = _new_runner(epic_wt, epic)
    corrupt_calls: list[Path] = []
    with patch.object(
        lifecycle_runner.ModelDispatcher,
        "dispatch",
        autospec=True,
        side_effect=_failing_dispatch(corrupt_calls),
    ):
        assert not corrupt.step_implementation()
    assert corrupt_calls == []
    assert corrupt.state.last_error is not None
    assert "SLOT_PRESERVED_FAILED" in corrupt.state.last_error
    assert work_file.read_text(encoding="utf-8") == work_text


def test_runner_batch_marks_every_failed_slot_and_resume_keeps_the_second(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When two batched tasks fail, both slots are marked failed and a resume cannot reset the second."""
    epic = "demo_batch_fail"
    tasks = ["task_01_a", "task_02_b"]
    repo, epic_wt = _seed_runner_epic(tmp_path, epic, tasks)
    slot1 = manage_worker_pool.get_slot_path(repo, epic, 1)
    slot2 = manage_worker_pool.get_slot_path(repo, epic, 2)

    runner = _new_runner(epic_wt, epic)
    monkeypatch.setattr(runner, "_compute_parallel_batches", lambda: [list(tasks)])
    calls: list[Path] = []
    with patch.object(
        lifecycle_runner.ModelDispatcher,
        "dispatch",
        autospec=True,
        side_effect=_failing_dispatch(calls),
    ):
        assert not runner.step_implementation()
    assert len(calls) == 2
    slots = _slot_heartbeat(repo, epic)
    for key in ("slot-1", "slot-2"):
        assert slots[key]["status"] == "failed", slots
        assert slots[key]["preserved_failed"] is True
    assert runner.state.last_error is not None
    assert str(slot2) in runner.state.last_error

    # The user recovers slot 1 and resumes.
    assert manage_worker_pool.sync_slot(
        repo,
        epic,
        epic,
        1,
        base_ref=f"epic/{epic}",
        status="idle",
        force_reset=True,
    )
    assert not (slot1 / "src" / "slot_work.py").exists()
    resumed = _new_runner(epic_wt, epic)
    monkeypatch.setattr(resumed, "_compute_parallel_batches", lambda: [list(tasks)])
    resumed_calls: list[Path] = []
    with patch.object(
        lifecycle_runner.ModelDispatcher,
        "dispatch",
        autospec=True,
        side_effect=_failing_dispatch(resumed_calls),
    ):
        assert not resumed.step_implementation()
    assert resumed_calls == []
    assert resumed.state.last_error is not None
    assert "SLOT_PRESERVED_FAILED" in resumed.state.last_error
    assert str(slot2) in resumed.state.last_error
    assert (slot2 / "src" / "slot_work.py").read_text(
        encoding="utf-8"
    ) == f"WORK = {slot2.name!r}\n"


@pytest.mark.parametrize("scheduler", ["dag", "batch"])
def test_runner_merge_failure_marks_slot_failed_and_resume_keeps_its_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scheduler: str
) -> None:
    """A merge failure marks the slot failed, so a resume cannot reset its committed work."""
    epic = f"demo_merge_{scheduler}"
    task = "task_01_merge"
    repo, epic_wt = _seed_runner_epic(tmp_path, epic, [task])
    slot1 = manage_worker_pool.get_slot_path(repo, epic, 1)
    slot_heads: list[str] = []
    executed: list[str] = []

    def commit_in_slot(
        self_r: Any,
        task_slug: str,
        worktree_dir: Path | None = None,
        dispatcher: Any = None,
        **_kw: Any,
    ) -> bool:
        _ = (self_r, dispatcher)
        assert worktree_dir is not None
        (worktree_dir / "src" / f"{task_slug}.py").write_text(
            "DONE = 1\n", encoding="utf-8"
        )
        _git(worktree_dir, "add", "-A")
        _git(worktree_dir, "commit", "-q", "-m", f"[DEMO] Execute {task_slug}")
        slot_heads.append(_git(worktree_dir, "rev-parse", "HEAD"))
        executed.append(task_slug)
        return True

    def new_scheduler_runner() -> Any:
        runner = _new_runner(epic_wt, epic)
        if scheduler == "batch":
            monkeypatch.setattr(runner, "_compute_parallel_batches", lambda: [[task]])
        return runner

    with patch.object(
        lifecycle_runner.LifecycleRunner,
        "_execute_single_task",
        autospec=True,
        side_effect=commit_in_slot,
    ):
        runner = new_scheduler_runner()
        load_real = runner._load_pool_module

        def merge_refusing_loader() -> Any:
            mod = load_real()
            mod.merge_slot = lambda *_a, **_kw: False
            return mod

        monkeypatch.setattr(runner, "_load_pool_module", merge_refusing_loader)
        assert not runner.step_implementation()
        slot_meta = _slot_heartbeat(repo, epic)["slot-1"]
        assert slot_meta["status"] == "failed", slot_meta
        assert slot_meta["task_id"] == task
        assert runner.state.last_error is not None
        assert f"merge failed for task {task}" in runner.state.last_error
        assert str(slot1) in runner.state.last_error

        resumed = new_scheduler_runner()
        assert not resumed.step_implementation()
    assert executed == [task]
    assert resumed.state.last_error is not None
    assert "SLOT_PRESERVED_FAILED" in resumed.state.last_error
    assert _git(slot1, "rev-parse", "HEAD") == slot_heads[0]


@pytest.mark.usefixtures("default_signal_dispositions")
def test_spawn_refused_after_a_stop_is_a_cancelled_task_failure_and_the_stop_ends_with_its_scope(
    tmp_path: Path,
) -> None:
    """After a stop signal a new dispatch is cancelled as a task failure, never an unavailable model; the stop ends with its scope."""
    disp = lifecycle_runner.ModelDispatcher(
        worktree_dir=tmp_path, timeout_seconds=10, idle_timeout_seconds=None
    )
    probe = [sys.executable, "-c", "print('ran')"]
    holder: list[subprocess.Popen[str] | None] = [None]
    with agy_dispatch.supervise_worker_signals():
        installed, registration = agy_dispatch._install_worker_sigterm_handler(holder)
        try:
            with pytest.raises(KeyboardInterrupt):
                signal.raise_signal(signal.SIGINT)
            cancelled = disp.dispatch(probe[0], probe[1:], "")
            launched = agy_dispatch._execute_launch(
                probe,
                cwd=tmp_path,
                env=dict(os.environ),
                stdin_text="",
                profile=None,
                via_ag_run=False,
                launcher=None,
                active_proc_holder=holder,
            )
        finally:
            agy_dispatch._restore_worker_signal_handlers(installed, registration)
    note = "dispatch cancelled: stopping on SIGINT"
    assert cancelled == (130, "", note)
    assert launched == (130, "", note)
    assert persona_config.classify_dispatch_failure(*cancelled) == "task_failure"
    rc, out, _err = disp.dispatch(probe[0], probe[1:], "")
    assert (rc, out.strip()) == (0, "ran")


def _wait_until(condition: Any, *, timeout: float = 30.0) -> None:
    """Poll `condition` until it holds; fail the test once `timeout` passes."""
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() >= deadline:
            pytest.fail(f"condition not met within {timeout}s")
        time.sleep(0.02)


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _kill_group(pid: int) -> None:
    """SIGKILL a session this test started, by its leader's pid."""
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, signal.SIGKILL)
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.kill(pid, signal.SIGKILL)


def _slot_entry_for(repo: Path, epic: str, task_id: str) -> dict[str, Any]:
    return dict(
        next(
            v
            for v in _slot_heartbeat(repo, epic).values()
            if v.get("task_id") == task_id
        )
    )


def _commit_in_slot(executed: list[str]) -> Any:
    """`_execute_single_task` stub that commits a finished task in its slot."""

    def execute(
        self_r: Any,
        task_slug: str,
        worktree_dir: Path | None = None,
        dispatcher: Any = None,
        **_kw: Any,
    ) -> bool:
        _ = (self_r, dispatcher)
        assert worktree_dir is not None
        (worktree_dir / "src" / f"{task_slug}.py").write_text(
            "DONE = 1", encoding="utf-8"
        )
        _git(worktree_dir, "add", "-A")
        _git(worktree_dir, "commit", "-q", "-m", f"[DEMO] Execute {task_slug}")
        executed.append(task_slug)
        return True

    return execute


@pytest.mark.parametrize("scheduler", ["dag", "batch"])
@pytest.mark.parametrize(
    "error",
    [
        RuntimeError("worker crashed after editing its slot"),
        KeyboardInterrupt(),
        SystemExit(3),
    ],
    ids=["RuntimeError", "KeyboardInterrupt", "SystemExit"],
)
def test_runner_records_every_slot_when_a_worker_raises(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    scheduler: str,
    error: BaseException,
) -> None:
    """A raising worker's slot keeps its work, its sibling still merges, and the error reaches the caller."""
    epic = f"demo_raise_{scheduler}"
    tasks = ["task_01_raise", "task_02_ok"]
    repo, epic_wt = _seed_runner_epic(tmp_path, epic, tasks)
    sibling_started = threading.Event()
    raising = threading.Event()

    def raise_in_one_slot(
        self_r: Any,
        task_slug: str,
        worktree_dir: Path | None = None,
        dispatcher: Any = None,
        **_kw: Any,
    ) -> bool:
        _ = (self_r, dispatcher)
        assert worktree_dir is not None
        if task_slug == tasks[0]:
            (worktree_dir / "src" / f"{task_slug}.py").write_text(
                "UNFINISHED = 1", encoding="utf-8"
            )
            assert sibling_started.wait(timeout=30)
            raising.set()
            raise error
        sibling_started.set()
        assert raising.wait(timeout=30)
        (worktree_dir / "src" / f"{task_slug}.py").write_text(
            "DONE = 1", encoding="utf-8"
        )
        _git(worktree_dir, "add", "-A")
        _git(worktree_dir, "commit", "-q", "-m", f"[DEMO] Execute {task_slug}")
        return True

    def new_runner() -> Any:
        runner = _new_runner(epic_wt, epic)
        if scheduler == "batch":
            monkeypatch.setattr(
                runner, "_compute_parallel_batches", lambda: [list(tasks)]
            )
        return runner

    runner = new_runner()
    with (
        patch.object(
            lifecycle_runner.LifecycleRunner,
            "_execute_single_task",
            autospec=True,
            side_effect=raise_in_one_slot,
        ),
        pytest.raises(type(error)) as raised,
    ):
        runner.step_implementation()
    assert raised.value is error
    entry = _slot_entry_for(repo, epic, tasks[0])
    assert entry["status"] == "failed", entry
    assert entry["preserved_failed"] is True
    work_file = Path(entry["path"]) / "src" / f"{tasks[0]}.py"
    assert work_file.read_text(encoding="utf-8") == "UNFINISHED = 1"
    assert tasks[1] in runner.state.completed_tasks
    assert (epic_wt / "src" / f"{tasks[1]}.py").read_text(
        encoding="utf-8"
    ) == "DONE = 1"
    assert runner.state.last_error is not None
    assert f"{tasks[0]} raised {type(error).__name__}" in runner.state.last_error

    executed: list[str] = []
    resumed = new_runner()
    with patch.object(
        lifecycle_runner.LifecycleRunner,
        "_execute_single_task",
        autospec=True,
        side_effect=_commit_in_slot(executed),
    ):
        assert not resumed.step_implementation()
    assert executed == []
    assert "SLOT_PRESERVED_FAILED" in (resumed.state.last_error or "")
    assert work_file.read_text(encoding="utf-8") == "UNFINISHED = 1"


@pytest.mark.parametrize(
    "error",
    [
        RuntimeError("worker crashed after editing its slot"),
        KeyboardInterrupt(),
        SystemExit(3),
    ],
    ids=["RuntimeError", "KeyboardInterrupt", "SystemExit"],
)
def test_single_task_batch_records_its_slot_when_the_worker_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    """A one-task batch runs on the runner's own thread; a raise there still leaves the slot `failed`."""
    epic = "demo_raise_single"
    task = "task_01_raise"
    repo, epic_wt = _seed_runner_epic(tmp_path, epic, [task])

    def raise_after_edit(
        self_r: Any,
        task_slug: str,
        worktree_dir: Path | None = None,
        dispatcher: Any = None,
        **_kw: Any,
    ) -> bool:
        _ = (self_r, dispatcher)
        assert worktree_dir is not None
        (worktree_dir / "src" / f"{task_slug}.py").write_text(
            "UNFINISHED = 1", encoding="utf-8"
        )
        raise error

    runner = _new_runner(epic_wt, epic)
    monkeypatch.setattr(runner, "_compute_parallel_batches", lambda: [[task]])
    with (
        patch.object(
            lifecycle_runner.LifecycleRunner,
            "_execute_single_task",
            autospec=True,
            side_effect=raise_after_edit,
        ),
        pytest.raises(type(error)) as raised,
    ):
        runner.step_implementation()
    assert raised.value is error
    entry = _slot_entry_for(repo, epic, task)
    assert entry["status"] == "failed", entry
    assert (Path(entry["path"]) / "src" / f"{task}.py").read_text(
        encoding="utf-8"
    ) == "UNFINISHED = 1"


_PID_THEN_WAIT_CHILD = """
import os, sys, time
with open(sys.argv[1], "w", encoding="utf-8") as fh:
    fh.write(str(os.getpid()))
time.sleep(60)
"""


_TIMEOUT_CHILD = """
import os, signal, sys, time

def _on_term(*_args):
    print("teardown stdout", flush=True)
    print("teardown stderr", file=sys.stderr, flush=True)
    raise SystemExit(0)

signal.signal(signal.SIGTERM, _on_term)
print("partial stdout diagnostic", flush=True)
print("partial stderr diagnostic", file=sys.stderr, flush=True)
print("x" * 1048576, flush=True)
if sys.argv[1] != "-":
    first = os.fork()
    if first == 0:
        os.setsid()
        if os.fork() == 0:
            with open(sys.argv[1], "w", encoding="utf-8") as fh:
                fh.write(str(os.getpid()))
            time.sleep(20)
        os._exit(0)
    os.waitpid(first, 0)
time.sleep(30)
"""


@pytest.mark.parametrize(
    "escaped_grandchild", [False, True], ids=["tree_reaped", "grandchild_holds_pipes"]
)
def test_direct_dispatch_timeout_keeps_both_streams_in_result_and_log(
    tmp_path: Path, escaped_grandchild: bool
) -> None:
    """A timed-out direct dispatch returns and logs what both streams carried, within a bounded drain."""
    gc_file = tmp_path / "grandchild.pid"
    log_path = tmp_path / "dispatch.log"
    disp = lifecycle_runner.ModelDispatcher(
        worktree_dir=tmp_path, timeout_seconds=1, idle_timeout_seconds=None
    )
    disp.set_dispatch_context(binding=None, mode="write", owner={}, log_path=log_path)
    started = time.monotonic()
    try:
        rc, out, err = disp.dispatch(
            sys.executable,
            ["-c", _TIMEOUT_CHILD, str(gc_file) if escaped_grandchild else "-"],
            "",
        )
        elapsed = time.monotonic() - started
    finally:
        disp.clear_dispatch_context()
        if gc_file.is_file():
            _kill_group(int(gc_file.read_text(encoding="utf-8")))
    assert rc == 124
    assert elapsed < 8, f"teardown drain was not bounded: {elapsed:.1f}s"
    assert "partial stdout diagnostic" in out
    assert "x" * 1048576 in out
    assert "partial stderr diagnostic" in err
    assert "Process timeout: execution timed out after 1s" in err
    if not escaped_grandchild:
        assert "teardown stdout" in out
        assert "teardown stderr" in err
    log_text = log_path.read_text(encoding="utf-8")
    for needle in (
        "partial stdout diagnostic",
        "partial stderr diagnostic",
        "exit_code=124",
    ):
        assert needle in log_text


def test_direct_dispatch_timeout_keeps_text_output_a_stubbed_process_carries(
    tmp_path: Path,
) -> None:
    """A `TimeoutExpired` carrying text, as a stubbed process raises it, keeps both streams."""
    proc = MagicMock()
    proc.communicate.side_effect = subprocess.TimeoutExpired(
        "claude",
        0.1,
        output="partial stdout diagnostic",
        stderr="partial stderr diagnostic",
    )
    disp = lifecycle_runner.ModelDispatcher(
        worktree_dir=tmp_path, timeout_seconds=1, idle_timeout_seconds=None
    )
    with (
        patch.object(lifecycle_runner.subprocess, "Popen", return_value=proc),
        patch.object(
            lifecycle_runner.ModelDispatcher, "_terminate_pgid_safely"
        ) as teardown,
    ):
        rc, out, err = disp.dispatch("claude", ["-p"], "hello")
    teardown.assert_called_once_with(proc)
    assert rc == 124
    assert out == "partial stdout diagnostic"
    assert "partial stderr diagnostic" in err
    assert "Process timeout" in err


_CTRL_C_DRIVER = """
import importlib.util, sys
from pathlib import Path

runner_path, workdir, pid_file, idle = sys.argv[1:5]
spec = importlib.util.spec_from_file_location("lifecycle_runner", runner_path)
runner = importlib.util.module_from_spec(spec)
sys.modules["lifecycle_runner"] = runner
spec.loader.exec_module(runner)
child = "import os, sys, time; open(sys.argv[1], 'w').write(str(os.getpid())); time.sleep(60)"
dispatcher = runner.ModelDispatcher(
    worktree_dir=Path(workdir), timeout_seconds=60, idle_timeout_seconds=float(idle) or None
)
dispatcher.dispatch(sys.executable, ["-c", child, pid_file], "")
"""


@pytest.mark.usefixtures("default_signal_dispositions")
@pytest.mark.parametrize("idle_timeout", ["0", "30"], ids=["communicate", "streaming"])
def test_ctrl_c_during_a_main_thread_dispatch_reaps_the_worker(
    tmp_path: Path, idle_timeout: str
) -> None:
    """Ctrl-C while the runner's own thread waits on a worker kills the worker's process tree."""
    driver_file = tmp_path / "driver.py"
    driver_file.write_text(_CTRL_C_DRIVER, encoding="utf-8")
    pid_file = tmp_path / "worker.pid"
    driver = subprocess.Popen(
        [
            sys.executable,
            str(driver_file),
            str(LIFECYCLE_SCRIPTS / "lifecycle_runner.py"),
            str(tmp_path),
            str(pid_file),
            idle_timeout,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    worker_pid: int | None = None
    try:
        _wait_until(
            lambda: (
                (
                    pid_file.is_file()
                    and pid_file.read_text(encoding="utf-8").strip() != ""
                )
                or driver.poll() is not None
            )
        )
        assert pid_file.is_file(), "driver exited before its worker started"
        worker_pid = int(pid_file.read_text(encoding="utf-8"))
        os.kill(driver.pid, signal.SIGINT)
        driver.communicate(timeout=20)
        alive_pid = worker_pid
        _wait_until(lambda: not _pid_alive(alive_pid), timeout=5)
    finally:
        if driver.poll() is None:
            _kill_group(driver.pid)
            driver.communicate(timeout=5)
        if worker_pid is not None:
            _kill_group(worker_pid)


_KILLED_RUNNER_DRIVER = """
import importlib.util, sys, threading
from pathlib import Path

runner_path, epic_wt, epic, marker, mode = sys.argv[1:6]
spec = importlib.util.spec_from_file_location("lifecycle_runner", runner_path)
lr = importlib.util.module_from_spec(spec)
sys.modules["lifecycle_runner"] = lr
spec.loader.exec_module(lr)


def block_in_slot(self, task_slug, worktree_dir=None, dispatcher=None, **_kw):
    if mode == "dirty":
        (Path(worktree_dir) / "src" / f"{task_slug}.py").write_text("UNFINISHED = 1", encoding="utf-8")
    Path(marker).write_text("running", encoding="utf-8")
    threading.Event().wait()
    return False


lr.LifecycleRunner._execute_single_task = block_in_slot
runner = lr.LifecycleRunner(root=Path(epic_wt), epic_slug=epic)
runner.quota_gate = lambda *_a, **_kw: 0
runner.step_implementation()
"""


@pytest.mark.parametrize("slot_state", ["dirty", "clean"])
def test_resume_after_the_runner_is_killed_mid_task_judges_the_slot_by_its_git_state(
    tmp_path: Path, slot_state: str
) -> None:
    """A slot a killed runner left `working` keeps its work on resume; a clean one is reused with no repair."""
    epic = f"demo_killed_{slot_state}"
    task = "task_01_killed"
    repo, epic_wt = _seed_runner_epic(tmp_path, epic, [task])
    driver_file = tmp_path / "runner_driver.py"
    driver_file.write_text(_KILLED_RUNNER_DRIVER, encoding="utf-8")
    marker = tmp_path / "worker_running"
    driver_log = tmp_path / "runner_driver.log"
    with driver_log.open("w", encoding="utf-8") as log_fh:
        driver = subprocess.Popen(
            [
                sys.executable,
                str(driver_file),
                str(LIFECYCLE_SCRIPTS / "lifecycle_runner.py"),
                str(epic_wt),
                epic,
                str(marker),
                slot_state,
            ],
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            _wait_until(
                lambda: marker.is_file() or driver.poll() is not None, timeout=60
            )
            assert marker.is_file(), driver_log.read_text(encoding="utf-8")
        finally:
            _kill_group(driver.pid)
            driver.wait(timeout=10)
    entry = _slot_entry_for(repo, epic, task)
    assert entry["status"] == "working"
    assert entry["runner_pid"] == driver.pid
    work_file = Path(entry["path"]) / "src" / f"{task}.py"

    executed: list[str] = []
    resumed = _new_runner(epic_wt, epic)
    with patch.object(
        lifecycle_runner.LifecycleRunner,
        "_execute_single_task",
        autospec=True,
        side_effect=_commit_in_slot(executed),
    ):
        ok = resumed.step_implementation()
    if slot_state == "dirty":
        assert not ok
        assert executed == []
        assert "SLOT_PRESERVED_FAILED" in (resumed.state.last_error or "")
        assert work_file.read_text(encoding="utf-8") == "UNFINISHED = 1"
    else:
        assert ok, resumed.state.last_error
        assert executed == [task]
        assert task in resumed.state.completed_tasks


_SIG_IGN_TREE_CHILD = """
import os, subprocess, sys, time

pid_dir, task = sys.argv[1], sys.argv[2]
grandchild = subprocess.Popen(
    [
        sys.executable,
        "-c",
        "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(300)",
    ],
    start_new_session=True,
)
for name, pid in (("grandchild", grandchild.pid), ("root", os.getpid())):
    tmp = os.path.join(pid_dir, f"{task}.{name}.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(str(pid))
    os.replace(tmp, os.path.join(pid_dir, f"{task}.{name}.pid"))
time.sleep(300)
"""

_TWO_WORKER_RUNNER_DRIVER = """
import sys
from pathlib import Path

runner_dir, epic_wt, epic, tree_file, pid_dir = sys.argv[1:6]
sys.path.insert(0, runner_dir)
import lifecycle_runner as lr


def dispatch_a_tree(self, task_slug, worktree_dir=None, dispatcher=None, **_kw):
    (Path(worktree_dir) / "src" / f"{task_slug}.py").write_text("UNFINISHED = 1", encoding="utf-8")
    rc, _out, _err = dispatcher.dispatch(sys.executable, [tree_file, pid_dir, task_slug], "")
    return rc == 0


def run_implementation_only(self, **_kw):
    self.quota_gate = lambda *_a, **_k: 0
    return 0 if self.step_implementation() else 1


lr.LifecycleRunner._execute_single_task = dispatch_a_tree
lr.LifecycleRunner.run = run_implementation_only
sys.exit(lr.main(["--epic", epic, "--root", epic_wt]))
"""


def test_sigterm_on_a_runner_with_two_live_workers_reaps_both_trees_and_resume_keeps_their_slots(
    tmp_path: Path,
) -> None:
    """SIGTERM on a runner whose pool threads run two worker trees ends both trees; both slots keep their work through a resume."""
    epic = "demo_sigterm_two"
    tasks = ["task_01_a", "task_02_b"]
    repo, epic_wt = _seed_runner_epic(tmp_path, epic, tasks)
    pid_dir = tmp_path / "pids"
    pid_dir.mkdir()
    tree_file = tmp_path / "tree.py"
    tree_file.write_text(_SIG_IGN_TREE_CHILD, encoding="utf-8")
    driver_file = tmp_path / "runner_driver.py"
    driver_file.write_text(_TWO_WORKER_RUNNER_DRIVER, encoding="utf-8")
    driver_log = tmp_path / "runner_driver.log"

    def tree_pids() -> list[int]:
        return [int(p.read_text(encoding="utf-8")) for p in pid_dir.glob("*.pid")]

    with driver_log.open("w", encoding="utf-8") as log_fh:
        driver = subprocess.Popen(
            [
                sys.executable,
                str(driver_file),
                str(LIFECYCLE_SCRIPTS),
                str(epic_wt),
                epic,
                str(tree_file),
                str(pid_dir),
            ],
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            _wait_until(
                lambda: len(tree_pids()) == 2 * len(tasks) or driver.poll() is not None,
                timeout=60,
            )
            assert driver.poll() is None, driver_log.read_text(encoding="utf-8")
            os.kill(driver.pid, signal.SIGTERM)
            driver.wait(timeout=20)
            assert driver.returncode == -signal.SIGTERM, driver_log.read_text(
                encoding="utf-8"
            )
            reaped = tree_pids()
            _wait_until(lambda: not any(_pid_alive(pid) for pid in reaped), timeout=5)
        finally:
            if driver.poll() is None:
                _kill_group(driver.pid)
                driver.wait(timeout=10)
            for pid in tree_pids():
                _kill_group(pid)

    for task in tasks:
        entry = _slot_entry_for(repo, epic, task)
        assert entry["status"] == "working", entry
        assert entry["runner_pid"] == driver.pid
        assert (Path(entry["path"]) / "src" / f"{task}.py").read_text(
            encoding="utf-8"
        ) == "UNFINISHED = 1"

    executed: list[str] = []
    resumed = _new_runner(epic_wt, epic)
    with patch.object(
        lifecycle_runner.LifecycleRunner,
        "_execute_single_task",
        autospec=True,
        side_effect=_commit_in_slot(executed),
    ):
        assert not resumed.step_implementation()
    assert executed == []
    assert "SLOT_PRESERVED_FAILED" in (resumed.state.last_error or "")
    for task in tasks:
        entry = _slot_entry_for(repo, epic, task)
        assert (Path(entry["path"]) / "src" / f"{task}.py").read_text(
            encoding="utf-8"
        ) == "UNFINISHED = 1"


@pytest.mark.usefixtures("default_signal_dispositions")
@pytest.mark.parametrize("scheduler", ["dag", "batch"])
def test_ctrl_c_while_workers_run_reaps_them_and_records_their_slots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scheduler: str
) -> None:
    """Ctrl-C while the scheduler waits ends every live worker tree, records each slot, then reaches the caller."""
    epic = f"demo_ctrl_c_{scheduler}"
    tasks = ["task_01_a", "task_02_b"]
    repo, epic_wt = _seed_runner_epic(tmp_path, epic, tasks)
    pid_dir = tmp_path / "pids"
    pid_dir.mkdir()
    exit_codes: list[int] = []

    def dispatch_a_real_child(
        self_r: Any,
        task_slug: str,
        worktree_dir: Path | None = None,
        dispatcher: Any = None,
        **_kw: Any,
    ) -> bool:
        _ = self_r
        assert worktree_dir is not None and dispatcher is not None
        (worktree_dir / "src" / f"{task_slug}.py").write_text(
            "STARTED = 1", encoding="utf-8"
        )
        rc, _out, _err = dispatcher.dispatch(
            sys.executable,
            ["-c", _PID_THEN_WAIT_CHILD, str(pid_dir / f"{task_slug}.pid")],
            "",
        )
        exit_codes.append(rc)
        return rc == 0

    def started_pids() -> list[int]:
        texts = [p.read_text(encoding="utf-8").strip() for p in pid_dir.glob("*.pid")]
        return [int(text) for text in texts if text]

    real_wait = lifecycle_runner.wait_futures
    interrupted = threading.Event()

    def ctrl_c_once_both_children_run(fs: Any, *args: Any, **kwargs: Any) -> Any:
        if not interrupted.is_set():
            interrupted.set()
            _wait_until(lambda: len(started_pids()) == len(tasks))
            signal.raise_signal(signal.SIGINT)
        return real_wait(fs, *args, **kwargs)

    monkeypatch.setattr(lifecycle_runner, "wait_futures", ctrl_c_once_both_children_run)
    runner = _new_runner(epic_wt, epic)
    runner.config.timeout_seconds = 30
    runner.config.idle_timeout_seconds = 60.0
    if scheduler == "batch":
        monkeypatch.setattr(runner, "_compute_parallel_batches", lambda: [list(tasks)])
    started = time.monotonic()
    try:
        with (
            agy_dispatch.supervise_worker_signals(),
            patch.object(
                lifecycle_runner.LifecycleRunner,
                "_execute_single_task",
                autospec=True,
                side_effect=dispatch_a_real_child,
            ),
            pytest.raises(KeyboardInterrupt),
        ):
            runner.step_implementation()
        assert time.monotonic() - started < 15, "workers were awaited, not stopped"
        child_pids = started_pids()
        assert len(child_pids) == len(tasks)
        assert [pid for pid in child_pids if _pid_alive(pid)] == []
        assert len(exit_codes) == len(tasks)
        assert all(rc != 0 for rc in exit_codes), exit_codes
        for task_id in tasks:
            entry = _slot_entry_for(repo, epic, task_id)
            assert entry["status"] == "failed", entry
            assert (Path(entry["path"]) / "src" / f"{task_id}.py").read_text(
                encoding="utf-8"
            ) == "STARTED = 1"
    finally:
        for pid in started_pids():
            _kill_group(pid)


def test_runner_review_briefs_for_an_agy_reviewer_carry_a_review_delta_line(
    tmp_path: Path,
) -> None:
    """An agy reviewer's runner brief marks where its delta is attached, for both passes, and writes nothing."""
    epic = "demo_review_delta_brief"
    _repo, epic_wt = _seed_runner_epic(tmp_path, epic, ["task_01_a"])
    runner = _new_runner(epic_wt, epic)
    head = _git(epic_wt, "rev-parse", "HEAD")
    status_before = _git(epic_wt, "status", "--porcelain")
    base = "0123abcd" * 5

    pass2 = runner._build_task_reviewer_prompt(
        "task_01_a",
        None,
        epic_wt,
        head,
        review_pass=2,
        pass1_tree_sha=base,
        pass1_blockers=[{"id": "B-1", "file": "src/task_01_a.py", "summary": "s"}],
    )
    assert f"REVIEW DELTA (epic `{epic}`, base `{base}`)" in pass2
    scope = next(ln for ln in pass2.splitlines() if ln.startswith("- Scope:"))
    assert "`REVIEW DELTA` section above" in scope
    assert f"git diff {base}" in scope
    assert "pre-attached" not in pass2

    pass1 = runner._build_task_reviewer_prompt(
        "task_01_a", None, epic_wt, head, review_pass=1, pre_task_sha=head
    )
    assert f"base `{head}`" in pass1
    assert _git(epic_wt, "status", "--porcelain") == status_before


def test_runner_dispatches_each_agy_review_pass_with_its_review_delta(
    tmp_path: Path,
) -> None:
    """The runner's agy reviewer gets the real Pass 1 and Pass 2 diffs in the prompt it is sent."""
    epic = "demo_review_delta_run"
    _repo, epic_wt = _seed_runner_epic(tmp_path, epic, ["task_01_a"])
    task_md = epic_wt / ".devtool" / "features" / "task_01_a.md"
    task_md.write_text(
        task_md.read_text(encoding="utf-8").replace(
            'review_tier: "skip"', 'review_tier: "full"'
        ),
        encoding="utf-8",
    )
    _git(epic_wt, "commit", "-qam", "[DEMO] Require review")
    fake_home = tmp_path / "_isolated_home"
    (fake_home / ".d3nexus").mkdir(parents=True, exist_ok=True)
    (fake_home / ".d3nexus" / "agy_profiles.json").write_text(
        json.dumps({"schema_version": 1, "pool": []}), encoding="utf-8"
    )
    runner = _new_runner(epic_wt, epic)
    reviewer_stdin: list[str] = []
    implemented = [0]

    def launch(
        argv: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        stdin_text: str,
        profile: str | None,
        via_ag_run: bool,
    ) -> tuple[int, str, str]:
        _ = (env, profile, via_ag_run)
        if "--sandbox" in argv:
            reviewer_stdin.append(stdin_text)
            first = len(reviewer_stdin) == 1
            verdict = {
                "task_id": "task_01_a",
                "pass": 1 if first else 2,
                "verdict": "CHANGES_REQUESTED" if first else "APPROVED",
                "head_sha": _git(cwd, "rev-parse", "HEAD"),
                "done_gate": "PASS",
                "blockers": [
                    {
                        "id": "B-1",
                        "category": "BDD_VIOLATION",
                        "file": "src/task_01_a.py",
                        "summary": "Raise BASE",
                        "remediation": "Raise BASE",
                    }
                ]
                if first
                else [],
                "observations": [],
            }
            return 0, f"```json\n{json.dumps(verdict)}\n```\n", ""
        implemented[0] += 1
        (Path(cwd) / "src" / "task_01_a.py").write_text(
            f"BASE = {implemented[0]}\n", encoding="utf-8"
        )
        _git(cwd, "commit", "-qam", f"[DEMO] Implement pass {implemented[0]}")
        summary = {
            "task_id": "task_01_a",
            "slot": 1,
            "status": "DONE",
            "head_sha": _git(cwd, "rev-parse", "HEAD"),
            "verify": "PASS",
            "changed_files": ["src/task_01_a.py"],
            "non_test_modules_changed": 1,
            "review_tier": "full",
            "labels": [],
            "finalized": False,
        }
        return 0, f"```json\n{json.dumps(summary)}\n```\n", ""

    runner.dispatcher.pool_dispatcher = lambda binding, mode, **kw: (
        agy_dispatch.run_on_pool(
            binding, mode, launcher=launch, host_profile="p1", **kw
        )
    )
    assert runner._execute_single_task("task_01_a"), runner.state.last_error
    assert len(reviewer_stdin) == 2
    first, second = reviewer_stdin
    assert "REVIEW DELTA (epic `" in first
    assert "-BASE = 0" in first and "+BASE = 1" in first
    assert "REVIEW DELTA (epic `" in second
    assert "-BASE = 1" in second and "+BASE = 2" in second
    assert "-BASE = 0" not in second


@pytest.mark.parametrize("review_pass", [1, 2])
def test_emitted_agy_review_brief_gets_its_review_delta_only_when_dispatched(
    tmp_path: Path, review_pass: int
) -> None:
    """`--emit-prompt brief` shows the Orchestrator no code; the dispatch attaches the slot's delta."""
    epic = "demo_review_delta_cli"
    repo, epic_wt = _seed_runner_epic(tmp_path, epic, ["task_01_a"])
    fake_home = tmp_path / "_isolated_home"
    slot = _add_slot(repo, epic)
    (slot / "src" / "task_01_a.py").write_text("BASE = 1\n", encoding="utf-8")
    _git(slot, "commit", "-qam", "[DEMO] Pass 1 work")
    p1 = manage_worker_pool.capture_slot_tree_sha(slot, epic)
    if review_pass == 2:
        (slot / "src" / "task_01_a.py").write_text("BASE = 2\n", encoding="utf-8")
        _git(slot, "commit", "-qam", "[DEMO] Fix pass")

    emitted = _run_resume_cli(
        epic_wt,
        [
            "--emit-prompt",
            "brief",
            "--brief-role",
            "task-reviewer",
            "--epic",
            epic,
            "--task",
            "task_01_a",
            "--review-pass",
            str(review_pass),
            *(["--pass1-tree-sha", p1] if review_pass == 2 else []),
        ],
        home_dir=fake_home,
    )
    assert emitted.returncode == 0, emitted.stderr
    assert "BASE = " not in emitted.stdout
    marker_base = p1 if review_pass == 2 else f"fork:epic/{epic}"
    assert f"REVIEW DELTA (epic `{epic}`, base `{marker_base}`)" in emitted.stdout

    prompt_file = tmp_path / "review_prompt.txt"
    prompt_file.write_text(emitted.stdout, encoding="utf-8")
    seen: list[str] = []

    def capture(
        argv: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        stdin_text: str,
        profile: str | None,
        via_ag_run: bool,
    ) -> tuple[int, str, str]:
        _ = (argv, cwd, env, profile, via_ag_run)
        seen.append(stdin_text)
        return 0, "```json\n{}\n```\n", ""

    res = agy_dispatch.run_on_pool(
        persona_config.resolve_persona(
            "ai_architect_reviewer", slot, real_home=fake_home
        ),
        "read-only",
        prompt_file=prompt_file,
        cwd=slot,
        log=tmp_path / "review.log",
        owner={
            "repo": slot.name,
            "epic": epic,
            "task": "task_01_a",
            "slot": 1,
            "role": "task-reviewer",
            "pid": os.getpid(),
            "host": "test",
        },
        real_home=fake_home,
        host_profile="p1",
        launcher=capture,
    )
    assert res.status == "ok", res
    head_tree = manage_worker_pool.capture_slot_tree_sha(slot, epic)
    base = p1 if review_pass == 2 else _git(slot, "merge-base", "HEAD", f"epic/{epic}")
    raw = _raw_diff(slot, base, head_tree)
    assert len(seen) == 1
    assert f"`git diff {base} {head_tree}`" in seen[0]
    assert raw in seen[0]
    assert hashlib.sha256(raw.encode("utf-8")).hexdigest() in seen[0]
    assert _git(slot, "status", "--porcelain") == ""
    assert _git(epic_wt, "status", "--porcelain") == ""


def test_review_delta_above_the_size_limit_lists_every_file_and_attaches_no_patch(
    tmp_path: Path,
) -> None:
    """A delta over the size cap names every changed file and attaches no patch."""
    epic = "demo_review_delta_big"
    repo, _epic_wt = _seed_runner_epic(tmp_path, epic, ["task_01_a"])
    slot = _add_slot(repo, epic)
    base = _git(slot, "rev-parse", "HEAD")
    (slot / "src" / "big.py").write_text(
        "".join(f"LINE_{i:06d} = {i}\n" for i in range(8000)), encoding="utf-8"
    )
    _git(slot, "add", "-A")
    _git(slot, "commit", "-qm", "[DEMO] Big file")
    text = agy_dispatch._attach_review_delta(
        f"REVIEW DELTA (epic `{epic}`, base `{base}`): x\n", slot
    )
    assert "A\tsrc/big.py" in text
    assert "The patch is not attached" in text
    assert "```diff" not in text
    assert "+LINE_000001" not in text


def test_review_delta_fence_outlasts_backticks_in_the_patch(tmp_path: Path) -> None:
    """A patch that holds a code fence is wrapped in a longer fence, so it cannot end the block early."""
    epic = "demo_review_delta_fence"
    repo, _epic_wt = _seed_runner_epic(tmp_path, epic, ["task_01_a"])
    slot = _add_slot(repo, epic)
    base = _git(slot, "rev-parse", "HEAD")
    (slot / "docs").mkdir()
    (slot / "docs" / "x.md").write_text("```python\nx = 1\n```\n", encoding="utf-8")
    _git(slot, "add", "-A")
    _git(slot, "commit", "-qm", "[DEMO] Doc with a fence")
    text = agy_dispatch._attach_review_delta(
        f"REVIEW DELTA (epic `{epic}`, base `{base}`): x\n", slot
    )
    assert "````diff\n" in text
    assert text.rstrip().endswith("````")


def test_review_delta_that_cannot_be_computed_is_reported_and_needs_no_shell(
    tmp_path: Path,
) -> None:
    """A brief without a base says so, and a dispatch that cannot compute the delta says why."""
    epic = "demo_review_delta_missing"
    repo, epic_wt = _seed_runner_epic(tmp_path, epic, ["task_01_a"])
    slot = _add_slot(repo, epic)
    emitted = _run_resume_cli(
        epic_wt,
        [
            "--emit-prompt",
            "brief",
            "--brief-role",
            "task-reviewer",
            "--epic",
            epic,
            "--task",
            "task_01_a",
            "--review-pass",
            "2",
        ],
        home_dir=tmp_path / "_isolated_home",
    )
    assert emitted.returncode == 0, emitted.stderr
    assert "REVIEW DELTA: none can be attached" in emitted.stdout
    assert "pre-attached" not in emitted.stdout
    text = agy_dispatch._attach_review_delta(
        f"REVIEW DELTA (epic `{epic}`, base `feedface`): x\n", slot
    )
    assert "No diff is attached: it could not be computed" in text


def test_write_mode_dispatch_never_attaches_a_review_delta(tmp_path: Path) -> None:
    """Only read-only dispatches are expanded; a write-mode prompt reaches the CLI as written."""
    epic = "demo_review_delta_write"
    repo, _epic_wt = _seed_runner_epic(tmp_path, epic, ["task_01_a"])
    fake_home = tmp_path / "_isolated_home"
    slot = _add_slot(repo, epic)
    base = _git(slot, "rev-parse", "HEAD")
    prompt_text = f"Implement.\nREVIEW DELTA (epic `{epic}`, base `{base}`): x\n"
    prompt_file = tmp_path / "write_prompt.txt"
    prompt_file.write_text(prompt_text, encoding="utf-8")
    seen: list[str] = []

    def capture(
        argv: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        stdin_text: str,
        profile: str | None,
        via_ag_run: bool,
    ) -> tuple[int, str, str]:
        _ = (argv, cwd, env, profile, via_ag_run)
        seen.append(stdin_text)
        return 0, "done\n", ""

    res = agy_dispatch.run_on_pool(
        persona_config.resolve_persona("programmer", slot, real_home=fake_home),
        "write",
        prompt_file=prompt_file,
        cwd=slot,
        log=tmp_path / "write.log",
        owner={
            "repo": slot.name,
            "epic": epic,
            "task": "task_01_a",
            "slot": 1,
            "role": "task-implementer",
            "pid": os.getpid(),
            "host": "test",
        },
        real_home=fake_home,
        host_profile="p1",
        launcher=capture,
    )
    assert res.status == "ok", res
    assert seen == [prompt_text]


def test_runner_refuses_to_finalize_a_task_in_a_slot_that_is_not_its_own_worktree(
    tmp_path: Path,
) -> None:
    """The runner never stages or commits from a slot that lost its worktree while the task ran."""
    epic = "demo_lost_slot"
    repo, epic_wt = _seed_runner_epic(tmp_path, epic, ["task_01_a"])
    slot = _add_slot(repo, epic, 1)
    runner = _new_runner(epic_wt, epic)
    (slot / "src" / "task_01_a.py").write_text("BASE = 1\n", encoding="utf-8")
    (slot / ".git").unlink()
    (repo / "README.md").write_text("# Edited and uncommitted\n", encoding="utf-8")

    def checkouts() -> tuple[str, str, str, str]:
        """Tip of `main`, the branch in the main checkout, and both checkouts' `git status`."""
        return (
            _git(repo, "rev-parse", "refs/heads/main"),
            _git(repo, "symbolic-ref", "HEAD"),
            _git(repo, "status", "--porcelain"),
            _git(epic_wt, "status", "--porcelain"),
        )

    before = checkouts()
    assert "README.md" in before[2]

    finalized = runner._finalize_task_done(
        "task_01_a",
        slot,
        slot
        / "skills"
        / "dev-implementation"
        / "resources"
        / "scripts"
        / "sync_task_status.py",
        commit_title="[DEMO_LOST_SLOT] Execute task_01_a",
    )

    assert checkouts() == before
    assert finalized is False
    assert "SLOT_NOT_A_WORKTREE" in (runner.state.last_error or "")
