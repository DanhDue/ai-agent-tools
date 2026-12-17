"""Phase 3 (P2) TDD suite: Bounded idle-stall watchdogs, SE-12 runner parity, and C7 safety guards."""

from __future__ import annotations

import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from types import ModuleType
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
BIN_D3NEXUS = REPO_ROOT / "bin" / "d3nexus"
LIFECYCLE_RUNNER_PATH = (
    REPO_ROOT
    / "skills"
    / "dev-lifecycle"
    / "resources"
    / "scripts"
    / "lifecycle_runner.py"
)
EXTERNAL_REVIEW_PATH = (
    REPO_ROOT
    / "skills"
    / "dev-implementation"
    / "resources"
    / "scripts"
    / "run_external_review.py"
)
CHECK_TASKS_PATH = (
    REPO_ROOT / "skills" / "check-tasks" / "resources" / "scripts" / "check_tasks.py"
)
CHECK_DOC_PATH = (
    REPO_ROOT
    / "skills"
    / "doc_quality_check"
    / "resources"
    / "scripts"
    / "check_document.py"
)
SYNC_CONTRACTS_PATH = (
    REPO_ROOT
    / "skills"
    / "sync-shared-contracts"
    / "resources"
    / "scripts"
    / "sync_contracts.py"
)
SYNC_TASK_STATUS_PATH = (
    REPO_ROOT
    / "skills"
    / "dev-implementation"
    / "resources"
    / "scripts"
    / "sync_task_status.py"
)


def _load_mod(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None) == str(path):
        return existing
    if not path.is_file():
        pytest.fail(f"Expected module missing: {path}")
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    parent = str(path.parent)
    inserted = False
    if parent not in sys.path:
        sys.path.insert(0, parent)
        inserted = True
    try:
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    finally:
        if inserted:
            try:
                sys.path.remove(parent)
            except ValueError:
                pass
    return mod


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"git {' '.join(args)} failed: {res.stderr}"
    return res.stdout.strip()


def _init_repo(repo: Path, branch: str = "main") -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", branch)
    _git(repo, "config", "user.email", "phase3@example.com")
    _git(repo, "config", "user.name", "Phase 3 Test")


# ---------------------------------------------------------------------------
# Cluster C6.1: Bounded Idle-Stall Watchdog in agy_dispatch & dev_config
# ---------------------------------------------------------------------------


def test_c6_agy_dispatch_idle_stall_terminates_and_logs_diagnostics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Stalled subprocess in agy_dispatch is killed after idle_timeout_seconds with idle_stall_timeout diagnostics."""
    pc = _load_mod("persona_config", SCRIPTS_DIR / "persona_config.py")
    ad = _load_mod("agy_dispatch", SCRIPTS_DIR / "agy_dispatch.py")

    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("REAL_HOME", str(fake_home))

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    # Fake claude CLI that prints one line then sleeps silently for 30s
    claude_bin = bin_dir / "claude"
    claude_bin.write_text(
        f"#!{sys.executable}\n"
        "import sys, time\n"
        "sys.stdout.write('booting worker...\\n')\n"
        "sys.stdout.flush()\n"
        "time.sleep(30)\n",
        encoding="utf-8",
    )
    claude_bin.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")

    cwd = tmp_path / "work"
    cwd.mkdir()
    prompt_file = tmp_path / "prompt.txt"
    prompt_file.write_text("hello\n", encoding="utf-8")
    log_file = tmp_path / "dispatch.log"

    binding = pc.PersonaBinding(
        persona="programmer",
        alias="claude-sonnet",
        cli="claude",
        model_id="sonnet",
        effort="high",
        quota_pool="provider",
        fallback_alias=None,
        sources={"model": "cli", "effort": "cli"},
    )

    t0 = time.monotonic()
    res = ad.run_on_pool(
        binding,
        "write",
        prompt_file=prompt_file,
        cwd=cwd,
        log=log_file,
        owner={"repo": "demo", "epic": "ep", "task": "t1", "slot": 1, "role": "runner"},
        real_home=fake_home,
        timeout_seconds=20.0,
        idle_timeout_seconds=0.75,
    )
    elapsed = time.monotonic() - t0

    assert elapsed < 6.0, f"Expected fast idle-stall kill, took {elapsed:.2f}s"
    assert res.status == "task_failure"
    assert res.exit_code == 124
    assert res.reason == "idle_stall_timeout"
    assert any("idle_stall_timeout" in line for line in res.report)
    log_text = log_file.read_text(encoding="utf-8")
    assert "booting worker..." in log_text
    assert "idle_stall_timeout" in log_text


def test_c6_agy_dispatch_env_idle_timeout_allows_active_streamer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D3NEXUS_IDLE_TIMEOUT_SECONDS permits processes whose total runtime exceeds idle_timeout while actively streaming."""
    pc = _load_mod("persona_config", SCRIPTS_DIR / "persona_config.py")
    ad = _load_mod("agy_dispatch", SCRIPTS_DIR / "agy_dispatch.py")

    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("REAL_HOME", str(fake_home))
    monkeypatch.setenv("D3NEXUS_IDLE_TIMEOUT_SECONDS", "0.45")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    claude_bin = bin_dir / "claude"
    claude_bin.write_text(
        f"#!{sys.executable}\n"
        "import sys, time\n"
        "for i in range(5):\n"
        "    sys.stdout.write(f'tick {i}\\n')\n"
        "    sys.stdout.flush()\n"
        "    time.sleep(0.15)\n",
        encoding="utf-8",
    )
    claude_bin.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")

    cwd = tmp_path / "work"
    cwd.mkdir()
    prompt_file = tmp_path / "prompt.txt"
    prompt_file.write_text("go\n", encoding="utf-8")
    log_file = tmp_path / "active.log"

    binding = pc.PersonaBinding(
        persona="programmer",
        alias="claude-sonnet",
        cli="claude",
        model_id="sonnet",
        effort="high",
        quota_pool="provider",
        fallback_alias=None,
        sources={"model": "cli", "effort": "cli"},
    )
    res = ad.run_on_pool(
        binding,
        "write",
        prompt_file=prompt_file,
        cwd=cwd,
        log=log_file,
        owner={"repo": "demo", "epic": "ep", "task": "t1", "slot": 1, "role": "runner"},
        real_home=fake_home,
        timeout_seconds=10.0,
    )
    assert res.status == "ok"
    assert res.exit_code == 0

    # And when the child stalls silently with idle_timeout_seconds=None, D3NEXUS_IDLE_TIMEOUT_SECONDS kills it!
    claude_bin.write_text(
        f"#!{sys.executable}\nimport time\ntime.sleep(30)\n",
        encoding="utf-8",
    )
    claude_bin.chmod(0o755)
    stall_log = tmp_path / "env_stall.log"
    res_stall = ad.run_on_pool(
        binding,
        "write",
        prompt_file=prompt_file,
        cwd=cwd,
        log=stall_log,
        owner={"repo": "demo", "epic": "ep", "task": "t2", "slot": 1, "role": "runner"},
        real_home=fake_home,
        timeout_seconds=15.0,
        idle_timeout_seconds=None,
    )
    assert res_stall.status == "task_failure"
    assert res_stall.reason == "idle_stall_timeout"
    assert res_stall.exit_code == 124
    assert "tick 4" in log_file.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Cluster C6.2: run_external_review.py & lifecycle_runner.py --idle-timeout
