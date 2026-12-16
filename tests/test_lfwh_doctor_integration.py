"""Integration tests for `scripts/doctor.py` pre-flight health checks.

Covers BDD scenarios: LFWH-HP-04, LFWH-EC-04, LFWH-ST-03, LFWH-FR-03.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
DOCTOR_SCRIPT = SCRIPTS_DIR / "doctor.py"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

_AMBIENT_GIT_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")


def _isolated_env(tmp_path: Path) -> tuple[dict[str, str], Path]:
    home_dir = tmp_path / "home"
    real_home = tmp_path / "real_home"
    home_dir.mkdir(parents=True, exist_ok=True)
    real_home.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    env["HOME"] = str(home_dir)
    env["REAL_HOME"] = str(real_home)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    return env, real_home


def _git(
    repo: Path, env: dict[str, str], *args: str
) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"git {' '.join(args)} failed: {proc.stderr}"
    return proc


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _init_git_repo(
    tmp_path: Path,
    env: dict[str, str],
    *,
    branch: str = "main",
    name: str = "repo",
) -> Path:
    repo = tmp_path / name
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, env, "init", "-b", branch)
    _git(repo, env, "config", "user.name", "Test Engineer")
    _git(repo, env, "config", "user.email", "test@example.com")
    return repo


def _commit_all(repo: Path, env: dict[str, str], message: str = "init") -> None:
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", message)


def _create_healthy_repo(
    tmp_path: Path,
    env: dict[str, str],
    *,
    tier: str = "oss",
    max_awaiting: int = 3,
    branch: str = "main",
    name: str = "repo",
) -> Path:
    repo = _init_git_repo(tmp_path, env, branch=branch, name=name)
    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repo / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
    _write_json(
        repo / ".agents" / "config" / "charter.json",
        {
            "schema_version": 1,
            "tier": tier,
            "load_bearing_paths": ["src/**"],
            "behaviour_doc_paths": ["AGENTS.md"],
            "max_epics_awaiting_finish": max_awaiting,
        },
    )
    _write_json(
        repo / ".agents" / "quality" / "check_quality.json",
        {"schema_version": 1, "providers": ["python"]},
    )
    _write_json(
        repo / ".agents" / "quality" / "python-quality.json",
        {
            "schema_version": 1,
            "capabilities": {
                "lint": "ruff check src",
                "todo_audit": {"command": "grep -rn TODO src"},
                "test": "pytest -q",
            },
            "profiles": {"pr": ["lint", "test"]},
            "heavy_capabilities": ["test"],
        },
    )
    _commit_all(repo, env, "initial healthy repository")
    return repo


def _run_doctor_cli(
    env: dict[str, str], *args: str
) -> tuple[subprocess.CompletedProcess[str], float]:
    start = time.monotonic()
    proc = subprocess.run(
        [sys.executable, str(DOCTOR_SCRIPT), *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return proc, time.monotonic() - start


def _seed_session_store(
    real_home: Path,
    *,
    fraction_5h: float,
    reset_5h: int = 1797415200,
    reset_weekly: int = 1797847200,
    last_checked: int = 1797400000,
) -> Path:
    db_path = real_home / ".devtool" / "state" / ".session_store.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS session_store (
                profile_hash TEXT PRIMARY KEY,
                reset_5h INTEGER,
                reset_weekly INTEGER,
                fraction_5h REAL,
                last_checked INTEGER,
                is_active INTEGER
            )
            """
        )
        conn.execute("DELETE FROM session_store")
        conn.execute(
            "INSERT INTO session_store VALUES (?, ?, ?, ?, ?, ?)",
            ("profile_a", reset_5h, reset_weekly, fraction_5h, last_checked, 1),
        )
        conn.commit()
    return db_path


