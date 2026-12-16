"""Integration tests for Task 02: runner watchdog clamp, worktree PATH isolation,
linked-worktree completion, cached quota_snapshot persistence, and release.sh --local-only.

Covers BDD Scenarios:
- LFWH-HP-02: LifecycleRunner clamps external review idle-timeout to >= 1800s and bootstraps sys.path
- LFWH-EC-02: release.sh --local-only stages only release artefacts, skips git push, and syncs clones
- LFWH-ST-01: resume_context.py --complete --workspace-root writes inside linked worktree cleanly
- LFWH-ST-02: Gate and checkpoint state transitions record cached quota_snapshot into heartbeats
- LFWH-AR-02: Worktree kit isolation prepends <cwd>/bin to PATH across agy_dispatch and ModelDispatcher
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from types import ModuleType
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
RUNNER_PATH = (
    REPO_ROOT
    / "skills"
    / "dev-lifecycle"
    / "resources"
    / "scripts"
    / "lifecycle_runner.py"
)
AGY_DISPATCH_PATH = SCRIPTS_DIR / "agy_dispatch.py"
STATE_ENVELOPE_PATH = SCRIPTS_DIR / "_state_envelope.py"
RESUME_CONTEXT_PATH = SCRIPTS_DIR / "resume_context.py"
TASK_REVIEW_POLICY_PATH = SCRIPTS_DIR / "_task_review_policy.py"
RELEASE_SCRIPT_PATH = REPO_ROOT / "scripts" / "release.sh"

_AMBIENT_GIT_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")


def _load_module(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(str(existing.__file__)).resolve() == path.resolve():
            return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None, f"Cannot load {path}"
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _clean_git_env(
    extra: dict[str, str] | None = None,
    *,
    home: Path | None = None,
    real_home: Path | None = None,
) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_AUTHOR_NAME"] = "Test User"
    env["GIT_AUTHOR_EMAIL"] = "test@example.com"
    env["GIT_COMMITTER_NAME"] = "Test User"
    env["GIT_COMMITTER_EMAIL"] = "test@example.com"
    if home is not None:
        env["HOME"] = str(home)
    if real_home is not None:
        env["REAL_HOME"] = str(real_home)
    if extra:
        env.update(extra)
    return env


def _git(repo: Path, *args: str, env: dict[str, str] | None = None) -> str:
    run_env = env if env is not None else _clean_git_env()
    res = subprocess.run(
        ["git", "-C", str(repo), *args],
        env=run_env,
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout


def _init_git_repo(repo: Path, *, branch: str = "main") -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-b", branch)
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.com")


def _make_sanitized_bin_dir(tmp_path: Path) -> Path:
    """Create a PATH directory with only essential POSIX/git/python tools (no claude/codex/kiro-cli)."""
    bin_dir = tmp_path / "sanitized_bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    tools = (
        "bash",
        "sh",
        "git",
        "python3",
        "dirname",
        "basename",
        "env",
        "mkdir",
        "rm",
        "cp",
        "mv",
        "cat",
        "tr",
        "sed",
        "awk",
        "head",
        "tail",
        "grep",
        "uname",
        "true",
        "false",
    )
    for tool in tools:
        resolved = shutil.which(tool)
        if resolved:
            link = bin_dir / tool
            if not link.exists():
                link.symlink_to(resolved)
    return bin_dir


def _seed_session_store_db(real_home: Path) -> Path:
    db_path = real_home / ".devtool" / "state" / ".session_store.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path))
    try:
        con.execute(
            """
            CREATE TABLE session_store (
                profile_hash TEXT PRIMARY KEY,
                reset_5h INTEGER,
                reset_weekly INTEGER,
                fraction_5h REAL,
                last_checked INTEGER,
                is_active INTEGER
            )
            """
        )
        con.execute(
            """
            INSERT INTO session_store
                (profile_hash, reset_5h, reset_weekly, fraction_5h, last_checked, is_active)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("prof_alpha", 1797433200, 1797724800, 0.85, 1797420000, 1),
        )
        con.commit()
    finally:
        con.close()
    return db_path


def _make_fake_kit_worktree(wt: Path) -> None:
    (wt / "bin").mkdir(parents=True, exist_ok=True)
    (wt / "bin" / "d3nexus").write_text("#!/usr/bin/env python3\n", encoding="utf-8")
    (wt / "scripts").mkdir(parents=True, exist_ok=True)
    (wt / "scripts" / "resume_context.py").write_text("# stub\n", encoding="utf-8")


def _make_fake_consumer_repo(consumer: Path) -> None:
    (consumer / "bin").mkdir(parents=True, exist_ok=True)
    (consumer / "bin" / "d3nexus").write_text("#!/usr/bin/env sh\n", encoding="utf-8")