# ---------------------------------------------------------------------------


def test_c6_external_review_execute_idle_timeout_and_cli_flag(tmp_path: Path) -> None:
    """run_external_review.execute aborts stalled review CLI via idle_timeout and main parser accepts --idle-timeout."""
    rer: Any = _load_mod("run_external_review", EXTERNAL_REVIEW_PATH)

    live_log = tmp_path / "live.log"
    t0 = time.monotonic()
    code, out, err = rer.execute(
        [
            sys.executable,
            "-c",
            "import sys, time; sys.stdout.write('partial\\n'); sys.stdout.flush(); time.sleep(30)",
        ],
        tmp_path,
        timeout=20,
        prompt="review prompt",
        idle_timeout=0.3,
        live_log_path=live_log,
    )
    elapsed = time.monotonic() - t0
    assert elapsed < 6.0
    assert code is None
    assert "partial" in out
    assert "idle_stall_timeout" in err
    assert live_log.is_file()
    assert "partial" in live_log.read_text(encoding="utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Cluster C6.3: check_tasks.py worktree standalone plan twin deduplication
# ---------------------------------------------------------------------------


def test_c6_check_tasks_reconciles_bg_worktree_with_background_standalone_plan(
    tmp_path: Path,
) -> None:
    """Linked worktree feat/bg-task-watchdog-and-stall-detection with background-* plan avoids duplicate twin epics."""
    ct: Any = _load_mod("check_tasks_mod", CHECK_TASKS_PATH)

    repo = tmp_path / "ai-agent-tools"
    _init_repo(repo, "main")
    (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-q", "-m", "Init")

    wt = repo / ".worktrees" / "bg_task_watchdog_and_stall_detection"
    _git(
        repo,
        "worktree",
        "add",
        "-q",
        "-b",
        "feat/bg-task-watchdog-and-stall-detection",
        str(wt),
        "HEAD",
    )
    plans_dir = wt / "docs" / "superpowers" / "plans"
    plans_dir.mkdir(parents=True, exist_ok=True)
    plan_file = (
        plans_dir / "2026-11-16-background-task-watchdog-and-stall-detection.en.md"
    )
    plan_file.write_text(
        "# Background Task Watchdog and Stall Detection Implementation Plan\n\n"
        "### Task 1: Add idle stall watchdog\n\n- [ ] Step 1\n",
        encoding="utf-8",
    )

    meta = ct.scan_repo(repo)
    assert meta.active_epic == "background-task-watchdog-and-stall-detection"
    assert meta.epics_summary is not None
    watchdog_epics = [
        e
        for e in meta.epics_summary.epics
        if "watchdog" in str(e.get("slug", "")).lower()
    ]
    assert len(watchdog_epics) == 1, f"Expected 1 epic entry, got: {watchdog_epics}"
    assert watchdog_epics[0]["slug"] == "background-task-watchdog-and-stall-detection"
    assert watchdog_epics[0]["has_worktree"] is True


# ---------------------------------------------------------------------------
# Cluster C6.4: SE-12 Runner-First AUTO MODE Parity
# ---------------------------------------------------------------------------


def test_c6_se12_d3nexus_lifecycle_runner_subcommand() -> None:
    """bin/d3nexus exposes lifecycle-runner and check-spec-path subcommands."""
    help_proc = subprocess.run(
        [sys.executable, str(BIN_D3NEXUS), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert help_proc.returncode == 0
    assert "lifecycle-runner" in help_proc.stdout
    assert "check-spec-path" in help_proc.stdout

    lr_help = subprocess.run(
        [sys.executable, str(BIN_D3NEXUS), "lifecycle-runner", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert lr_help.returncode == 0
    assert "--idle-timeout" in lr_help.stdout
    assert "--base" in lr_help.stdout


def test_c6_se12_runner_passes_base_and_emits_role_contract_briefs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """lifecycle_runner passes --base/--auto-quota to run_external_review and emits canonical Role briefs."""
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("REAL_HOME", str(fake_home))

    lc_mod: Any = _load_mod("lifecycle_runner", LIFECYCLE_RUNNER_PATH)

    repo = tmp_path / "repo"
    _init_repo(repo, "develop")
    epic_dir = repo / ".devtool" / "epic" / "demo_se12"
    features_dir = repo / ".devtool" / "features"
    epic_dir.mkdir(parents=True, exist_ok=True)
    features_dir.mkdir(parents=True, exist_ok=True)
    (epic_dir / "demo_se12.md").write_text("# Epic: Demo SE12\n", encoding="utf-8")
    (epic_dir / "bdd_scenarios.md").write_text("# BDD\n", encoding="utf-8")
    task_file = features_dir / "task_01_alpha.md"
    task_file.write_text(
        "---\nid: task_01_alpha\nepic: demo_se12\nstatus: todo\n---\n\n"
        "# Task 1: Alpha\n\n## Files\nAllowed files:\n- `src/alpha.py`\n",
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[DEMO_SE12] Init")

    cfg = lc_mod.RunnerConfig(base_branch="develop", real_home=fake_home)
    runner = lc_mod.LifecycleRunner(root=repo, epic_slug="demo_se12", config=cfg)

    # 1. Verify canonical Role briefs in _build_task_prompt, _build_task_reviewer_prompt, and _apply_code_fixes
    impl_prompt = runner._build_task_prompt("task_01_alpha", task_file, repo)
    assert "[PERSONA: Role 2.3 Programmer" in impl_prompt
    assert "deviations_from_task" in impl_prompt
    assert "Definition of Done" in impl_prompt

    rev_prompt = runner._build_task_reviewer_prompt(
        "task_01_alpha", task_file, repo, "deadbeef", review_pass=1
    )
    assert "[PERSONA: Role 2.1 AI Architect & Reviewer" in rev_prompt
    assert "SUBAGENT BRIEF & BOUNDARIES:" in rev_prompt

    captured_fixer_prompts: list[str] = []
    with patch.object(
        runner,
        "_dispatch_persona",
        side_effect=lambda persona, mode, prompt, **kw: (
            captured_fixer_prompts.append(prompt) or (0, "", "", True)
        ),
    ):
        assert runner._apply_code_fixes(
            1,
            findings=[
                {"id": "1", "severity": "Minor", "target": "src/a.py", "problem": "p"}
            ],
        )
    assert captured_fixer_prompts
    assert "[PERSONA: Role 2.3 Programmer" in captured_fixer_prompts[0]
    assert "review-fixer" in captured_fixer_prompts[0]

    # 2. Verify --base develop and --auto-quota are passed to run_external_review.py run
    recorded_review_cmds: list[list[str]] = []

    def fake_subproc_run(
        cmd: Any, *args: Any, **kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        argv = [str(c) for c in cmd] if isinstance(cmd, (list, tuple)) else [str(cmd)]
        if any("run_external_review.py" in tok for tok in argv):
            recorded_review_cmds.append(argv)
            if "run" in argv:
                kind = argv[argv.index("--kind") + 1]
                fname = (
                    "principal_review.md"
                    if kind == "principal"
                    else "review_results.md"
                )
                (epic_dir / fname).write_text(
                    "## Round 1\n- **Verdict**: PASS\n", encoding="utf-8"
                )
                return subprocess.CompletedProcess(argv, 0, "Verdict: PASS\n", "")
            if "triage" in argv:
                return subprocess.CompletedProcess(
                    argv, 0, "- **Action**: AUTO_PASS_CLEAN\n", ""
                )
        return subprocess.CompletedProcess(argv, 0, "", "")

    with (
        patch.object(lc_mod.subprocess, "run", side_effect=fake_subproc_run),
        patch.object(runner, "_complete_post_review_gate4", return_value=True),
        patch.object(runner, "_commit_clean_review_artifact", return_value=True),
    ):
        assert runner.step_principal_review() is True
        assert runner.step_cross_model_review() is True

    run_cmds = [c for c in recorded_review_cmds if "run" in c]
    assert len(run_cmds) == 2
    for rc_argv in run_cmds:
        assert "--base" in rc_argv
        assert rc_argv[rc_argv.index("--base") + 1] == "develop"
        assert "--auto-quota" in rc_argv


def test_c6_se12_deviations_from_task_forces_architect_review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Non-empty deviations_from_task in implementer summary forces Role 2.1 task-reviewer Pass 1 even on skip tier."""
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("REAL_HOME", str(fake_home))

    lc_mod: Any = _load_mod("lifecycle_runner", LIFECYCLE_RUNNER_PATH)
    repo = tmp_path / "repo"
    _init_repo(repo, "main")
    features_dir = repo / ".devtool" / "features"
    features_dir.mkdir(parents=True, exist_ok=True)
    task_file = features_dir / "task_01_cert.md"
    task_file.write_text(
        '---\nid: task_01_cert\nepic: ep\nstatus: todo\nreview_tier: "skip"\nlabels: [acceptance]\n---\n\n'
        "# Task 1: Cert\n\n## Files\nAllowed files:\n- `tests/test_cert.py`\n",
        encoding="utf-8",
    )
    (repo / "tests").mkdir(parents=True, exist_ok=True)
    (repo / "tests" / "test_cert.py").write_text("assert True\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[EP] Init")
    head_sha = _git(repo, "rev-parse", "HEAD")

    runner = lc_mod.LifecycleRunner(
        root=repo, epic_slug="ep", config=lc_mod.RunnerConfig(real_home=fake_home)
    )
    dispatched_roles: list[str] = []

    def fake_dispatch_persona(
        persona: str, mode: str, prompt: str, **kwargs: Any
    ) -> tuple[int, str, str, bool]:
        role = str(kwargs.get("brief_role") or "")
        dispatched_roles.append(role)
        if role == "task-implementer":
            summary = {
                "task_id": "task_01_cert",
                "slot": 1,
                "status": "DONE",
                "head_sha": head_sha,
                "verify": "PASS",
                "changed_files": ["tests/test_cert.py"],
                "non_test_modules_changed": 0,
                "review_tier": "skip",
                "labels": ["acceptance"],
                "deviations_from_task": [
                    "Used stand-in router delegate instead of production router"
                ],
                "finalized": False,
            }
            return 0, f"```json\n{json.dumps(summary)}\n```\n", "", True
        assert role == "task-reviewer"
        assert "Used stand-in router delegate" in prompt
        rev = {
            "task_id": "task_01_cert",
            "pass": 1,
            "verdict": "APPROVED",
            "head_sha": head_sha,
            "done_gate": "PASS",
            "blockers": [],
            "observations": [],
        }
        return 0, f"```json\n{json.dumps(rev)}\n```\n", "", True

    with (
        patch.object(runner, "_dispatch_persona", side_effect=fake_dispatch_persona),
        patch.object(runner, "_finalize_task_done", return_value=True),
    ):
        assert runner._execute_single_task("task_01_cert") is True

    assert dispatched_roles == ["task-implementer", "task-reviewer"]


def test_c6_se12_ready_queue_slot_scheduling_avoids_wave_barrier_idle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Idle pool slot immediately pulls next dependency-ready non-overlapping task while slow sibling runs."""
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("REAL_HOME", str(fake_home))

    lc_mod: Any = _load_mod("lifecycle_runner", LIFECYCLE_RUNNER_PATH)
    repo = tmp_path / "repo"
    _init_repo(repo, "main")
    features_dir = repo / ".devtool" / "features"
    features_dir.mkdir(parents=True, exist_ok=True)

    # task_01 (fast) -> unblocks task_03 (fast, disjoint file src/c.py) while task_02 (slow, src/b.py) is still running!
    # task_04 shares src/b.py with task_02 so it MUST wait until task_02 finishes!
    (features_dir / "task_01.md").write_text(
        "---\nid: task_01\nepic: dag_ep\nstatus: todo\npriority: high\n---\n\n"
        "# Task 1: Fast A\n\n## Dependencies & Blockers\n- None\n\n## Files\nAllowed files:\n- `src/a.py`\n",
        encoding="utf-8",
    )
    (features_dir / "task_02.md").write_text(
        "---\nid: task_02\nepic: dag_ep\nstatus: todo\npriority: high\n---\n\n"
        "# Task 2: Slow B\n\n## Dependencies & Blockers\n- None\n\n## Files\nAllowed files:\n- `src/b.py`\n",
        encoding="utf-8",
    )
    (features_dir / "task_03.md").write_text(
        "---\nid: task_03\nepic: dag_ep\nstatus: todo\npriority: high\n---\n\n"
        "# Task 3: Ready C\n\n## Dependencies & Blockers\n- Blocked by [Task 1](task_01.md)\n\n"
        "## Files\nAllowed files:\n- `src/c.py`\n",
        encoding="utf-8",
    )
    (features_dir / "task_04.md").write_text(
        "---\nid: task_04\nepic: dag_ep\nstatus: todo\npriority: medium\n---\n\n"
        "# Task 4: Overlap B\n\n## Dependencies & Blockers\n- None\n\n## Files\nAllowed files:\n- `src/b.py`\n",
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[DAG_EP] Init")

    runner = lc_mod.LifecycleRunner(
        root=repo, epic_slug="dag_ep", config=lc_mod.RunnerConfig(real_home=fake_home)
    )

    task2_entered = threading.Event()
    task3_finished_while_task2_running = [False]
    task4_started_before_task2_done = [False]
    task2_done = [False]
    overlap_lock = threading.Lock()
    in_flight_files: dict[str, set[str]] = {}

    fake_pool = MagicMock()
    fake_pool.resolve_pool_roots.return_value = (repo, repo)
    fake_pool.get_slot_path.side_effect = lambda r, e, s: r / f"slot_{s}"
    fake_pool.sync_slot.return_value = True
    fake_pool.merge_slot.return_value = True

    file_map = {
        "task_01": {"src/a.py"},
        "task_02": {"src/b.py"},
        "task_03": {"src/c.py"},
        "task_04": {"src/b.py"},
    }

    def fake_exec_single(
        self_r: Any,
        task_slug: str,
        worktree_dir: Path | None = None,
        dispatcher: Any = None,
        **kw: Any,
    ) -> bool:
        my_files = file_map[task_slug]
        with overlap_lock:
            for other_t, other_f in in_flight_files.items():
                assert not (my_files & other_f), (
                    f"File collision between {task_slug} and active {other_t}!"
                )
            in_flight_files[task_slug] = my_files

        try:
            if task_slug == "task_01":
                task2_entered.wait(timeout=2.0)
                time.sleep(0.05)
            elif task_slug == "task_02":
                task2_entered.set()
                time.sleep(0.45)
                task2_done[0] = True
            elif task_slug == "task_03":
                time.sleep(0.05)
                if not task2_done[0]:
                    task3_finished_while_task2_running[0] = True
            elif task_slug == "task_04":
                if not task2_done[0]:
                    task4_started_before_task2_done[0] = True
            return True
        finally:
            with overlap_lock:
                in_flight_files.pop(task_slug, None)

    compute_script = (
        REPO_ROOT
        / "skills"
        / "dev-implementation"
        / "resources"
        / "scripts"
        / "compute_execution_order.py"
    )
    orig_resolve = runner._resolve_script

    def resolve_kit_scripts(rel: str) -> Path | None:
        if rel.endswith("compute_execution_order.py"):
            return compute_script
        return orig_resolve(rel)

    with (
        patch.object(runner, "_load_pool_module", return_value=fake_pool),
        patch.object(runner, "_resolve_script", side_effect=resolve_kit_scripts),
        patch.object(runner, "_check_disk_budget_stop", return_value=False),
        patch.object(runner, "_run_quota_gate", return_value=True),
        patch.object(
            lc_mod.LifecycleRunner,
            "_execute_single_task",
            autospec=True,
            side_effect=fake_exec_single,
        ),
    ):
        assert runner.step_implementation() is True

    assert task3_finished_while_task2_running[0] is True, (
        "Expected idle Slot 1 to pull and finish task_03 before slow task_02 finished!"
    )
    assert task4_started_before_task2_done[0] is False, (
        "Expected task_04 (overlapping src/b.py) to wait until task_02 finished!"
    )
    assert set(runner.state.completed_tasks) == {
        "task_01",
        "task_02",
        "task_03",
        "task_04",
    }


# ---------------------------------------------------------------------------
# Cluster C6.5: Cross-CLI quota-check & dispatch parity (#2271)
# ---------------------------------------------------------------------------


def test_c6_cross_cli_quota_check_handles_idle_claude_and_codex_null_weekly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """quota-check handles IDLE Claude/Codex windows, null weekly windows, and reports unexamined providers."""
    dc: Any = _load_mod("dev_config", SCRIPTS_DIR / "dev_config.py")

    real_home = tmp_path / "real_home"
    real_home.mkdir()
    project = tmp_path / "project"
    cfg_file = project / ".agents" / "config" / "personas.json"
    cfg_file.parent.mkdir(parents=True, exist_ok=True)
    cfg_file.write_text(
        json.dumps(
            {
                "overrides": {
                    "ai_architect_reviewer": {"model": "claude-opus", "effort": "high"},
                    "orchestrator": {"model": "codex-gpt", "effort": "medium"},
                    "programmer": {"model": "claude-sonnet", "effort": "high"},
                }
            }
        ),
        encoding="utf-8",
    )

    def fetcher(cli: str) -> dict[str, Any]:
        if cli == "claude":
            return {
                "status": "IDLE",
                "email": "dev@example.com",
                "gemini5h": {"fraction": None},
                "geminiWeekly": {"fraction": 0.65},
            }
        if cli == "codex":
            return {
                "status": "ACTIVE",
                "gemini5h": {"fraction": 0.72},
                "geminiWeekly": None,
            }
        return {}

    rc = dc.cmd_quota_check(
        project,
        json_output=True,
        fetcher=fetcher,
        real_home=real_home,
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["sufficient"] is True
    assert set(payload["examined_providers"]) == {"claude", "codex"}
    assert "agy" in payload["unexamined_providers"]
    by_p = {item["persona"]: item for item in payload["personas"]}
    assert by_p["ai_architect_reviewer"]["sufficient"] is True
    assert by_p["orchestrator"]["sufficient"] is True


# ---------------------------------------------------------------------------
# Cluster C7.1: git check-ignore -v Spec/Plan Commit Guard (#2173)
# ---------------------------------------------------------------------------


def test_c7_check_document_git_ignore_guard(tmp_path: Path) -> None:
    """check_document.py --check-git-ignore exits 2 on gitignored spec naming rule and 3 choices."""
    repo = tmp_path / "sat_repo"
    _init_repo(repo, "main")
    (repo / ".gitignore").write_text("docs/superpowers/\n", encoding="utf-8")
    spec = repo / "docs" / "superpowers" / "specs" / "2026-12-07-demo-design.md"
    spec.parent.mkdir(parents=True, exist_ok=True)
    spec.write_text("# Demo Spec\n", encoding="utf-8")

    ignored_res = subprocess.run(
        [sys.executable, str(CHECK_DOC_PATH), "--check-git-ignore", str(spec)],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ignored_res.returncode == 2
    combined = ignored_res.stdout + ignored_res.stderr
    assert ".gitignore" in combined
    assert "docs/superpowers/" in combined
    assert "git add -f" in combined
    assert str(spec.resolve()) in combined

    tracked_spec = repo / ".devtool" / "epic" / "demo" / "2026-12-07-demo-design.md"
    tracked_spec.parent.mkdir(parents=True, exist_ok=True)
    tracked_spec.write_text("# Demo Spec\n", encoding="utf-8")
    ok_res = subprocess.run(
        [sys.executable, str(BIN_D3NEXUS), "check-spec-path", str(tracked_spec)],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ok_res.returncode == 0


# ---------------------------------------------------------------------------
# Cluster C7.2: vscode_workspace_sync.py *.vi.md Exclusion (#2236 / Rule 11)
# ---------------------------------------------------------------------------


def test_c7_vscode_workspace_sync_excludes_vietnamese_mirrors(tmp_path: Path) -> None:
    """scripts/vscode_workspace_sync.py filters out *.vi.md paths and syncs English-only window titles."""
    vws_path = SCRIPTS_DIR / "vscode_workspace_sync.py"
    vws: Any = _load_mod("vscode_workspace_sync", vws_path)

    repo = tmp_path / "ai-agent-tools"
    _init_repo(repo, "main")
    epic_dir = repo / ".devtool" / "epic" / "demo_sync"
    epic_dir.mkdir(parents=True, exist_ok=True)
    (epic_dir / "demo_sync.vi.md").write_text(
        "# Epic: Bản Dịch Tiếng Việt Không Được Đọc\n", encoding="utf-8"
    )
    (epic_dir / "demo_sync.md").write_text(
        "# Epic: English Canonical Title\n", encoding="utf-8"
    )

    scanned = vws.scan_workspace_markdown_files(repo)
    assert all(not p.name.lower().endswith(".vi.md") for p in scanned)
    assert (epic_dir / "demo_sync.md") in scanned

    vws.sync_workspace(
        repo, epic_slug="demo_sync", stage="Stage 2: Design", profile="tester"
    )
    settings = json.loads(
        (repo / ".vscode" / "settings.json").read_text(encoding="utf-8")
    )
    assert "English Canonical Title" in settings["window.title"]
    assert "Tiếng Việt" not in settings["window.title"]


# ---------------------------------------------------------------------------
# Cluster C7.3: --revoke-gate & Explicit Gate 1 Confirmation Guard (#2152, #2253)
# ---------------------------------------------------------------------------


def test_c7_revoke_gate_and_gate1_ambiguous_confirmation_guard(tmp_path: Path) -> None:
    """--revoke-gate withdraws gate approval until re-approved, and --gate 1 rejects bare 'continue'."""
    repo = tmp_path / "repo"
    _init_repo(repo, "main")
    (repo / "README.md").write_text("# Gate Repo\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-q", "-m", "Init")

    resume_script = SCRIPTS_DIR / "resume_context.py"

    # 1. Ambiguous Gate 1 confirmation ("continue", "tiếp tục", "ok") rejected with exit 2
    for bare_word in ("continue", "tiếp", "tiếp tục", "ok", "next"):
        bad = subprocess.run(
            [
                sys.executable,
                str(resume_script),
                "--gate",
                "1",
                "--epic",
                "auth_rel",
                "--approved",
                "Spec approved",
                "--confirm-text",
                bare_word,
            ],
            cwd=repo,
            capture_output=True,
            text=True,
            check=False,
        )
        assert bad.returncode == 2, (
            f"Expected exit 2 for {bare_word!r}, got {bad.returncode}"
        )
        assert "AMBIGUOUS_GATE1_CONFIRMATION" in (bad.stderr + bad.stdout)

    # 2. Explicit Gate 1 confirmation succeeds
    good = subprocess.run(
        [
            sys.executable,
            str(resume_script),
            "--gate",
            "1",
            "--epic",
            "auth_rel",
            "--approved",
            "Spec approved",
            "--confirm-text",
            "Approve Gate 1 design spec",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert good.returncode == 0

    chk1 = subprocess.run(
        [sys.executable, str(resume_script), "--check-gate", "1", "--epic", "auth_rel"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert chk1.returncode == 0

    # 3. --revoke-gate 1 withdraws approval in both JSONL and GATE_LEDGER.md
    rev = subprocess.run(
        [
            sys.executable,
            str(resume_script),
            "--revoke-gate",
            "1",
            "--epic",
            "auth_rel",
            "--reason",
            "Recorded prematurely before spec review",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert rev.returncode == 0
    ledger_md = (repo / ".devtool" / "GATE_LEDGER.md").read_text(encoding="utf-8")
    assert "REVOKED" in ledger_md
    assert "Recorded prematurely before spec review" in ledger_md

    chk_after_revoke = subprocess.run(
        [sys.executable, str(resume_script), "--check-gate", "1", "--epic", "auth_rel"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert chk_after_revoke.returncode != 0

    # 4. Fresh --gate 1 restores approval
    reapprove = subprocess.run(
        [
            sys.executable,
            str(resume_script),
            "--gate",
            "1",
            "--epic",
            "auth_rel",
            "--approved",
            "Re-approved after user spec review",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert reapprove.returncode == 0
    chk_reapproved = subprocess.run(
        [sys.executable, str(resume_script), "--check-gate", "1", "--epic", "auth_rel"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert chk_reapproved.returncode == 0


# ---------------------------------------------------------------------------
# Cluster C7.4: Hypervisor & Docker Process Protection + Worktree Conflict Check (#2267)
# ---------------------------------------------------------------------------


def test_c7_hypervisor_and_docker_process_protection() -> None:
    """is_protected_host_or_vm_process shields Docker/VM daemons from watchdog and orphan kills."""
    ps_mod: Any = _load_mod("_process_safety", SCRIPTS_DIR / "_process_safety.py")
    rer: Any = _load_mod("run_external_review", EXTERNAL_REVIEW_PATH)

    protected_samples = (
        "/Applications/Docker.app/Contents/MacOS/com.docker.virtualization --disk Docker.raw",
        "/Applications/Docker Desktop.app/Contents/MacOS/Docker Desktop",
        "/System/Library/Frameworks/Virtualization.framework/Versions/A/XPCServices/...",
        "/opt/homebrew/bin/qemu-system-aarch64 -m 4096",
        "/opt/homebrew/bin/colima start",
        "/Applications/OrbStack.app/Contents/MacOS/orbstack",
        "/usr/local/bin/containerd --config /etc/containerd/config.toml",
        "/opt/homebrew/bin/limactl start default",
    )
    for sample in protected_samples:
        assert ps_mod.is_protected_host_or_vm_process(sample) is True, sample

    assert (
        ps_mod.is_protected_host_or_vm_process(
            "agy --model gemini-4-hydrogen-xhigh --mode auto"
        )
        is False
    )

    # Nested agent watchdog must never select a protected VM child even if command string contains run_workflow
    ps_rows = [
        (100, 1, "claude -p --model opus"),
        (
            200,
            100,
            "/Applications/Docker.app/Contents/MacOS/com.docker.backend run_workflow Docker.raw",
        ),
        (300, 100, "claude -p --model sonnet"),
    ]
    targets = rer._find_runaway_nested_pids(100, ps_rows)
    assert 200 not in targets
    assert 300 in targets


def test_c7_check_conflicts_reads_executing_worktree_done_status(
    tmp_path: Path,
) -> None:
    """sync_task_status.py check-conflicts ignores tasks already marked done in the executing epic's worktree."""
    sts: Any = _load_mod("sync_task_status_mod", SYNC_TASK_STATUS_PATH)

    repo = tmp_path / "repo"
    _init_repo(repo, "develop")
    ep_a = repo / ".devtool" / "epic" / "epic_a"
    ep_b = repo / ".devtool" / "epic" / "epic_b"
    feat = repo / ".devtool" / "features"
    for d in (ep_a, ep_b, feat):
        d.mkdir(parents=True, exist_ok=True)
    (ep_a / "epic_a.md").write_text("# Epic A\n", encoding="utf-8")
    (ep_b / "epic_b.md").write_text("# Epic B\n", encoding="utf-8")

    task_a1 = (
        "---\nid: task_01_a\nepic: epic_a\nstatus: todo\n---\n\n"
        "# Task A1\n\n## Files\nAllowed files:\n- `src/shared.py`\n"
    )
    task_b1 = (
        "---\nid: task_01_b\nepic: epic_b\nstatus: backlog\n---\n\n"
        "# Task B1\n\n## Files\nAllowed files:\n- `src/shared.py`\n"
    )
    (ep_a / "task_01_a.md").write_text(task_a1, encoding="utf-8")
    (feat / "task_01_a.md").write_text(task_a1, encoding="utf-8")
    (ep_b / "task_01_b.md").write_text(task_b1, encoding="utf-8")
    (feat / "task_01_b.md").write_text(task_b1, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Setup epics")

    # Before worktree completes task_01_a, conflict exists
    assert sts.check_epic_file_conflicts(repo, "epic_b") == {
        "epic_a": ["src/shared.py"]
    }

    # Create executing worktree for epic_a and mark task_01_a done inside the worktree
    wt_a = repo / ".worktrees" / "epic_a"
    _git(repo, "worktree", "add", "-q", "-b", "epic/epic_a", str(wt_a), "HEAD")
    done_dir = wt_a / ".devtool" / "features" / "done"
    done_dir.mkdir(parents=True, exist_ok=True)
    (wt_a / ".devtool" / "features" / "task_01_a.md").unlink()
    (done_dir / "task_01_a.md").write_text(
        task_a1.replace("status: todo", "status: done"), encoding="utf-8"
    )

    assert sts.check_epic_file_conflicts(repo, "epic_b") == {}


# ---------------------------------------------------------------------------
# Cluster C7.5: Scoped --rfc Contract Sync Check (#2295)
# ---------------------------------------------------------------------------


def test_c7_sync_contracts_scoped_rfc_ignores_unacked_out_of_scope_wave0_additions(
    tmp_path: Path,
) -> None:
    """sync_contracts.py check --rfc <ID> --ignore-unacked-out-of-scope --strict passes when Wave 0 adds new RFCs."""
    sc: Any = _load_mod("sync_contracts_mod", SYNC_CONTRACTS_PATH)

    repo = tmp_path / "hub"
    cdir = repo / "shared-contracts" / "nexus"
    cdir.mkdir(parents=True, exist_ok=True)

    (cdir / "api_contract.md").write_text(
        "<!-- Version: 1.0.0 -->\n# API\n\n### Get Tracks (GET /api/v1/tracks)\n"
        "* **Headers**: `Authorization`\n* **Payload**: `track_id` (string)\n",
        encoding="utf-8",
    )
    (cdir / "architecture_and_flow.md").write_text(
        "# Flow\n\n1. **Ingest**: validate input\n", encoding="utf-8"
    )
    (cdir / "gaps_and_rfcs.md").write_text(
        "# Gaps & RFCs\n\n| ID | Title | Owner | Status | Target Version | Breaking |\n"
        "|---|---|---|---|---|---|\n"
        "| RFC-001 | Prior Epic Contract | Hub | ACCEPTED | 1.0.0 | No |\n",
        encoding="utf-8",
    )

    assert (
        sc.main(
            ["ack", "--repo-root", str(repo), "--domain", "nexus", "--rfc", "RFC-001"]
        )
        == 0
    )

    # Wave 0 of a new epic adds RFC-002 + an additive endpoint before final-wave ack
    (cdir / "api_contract.md").write_text(
        "<!-- Version: 1.1.0 -->\n# API\n\n### Get Tracks (GET /api/v1/tracks)\n"
        "* **Headers**: `Authorization`\n* **Payload**: `track_id` (string)\n\n"
        "### Quota Check (GET /api/v1/quota)\n* **Payload**: `quota_left` (integer)\n",
        encoding="utf-8",
    )
    (cdir / "gaps_and_rfcs.md").write_text(
        "# Gaps & RFCs\n\n| ID | Title | Owner | Status | Target Version | Breaking |\n"
        "|---|---|---|---|---|---|\n"
        "| RFC-001 | Prior Epic Contract | Hub | ACCEPTED | 1.0.0 | No |\n"
        "| RFC-002 | New Wave 0 Contract | Hub | ACCEPTED | 1.1.0 | No |\n",
        encoding="utf-8",
    )

    # Without --ignore-unacked-out-of-scope, hash drift is still caught (preserving #2152)
    assert (
        sc.main(
            [
                "check",
                "--repo-root",
                str(repo),
                "--domain",
                "nexus",
                "--rfc",
                "RFC-001",
                "--strict",
            ]
        )
        == 1
    )
    # With --ignore-unacked-out-of-scope, intermediate-wave regression for RFC-001 passes cleanly!
    buf = io.StringIO()
    with patch("sys.stdout", buf):
        rc_ok = sc.main(
            [
                "check",
                "--repo-root",
                str(repo),
                "--domain",
                "nexus",
                "--rfc",
                "RFC-001",
                "--ignore-unacked-out-of-scope",
                "--strict",
                "--json",
            ]
        )
    assert rc_ok == 0
    assert json.loads(buf.getvalue())["status"] == "IN_SYNC"

    # Modifying RFC-001 itself still fails even under --ignore-unacked-out-of-scope!
    (cdir / "gaps_and_rfcs.md").write_text(
        "# Gaps & RFCs\n\n| ID | Title | Owner | Status | Target Version | Breaking |\n"
        "|---|---|---|---|---|---|\n"
        "| RFC-001 | Modified Title | Hub | PROPOSED | 1.0.0 | No |\n"
        "| RFC-002 | New Wave 0 Contract | Hub | ACCEPTED | 1.1.0 | No |\n",
        encoding="utf-8",
    )
    assert (
        sc.main(
            [
                "check",
                "--repo-root",
                str(repo),
                "--domain",
                "nexus",
                "--rfc",
                "RFC-001",
                "--ignore-unacked-out-of-scope",
                "--strict",
            ]
        )
        == 1
    )


# ---------------------------------------------------------------------------
# Cluster C7.6: Skill Grounding Pointers & Strict Word/Byte Ceilings
# ---------------------------------------------------------------------------


def test_c7_skill_grounding_pointers_and_caps() -> None:
    """High-signal C6/C7 grounding pointers exist while all SKILL.md and CRITICAL_RULES.md caps hold."""
    lifecycle_md = (REPO_ROOT / "skills" / "dev-lifecycle" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    impl_md = (REPO_ROOT / "skills" / "dev-implementation" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    brain_md = (REPO_ROOT / "skills" / "dev-brainstorming" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    designer_md = (REPO_ROOT / "skills" / "dev-designer" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    contracts_md = (
        REPO_ROOT / "skills" / "sync-shared-contracts" / "SKILL.md"
    ).read_text(encoding="utf-8")

    assert (
        "d3nexus lifecycle-runner" in lifecycle_md
        or "d3nexus lifecycle-runner" in impl_md
    )
    assert "deviations_from_task" in impl_md
    assert "--check-git-ignore" in brain_md
    assert "A/A" in designer_md
    assert "--ignore-unacked-out-of-scope" in contracts_md

    assert len((REPO_ROOT / "rules" / "CRITICAL_RULES.md").read_bytes()) <= 8192
    assert len(lifecycle_md.split()) <= 2495
    assert len(impl_md.split()) <= 4490
    assert (
        len((REPO_ROOT / "skills" / "dev-designer" / "SKILL.md").read_bytes()) <= 22528
    )


def test_c7_nullable_json_example_does_not_clobber_known_field_type_to_unknown(
    tmp_path: Path,
) -> None:
    """A later JSON block with null for an already-typed string field must not report string -> unknown drift."""
    sc: Any = _load_mod("sync_contracts_nullable_mod", SYNC_CONTRACTS_PATH)

    repo = tmp_path / "hub"
    cdir = repo / "shared-contracts" / "nexus"
    cdir.mkdir(parents=True, exist_ok=True)

    (cdir / "api_contract.md").write_text(
        "<!-- Version: 1.0.0 -->\n# API\n\n### Get Profile (GET /api/v1/profile)\n"
        '```json\n{"avatar_url": "https://cdn.example.com/a.webp", "data": {"avatar_url": "https://cdn.example.com/a.webp"}}\n```\n',
        encoding="utf-8",
    )
    (cdir / "architecture_and_flow.md").write_text(
        "# Flow\n\n1. **Fetch**: read profile\n", encoding="utf-8"
    )
    (cdir / "gaps_and_rfcs.md").write_text(
        "# Gaps & RFCs\n\n| ID | Title | Owner | Status | Target Version | Breaking |\n"
        "|---|---|---|---|---|---|\n"
        "| RFC-001 | Profile Contract | Hub | ACCEPTED | 1.0.0 | No |\n",
        encoding="utf-8",
    )

    assert (
        sc.main(
            ["ack", "--repo-root", str(repo), "--domain", "nexus", "--rfc", "RFC-001"]
        )
        == 0
    )

    # Wave 0 updates the sole data.avatar_url sample value to null while adding an additive endpoint
    (cdir / "api_contract.md").write_text(
        "<!-- Version: 1.1.0 -->\n# API\n\n### Get Profile (GET /api/v1/profile)\n"
        '```json\n{"avatar_url": "https://cdn.example.com/a.webp", "data": {"avatar_url": null}}\n```\n\n'
        "### Get Channel (GET /api/v1/channel)\n"
        '```json\n{"avatar_url": null, "data": {"avatar_url": null}}\n```\n',
        encoding="utf-8",
    )

    buf = io.StringIO()
    with patch("sys.stdout", buf):
        rc = sc.main(
            [
                "check",
                "--repo-root",
                str(repo),
                "--domain",
                "nexus",
                "--rfc",
                "RFC-001",
                "--ignore-unacked-out-of-scope",
                "--strict",
                "--json",
            ]
        )
    assert rc == 0
    assert json.loads(buf.getvalue())["status"] == "IN_SYNC"

    # A real concrete wire-type break (string -> integer) MUST still fail!
    (cdir / "api_contract.md").write_text(
        "<!-- Version: 1.1.0 -->\n# API\n\n### Get Profile (GET /api/v1/profile)\n"
        '```json\n{"avatar_url": 12345, "data": {"avatar_url": null}}\n```\n',
        encoding="utf-8",
    )
    assert (
        sc.main(
            [
                "check",
                "--repo-root",
                str(repo),
                "--domain",
                "nexus",
                "--rfc",
                "RFC-001",
                "--ignore-unacked-out-of-scope",
                "--strict",
            ]
        )
        == 1
    )