def test_lfwh_hp_04_doctor_passes_under_two_seconds_on_healthy_repo(
    tmp_path: Path,
) -> None:
    """[LFWH-HP-04] d3nexus doctor passes in < 2.0 s on a healthy repository."""
    import doctor

    env, real_home = _isolated_env(tmp_path)
    repo = _create_healthy_repo(tmp_path, env, tier="oss")

    # Direct Python API verification
    code, report = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert code == 0
    assert report["status"] == "ok"
    assert report["passed"] == 5
    assert report["warned"] == 0
    assert report["failed"] == 0
    assert report["tier"] == "oss"
    assert report["base"] == "main"
    assert "quota cache empty" in report["checks"]["review_and_quota"]["detail"]

    # Subprocess text mode
    text_proc, text_elapsed = _run_doctor_cli(
        env, "--repo", str(repo), "--base", "main"
    )
    assert text_proc.returncode == 0, text_proc.stderr
    assert text_elapsed < 2.0, f"text invocation took {text_elapsed:.3f}s"
    lines = [line for line in text_proc.stdout.splitlines() if line.strip()]
    for check_name in (
        "charter",
        "quality_manifests",
        "workspace_hygiene",
        "base_branch",
        "review_and_quota",
    ):
        assert any(f"[OK] {check_name}:" in line for line in lines), text_proc.stdout
    assert (
        lines[-1] == "DOCTOR: status=ok passed=5 warned=0 failed=0 tier=oss base=main"
    )

    # Subprocess JSON mode
    json_proc, json_elapsed = _run_doctor_cli(
        env, "--repo", str(repo), "--base", "main", "--json"
    )
    assert json_proc.returncode == 0, json_proc.stderr
    assert json_elapsed < 2.0, f"json invocation took {json_elapsed:.3f}s"
    payload = json.loads(json_proc.stdout)
    assert payload["status"] == "ok"
    assert payload["passed"] == 5
    assert payload["warned"] == 0
    assert payload["failed"] == 0
    assert payload["tier"] == "oss"
    assert payload["base"] == "main"
    assert (
        payload["verdict"]
        == "DOCTOR: status=ok passed=5 warned=0 failed=0 tier=oss base=main"
    )

    # Strictly read-only: repository status remains clean
    dirty = _git(repo, env, "status", "--porcelain", "-uall").stdout.strip()
    assert dirty == ""


def test_lfwh_ec_04_doctor_warns_on_absent_charter_orphan_worktree_and_done_state_ghost(
    tmp_path: Path,
) -> None:
    """[LFWH-EC-04] d3nexus doctor warns without failing on absent charter, orphan worktrees, and Done state ghosts."""
    import doctor

    env, real_home = _isolated_env(tmp_path)
    repo = _init_git_repo(tmp_path, env, branch="main")
    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "main.py").write_text("print('ok')\n", encoding="utf-8")
    _write_json(
        repo / ".agents" / "quality" / "python-quality.json",
        {"capabilities": {"lint": "ruff check src"}},
    )
    # Completed epic HLD + stale state ghost
    hld_done = repo / ".devtool" / "epic" / "old_epic" / "old_epic.md"
    hld_done.parent.mkdir(parents=True, exist_ok=True)
    hld_done.write_text("# Old Epic\n\n- **Status**: Done\n", encoding="utf-8")
    # Active epic HLD + active state file (must not trigger ghost warning)
    hld_active = repo / ".devtool" / "epic" / "active_epic" / "active_epic.md"
    hld_active.parent.mkdir(parents=True, exist_ok=True)
    hld_active.write_text(
        "# Active Epic\n\n- **Status**: In Progress\n", encoding="utf-8"
    )
    _commit_all(repo, env, "setup repo without charter")

    # Add one legitimate registered worktree and one unregistered orphan directory
    registered_wt = repo / ".worktrees" / "registered_slot"
    _git(repo, env, "worktree", "add", "-q", "-b", "slot-branch", str(registered_wt))
    orphan_wt = repo / ".worktrees" / "orphan_slot"
    orphan_wt.mkdir(parents=True, exist_ok=True)

    # Create state ghost, active state file, and *.vi.md mirror (must be ignored)
    state_dir = repo / ".devtool" / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "old_epic.md").write_text("# stale\n", encoding="utf-8")
    (state_dir / "old_epic.vi.md").write_text("# ignored mirror\n", encoding="utf-8")
    (state_dir / "active_epic.md").write_text("# active\n", encoding="utf-8")

    # Verify via CLI --json
    proc, _ = _run_doctor_cli(env, "--repo", str(repo), "--base", "main", "--json")
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["status"] == "warn"
    assert payload["tier"] == "none"
    assert payload["failed"] == 0
    assert payload["warned"] >= 2

    charter_chk = payload["checks"]["charter"]
    assert charter_chk["status"] == "warn"
    assert "charter absent" in charter_chk["detail"]

    hygiene_chk = payload["checks"]["workspace_hygiene"]
    assert hygiene_chk["status"] == "warn"
    hygiene_warnings = hygiene_chk["warnings"]
    assert any("orphan_slot" in item for item in hygiene_warnings)
    assert any("old_epic.md" in item for item in hygiene_warnings)
    assert not any("registered_slot" in item for item in hygiene_warnings)
    assert not any("active_epic.md" in item for item in hygiene_warnings)
    assert not any(".vi.md" in item for item in hygiene_warnings)

    # Confirm parity via direct Python API
    code, direct_report = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert code == 0
    assert direct_report["status"] == "warn"