def test_lfwh_hp_02_runner_clamps_external_review_idle_timeout_and_bootstraps_sys_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[LFWH-HP-02] LifecycleRunner clamps external review --idle-timeout to >=1800s and bootstraps sys.path."""
    tmp_home = tmp_path / "home"
    tmp_real_home = tmp_path / "real_home"
    tmp_home.mkdir()
    tmp_real_home.mkdir()
    monkeypatch.setenv("HOME", str(tmp_home))
    monkeypatch.setenv("REAL_HOME", str(tmp_real_home))

    lr = _load_module("lifecycle_runner", RUNNER_PATH)

    assert hasattr(lr, "REVIEW_MIN_IDLE_TIMEOUT_SECONDS")
    assert lr.REVIEW_MIN_IDLE_TIMEOUT_SECONDS == 1800.0
    assert lr._effective_review_idle_timeout(None) == 1800.0
    assert lr._effective_review_idle_timeout(0.0) == 0
    assert lr._effective_review_idle_timeout(-5.0) == 0
    assert lr._effective_review_idle_timeout(600.0) == 1800.0
    assert lr._effective_review_idle_timeout(2400.0) == 2400.0

    triage_clean = (
        "## Auto-Triage Gate\n\n"
        "- **Action**: AUTO_PASS_CLEAN\n"
        "- **Round**: 1 / 3\n"
        "- **Directive**: 0 findings.\n"
    )

    for configured_idle, expected_arg in (
        (600.0, "1800.0"),
        (2400.0, "2400.0"),
        (None, "1800.0"),
        (0.0, "0"),
    ):
        repo = tmp_path / f"kit_wt_{configured_idle}"
        _make_fake_kit_worktree(repo)
        (repo / ".devtool" / "epic" / "demo_epic").mkdir(parents=True, exist_ok=True)

        cfg = lr.RunnerConfig(
            base_branch="main",
            idle_timeout_seconds=configured_idle,
        )
        runner = lr.LifecycleRunner(root=repo, epic_slug="demo_epic", config=cfg)

        captured: list[tuple[list[str], dict[str, Any]]] = []

        def fake_run(
            cmd: Any,
            *,
            _captured: list[tuple[list[str], dict[str, Any]]] = captured,
            **kwargs: Any,
        ) -> MagicMock:
            if isinstance(cmd, list) and any(
                "run_external_review.py" in str(part) for part in cmd
            ):
                if "run" in cmd:
                    _captured.append(([str(x) for x in cmd], dict(kwargs)))
                    return MagicMock(returncode=0, stdout="", stderr="")
                if "triage" in cmd:
                    return MagicMock(returncode=0, stdout=triage_clean, stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        with (
            patch("subprocess.run", side_effect=fake_run),
            patch.object(runner, "_complete_post_review_gate4", return_value=True),
        ):
            assert runner.step_principal_review() is True
            assert runner.step_cross_model_review() is True

        assert len(captured) == 2
        kinds = []
        for argv, kwargs in captured:
            kind_idx = argv.index("--kind")
            kinds.append(argv[kind_idx + 1])
            assert "--idle-timeout" in argv
            idx = argv.index("--idle-timeout")
            assert argv[idx + 1] == expected_arg
            child_env = kwargs.get("env")
            assert isinstance(child_env, dict)
            first_path = child_env["PATH"].split(os.pathsep)[0]
            assert first_path == str((repo / "bin").resolve())
            assert child_env.get("D3NEXUS_KIT") == str(repo.resolve())
        assert kinds == ["principal", "code"]

    # Fresh Python interpreter import without PYTHONPATH must bootstrap sys.path
    clean_env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    probe = (
        "import importlib.util, json, sys; "
        f"spec = importlib.util.spec_from_file_location('lifecycle_runner', {str(RUNNER_PATH)!r}); "
        "mod = importlib.util.module_from_spec(spec); "
        "sys.modules['lifecycle_runner'] = mod; "
        "spec.loader.exec_module(mod); "
        "print(json.dumps(sys.path))"
    )
    res = subprocess.run(
        [sys.executable, "-c", probe],
        env=clean_env,
        capture_output=True,
        text=True,
        check=True,
    )
    imported_sys_path = json.loads(res.stdout)
    expected_impl_scripts = str(
        (
            REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
        ).resolve()
    )
    expected_scripts = str((REPO_ROOT / "scripts").resolve())
    assert expected_impl_scripts in imported_sys_path
    assert expected_scripts in imported_sys_path


def test_lfwh_runner_delegates_task_review_and_wave_personas_to_policy(
    tmp_path: Path,
) -> None:
    """LifecycleRunner delegates _task_requires_architect_review and _wave_personas to _task_review_policy."""
    lr = _load_module("lifecycle_runner", RUNNER_PATH)
    policy = _load_module("_task_review_policy", TASK_REVIEW_POLICY_PATH)

    assert lr._HIGH_RISK_LABELS == policy.HIGH_RISK_LABELS

    repo = tmp_path / "policy_repo"
    _init_git_repo(repo)
    (repo / "init.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "init.txt")
    _git(repo, "commit", "-m", "init")
    pre_sha = _git(repo, "rev-parse", "HEAD").strip()

    for rel in ("scripts/a.py", "scripts/b.py", "README.md", "CHANGELOG.md"):
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("changed\n", encoding="utf-8")
    _git(repo, "add", "scripts/a.py", "scripts/b.py", "README.md", "CHANGELOG.md")
    _git(repo, "commit", "-m", "touch 2 py and 2 md")
    head_sha = _git(repo, "rev-parse", "HEAD").strip()

    features_dir = repo / ".devtool" / "features"
    features_dir.mkdir(parents=True, exist_ok=True)
    task_std = features_dir / "task_01_cli.md"
    task_std.write_text(
        '---\nid: "task_01_cli"\nreview_tier: "standard"\nlabels: ["cli"]\n---\n',
        encoding="utf-8",
    )

    runner = lr.LifecycleRunner(root=repo, epic_slug="demo_epic")
    # Required contract test: 2 py + 2 ordinary md with labels=["cli"] and summary=None -> False
    assert (
        runner._task_requires_architect_review(task_std, repo, pre_sha, head_sha, None)
        is False
    )

    # With charter declaring skills/**/*.md as behaviour_doc_paths + a 3rd production file -> True
    charter_repo = tmp_path / "policy_charter_repo"
    _init_git_repo(charter_repo)
    charter_path = charter_repo / ".agents" / "config" / "charter.json"
    charter_path.parent.mkdir(parents=True, exist_ok=True)
    charter_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "tier": "oss",
                "load_bearing_paths": [],
                "behaviour_doc_paths": ["skills/**/*.md"],
            }
        ),
        encoding="utf-8",
    )
    _git(charter_repo, "add", ".agents/config/charter.json")
    _git(charter_repo, "commit", "-m", "init with charter")
    charter_pre_sha = _git(charter_repo, "rev-parse", "HEAD").strip()

    for rel in ("scripts/a.py", "scripts/b.py", "skills/demo/SKILL.md"):
        target = charter_repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("changed\n", encoding="utf-8")
    _git(charter_repo, "add", "scripts/a.py", "scripts/b.py", "skills/demo/SKILL.md")
    _git(charter_repo, "commit", "-m", "touch 2 py and 1 skill doc")
    charter_head_sha = _git(charter_repo, "rev-parse", "HEAD").strip()

    charter_runner = lr.LifecycleRunner(root=charter_repo, epic_slug="demo_epic")
    assert (
        charter_runner._task_requires_architect_review(
            task_std, charter_repo, charter_pre_sha, charter_head_sha, None
        )
        is True
    )

    # Invalid charter committed before pre_sha falls back to charter=None without raising CharterError
    bad_charter_repo = tmp_path / "policy_bad_charter_repo"
    _init_git_repo(bad_charter_repo)
    bad_charter = bad_charter_repo / ".agents" / "config" / "charter.json"
    bad_charter.parent.mkdir(parents=True, exist_ok=True)
    bad_charter.write_text("{not-valid-json", encoding="utf-8")
    _git(bad_charter_repo, "add", ".agents/config/charter.json")
    _git(bad_charter_repo, "commit", "-m", "init with malformed charter")
    bad_pre_sha = _git(bad_charter_repo, "rev-parse", "HEAD").strip()

    for rel in ("scripts/a.py", "scripts/b.py", "skills/demo/SKILL.md"):
        target = bad_charter_repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("changed\n", encoding="utf-8")
    _git(
        bad_charter_repo, "add", "scripts/a.py", "scripts/b.py", "skills/demo/SKILL.md"
    )
    _git(bad_charter_repo, "commit", "-m", "touch 2 py and 1 md under bad charter")
    bad_head_sha = _git(bad_charter_repo, "rev-parse", "HEAD").strip()

    bad_runner = lr.LifecycleRunner(root=bad_charter_repo, epic_slug="demo_epic")
    assert (
        bad_runner._task_requires_architect_review(
            task_std, bad_charter_repo, bad_pre_sha, bad_head_sha, None
        )
        is False
    )

    # review_tier: "skip" suppresses review unless deviations_from_task is non-empty
    task_skip = features_dir / "task_02_skip.md"
    task_skip.write_text(
        '---\nid: "task_02_skip"\nreview_tier: "skip"\nlabels: ["architecture"]\n---\n',
        encoding="utf-8",
    )
    assert (
        runner._task_requires_architect_review(task_skip, repo, pre_sha, head_sha, None)
        is False
    )
    assert (
        runner._task_requires_architect_review(
            task_skip,
            repo,
            pre_sha,
            head_sha,
            {"deviations_from_task": ["adjusted CLI flag"]},
        )
        is True
    )

    # _wave_personas delegates to needs_task_review
    task_full = features_dir / "task_03_full.md"
    task_full.write_text(
        '---\nid: "task_03_full"\nreview_tier: "full"\nlabels: ["cli"]\n---\n',
        encoding="utf-8",
    )
    task_sec = features_dir / "task_04_sec.md"
    task_sec.write_text(
        '---\nid: "task_04_sec"\nreview_tier: "standard"\nlabels: ["security"]\n---\n',
        encoding="utf-8",
    )
    assert runner._wave_personas(["task_01_cli"]) == ("orchestrator", "programmer")
    assert runner._wave_personas(["task_02_skip"]) == ("orchestrator", "programmer")
    assert runner._wave_personas(["task_03_full"]) == (
        "orchestrator",
        "programmer",
        "ai_architect_reviewer",
    )
    assert runner._wave_personas(["task_04_sec"]) == (
        "orchestrator",
        "programmer",
        "ai_architect_reviewer",
    )


def test_lfwh_ar_02_worktree_kit_path_isolation_agy_and_model_dispatcher(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[LFWH-AR-02] Worktree kit isolation prepends <cwd>/bin to PATH and sets D3NEXUS_KIT only for kit worktrees."""
    ad = _load_module("agy_dispatch", AGY_DISPATCH_PATH)
    lr = _load_module("lifecycle_runner", RUNNER_PATH)

    wt = tmp_path / "kit_wt"
    consumer = tmp_path / "consumer_repo"
    _make_fake_kit_worktree(wt)
    _make_fake_consumer_repo(consumer)

    wt_bin = str((wt / "bin").resolve())
    wt_resolved = str(wt.resolve())
    consumer_bin = str((consumer / "bin").resolve())

    # Direct inject_worktree_kit_env checks (including deduplication and empty PATH)
    dup_env = {
        "PATH": os.pathsep.join(["/usr/bin", wt_bin, "/bin", wt_bin]),
    }
    injected = ad.inject_worktree_kit_env(dup_env, wt)
    path_entries = injected["PATH"].split(os.pathsep)
    assert path_entries[0] == wt_bin
    assert path_entries.count(wt_bin) == 1
    assert injected["D3NEXUS_KIT"] == wt_resolved

    empty_path_injected = ad.inject_worktree_kit_env({}, wt)
    assert empty_path_injected["PATH"] == wt_bin
    assert empty_path_injected["D3NEXUS_KIT"] == wt_resolved

    consumer_out = ad.inject_worktree_kit_env({"PATH": "/usr/bin:/bin"}, consumer)
    assert consumer_out == {"PATH": "/usr/bin:/bin"}
    assert "D3NEXUS_KIT" not in consumer_out

    # _isolate_launch_env: both ws != None and ws == None return paths
    base_env = {"PATH": "/usr/bin:/bin"}
    iso_wt = ad._isolate_launch_env(wt, dict(base_env))
    assert iso_wt["PATH"].split(os.pathsep)[0] == wt_bin
    assert iso_wt.get("D3NEXUS_KIT") == wt_resolved

    iso_consumer = ad._isolate_launch_env(consumer, dict(base_env))
    assert consumer_bin not in iso_consumer["PATH"].split(os.pathsep)
    assert "D3NEXUS_KIT" not in iso_consumer

    with patch.object(ad, "_load_worktree_storage", return_value=None):
        iso_wt_nows = ad._isolate_launch_env(wt, dict(base_env))
        assert iso_wt_nows["PATH"].split(os.pathsep)[0] == wt_bin
        assert iso_wt_nows.get("D3NEXUS_KIT") == wt_resolved

        iso_consumer_nows = ad._isolate_launch_env(consumer, dict(base_env))
        assert consumer_bin not in iso_consumer_nows["PATH"].split(os.pathsep)
        assert "D3NEXUS_KIT" not in iso_consumer_nows

    # ModelDispatcher.dispatch non-pool execution path
    monkeypatch.delenv("D3NEXUS_KIT", raising=False)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")

    captured_envs: list[dict[str, str]] = []

    def fake_popen(cmd: Any, **kwargs: Any) -> MagicMock:
        captured_envs.append(dict(kwargs["env"]))
        proc = MagicMock()
        proc.returncode = 0
        proc.communicate.return_value = ("ok", "")
        return proc

    with patch("subprocess.Popen", side_effect=fake_popen):
        disp_wt = lr.ModelDispatcher(worktree_dir=wt)
        rc1, out1, _ = disp_wt.dispatch("claude", ["-p"], "hello")
        assert rc1 == 0 and out1 == "ok"

        disp_consumer = lr.ModelDispatcher(worktree_dir=consumer)
        rc2, out2, _ = disp_consumer.dispatch("claude", ["-p"], "hello")
        assert rc2 == 0 and out2 == "ok"

    assert len(captured_envs) == 2
    assert captured_envs[0]["PATH"].split(os.pathsep)[0] == wt_bin
    assert captured_envs[0].get("D3NEXUS_KIT") == wt_resolved

    assert consumer_bin not in captured_envs[1]["PATH"].split(os.pathsep)
    assert "D3NEXUS_KIT" not in captured_envs[1]


def test_lfwh_st_01_resume_context_complete_workspace_root_writes_inside_linked_worktree(
    tmp_path: Path,
) -> None:
    """[LFWH-ST-01] resume_context.py --complete --workspace-root writes inside linked worktree cleanly."""
    tmp_home = tmp_path / "home"
    tmp_real_home = tmp_path / "real_home"
    tmp_home.mkdir()
    tmp_real_home.mkdir()

    primary = tmp_path / "primary_repo"
    _init_git_repo(primary, branch="main")
    (primary / ".gitignore").write_text(
        ".vscode/\n"
        ".worktrees/\n"
        ".devtool/.memory.lock\n"
        ".devtool/.state.lock\n"
        ".devtool/state/\n"
        ".devtool/logs/\n"
        ".devtool/archive/\n"
        ".devtool/assistant_state.md\n"
        ".devtool/activity_stream.log\n",
        encoding="utf-8",
    )
    ledger = primary / ".devtool" / "PROJECT_LEDGER.md"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_text(
        "# Project Ledger\n\n## 2. Completed Epics & Architectural Milestones\n",
        encoding="utf-8",
    )
    _git(primary, "add", ".gitignore", ".devtool/PROJECT_LEDGER.md")
    _git(primary, "commit", "-m", "Initial primary commit")

    wt_path = primary / ".worktrees" / "demo_feature"
    _git(primary, "worktree", "add", "-b", "epic/demo_feature", str(wt_path), "main")

    plan_doc = wt_path / "docs" / "superpowers" / "plans" / "2026-12-16-demo-feature.md"
    plan_doc.parent.mkdir(parents=True, exist_ok=True)
    plan_doc.write_text(
        "# Demo Feature Plan\n\n"
        "- **Status**: In Progress\n\n"
        "## Checklist\n\n"
        "- [ ] Implement core\n"
        "- [ ] Run tests\n",
        encoding="utf-8",
    )
    _git(wt_path, "add", "docs/superpowers/plans/2026-12-16-demo-feature.md")
    _git(wt_path, "commit", "-m", "Add demo feature plan")

    outside_cwd = tmp_path / "outside"
    outside_cwd.mkdir()
    env = _clean_git_env(home=tmp_home, real_home=tmp_real_home)
    res = subprocess.run(
        [
            sys.executable,
            str(RESUME_CONTEXT_PATH),
            "--workspace-root",
            str(wt_path),
            "--complete",
            "demo_feature",
            "Shipped demo feature",
        ],
        cwd=outside_cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"stderr={res.stderr}\nstdout={res.stdout}"

    wt_ledger_text = (wt_path / ".devtool" / "PROJECT_LEDGER.md").read_text(
        encoding="utf-8"
    )
    assert "`demo_feature`" in wt_ledger_text
    assert "Shipped demo feature" in wt_ledger_text

    plan_text = plan_doc.read_text(encoding="utf-8")
    assert "Done" in plan_text
    assert "- [x] Implement core" in plan_text
    assert "- [x] Run tests" in plan_text

    # Primary checkout must remain completely clean (no tracked-ledger modifications on main)
    primary_ledger_text = (primary / ".devtool" / "PROJECT_LEDGER.md").read_text(
        encoding="utf-8"
    )
    assert "demo_feature" not in primary_ledger_text
    assert _git(primary, "status", "--porcelain").strip() == ""


def test_lfwh_st_02_gate_and_checkpoint_record_cached_quota_snapshot_without_subprocess(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[LFWH-ST-02] Gate and checkpoint transitions record cached quota_snapshot without network/CLI subprocesses."""
    tmp_home = tmp_path / "home"
    tmp_real_home = tmp_path / "real_home"
    tmp_home.mkdir()
    tmp_real_home.mkdir()
    _seed_session_store_db(tmp_real_home)

    repo = tmp_path / "active_epic_repo"
    _init_git_repo(repo, branch="main")
    (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-m", "initial")

    env = _clean_git_env(home=tmp_home, real_home=tmp_real_home)
    gate_res = subprocess.run(
        [
            sys.executable,
            str(RESUME_CONTEXT_PATH),
            "--workspace-root",
            str(repo),
            "--gate",
            "2",
            "--epic",
            "demo_epic",
            "--approved",
            "Tasks locked",
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert gate_res.returncode == 0, (
        f"stderr={gate_res.stderr}\nstdout={gate_res.stdout}"
    )

    hb_path = repo / ".devtool" / "state" / "demo_epic.heartbeat.json"
    assert hb_path.is_file()
    hb_after_gate = json.loads(hb_path.read_text(encoding="utf-8"))
    snap_gate = hb_after_gate.get("quota_snapshot")
    assert isinstance(snap_gate, dict)
    assert snap_gate["max_fraction_5h"] == 0.85
    assert snap_gate["reset_5h"] == 1797433200
    assert snap_gate["reset_weekly"] == 1797724800
    assert "5h" in snap_gate["resets"] and "7d" in snap_gate["resets"]

    gate_jsonl = repo / ".devtool" / "state" / "gate_ledger.jsonl"
    gate_entries = [
        json.loads(line)
        for line in gate_jsonl.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert gate_entries[-1]["quota_snapshot"]["max_fraction_5h"] == 0.85

    ckpt_res = subprocess.run(
        [
            sys.executable,
            str(RESUME_CONTEXT_PATH),
            "--workspace-root",
            str(repo),
            "--checkpoint",
            "wave_merged",
            "--epic",
            "demo_epic",
            "--next",
            "Start wave 2",
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ckpt_res.returncode == 0, (
        f"stderr={ckpt_res.stderr}\nstdout={ckpt_res.stdout}"
    )

    hb_after_ckpt = json.loads(hb_path.read_text(encoding="utf-8"))
    assert isinstance(hb_after_ckpt.get("quota_snapshot"), dict)
    assert hb_after_ckpt["quota_snapshot"]["max_fraction_5h"] == 0.85
    assert isinstance(hb_after_ckpt["checkpoint"].get("quota_snapshot"), dict)
    assert hb_after_ckpt["checkpoint"]["quota_snapshot"]["reset_5h"] == 1797433200

    # Verify in-process that quota snapshot reading spawns zero subprocesses or network calls
    rc = _load_module("resume_context", RESUME_CONTEXT_PATH)
    se = _load_module("_state_envelope", STATE_ENVELOPE_PATH)
    monkeypatch.setenv("HOME", str(tmp_home))
    monkeypatch.setenv("REAL_HOME", str(tmp_real_home))

    real_run = subprocess.run
    spawned: list[list[str]] = []

    def guarded_run(cmd: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(cmd, (list, tuple)) and cmd:
            spawned.append([str(c) for c in cmd])
            if str(cmd[0]) != "git":
                raise AssertionError(f"Unexpected non-git subprocess: {cmd}")
        return real_run(cmd, *args, **kwargs)

    with patch("subprocess.run", side_effect=guarded_run):
        entry = rc.record_gate_approval(repo, "demo_epic", 3, "DAG approved")
        assert entry["quota_snapshot"]["max_fraction_5h"] == 0.85
        stored = rc.record_checkpoint_event(
            repo,
            repo,
            repo,
            repo,
            "demo_epic",
            event="subagent_returned",
            next_step="Review task",
            real_home=str(tmp_real_home),
        )
        assert stored["quota_snapshot"]["max_fraction_5h"] == 0.85
        hb_after_inproc = se.read_epic_heartbeat(repo, "demo_epic")
        assert hb_after_inproc["quota_snapshot"]["max_fraction_5h"] == 0.85
        assert (
            hb_after_inproc["checkpoint"]["quota_snapshot"]["max_fraction_5h"] == 0.85
        )

    # Empty/None quota_snapshot must not overwrite existing snapshot
    se.update_epic_heartbeat(repo, "demo_epic", quota_snapshot=None, last_event="noop")
    hb_preserved = se.read_epic_heartbeat(repo, "demo_epic")
    assert hb_preserved["quota_snapshot"]["max_fraction_5h"] == 0.85

    # Verify brief contract updates in resume_context.py
    ti_obj, ti_schema = rc._BRIEF_ROLE_CONTRACTS["task-implementer"]
    assert '"review_tier": "standard|full|skip"' in ti_schema
    assert "Definition of Done" in ti_obj

    g4_obj, _ = rc._BRIEF_ROLE_CONTRACTS["gate4-verifier"]
    assert "./bin/d3nexus prove-tests" in g4_obj
    assert "d3nexus prove-tests" in g4_obj


def test_lfwh_ec_02_release_sh_local_only_stages_only_manifests_skips_push_and_syncs_clones(
    tmp_path: Path,
) -> None:
    """[LFWH-EC-02] release.sh --local-only stages only release artefacts, preserves dirty/staged files, skips push, and syncs clones."""
    syntax_check = subprocess.run(
        ["bash", "-n", str(RELEASE_SCRIPT_PATH)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert syntax_check.returncode == 0, syntax_check.stderr

    tmp_home = tmp_path / "home"
    tmp_real_home = tmp_path / "real_home"
    tmp_home.mkdir()
    tmp_real_home.mkdir()
    safe_bin = _make_sanitized_bin_dir(tmp_path)

    bare_origin = tmp_path / "origin.git"
    bare_origin.mkdir()
    _git(bare_origin, "init", "--bare")
    push_sentinel = tmp_path / "push_attempted.sentinel"
    pre_receive = bare_origin / "hooks" / "pre-receive"
    pre_receive.write_text(
        f"#!/usr/bin/env bash\necho PUSHED > {str(push_sentinel)!r}\nexit 1\n",
        encoding="utf-8",
    )
    pre_receive.chmod(0o755)

    kit_repo = tmp_path / "kit_repo"
    _init_git_repo(kit_repo, branch="main")
    _git(kit_repo, "remote", "add", "origin", str(bare_origin))

    # Populate manifests, CHANGELOG, stub verify.sh, release.sh, and unrelated files
    (kit_repo / "plugin.json").write_text(
        json.dumps({"name": "d3nexus", "version": "1.45.0"}, indent=2) + "\n",
        encoding="utf-8",
    )
    (kit_repo / ".claude-plugin").mkdir(parents=True, exist_ok=True)
    (kit_repo / ".claude-plugin" / "plugin.json").write_text(
        json.dumps({"name": "d3nexus", "version": "1.45.0"}, indent=2) + "\n",
        encoding="utf-8",
    )
    (kit_repo / ".claude-plugin" / "marketplace.json").write_text(
        json.dumps(
            {
                "name": "danhdue-agent-tools",
                "plugins": [{"name": "d3nexus", "version": "1.45.0"}],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (kit_repo / ".codex-plugin").mkdir(parents=True, exist_ok=True)
    (kit_repo / ".codex-plugin" / "plugin.json").write_text(
        json.dumps({"name": "d3nexus", "version": "1.45.0"}, indent=2) + "\n",
        encoding="utf-8",
    )
    (kit_repo / "CHANGELOG.md").write_text(
        "# Changelog\n\n## 1.46.0 — 2026-12-16\n\n- Hardened runner and release sync.\n",
        encoding="utf-8",
    )
    (kit_repo / "RELEASE_NOTES.md").write_text("initial notes\n", encoding="utf-8")
    (kit_repo / "scripts").mkdir(parents=True, exist_ok=True)
    verify_stub = kit_repo / "scripts" / "verify.sh"
    verify_stub.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    verify_stub.chmod(0o755)
    shutil.copy2(RELEASE_SCRIPT_PATH, kit_repo / "scripts" / "release.sh")

    vscode_settings = kit_repo / ".vscode" / "settings.json"
    vscode_settings.parent.mkdir(parents=True, exist_ok=True)
    vscode_settings.write_text('{"window.title": "initial"}\n', encoding="utf-8")

    dashboard_html = (
        kit_repo
        / "skills"
        / "check-quota"
        / "resources"
        / "dashboard"
        / "quota_dashboard.html"
    )
    dashboard_html.parent.mkdir(parents=True, exist_ok=True)
    dashboard_html.write_text("<html>initial</html>\n", encoding="utf-8")

    unrelated_staged = kit_repo / "unrelated_staged.txt"
    unrelated_staged.write_text("base\n", encoding="utf-8")

    _git(kit_repo, "add", "-A")
    _git(kit_repo, "commit", "-m", "Initial release baseline 1.45.0")

    # Create local plugin clone and local codex marketplace clone at 1.45.0
    plugin_clone = (
        tmp_real_home
        / "antigravity_homes"
        / "trananh"
        / ".gemini"
        / "config"
        / "plugins"
        / "d3nexus"
    )
    plugin_clone.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "clone", "-q", str(kit_repo), str(plugin_clone)],
        env=_clean_git_env(),
        check=True,
    )
    codex_clone = (
        tmp_real_home / ".codex" / ".tmp" / "marketplaces" / "danhdue-agent-tools"
    )
    codex_clone.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "clone", "-q", str(kit_repo), str(codex_clone)],
        env=_clean_git_env(),
        check=True,
    )

    # Dirty uncommitted bookkeeping edits + modified RELEASE_NOTES.md
    dirty_settings_content = '{"window.title": "dirty-user-edit"}\n'
    dirty_dashboard_content = "<html>dirty-dashboard-edit</html>\n"
    vscode_settings.write_text(dirty_settings_content, encoding="utf-8")
    dashboard_html.write_text(dirty_dashboard_content, encoding="utf-8")
    (kit_repo / "RELEASE_NOTES.md").write_text(
        "Release 1.46.0 notes\n", encoding="utf-8"
    )

    run_env = _clean_git_env(
        extra={"PATH": str(safe_bin)},
        home=tmp_home,
        real_home=tmp_real_home,
    )

    # Unknown flag must exit 2
    bad_flag = subprocess.run(
        ["bash", "scripts/release.sh", "--bogus-flag"],
        cwd=kit_repo,
        env=run_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad_flag.returncode == 2

    # Run release.sh 1.46.0 --local-only (succeeds without --allow-dirty for exempt bookkeeping paths)
    res = subprocess.run(
        ["bash", "scripts/release.sh", "1.46.0", "--local-only"],
        cwd=kit_repo,
        env=run_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"stderr={res.stderr}\nstdout={res.stdout}"
    assert "skipped git push (--local-only)" in res.stdout
    assert not push_sentinel.exists(), "git push was unexpectedly invoked!"

    # Verify all four manifests bumped to 1.46.0
    for mf in (
        "plugin.json",
        ".claude-plugin/plugin.json",
        ".codex-plugin/plugin.json",
    ):
        assert (
            json.loads((kit_repo / mf).read_text(encoding="utf-8"))["version"]
            == "1.46.0"
        )
    mp = json.loads(
        (kit_repo / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8")
    )
    assert mp["plugins"][0]["version"] == "1.46.0"

    # Verify commit subject, tags, and exact committed files
    commit_subject = _git(kit_repo, "log", "-1", "--format=%s").strip()
    assert commit_subject == "[RELEASE] Release 1.46.0"
    committed_files = set(
        _git(kit_repo, "show", "--name-only", "--format=", "HEAD").splitlines()
    )
    assert ".vscode/settings.json" not in committed_files
    assert (
        "skills/check-quota/resources/dashboard/quota_dashboard.html"
        not in committed_files
    )
    assert "unrelated_staged.txt" not in committed_files
    assert {
        "plugin.json",
        ".claude-plugin/plugin.json",
        ".claude-plugin/marketplace.json",
        ".codex-plugin/plugin.json",
        "RELEASE_NOTES.md",
    }.issubset(committed_files)

    tags = set(_git(kit_repo, "tag", "--points-at", "HEAD").splitlines())
    assert {"v1.46.0", "d3nexus--v1.46.0"}.issubset(tags)

    # Verify dirty bookkeeping files preserved verbatim
    assert vscode_settings.read_text(encoding="utf-8") == dirty_settings_content
    assert dashboard_html.read_text(encoding="utf-8") == dirty_dashboard_content
    porcelain = _git(kit_repo, "status", "--porcelain")
    assert " M .vscode/settings.json" in porcelain
    assert " M skills/check-quota/resources/dashboard/quota_dashboard.html" in porcelain

    # Verify local plugin clone and codex marketplace clone synced to 1.46.0
    cloned_plugin = json.loads(
        (plugin_clone / "plugin.json").read_text(encoding="utf-8")
    )
    assert cloned_plugin["version"] == "1.46.0"
    cloned_codex = json.loads((codex_clone / "plugin.json").read_text(encoding="utf-8"))
    assert cloned_codex["version"] == "1.46.0"

    # Stage an unrelated file and verify --allow-dirty + flag-first order keeps it staged via --only
    unrelated_staged.write_text("staged-not-for-release\n", encoding="utf-8")
    _git(kit_repo, "add", "unrelated_staged.txt")
    (kit_repo / "CHANGELOG.md").write_text(
        "# Changelog\n\n## 1.46.1 — 2026-12-16\n\n- Patch sync.\n\n"
        "## 1.46.0 — 2026-12-16\n\n- Hardened runner and release sync.\n",
        encoding="utf-8",
    )
    res_patch = subprocess.run(
        ["bash", "scripts/release.sh", "--local-only", "--allow-dirty"],
        cwd=kit_repo,
        env=run_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_patch.returncode == 0, (
        f"stderr={res_patch.stderr}\nstdout={res_patch.stdout}"
    )
    patch_committed = set(
        _git(kit_repo, "show", "--name-only", "--format=", "HEAD").splitlines()
    )
    assert "unrelated_staged.txt" not in patch_committed
    assert "M  unrelated_staged.txt" in _git(kit_repo, "status", "--porcelain")
    assert (
        json.loads((kit_repo / "plugin.json").read_text(encoding="utf-8"))["version"]
        == "1.46.1"
    )
    assert (
        json.loads((plugin_clone / "plugin.json").read_text(encoding="utf-8"))[
            "version"
        ]
        == "1.46.1"
    )
    assert not push_sentinel.exists()


def test_release_sh_aborts_on_unexempted_dirty_tree_without_allow_dirty(
    tmp_path: Path,
) -> None:
    """release.sh aborts before verify.sh on unexempted dirty/untracked files and verifies clean candidate tree under --allow-dirty."""
    tmp_home = tmp_path / "home"
    tmp_real_home = tmp_path / "real_home"
    tmp_home.mkdir()
    tmp_real_home.mkdir()
    safe_bin = _make_sanitized_bin_dir(tmp_path)

    kit_repo = tmp_path / "dirty_kit_repo"
    _init_git_repo(kit_repo, branch="main")

    (kit_repo / "plugin.json").write_text(
        json.dumps({"name": "d3nexus", "version": "1.45.0"}, indent=2) + "\n",
        encoding="utf-8",
    )
    (kit_repo / ".claude-plugin").mkdir(parents=True, exist_ok=True)
    (kit_repo / ".claude-plugin" / "plugin.json").write_text(
        json.dumps({"name": "d3nexus", "version": "1.45.0"}, indent=2) + "\n",
        encoding="utf-8",
    )
    (kit_repo / ".claude-plugin" / "marketplace.json").write_text(
        json.dumps(
            {
                "name": "danhdue-agent-tools",
                "plugins": [{"name": "d3nexus", "version": "1.45.0"}],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (kit_repo / ".codex-plugin").mkdir(parents=True, exist_ok=True)
    (kit_repo / ".codex-plugin" / "plugin.json").write_text(
        json.dumps({"name": "d3nexus", "version": "1.45.0"}, indent=2) + "\n",
        encoding="utf-8",
    )
    (kit_repo / "CHANGELOG.md").write_text(
        "# Changelog\n\n## 1.46.0 — 2026-12-16\n\n- Release guard test.\n",
        encoding="utf-8",
    )
    (kit_repo / "tracked_code.txt").write_text("committed-base\n", encoding="utf-8")
    (kit_repo / "scripts").mkdir(parents=True, exist_ok=True)
    verify_log = tmp_path / "verify_observed.log"
    verify_stub = kit_repo / "scripts" / "verify.sh"
    verify_stub.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        f"cat tracked_code.txt >> {str(verify_log)!r}\n"
        "if [ -e stray_untracked.txt ]; then\n"
        "  echo 'stray file leaked into verified tree' >&2\n"
        "  exit 1\n"
        "fi\n"
        "exit 0\n",
        encoding="utf-8",
    )
    verify_stub.chmod(0o755)
    shutil.copy2(RELEASE_SCRIPT_PATH, kit_repo / "scripts" / "release.sh")
    _git(kit_repo, "add", "-A")
    _git(kit_repo, "commit", "-m", "Initial baseline 1.45.0")

    run_env = _clean_git_env(
        extra={"PATH": str(safe_bin)},
        home=tmp_home,
        real_home=tmp_real_home,
    )

    # 1. Unexempted dirty tracked file aborts BEFORE verify.sh without --allow-dirty
    (kit_repo / "tracked_code.txt").write_text("dirty-uncommitted\n", encoding="utf-8")
    blocked_tracked = subprocess.run(
        ["bash", "scripts/release.sh", "1.46.0", "--local-only"],
        cwd=kit_repo,
        env=run_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert blocked_tracked.returncode == 1
    assert "tracked_code.txt" in blocked_tracked.stderr
    assert not verify_log.exists(), "verify.sh must not run when dirty guard rejects"
    assert (
        json.loads((kit_repo / "plugin.json").read_text(encoding="utf-8"))["version"]
        == "1.45.0"
    )

    # 2. Unexempted untracked file also aborts BEFORE verify.sh without --allow-dirty
    (kit_repo / "tracked_code.txt").write_text("committed-base\n", encoding="utf-8")
    (kit_repo / "stray_untracked.txt").write_text("stray\n", encoding="utf-8")
    blocked_untracked = subprocess.run(
        ["bash", "scripts/release.sh", "1.46.0", "--local-only"],
        cwd=kit_repo,
        env=run_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert blocked_untracked.returncode == 1
    assert "stray_untracked.txt" in blocked_untracked.stderr
    assert not verify_log.exists()

    # 3. With --allow-dirty (plus exempt .devtool/ & skill-observations/), verify.sh checks the clean candidate tree
    (kit_repo / "tracked_code.txt").write_text("dirty-uncommitted\n", encoding="utf-8")
    (kit_repo / ".devtool" / "state").mkdir(parents=True, exist_ok=True)
    (kit_repo / ".devtool" / "state" / "note.json").write_text("{}\n", encoding="utf-8")
    (kit_repo / "skill-observations").mkdir(parents=True, exist_ok=True)
    (kit_repo / "skill-observations" / "obs.md").write_text("obs\n", encoding="utf-8")

    allowed_res = subprocess.run(
        ["bash", "scripts/release.sh", "1.46.0", "--local-only", "--allow-dirty"],
        cwd=kit_repo,
        env=run_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert allowed_res.returncode == 0, (
        f"stderr={allowed_res.stderr}\nstdout={allowed_res.stdout}"
    )
    assert verify_log.is_file()
    observed = verify_log.read_text(encoding="utf-8").splitlines()
    assert observed == ["committed-base", "committed-base"]
    assert (kit_repo / "tracked_code.txt").read_text(
        encoding="utf-8"
    ) == "dirty-uncommitted\n"
    committed_files = set(
        _git(kit_repo, "show", "--name-only", "--format=", "HEAD").splitlines()
    )
    assert "tracked_code.txt" not in committed_files
    assert "stray_untracked.txt" not in committed_files
    # Temporary detached worktree must be removed cleanly
    wt_list = _git(kit_repo, "worktree", "list", "--porcelain")
    assert wt_list.count("worktree ") == 1


def test_agy_dispatch_startup_idle_floor_and_post_activity_stall(
    tmp_path: Path,
) -> None:
    """agy_dispatch._execute_launch allows cold-boot silence past idle_timeout before first output, then kills post-activity stalls."""
    ad = _load_module("agy_dispatch", AGY_DISPATCH_PATH)
    cwd = tmp_path / "launch_cwd"
    cwd.mkdir()
    holder: list[subprocess.Popen[str] | None] = [None]
    clean_env = {
        k: v
        for k, v in os.environ.items()
        if k != "D3NEXUS_IDLE_TIMEOUT_SECONDS" and k not in _AMBIENT_GIT_VARS
    }

    # Case 1: sleeps 0.45s (> 0.25s idle_timeout) before first stdout line -> cold-boot floor allows completion
    rc_ok, out_ok, err_ok = ad._execute_launch(
        [
            sys.executable,
            "-c",
            "import sys, time; time.sleep(0.45); sys.stdout.write('cold-boot-ok\\n'); sys.stdout.flush()",
        ],
        cwd=cwd,
        env=clean_env,
        stdin_text="",
        profile=None,
        via_ag_run=False,
        launcher=None,
        active_proc_holder=holder,
        timeout_seconds=5.0,
        idle_timeout_seconds=0.25,
    )
    assert rc_ok == 0, f"stderr={err_ok}"
    assert "cold-boot-ok" in out_ok
    assert holder[0] is None

    # Case 2: prints first stdout line immediately then stalls past idle_timeout -> triggers idle_stall_timeout (exit 124)
    rc_stall, out_stall, err_stall = ad._execute_launch(
        [
            sys.executable,
            "-c",
            (
                "import sys, time; sys.stdout.write('first-line\\n'); sys.stdout.flush(); "
                "time.sleep(0.6); sys.stdout.write('too-late\\n'); sys.stdout.flush()"
            ),
        ],
        cwd=cwd,
        env=clean_env,
        stdin_text="",
        profile=None,
        via_ag_run=False,
        launcher=None,
        active_proc_holder=holder,
        timeout_seconds=5.0,
        idle_timeout_seconds=0.25,
    )
    assert rc_stall == 124
    assert "first-line" in out_stall
    assert "too-late" not in out_stall
    assert "idle_stall_timeout" in err_stall
    assert holder[0] is None