def test_lfwh_st_03_doctor_base_branch_transitions_between_warn_fail_and_ok(
    tmp_path: Path,
) -> None:
    """[LFWH-ST-03] d3nexus doctor transitions base_branch from warn (oss) to fail (client-production stop) to ok (HLD Done)."""
    import doctor

    env, real_home = _isolated_env(tmp_path)
    repo = _create_healthy_repo(tmp_path, env, tier="oss", max_awaiting=1)

    # Add an unfinished Gate-4-approved epic in GATE_LEDGER.md
    epic_hld = repo / ".devtool" / "epic" / "pending_epic" / "pending_epic.md"
    epic_hld.parent.mkdir(parents=True, exist_ok=True)
    epic_hld.write_text(
        "# Pending Epic\n\n- **Status**: In Progress\n", encoding="utf-8"
    )
    ledger = repo / ".devtool" / "GATE_LEDGER.md"
    ledger.write_text(
        "# Gate Ledger\n\n"
        "| Timestamp | Epic | Gate | Commit | Approved | Profile | Status |\n"
        "|---|---|---|---|---|---|---|\n"
        "| 2026-12-16T10:00:00Z | pending_epic | 4 | abcdef1 | Gate 4 passed | dev | APPROVED |\n",
        encoding="utf-8",
    )
    _commit_all(repo, env, "add awaiting epic under oss tier")

    # On oss tier, back-pressure emits warn (exit 0)
    warn_code, warn_report = doctor.run_doctor(
        repo, base_ref="main", real_home=real_home
    )
    assert warn_code == 0
    assert warn_report["status"] == "warn"
    assert warn_report["checks"]["base_branch"]["status"] == "warn"
    assert "back-pressure" in warn_report["checks"]["base_branch"]["detail"].lower()

    # Transition charter tier to client-production (back-pressure stop -> fail, exit 1)
    _write_json(
        repo / ".agents" / "config" / "charter.json",
        {
            "schema_version": 1,
            "tier": "client-production",
            "load_bearing_paths": ["src/**"],
            "behaviour_doc_paths": ["AGENTS.md"],
            "max_epics_awaiting_finish": 1,
        },
    )
    _commit_all(repo, env, "switch tier to client-production")

    fail_proc, _ = _run_doctor_cli(env, "--repo", str(repo), "--base", "main")
    assert fail_proc.returncode == 1
    assert "[FAIL] base_branch:" in fail_proc.stdout
    assert "back-pressure stop" in fail_proc.stdout.lower()
    assert "DOCTOR: status=fail" in fail_proc.stdout
    assert "tier=client-production" in fail_proc.stdout

    # Transition awaiting epic's HLD Status to Done -> recovers to ok (exit 0)
    epic_hld.write_text("# Pending Epic\n\n- **Status**: Done\n", encoding="utf-8")
    _commit_all(repo, env, "mark pending_epic HLD Done")

    ok_proc, _ = _run_doctor_cli(env, "--repo", str(repo), "--base", "main")
    assert ok_proc.returncode == 0, ok_proc.stdout + ok_proc.stderr
    assert "[OK] base_branch:" in ok_proc.stdout
    assert (
        "DOCTOR: status=ok passed=5 warned=0 failed=0 tier=client-production base=main"
        in ok_proc.stdout
    )


def test_lfwh_fr_03_doctor_fails_on_placeholder_or_malformed_quality_manifest_and_zero_cross_family(
    tmp_path: Path,
) -> None:
    """[LFWH-FR-03] d3nexus doctor exits 1 on placeholder/malformed quality manifests or 0 cross-family providers on load-bearing repos."""
    import doctor

    env, real_home = _isolated_env(tmp_path)
    repo = _create_healthy_repo(tmp_path, env, tier="client-production")

    # Taint python-quality.json with TODO placeholder and set provider_priority to same-family only ('agy' -> google)
    _write_json(
        repo / ".agents" / "quality" / "python-quality.json",
        {
            "capabilities": {
                "lint": "TODO: configure linter",
                "test": "pytest -q",
            },
            "profiles": {"pr": ["lint", "test"]},
        },
    )
    _write_json(
        repo / ".agents" / "config" / "personas.json",
        {
            "schema_version": 1,
            "review": {"provider_priority": ["agy"]},
        },
    )
    _commit_all(repo, env, "introduce placeholder manifest and same-family priority")

    proc, _ = _run_doctor_cli(env, "--repo", str(repo), "--base", "main")
    assert proc.returncode == 1
    assert "[FAIL] quality_manifests:" in proc.stdout
    assert "python-quality.json" in proc.stdout
    assert "TODO" in proc.stdout
    assert "[FAIL] review_and_quota:" in proc.stdout
    assert "DOCTOR: status=fail" in proc.stdout

    # Angle-bracket placeholder in profiles + invalid heavy_capabilities
    _write_json(
        repo / ".agents" / "quality" / "python-quality.json",
        {
            "capabilities": {"lint": "ruff check <TARGET_DIR>"},
            "profiles": {"pr": ["TBD"]},
            "heavy_capabilities": [""],
        },
    )
    code, report = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert code == 1
    qm_errors = report["checks"]["quality_manifests"]["errors"]
    assert any("<TARGET_DIR>" in err for err in qm_errors)
    assert any("TBD" in err for err in qm_errors)
    assert any("heavy_capabilities" in err for err in qm_errors)

    # Malformed JSON manifest + invalid check_quality.json
    (repo / ".agents" / "quality" / "python-quality.json").write_text(
        "{not valid json", encoding="utf-8"
    )
    _write_json(
        repo / ".agents" / "quality" / "check_quality.json",
        {"schema_version": 1, "providers": "not-a-list"},
    )
    _write_json(repo / ".agents" / "quality" / "list-root.json", ["bad"])
    _write_json(repo / ".agents" / "quality" / "missing-keys.json", {"version": 1})
    _write_json(
        repo / ".agents" / "quality" / "bad-types.json",
        {"capabilities": ["not-a-dict"], "profiles": ["not-a-dict"]},
    )
    code, report = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert code == 1
    qm_errors = report["checks"]["quality_manifests"]["errors"]
    assert any("python-quality.json" in err for err in qm_errors)
    assert any("check_quality.json" in err for err in qm_errors)
    assert any("list-root.json" in err for err in qm_errors)
    assert any("missing-keys.json" in err for err in qm_errors)
    assert any("bad-types.json" in err and "capabilities" in err for err in qm_errors)
    assert any("bad-types.json" in err and "profiles" in err for err in qm_errors)

    # Missing .agents/quality directory -> warn
    for manifest in (repo / ".agents" / "quality").glob("*.json"):
        manifest.unlink()
    code, report = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert report["checks"]["quality_manifests"]["status"] == "warn"
    (repo / ".agents" / "quality").rmdir()
    code, report = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert report["checks"]["quality_manifests"]["status"] == "warn"

    # Without load_bearing_paths, 0 cross-family providers emits warn (not fail)
    _write_json(
        repo / ".agents" / "config" / "charter.json",
        {
            "schema_version": 1,
            "tier": "oss",
            "load_bearing_paths": [],
            "behaviour_doc_paths": ["AGENTS.md"],
        },
    )
    code, report = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert report["checks"]["review_and_quota"]["status"] == "warn"

    # Invalid personas.json -> PersonaConfigError -> fail
    (repo / ".agents" / "config" / "personas.json").write_text(
        "{bad json", encoding="utf-8"
    )
    code, report = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert code == 1
    assert report["checks"]["review_and_quota"]["status"] == "fail"


def test_doctor_charter_invalid_and_unmatched_glob_branches(tmp_path: Path) -> None:
    """Verify Check 1 handles CharterError (tier=invalid) and unmatched tracked globs (warn)."""
    import doctor

    env, real_home = _isolated_env(tmp_path)
    repo = _create_healthy_repo(tmp_path, env, tier="oss")

    # Unmatched glob in load_bearing_paths and behaviour_doc_paths -> warn
    _write_json(
        repo / ".agents" / "config" / "charter.json",
        {
            "schema_version": 1,
            "tier": "oss",
            "load_bearing_paths": ["src/**", "does_not_exist/**"],
            "behaviour_doc_paths": ["AGENTS.md", "missing_docs/*.md"],
        },
    )
    _commit_all(repo, env, "add unmatched globs")
    code, report = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert code == 0
    assert report["checks"]["charter"]["status"] == "warn"
    assert any(
        "does_not_exist/**" in w for w in report["checks"]["charter"]["warnings"]
    )
    assert any(
        "missing_docs/*.md" in w for w in report["checks"]["charter"]["warnings"]
    )

    # Corrupt charter -> fail and tier=invalid
    (repo / ".agents" / "config" / "charter.json").write_text(
        '{"schema_version": 99, "tier": "unknown"}', encoding="utf-8"
    )
    code, report = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert code == 1
    assert report["tier"] == "invalid"
    assert report["checks"]["charter"]["status"] == "fail"
    assert "tier=invalid" in report["verdict"]


def test_doctor_base_branch_auto_detect_dirty_and_bookkeeping_exemptions(
    tmp_path: Path,
) -> None:
    """Verify base ref auto-detection (develop -> main -> HEAD), unresolved ref fail, and dirty-tree exemptions."""
    import doctor

    env, real_home = _isolated_env(tmp_path)

    # 1. Auto-detect main, then develop when refs/heads/develop exists
    repo = _create_healthy_repo(tmp_path, env, tier="oss", branch="main")
    code, report = doctor.run_doctor(repo, real_home=real_home)
    assert code == 0
    assert report["base"] == "main"

    _git(repo, env, "branch", "develop")
    code, report = doctor.run_doctor(repo, real_home=real_home)
    assert code == 0
    assert report["base"] == "develop"

    # 2. Auto-detect falls back to HEAD when neither develop nor main exists
    feature_repo = _create_healthy_repo(
        tmp_path, env, tier="oss", branch="feature-only", name="feature_repo"
    )
    code, report = doctor.run_doctor(feature_repo, real_home=real_home)
    assert code == 0
    assert report["base"] == "HEAD"

    # 3. Unresolved explicit base ref -> fail
    code, report = doctor.run_doctor(
        repo, base_ref="nonexistent-branch", real_home=real_home
    )
    assert code == 1
    assert report["checks"]["base_branch"]["status"] == "fail"

    # 4. Bookkeeping paths & title-only .vscode/settings.json are ignored
    (repo / ".devtool" / "state").mkdir(parents=True, exist_ok=True)
    (repo / ".devtool" / "state" / "note.txt").write_text("v1\n", encoding="utf-8")
    (repo / ".vscode").mkdir(parents=True, exist_ok=True)
    _write_json(
        repo / ".vscode" / "settings.json",
        {"editor.tabSize": 4, "window.title": "old"},
    )
    _commit_all(repo, env, "track bookkeeping and vscode settings")

    (repo / ".devtool" / "state" / "note.txt").write_text("v2\n", encoding="utf-8")
    _write_json(
        repo / ".vscode" / "settings.json",
        {"editor.tabSize": 4, "window.title": "new title"},
    )
    code, report = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert code == 0
    assert report["checks"]["base_branch"]["status"] == "ok"

    # 5. Non-title .vscode/settings.json edit and tracked source edit trigger warn
    _write_json(
        repo / ".vscode" / "settings.json",
        {"editor.tabSize": 2, "window.title": "new title"},
    )
    (repo / "src" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    code, report = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert code == 0
    assert report["checks"]["base_branch"]["status"] == "warn"
    dirty_files = report["checks"]["base_branch"]["data"]["dirty_files"]
    assert "src/app.py" in dirty_files
    assert ".vscode/settings.json" in dirty_files


def test_doctor_cached_quota_healthy_low_and_live_quota_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify Check 5 cached quota healthy/low thresholds and opt-in --live-quota delegation."""
    import dev_config
    import doctor

    env, real_home = _isolated_env(tmp_path)
    repo = _create_healthy_repo(tmp_path, env, tier="oss")

    # Healthy cached quota (>= 0.10) -> ok with reset summary
    _seed_session_store(real_home, fraction_5h=0.85)
    code, report = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert code == 0
    rq = report["checks"]["review_and_quota"]
    assert rq["status"] == "ok"
    assert "85%" in rq["detail"]
    assert rq["data"]["quota_snapshot"]["max_fraction_5h"] == 0.85

    # Low cached quota (< 0.10) -> warn (exit 0)
    _seed_session_store(real_home, fraction_5h=0.05)
    code, report = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert code == 0
    rq = report["checks"]["review_and_quota"]
    assert rq["status"] == "warn"
    assert any("cached quota low" in w for w in rq["warnings"])

    # Opt-in --live-quota delegates to dev_config.cmd_quota_check (sufficient -> ok)
    def _fake_live_ok(
        project_root: Path,
        *,
        json_output: bool = False,
        real_home: Path | None = None,
        **_kwargs: Any,
    ) -> int:
        _ = (project_root, real_home)
        if json_output:
            print(
                json.dumps(
                    {
                        "sufficient": True,
                        "personas": [
                            {
                                "persona": "programmer",
                                "cli": "agy",
                                "sufficient": True,
                                "quota_line": "5H=90.0%",
                                "resets": {"5h": "2026-12-16T20:00:00Z"},
                            }
                        ],
                    }
                )
            )
        return 0

    monkeypatch.setattr(dev_config, "cmd_quota_check", _fake_live_ok)
    code, report = doctor.run_doctor(
        repo, base_ref="main", live_quota=True, real_home=real_home
    )
    assert code == 0
    assert report["checks"]["review_and_quota"]["status"] == "ok"
    assert report["checks"]["review_and_quota"]["data"]["quota_mode"] == "live"

    # Opt-in --live-quota insufficient -> warn
    def _fake_live_low(
        project_root: Path,
        *,
        json_output: bool = False,
        real_home: Path | None = None,
        **_kwargs: Any,
    ) -> int:
        _ = (project_root, real_home)
        if json_output:
            print(
                json.dumps(
                    {
                        "sufficient": False,
                        "personas": [
                            {
                                "persona": "programmer",
                                "cli": "agy",
                                "sufficient": False,
                                "quota_line": "5H=4.0%",
                                "resets": {},
                            }
                        ],
                    }
                )
            )
        return 2

    monkeypatch.setattr(dev_config, "cmd_quota_check", _fake_live_low)
    code, report = doctor.run_doctor(
        repo, base_ref="main", live_quota=True, real_home=real_home
    )
    assert code == 0
    assert report["checks"]["review_and_quota"]["status"] == "warn"

    # Opt-in --live-quota probe exception -> warn (does not crash)
    def _fake_live_boom(
        project_root: Path,
        *,
        json_output: bool = False,
        real_home: Path | None = None,
        **_kwargs: Any,
    ) -> int:
        _ = (project_root, json_output, real_home)
        raise RuntimeError("offline sandbox")

    monkeypatch.setattr(dev_config, "cmd_quota_check", _fake_live_boom)
    code, report = doctor.run_doctor(
        repo, base_ref="main", live_quota=True, real_home=real_home
    )
    assert code == 0
    assert report["checks"]["review_and_quota"]["status"] == "warn"
    assert any(
        "live quota probe failed" in w
        for w in report["checks"]["review_and_quota"]["warnings"]
    )


def test_doctor_cli_rejects_invalid_flags_with_exit_2_without_traceback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify empty --base and missing --repo exit 2 with concise stderr error and no tracebacks."""
    import doctor

    env, real_home = _isolated_env(tmp_path)
    repo = _create_healthy_repo(tmp_path, env, tier="oss")

    empty_base_proc, _ = _run_doctor_cli(env, "--repo", str(tmp_path), "--base", "")
    assert empty_base_proc.returncode == 2
    assert "error:" in empty_base_proc.stderr.lower()
    assert "Traceback" not in empty_base_proc.stderr

    missing_repo = tmp_path / "does_not_exist_repo"
    missing_proc, _ = _run_doctor_cli(env, "--repo", str(missing_repo))
    assert missing_proc.returncode == 2
    assert "error:" in missing_proc.stderr.lower()
    assert "Traceback" not in missing_proc.stderr

    # In-process main() validation and text/json rendering coverage
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("REAL_HOME", str(real_home))
    assert doctor.main(["--repo", "", "--base", "main"]) == 2
    assert doctor.main(["--repo", str(missing_repo)]) == 2
    assert doctor.main(["--repo", str(tmp_path), "--base", "   "]) == 2
    with pytest.raises(ValueError, match="does not exist"):
        doctor.run_doctor(missing_repo, real_home=real_home)
    with pytest.raises(ValueError, match="non-empty git ref"):
        doctor.run_doctor(repo, base_ref=" ", real_home=real_home)

    capsys.readouterr()
    assert doctor.main(["--repo", str(repo), "--base", "main"]) == 0
    out_text = capsys.readouterr().out
    assert "DOCTOR: status=ok passed=5 warned=0 failed=0 tier=oss base=main" in out_text

    assert doctor.main(["--repo", str(repo), "--base", "main", "--json"]) == 0
    out_json = json.loads(capsys.readouterr().out)
    assert out_json["status"] == "ok"
    sample = doctor.CheckResult(name="charter", status="ok", detail="healthy")
    assert sample.text_line() == "[OK] charter: healthy"


def test_doctor_auxiliary_quality_files_argv_placeholders_and_worktree_symlinks(
    tmp_path: Path,
) -> None:
    """Verify auxiliary quality manifests, argv placeholder scanning, and .worktrees symlink/git-error safety."""
    import doctor

    env, real_home = _isolated_env(tmp_path)
    repo = _create_healthy_repo(tmp_path, env, tier="oss")

    # 1. Valid auxiliary files + argv list containing non-leading 'TODO' pass cleanly
    _write_json(
        repo / ".agents" / "quality" / "standards_catalog.json",
        {"schema_version": 1, "standards": [{"id": "STD-01", "title": "Clean Code"}]},
    )
    _write_json(
        repo / ".agents" / "quality" / "coverage_floors.json",
        {"schema_version": 1, "floors": {"scripts": 90.0}},
    )
    _write_json(
        repo / ".agents" / "quality" / "semver-baseline.json",
        {"version": "1.0.0"},
    )
    _write_json(
        repo / ".agents" / "quality" / "relocation_shims.json",
        {"shims": {}},
    )
    _write_json(
        repo / ".agents" / "quality" / "python-quality.json",
        {
            "schema_version": 1,
            "capabilities": {
                "lint": ["ruff", "check", "src"],
                "todo_audit": ["grep", "-rn", "TODO", "src"],
            },
            "profiles": {"pr": ["lint", "todo_audit"]},
        },
    )
    _commit_all(repo, env, "add auxiliary manifests and argv capability")
    # Protected .worktrees/<hub> symlink pointing to external repo directory
    hub_dir = tmp_path / "external_hub"
    hub_dir.mkdir(parents=True, exist_ok=True)
    worktrees_dir = repo / ".worktrees"
    worktrees_dir.mkdir(parents=True, exist_ok=True)
    (worktrees_dir / "D3Nexus").symlink_to(hub_dir)

    code, report = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert code == 0
    assert report["checks"]["quality_manifests"]["status"] == "ok"
    assert report["checks"]["workspace_hygiene"]["status"] == "ok"
    assert report["checks"]["workspace_hygiene"]["data"]["orphan_worktrees"] == []

    # 2. Argv index 0 leading placeholder and angle-bracket token at any index still fail
    _write_json(
        repo / ".agents" / "quality" / "python-quality.json",
        {
            "capabilities": {
                "bad_leading": ["TODO", "configure"],
                "bad_angle": ["ruff", "check", "<TARGET_DIR>"],
            },
            "profiles": {"pr": ["bad_leading", "TBD"]},
        },
    )
    code, report = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert code == 1
    qm_errors = report["checks"]["quality_manifests"]["errors"]
    assert any("bad_leading[0]" in err and "TODO" in err for err in qm_errors)
    assert any("bad_angle[2]" in err and "<TARGET_DIR>" in err for err in qm_errors)
    assert any("profiles.pr[1]" in err and "TBD" in err for err in qm_errors)

    # 3. Auxiliary-only .agents/quality/ (zero check_quality.json or provider manifests) -> warn
    (repo / ".agents" / "quality" / "check_quality.json").unlink()
    (repo / ".agents" / "quality" / "python-quality.json").unlink()
    code, report = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert code == 0
    assert report["checks"]["quality_manifests"]["status"] == "warn"
    assert "auxiliary" in report["checks"]["quality_manifests"]["detail"].lower()

    # 4. Malformed standards_catalog.json, non-object coverage_floors.json, and unknown JSON fail
    _write_json(
        repo / ".agents" / "quality" / "standards_catalog.json",
        {"schema_version": 1, "standards": "not-a-list"},
    )
    _write_json(
        repo / ".agents" / "quality" / "coverage_floors.json",
        ["not-an-object"],
    )
    _write_json(
        repo / ".agents" / "quality" / "unknown.json",
        {"schema_version": 1},
    )
    code, report = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert code == 1
    qm_errors = report["checks"]["quality_manifests"]["errors"]
    assert any("standards_catalog.json" in err for err in qm_errors)
    assert any("coverage_floors.json" in err for err in qm_errors)
    assert any("unknown.json" in err for err in qm_errors)

    # 5. Non-git directory -> _registered_worktrees returns None and skips orphan diffing
    non_git = tmp_path / "not_a_git_repo"
    (non_git / ".worktrees" / "some_dir").mkdir(parents=True, exist_ok=True)
    assert doctor._registered_worktrees(non_git) is None
    hygiene = doctor._check_workspace_hygiene(non_git)
    assert hygiene.status == "ok"
    assert hygiene.data["orphan_worktrees"] == []


def test_doctor_leading_placeholder_boundary_and_dirty_checkout_wording(
    tmp_path: Path,
) -> None:
    """doctor.py accepts hyphenated commands like todo-cli check while rejecting placeholders, and labels dirty checkout accurately."""
    import doctor

    env, real_home = _isolated_env(tmp_path)
    repo = _create_healthy_repo(tmp_path, env, tier="oss")

    # Hyphenated command starting with 'todo-cli' must NOT false-fail quality_manifests
    _write_json(
        repo / ".agents" / "quality" / "python-quality.json",
        {
            "schema_version": 1,
            "capabilities": {
                "todo_str": "todo-cli check",
                "todo_argv": ["todo-cli", "check"],
            },
            "profiles": {"pr": ["todo_str", "todo_argv"]},
        },
    )
    _commit_all(repo, env, "add todo-cli capability")

    code, report = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert code == 0
    assert report["checks"]["quality_manifests"]["status"] == "ok"

    # Real placeholders still fail
    _write_json(
        repo / ".agents" / "quality" / "python-quality.json",
        {
            "capabilities": {
                "a": "TODO",
                "b": "TODO: configure",
                "c": "TBD",
                "d": "CHANGEME",
            },
            "profiles": {"pr": ["a", "b", "c", "d"]},
        },
    )
    code_bad, report_bad = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert code_bad == 1
    qm_errors = report_bad["checks"]["quality_manifests"]["errors"]
    assert len(qm_errors) == 4
    assert any("capabilities.a" in e for e in qm_errors)
    assert any("capabilities.b" in e for e in qm_errors)
    assert any("capabilities.c" in e for e in qm_errors)
    assert any("capabilities.d" in e for e in qm_errors)

    # Restore valid manifest and verify truthful dirty-checkout wording on base vs feature branch
    _git(repo, env, "checkout", "--", ".agents/quality/python-quality.json")
    (repo / "src" / "app.py").write_text("VALUE = 99\n", encoding="utf-8")
    _, base_dirty_report = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert base_dirty_report["checks"]["base_branch"]["status"] == "warn"
    assert (
        "dirty tracked files on base checkout: src/app.py"
        in base_dirty_report["checks"]["base_branch"]["detail"]
    )

    _git(repo, env, "checkout", "--", "src/app.py")
    _git(repo, env, "checkout", "-b", "epic/feature_branch")
    (repo / "src" / "feature.py").write_text("FEAT = 1\n", encoding="utf-8")
    _commit_all(repo, env, "commit on feature branch")
    (repo / "src" / "app.py").write_text("VALUE = 100\n", encoding="utf-8")
    _, feat_dirty_report = doctor.run_doctor(repo, base_ref="main", real_home=real_home)
    assert feat_dirty_report["checks"]["base_branch"]["status"] == "warn"
    assert (
        "dirty tracked files in current checkout: src/app.py"
        in feat_dirty_report["checks"]["base_branch"]["detail"]
    )
