#!/usr/bin/env python3
"""Integration and unit TDD suite for Full Auto Mode lifecycle hooks.

Covers BDD scenarios:
- FAM-HP-02
- FAM-ST-02
- FAM-FR-02
- FAM-EC-02 (CLI Stage 1 wildcard pre/post bind-epic gate validation)
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from types import ModuleType
from types import SimpleNamespace
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
BIN_D3NEXUS = REPO_ROOT / "bin" / "d3nexus"
RESUME_SCRIPT = SCRIPTS_DIR / "resume_context.py"
SYNC_TASK_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "dev-implementation"
    / "resources"
    / "scripts"
    / "sync_task_status.py"
)


def _load_module(name: str, path: Path) -> Any:
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(str(existing.__file__)).resolve() == path.resolve():
            return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod: ModuleType = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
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


def _init_git_repo(repo: Path, branch: str = "main") -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", branch)
    _git(repo, "config", "user.email", "fam-hooks-test@example.com")
    _git(repo, "config", "user.name", "FAM Hooks Test")
    (repo / ".gitignore").write_text(
        ".devtool/state/\n.devtool/logs/\nbuild/\n",
        encoding="utf-8",
    )
    (repo / "README.md").write_text("# Demo Repo\n", encoding="utf-8")
    _git(repo, "add", ".gitignore", "README.md")
    _git(repo, "commit", "-q", "-m", "Initial commit")
    (repo / ".devtool").mkdir(exist_ok=True)


def _run_d3nexus(
    cwd: Path,
    *args: str,
    stdin_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(BIN_D3NEXUS), *args],
        cwd=cwd,
        input=stdin_text,
        capture_output=True,
        text=True,
        check=False,
    )


def _run_resume(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(RESUME_SCRIPT), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def _run_sync(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SYNC_TASK_SCRIPT), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def _write_task_file(
    path: Path,
    *,
    task_id: str,
    epic_slug: str,
    status: str = "done",
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f'---\nid: "{task_id}"\nepic: "{epic_slug}"\nstatus: "{status}"\n---\n\n'
        f"# {task_id}\n",
        encoding="utf-8",
    )


def _write_gate4_receipt(
    wt_root: Path,
    *,
    repository_sha: str,
    status: str = "PASS",
    profile: str = "epic",
    gate4_complete: bool = True,
) -> Path:
    receipt_path = wt_root / "build" / "quality" / "gate4_receipt.json"
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "status": status,
        "profile": profile,
        "repository_sha": repository_sha,
        "verified_code_sha": repository_sha,
        "gate4_complete": gate4_complete,
    }
    receipt_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return receipt_path


def _setup_stacked_epics_fixture(
    repo: Path,
    *,
    prereq_status: str = "In Progress",
    root_task_status: str = "done",
    wt_task_status: str = "done",
    wt_dir_name: str = "playlist_core",
    create_worktree: bool = True,
    write_receipt: bool = True,
    receipt_profile: str = "epic",
    receipt_status: str = "PASS",
    receipt_complete: bool = True,
) -> tuple[Path, str]:
    """Create `playlist_core` + dependent `album_playback` and optional linked worktree."""
    _init_git_repo(repo)

    prereq_dir = repo / ".devtool" / "epic" / "playlist_core"
    prereq_dir.mkdir(parents=True, exist_ok=True)
    (prereq_dir / "playlist_core.md").write_text(
        "# Playlist Core HLD\n\n"
        "- **Epic**: `playlist-core`\n"
        f"- **Status**: {prereq_status}\n"
        "- **Depends on epic**: none\n",
        encoding="utf-8",
    )
    (prereq_dir / "2026-12-08-playlist-core-design.md").write_text(
        "# Playlist Core Spec\n\nApproved specification.\n",
        encoding="utf-8",
    )
    _write_task_file(
        prereq_dir / "task_01_playlist_core.md",
        task_id="task_01_playlist_core",
        epic_slug="playlist-core",
        status=root_task_status,
    )

    child_dir = repo / ".devtool" / "epic" / "album_playback"
    child_dir.mkdir(parents=True, exist_ok=True)
    (child_dir / "album_playback.md").write_text(
        "# Album Playback HLD\n\n"
        "- **Epic**: `album-playback`\n"
        "- **Status**: Packaged\n"
        "- **Depends on epic**: playlist_core\n",
        encoding="utf-8",
    )
    _write_task_file(
        child_dir / "task_01_album_playback.md",
        task_id="task_01_album_playback",
        epic_slug="album-playback",
        status="todo",
    )

    _git(repo, "add", ".devtool/epic")
    _git(repo, "commit", "-q", "-m", "Add stacked epic HLDs and tasks")

    wt_path = repo / ".worktrees" / wt_dir_name
    wt_head = ""
    if create_worktree:
        _git(repo, "worktree", "add", "-q", str(wt_path), "-b", "epic/playlist-core")
        _write_task_file(
            wt_path
            / ".devtool"
            / "epic"
            / "playlist_core"
            / "task_01_playlist_core.md",
            task_id="task_01_playlist_core",
            epic_slug="playlist-core",
            status=wt_task_status,
        )
        (wt_path / "playlist_impl.py").write_text(
            "def play() -> str:\n    return 'ok'\n",
            encoding="utf-8",
        )
        _git(wt_path, "add", ".")
        _git(wt_path, "commit", "-q", "-m", "[PLAYLIST_CORE] Implement playlist core")
        wt_head = _git(wt_path, "rev-parse", "HEAD")
        if write_receipt:
            _write_gate4_receipt(
                wt_path,
                repository_sha=wt_head,
                status=receipt_status,
                profile=receipt_profile,
                gate4_complete=receipt_complete,
            )

    return wt_path, wt_head


def _valid_decision_payload() -> dict[str, Any]:
    return {
        "stage": "cross_model_review",
        "round": 1,
        "trigger": "DEBATABLE_TRADEOFF",
        "reported_location": "src/playlist/queue.py:44",
        "symbol": "reorder_queue",
        "category": "RUNTIME_SAFETY",
        "decided_by_persona": "ai_architect_reviewer",
        "decided_by_model": "claude-opus-4-6",
        "options": [
            {
                "id": "A",
                "summary": "Mutate queue list in-place",
                "tradeoffs": "Minimal diff, risks aliasing bug",
            },
            {
                "id": "B",
                "summary": "Return immutable reordered copy",
                "tradeoffs": "Preserves Tier-1 ordering invariant cleanly",
            },
        ],
        "selected_option": "B",
        "rationale": "Preserves Tier-1 queue ordering invariant without aliasing side effects.",
    }


def _write_design_pass_record(repo: Path, epic_dir: str) -> None:
    """Record a no-objection design pass for the fixture as it stands, so a Gate 2 stamp --by full-auto finds an outcome."""
    critic = _load_module(
        "critic_review",
        REPO_ROOT
        / "skills"
        / "dev-implementation"
        / "resources"
        / "scripts"
        / "critic_review.py",
    )
    reply = {
        "candidate_sha": "0" * 40,
        "position": "no-objection",
        "strongest_objection": "none",
        "assumptions_introduced": [],
        "maintainability_cost": "none",
        "simpler_alternative": "none",
        "would_a_stranger_understand": "yes",
        "stranger_missing": "",
    }
    record = critic.build_record(
        reply,
        target="design",
        bound_sha=critic.design_fingerprint(repo, epic_dir),
        head_sha="0" * 40,
        candidate=SimpleNamespace(
            provider="codex", model_id="gpt-5-5", family="openai"
        ),
        profile="default",
        design_models=[],
        design_family=[],
        design_model_source="binding",
    )
    record_path = repo / ".devtool" / "epic" / epic_dir / "critic_design.json"
    record_path.write_text(json.dumps(record) + "\n", encoding="utf-8")


class TestFamLifecycleHooks_Integration:
    """[Tier C - Integration] Subcutaneous CLI and worktree tests for Full Auto lifecycle hooks."""

    def test_fam_hp_02_armed_gate_stamping_heartbeat_prefix_and_stacked_prereq(
        self,
        tmp_path: Path,
    ) -> None:
        """[FAM-HP-02] [Tier C - Integration] Armed lifecycle stamps Gate 1 and Gate 2 with --by full-auto, prefixes heartbeats, and unlocks Gate-4-certified stacked prerequisites."""
        repo = tmp_path / "repo"
        _setup_stacked_epics_fixture(repo)

        arm_res = _run_d3nexus(
            repo,
            "full-auto",
            "on",
            "--epics",
            "playlist-core,album-playback",
            "--base",
            "main",
            "--for",
            "12",
        )
        assert arm_res.returncode == 0, arm_res.stderr

        # 1. Stamp Gate 1 and Gate 2 with --by full-auto
        g1_res = _run_resume(
            repo,
            "--gate",
            "1",
            "--epic",
            "playlist-core",
            "--by",
            "full-auto",
            "--approved",
            "[FULL-AUTO] Spec verified",
        )
        assert g1_res.returncode == 0, g1_res.stderr

        _write_design_pass_record(repo, "playlist_core")
        g2_res = _run_resume(
            repo,
            "--gate",
            "2",
            "--epic",
            "playlist-core",
            "--by",
            "full-auto",
            "--approved",
            "[FULL-AUTO] HLD and tasks verified",
        )
        assert g2_res.returncode == 0, g2_res.stderr

        gate_md = (repo / ".devtool" / "GATE_LEDGER.md").read_text(encoding="utf-8")
        assert "playlist-core" in gate_md
        assert "full-auto" in gate_md
        assert "[FULL-AUTO] Spec verified" in gate_md
        assert "[FULL-AUTO] HLD and tasks verified" in gate_md

        # 2. Record state and verify [FULL-AUTO] heartbeat prefix (no double-prefix)
        st_res = _run_resume(
            repo,
            "--state",
            "--epic",
            "playlist-core",
            "--status",
            "Implementing Wave 1",
        )
        assert st_res.returncode == 0, st_res.stderr

        hb_file = repo / ".devtool" / "state" / "playlist-core.heartbeat.json"
        assert hb_file.is_file()
        hb = json.loads(hb_file.read_text(encoding="utf-8"))
        assert hb["stage"] == "[FULL-AUTO] Implementing Wave 1"

        st_idempotent = _run_resume(
            repo,
            "--state",
            "--epic",
            "playlist-core",
            "--status",
            "[FULL-AUTO] Implementing Wave 1",
        )
        assert st_idempotent.returncode == 0, st_idempotent.stderr
        hb_after = json.loads(hb_file.read_text(encoding="utf-8"))
        assert hb_after["stage"] == "[FULL-AUTO] Implementing Wave 1"

        # 3. Verify stacked prerequisite unlocks via --allow-gate4-worktree
        prereq_res = _run_sync(
            repo,
            "check-prereqs",
            "album_playback",
            "--allow-gate4-worktree",
        )
        assert prereq_res.returncode == 0, prereq_res.stderr
        assert "0 unfinished prerequisites" in prereq_res.stdout

    def test_fam_st_02_manual_off_disarms_immediately_and_preserves_decision_ledger(
        self,
        tmp_path: Path,
    ) -> None:
        """[FAM-ST-02] [Tier C - Integration] Manual /full-auto-off disarms mid-run immediately while preserving recorded Decision Ledgers for audit."""
        repo = tmp_path / "repo"
        _init_git_repo(repo)

        arm_res = _run_d3nexus(
            repo, "full-auto", "on", "--epics", "playlist-core", "--base", "main"
        )
        assert arm_res.returncode == 0, arm_res.stderr

        log_res = _run_d3nexus(
            repo,
            "full-auto",
            "log-decision",
            "--epic",
            "playlist-core",
            stdin_text=json.dumps(_valid_decision_payload()),
        )
        assert log_res.returncode == 0, log_res.stderr
        logged = json.loads(log_res.stdout)
        assert logged["decision_id"] == "FAD-01"

        off_res = _run_d3nexus(
            repo,
            "full-auto",
            "off",
            "--reason",
            "Operator requested interactive review",
        )
        assert off_res.returncode == 0, off_res.stderr

        status_res = _run_d3nexus(repo, "full-auto", "status", "--json")
        assert status_res.returncode == 0, status_res.stderr
        status_obj = json.loads(status_res.stdout)
        assert status_obj["armed"] is False
        assert status_obj["disarmed_reason"] == "Operator requested interactive review"

        g2_res = _run_resume(
            repo,
            "--gate",
            "2",
            "--epic",
            "playlist-core",
            "--by",
            "full-auto",
            "--approved",
            "[FULL-AUTO] Gate 2 verified",
        )
        assert g2_res.returncode == 2
        assert not (repo / ".devtool" / "GATE_LEDGER.md").exists()

        ledger_path = (
            repo / ".devtool" / "state" / "full_auto_decisions.playlist-core.jsonl"
        )
        assert ledger_path.is_file()
        records = [
            json.loads(line)
            for line in ledger_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert len(records) == 1
        assert records[0]["decision_id"] == "FAD-01"
        assert "Tier-1 queue ordering invariant" in records[0]["rationale"]

    def test_fam_fr_02_stacked_check_prereqs_requires_certification_and_fails_closed(
        self,
        tmp_path: Path,
    ) -> None:
        """[FAM-FR-02] [Tier C - Integration] Stacked check-prereqs --allow-gate4-worktree requires certification even when inherited tasks are done and fails closed on missing, pr-only, or stale receipts."""
        repo = tmp_path / "repo"
        wt_path, wt_head = _setup_stacked_epics_fixture(
            repo,
            prereq_status="In Progress",
            root_task_status="done",
            wt_task_status="done",
            write_receipt=False,
        )

        # Legacy check-prereqs WITHOUT --allow-gate4-worktree retains baseline task-done behavior
        legacy_res = _run_sync(repo, "check-prereqs", "album_playback")
        assert legacy_res.returncode == 0, legacy_res.stderr
        assert "0 unfinished prerequisites" in legacy_res.stdout

        # (a) Full Auto Mode disarmed -> exit 1 (never bypassed by inherited done tasks)
        res_a = _run_sync(
            repo, "check-prereqs", "album_playback", "--allow-gate4-worktree"
        )
        assert res_a.returncode == 1
        assert "playlist_core" in res_a.stderr
        assert "Gate-4-certified" in res_a.stderr

        # Arm Full Auto Mode for remaining checks
        arm_res = _run_d3nexus(
            repo,
            "full-auto",
            "on",
            "--epics",
            "playlist-core,album-playback",
            "--base",
            "main",
        )
        assert arm_res.returncode == 0, arm_res.stderr

        # (b) Armed with missing gate4_receipt.json -> exit 1
        res_b = _run_sync(
            repo, "check-prereqs", "album_playback", "--allow-gate4-worktree"
        )
        assert res_b.returncode == 1
        assert "playlist_core" in res_b.stderr
        assert "Gate-4-certified" in res_b.stderr

        # (c) Armed with profile "pr" and status "PASS" -> exit 1
        _write_gate4_receipt(
            wt_path,
            repository_sha=wt_head,
            status="PASS",
            profile="pr",
            gate4_complete=True,
        )
        res_c = _run_sync(
            repo, "check-prereqs", "album_playback", "--allow-gate4-worktree"
        )
        assert res_c.returncode == 1
        assert "playlist_core" in res_c.stderr

        # (d) Armed with valid epic receipt, then new commit moves HEAD past repository_sha -> exit 1
        _write_gate4_receipt(
            wt_path,
            repository_sha=wt_head,
            status="PASS",
            profile="epic",
            gate4_complete=True,
        )
        ok_before_drift = _run_sync(
            repo, "check-prereqs", "album_playback", "--allow-gate4-worktree"
        )
        assert ok_before_drift.returncode == 0, ok_before_drift.stderr

        (wt_path / "drift.py").write_text("DRIFT = 1\n", encoding="utf-8")
        _git(wt_path, "add", "drift.py")
        _git(wt_path, "commit", "-q", "-m", "Move HEAD past receipt SHA")
        new_head = _git(wt_path, "rev-parse", "HEAD")
        assert new_head != wt_head

        res_d = _run_sync(
            repo, "check-prereqs", "album_playback", "--allow-gate4-worktree"
        )
        assert res_d.returncode == 1
        assert "playlist_core" in res_d.stderr
        assert "Gate-4-certified" in res_d.stderr

        # Additional fail-closed receipt & worktree guards:
        # (e) gate4_complete=False
        _write_gate4_receipt(
            wt_path,
            repository_sha=new_head,
            status="PASS",
            profile="epic",
            gate4_complete=False,
        )
        assert (
            _run_sync(
                repo, "check-prereqs", "album_playback", "--allow-gate4-worktree"
            ).returncode
            == 1
        )

        # (f) status="FAIL"
        _write_gate4_receipt(
            wt_path,
            repository_sha=new_head,
            status="FAIL",
            profile="epic",
            gate4_complete=True,
        )
        assert (
            _run_sync(
                repo, "check-prereqs", "album_playback", "--allow-gate4-worktree"
            ).returncode
            == 1
        )

        # (g) corrupt JSON receipt
        (wt_path / "build" / "quality" / "gate4_receipt.json").write_text(
            "{not-json", encoding="utf-8"
        )
        assert (
            _run_sync(
                repo, "check-prereqs", "album_playback", "--allow-gate4-worktree"
            ).returncode
            == 1
        )

        # (h) dirty non-bookkeeping working tree blocks, whereas bookkeeping .devtool/state is allowed
        _write_gate4_receipt(
            wt_path,
            repository_sha=new_head,
            status="PASS",
            profile="epic",
            gate4_complete=True,
        )
        dirty_file = wt_path / "uncommitted_edit.py"
        dirty_file.write_text("X = 1\n", encoding="utf-8")
        assert (
            _run_sync(
                repo, "check-prereqs", "album_playback", "--allow-gate4-worktree"
            ).returncode
            == 1
        )
        dirty_file.unlink()
        bookkeeping_file = wt_path / ".devtool" / "state" / "ephemeral.json"
        bookkeeping_file.parent.mkdir(parents=True, exist_ok=True)
        bookkeeping_file.write_text("{}\n", encoding="utf-8")
        assert (
            _run_sync(
                repo, "check-prereqs", "album_playback", "--allow-gate4-worktree"
            ).returncode
            == 0
        )

        # (i) non-done task in worktree fails closed
        _write_task_file(
            wt_path
            / ".devtool"
            / "epic"
            / "playlist_core"
            / "task_01_playlist_core.md",
            task_id="task_01_playlist_core",
            epic_slug="playlist-core",
            status="in-progress",
        )
        _git(wt_path, "add", ".devtool/epic/playlist_core/task_01_playlist_core.md")
        _git(wt_path, "commit", "-q", "-m", "Mark task in-progress")
        in_prog_head = _git(wt_path, "rev-parse", "HEAD")
        _write_gate4_receipt(
            wt_path,
            repository_sha=in_prog_head,
            status="PASS",
            profile="epic",
            gate4_complete=True,
        )
        assert (
            _run_sync(
                repo, "check-prereqs", "album_playback", "--allow-gate4-worktree"
            ).returncode
            == 1
        )

        # Restore task done + valid receipt, then verify expired TTL triggers TTL_EXPIRED halt
        _write_task_file(
            wt_path
            / ".devtool"
            / "epic"
            / "playlist_core"
            / "task_01_playlist_core.md",
            task_id="task_01_playlist_core",
            epic_slug="playlist-core",
            status="done",
        )
        _git(wt_path, "add", ".devtool/epic/playlist_core/task_01_playlist_core.md")
        _git(wt_path, "commit", "-q", "-m", "Restore task done")
        restored_head = _git(wt_path, "rev-parse", "HEAD")
        _write_gate4_receipt(
            wt_path,
            repository_sha=restored_head,
            status="PASS",
            profile="epic",
            gate4_complete=True,
        )
        state_file = repo / ".devtool" / "state" / "full_auto_mode.json"
        state_data = json.loads(state_file.read_text(encoding="utf-8"))
        past_iso = (datetime.now(timezone.utc) - timedelta(minutes=5)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        state_data["expires_at"] = past_iso
        state_file.write_text(json.dumps(state_data, indent=2) + "\n", encoding="utf-8")

        res_ttl = _run_sync(
            repo, "check-prereqs", "album_playback", "--allow-gate4-worktree"
        )
        assert res_ttl.returncode == 1
        post_state = json.loads(state_file.read_text(encoding="utf-8"))
        assert post_state["armed"] is False
        assert post_state["disarmed_reason"] == "TTL_EXPIRED"

    def test_fam_ec_02_cli_stage1_wildcard_blocks_gate1_until_bind_epic(
        self,
        tmp_path: Path,
    ) -> None:
        """[FAM-EC-02] [Tier C - Integration] Stage 1 wildcard bootstrap blocks Gate 1 CLI stamping until bind-epic locks the concrete slug."""
        repo = tmp_path / "repo"
        _init_git_repo(repo)

        spec_path = (
            repo
            / "docs"
            / "superpowers"
            / "specs"
            / "2026-12-08-new-audio-epic-design.md"
        )
        spec_path.parent.mkdir(parents=True, exist_ok=True)
        spec_path.write_text("# New Audio Epic Spec\n", encoding="utf-8")

        arm_res = _run_d3nexus(
            repo,
            "full-auto",
            "on",
            "--stage1-bootstrap",
            "--base",
            "main",
            "--for",
            "12",
        )
        assert arm_res.returncode == 0, arm_res.stderr

        # Heartbeat prefix allows Stage 1 wildcard while drafting spec
        st_res = _run_resume(
            repo,
            "--state",
            "--epic",
            "new-audio-epic",
            "--status",
            "Drafting Stage 1 spec",
        )
        assert st_res.returncode == 0, st_res.stderr
        hb = json.loads(
            (repo / ".devtool" / "state" / "new-audio-epic.heartbeat.json").read_text(
                encoding="utf-8"
            )
        )
        assert hb["stage"] == "[FULL-AUTO] Drafting Stage 1 spec"

        # Pre-bind Gate 1 stamping must fail closed (exit 2) without writing GATE_LEDGER.md
        pre_bind = _run_resume(
            repo,
            "--gate",
            "1",
            "--epic",
            "new-audio-epic",
            "--by",
            "full-auto",
            "--approved",
            "[FULL-AUTO] Spec verified",
        )
        assert pre_bind.returncode == 2
        assert not (repo / ".devtool" / "GATE_LEDGER.md").exists()

        # Bind concrete epic slug via CLI
        bind_res = _run_d3nexus(
            repo, "full-auto", "bind-epic", "--epic", "new-audio-epic", "--json"
        )
        assert bind_res.returncode == 0, bind_res.stderr
        bound = json.loads(bind_res.stdout)
        assert bound["target_epics"] == ["new-audio-epic"]
        assert bound["bootstrap_stage1_wildcard"] is False

        # Post-bind Gate 1 stamping succeeds
        post_bind = _run_resume(
            repo,
            "--gate",
            "1",
            "--epic",
            "new-audio-epic",
            "--by",
            "full-auto",
            "--approved",
            "[FULL-AUTO] Spec verified",
        )
        assert post_bind.returncode == 0, post_bind.stderr
        gate_md = (repo / ".devtool" / "GATE_LEDGER.md").read_text(encoding="utf-8")
        assert "new-audio-epic" in gate_md
        assert "full-auto" in gate_md


def test_fam_hp_02_armed_gate_stamping_heartbeat_prefix_and_stacked_prereq(
    tmp_path: Path,
) -> None:
    """[FAM-HP-02] Module-level alias preserving V1 node ID selector."""
    TestFamLifecycleHooks_Integration().test_fam_hp_02_armed_gate_stamping_heartbeat_prefix_and_stacked_prereq(
        tmp_path
    )


def test_full_auto_gate_rejection_guards_and_ttl_expiry(tmp_path: Path) -> None:
    """Verify every fail-closed --by full-auto rejection branch while keeping developer baseline untouched."""
    repo = tmp_path / "repo"
    _init_git_repo(repo)

    # Disarmed developer baseline still works
    dev_g1 = _run_resume(
        repo,
        "--gate",
        "1",
        "--epic",
        "baseline-epic",
        "--by",
        "developer",
        "--approved",
        "Approved spec by human",
    )
    assert dev_g1.returncode == 0, dev_g1.stderr

    # Arm for playlist-core
    assert (
        _run_d3nexus(
            repo, "full-auto", "on", "--epics", "playlist-core", "--base", "main"
        ).returncode
        == 0
    )

    # Gate 5 is strictly human-only even when armed (and case-insensitive)
    for by_val in ("full-auto", "FULL-AUTO"):
        g5 = _run_resume(
            repo,
            "--gate",
            "5",
            "--epic",
            "playlist-core",
            "--by",
            by_val,
            "--approved",
            "[FULL-AUTO] Attempt Gate 5",
        )
        assert g5.returncode == 2
        assert "Gate 5" in g5.stderr

    # Missing [FULL-AUTO] marker in --approved exits 2 on Gate 2
    missing_tag = _run_resume(
        repo,
        "--gate",
        "2",
        "--epic",
        "playlist-core",
        "--by",
        "full-auto",
        "--approved",
        "HLD verified without marker",
    )
    assert missing_tag.returncode == 2
    assert "[FULL-AUTO]" in missing_tag.stderr

    # Missing spec file on Gate 1 exits 2 (even with unrelated spec, task file, or .vi.md)
    (repo / "docs" / "superpowers" / "specs").mkdir(parents=True, exist_ok=True)
    (
        repo / "docs" / "superpowers" / "specs" / "2026-12-08-other-epic-design.md"
    ).write_text("# Other Spec\n", encoding="utf-8")
    epic_dir = repo / ".devtool" / "epic" / "playlist_core"
    epic_dir.mkdir(parents=True, exist_ok=True)
    _write_task_file(
        epic_dir / "task_01_playlist_core.md",
        task_id="task_01_playlist_core",
        epic_slug="playlist-core",
        status="todo",
    )
    (epic_dir / "2026-12-08-playlist-core-design.vi.md").write_text(
        "# Vietnamese mirror\n", encoding="utf-8"
    )

    missing_spec = _run_resume(
        repo,
        "--gate",
        "1",
        "--epic",
        "playlist-core",
        "--by",
        "full-auto",
        "--approved",
        "[FULL-AUTO] Spec verified",
    )
    assert missing_spec.returncode == 2
    assert "spec" in missing_spec.stderr.lower()

    # Unselected epic fails closed without disarming playlist-core
    unselected = _run_resume(
        repo,
        "--gate",
        "2",
        "--epic",
        "other-epic",
        "--by",
        "full-auto",
        "--approved",
        "[FULL-AUTO] Unselected gate",
    )
    assert unselected.returncode == 2
    status_still_armed = json.loads(
        _run_d3nexus(repo, "full-auto", "status", "--json").stdout
    )
    assert status_still_armed["armed"] is True

    # Add real English spec, then expire TTL -> enforce_ttl_or_halt fires BEFORE armed check
    (epic_dir / "2026-12-08-playlist-core-design.md").write_text(
        "# Playlist Core Spec\n", encoding="utf-8"
    )
    state_file = repo / ".devtool" / "state" / "full_auto_mode.json"
    state_data = json.loads(state_file.read_text(encoding="utf-8"))
    state_data["expires_at"] = (
        datetime.now(timezone.utc) - timedelta(minutes=10)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    state_file.write_text(json.dumps(state_data, indent=2) + "\n", encoding="utf-8")

    expired_g1 = _run_resume(
        repo,
        "--gate",
        "1",
        "--epic",
        "playlist-core",
        "--by",
        "full-auto",
        "--approved",
        "[FULL-AUTO] Spec verified",
    )
    assert expired_g1.returncode == 2
    assert "TTL_EXPIRED" in expired_g1.stderr

    post_state = json.loads(state_file.read_text(encoding="utf-8"))
    assert post_state["armed"] is False
    assert post_state["disarmed_reason"] == "TTL_EXPIRED"
    pending_path = repo / ".devtool" / "state" / "pending_decision.json"
    assert pending_path.is_file()
    assert "/full-auto-on --for" in pending_path.read_text(encoding="utf-8")

    # Direct Python API enforces the same guard when disarmed
    resume_mod = _load_module("resume_context", RESUME_SCRIPT)
    with pytest.raises(ValueError):
        resume_mod.record_gate_approval(
            repo,
            "playlist-core",
            2,
            "[FULL-AUTO] Direct API call while disarmed",
            by="full-auto",
        )


def test_fix_planner_brief_emits_arbiter_contract_only_when_armed(
    tmp_path: Path,
) -> None:
    """Verify --emit-prompt brief --brief-role fix-planner appends Role 2.1 Arbiter schema only while armed for that epic."""
    repo = tmp_path / "repo"
    _init_git_repo(repo)

    # 1. Disarmed baseline brief preserves legacy PLANNED|ESCALATE contract
    disarmed = _run_resume(
        repo,
        "--emit-prompt",
        "brief",
        "--brief-role",
        "fix-planner",
        "--epic",
        "playlist-core",
    )
    assert disarmed.returncode == 0, disarmed.stderr
    assert "PLANNED|ESCALATE" in disarmed.stdout
    assert "autonomous_decisions" not in disarmed.stdout
    assert "HARD_HALT" not in disarmed.stdout

    # 2. Armed for playlist-core appends Role 2.1 Circuit-Breaker Arbiter JSON contract
    assert (
        _run_d3nexus(
            repo, "full-auto", "on", "--epics", "playlist-core", "--base", "main"
        ).returncode
        == 0
    )

    armed = _run_resume(
        repo,
        "--emit-prompt",
        "brief",
        "--brief-role",
        "fix-planner",
        "--epic",
        "playlist-core",
    )
    assert armed.returncode == 0, armed.stderr
    for token in (
        "PLANNED|HARD_HALT",
        "autonomous_decisions",
        "options",
        "symbol",
        "category",
        "selected_option",
        "rationale",
    ):
        assert token in armed.stdout, f"Missing {token!r} in armed fix-planner brief"

    # 3. Unselected epic receives baseline brief and unprefixed heartbeat
    other_brief = _run_resume(
        repo,
        "--emit-prompt",
        "brief",
        "--brief-role",
        "fix-planner",
        "--epic",
        "other-epic",
    )
    assert other_brief.returncode == 0, other_brief.stderr
    assert "PLANNED|ESCALATE" in other_brief.stdout
    assert "autonomous_decisions" not in other_brief.stdout

    other_state = _run_resume(
        repo,
        "--state",
        "--epic",
        "other-epic",
        "--status",
        "Implementing Wave 1",
    )
    assert other_state.returncode == 0, other_state.stderr
    other_hb = json.loads(
        (repo / ".devtool" / "state" / "other-epic.heartbeat.json").read_text(
            encoding="utf-8"
        )
    )
    assert other_hb["stage"] == "Implementing Wave 1"


def test_check_prereqs_hld_done_bypass_missing_worktree_and_features_done(
    tmp_path: Path,
) -> None:
    """Verify HLD Status Done bypasses certification even when disarmed, missing worktree fails closed, and hyphen worktree + features/done tasks certify cleanly."""
    # Case 1: HLD Status: Done bypasses certification even while disarmed without worktree
    repo_done = tmp_path / "repo_done"
    _setup_stacked_epics_fixture(
        repo_done,
        prereq_status="Done (2026-12-08)",
        create_worktree=False,
        write_receipt=False,
    )
    res_done = _run_sync(
        repo_done, "check-prereqs", "album_playback", "--allow-gate4-worktree"
    )
    assert res_done.returncode == 0, res_done.stderr
    assert "0 unfinished prerequisites" in res_done.stdout

    # Case 2: Armed but missing worktree fails closed
    repo_no_wt = tmp_path / "repo_no_wt"
    _setup_stacked_epics_fixture(
        repo_no_wt,
        prereq_status="In Progress",
        create_worktree=False,
        write_receipt=False,
    )
    assert (
        _run_d3nexus(
            repo_no_wt,
            "full-auto",
            "on",
            "--epics",
            "playlist-core,album-playback",
            "--base",
            "main",
        ).returncode
        == 0
    )
    res_no_wt = _run_sync(
        repo_no_wt, "check-prereqs", "album_playback", "--allow-gate4-worktree"
    )
    assert res_no_wt.returncode == 1
    assert "playlist_core" in res_no_wt.stderr

    # Case 3: Hyphenated worktree dir `.worktrees/playlist-core` with tasks only in `.devtool/features/done/`
    repo_hyph = tmp_path / "repo_hyph"
    wt_hyph, _ = _setup_stacked_epics_fixture(
        repo_hyph,
        prereq_status="In Progress",
        wt_dir_name="playlist-core",
        create_worktree=True,
        write_receipt=False,
    )
    (
        wt_hyph / ".devtool" / "epic" / "playlist_core" / "task_01_playlist_core.md"
    ).unlink()
    _write_task_file(
        wt_hyph / ".devtool" / "features" / "done" / "task_01_playlist_core.md",
        task_id="task_01_playlist_core",
        epic_slug="playlist-core",
        status="done",
    )
    _git(wt_hyph, "add", "-A")
    _git(wt_hyph, "commit", "-q", "-m", "Move task into features/done")
    hyph_head = _git(wt_hyph, "rev-parse", "HEAD")
    _write_gate4_receipt(
        wt_hyph,
        repository_sha=hyph_head,
        status="PASS",
        profile="epic",
        gate4_complete=True,
    )
    assert (
        _run_d3nexus(
            repo_hyph,
            "full-auto",
            "on",
            "--epics",
            "playlist-core,album-playback",
            "--base",
            "main",
        ).returncode
        == 0
    )

    sync_mod = _load_module("sync_task_status", SYNC_TASK_SCRIPT)
    assert (
        sync_mod.check_epic_prerequisites(
            repo_hyph, "album_playback", allow_gate4_worktree=True
        )
        == []
    )

    # Active non-done task in `.devtool/features/` must fail closed
    active_task = wt_hyph / ".devtool" / "features" / "task_02_playlist_core.md"
    _write_task_file(
        active_task,
        task_id="task_02_playlist_core",
        epic_slug="playlist-core",
        status="todo",
    )
    _git(wt_hyph, "add", ".devtool/features/task_02_playlist_core.md")
    _git(wt_hyph, "commit", "-q", "-m", "Add incomplete feature task")
    _write_gate4_receipt(
        wt_hyph,
        repository_sha=_git(wt_hyph, "rev-parse", "HEAD"),
        status="PASS",
        profile="epic",
        gate4_complete=True,
    )
    blockers = sync_mod.check_epic_prerequisites(
        repo_hyph, "album_playback", allow_gate4_worktree=True
    )
    assert len(blockers) == 1
    assert "playlist_core" in blockers[0]

    # Non-title edit to `.vscode/settings.json` fails clean-tree check
    _git(wt_hyph, "rm", "-q", ".devtool/features/task_02_playlist_core.md")
    _git(wt_hyph, "commit", "-q", "-m", "Remove incomplete feature task")
    _write_gate4_receipt(
        wt_hyph,
        repository_sha=_git(wt_hyph, "rev-parse", "HEAD"),
        status="PASS",
        profile="epic",
        gate4_complete=True,
    )
    vscode_settings = wt_hyph / ".vscode" / "settings.json"
    vscode_settings.parent.mkdir(parents=True, exist_ok=True)
    vscode_settings.write_text(
        json.dumps({"window.title": "Epic Title", "editor.tabSize": 2}) + "\n",
        encoding="utf-8",
    )
    assert (
        len(
            sync_mod.check_epic_prerequisites(
                repo_hyph, "album_playback", allow_gate4_worktree=True
            )
        )
        == 1
    )
    vscode_settings.write_text(
        json.dumps({"window.title": "Epic Title"}) + "\n",
        encoding="utf-8",
    )
    assert (
        sync_mod.check_epic_prerequisites(
            repo_hyph, "album_playback", allow_gate4_worktree=True
        )
        == []
    )


def test_gate1_full_auto_rejects_hld_overview_and_substring_neighbor_specs(
    tmp_path: Path,
) -> None:
    """Gate 1 with --by full-auto rejects HLD overview files, HLD-marker docs, and substring-neighbor specs."""
    repo = tmp_path / "repo_gate1_bound"
    _init_git_repo(repo)

    arm_res = _run_d3nexus(
        repo, "full-auto", "on", "--epics", "audio", "--base", "main", "--for", "12"
    )
    assert arm_res.returncode == 0, arm_res.stderr

    epic_dir = repo / ".devtool" / "epic" / "audio"
    epic_dir.mkdir(parents=True, exist_ok=True)
    (epic_dir / "audio.md").write_text(
        "# Audio HLD\n\n"
        "- **Status**: Draft\n"
        "- **Depends on epic**: none\n\n"
        "## Kanban Tasks Breakdown\n\n"
        "- task_01_audio\n",
        encoding="utf-8",
    )
    (epic_dir / "hld.md").write_text(
        "# Audio HLD Overview\n\n- **Depends on epic**: none\n",
        encoding="utf-8",
    )
    (epic_dir / "2026-12-08-audio-player-design.md").write_text(
        "# Audio Player Spec\n\nNeighboring epic spec.\n",
        encoding="utf-8",
    )

    specs_dir = repo / "docs" / "superpowers" / "specs"
    specs_dir.mkdir(parents=True, exist_ok=True)
    (specs_dir / "2026-12-08-audio-player-design.md").write_text(
        "# Audio Player Spec\n\nNeighboring epic spec.\n",
        encoding="utf-8",
    )

    rejected = _run_resume(
        repo,
        "--gate",
        "1",
        "--epic",
        "audio",
        "--by",
        "full-auto",
        "--approved",
        "[FULL-AUTO] Spec verified",
    )
    assert rejected.returncode == 2
    assert not (repo / ".devtool" / "GATE_LEDGER.md").exists()

    # Exact slug stem in superpowers/specs carrying Stage 2 HLD markers is still rejected
    (specs_dir / "audio.md").write_text(
        "# Audio Overview\n\n## Kanban Tasks Breakdown\n\n- task_01\n",
        encoding="utf-8",
    )
    rejected_hld_markers = _run_resume(
        repo,
        "--gate",
        "1",
        "--epic",
        "audio",
        "--by",
        "full-auto",
        "--approved",
        "[FULL-AUTO] Spec verified",
    )
    assert rejected_hld_markers.returncode == 2
    assert not (repo / ".devtool" / "GATE_LEDGER.md").exists()

    # Clean explicitly slug-bound English spec passes Gate 1
    (specs_dir / "2026-12-08-audio-design.md").write_text(
        "# Audio Design Specification\n\nApproved architecture and scope.\n",
        encoding="utf-8",
    )
    accepted = _run_resume(
        repo,
        "--gate",
        "1",
        "--epic",
        "audio",
        "--by",
        "full-auto",
        "--approved",
        "[FULL-AUTO] Spec verified",
    )
    assert accepted.returncode == 0, accepted.stderr
    assert (repo / ".devtool" / "GATE_LEDGER.md").is_file()


def test_stacked_check_prereqs_rejects_main_branch_and_detached_head_worktrees(
    tmp_path: Path,
) -> None:
    """Stacked check-prereqs --allow-gate4-worktree requires membership in expected prerequisite epic branches."""
    repo = tmp_path / "repo_prereq_branches"
    wt_path, _ = _setup_stacked_epics_fixture(repo)

    arm_res = _run_d3nexus(
        repo,
        "full-auto",
        "on",
        "--epics",
        "playlist-core,album-playback",
        "--base",
        "main",
        "--for",
        "12",
    )
    assert arm_res.returncode == 0, arm_res.stderr

    # 1. Detached HEAD with fresh matching receipt must fail closed
    _git(wt_path, "checkout", "--detach", "HEAD")
    detached_head = _git(wt_path, "rev-parse", "HEAD")
    _write_gate4_receipt(
        wt_path,
        repository_sha=detached_head,
        status="PASS",
        profile="epic",
        gate4_complete=True,
    )
    res_detached = _run_sync(
        repo, "check-prereqs", "album_playback", "--allow-gate4-worktree"
    )
    assert res_detached.returncode == 1
    assert "playlist_core" in res_detached.stderr

    # 2. Non-epic branch checkout in worktree with fresh matching receipt must fail closed
    _git(wt_path, "checkout", "-B", "non-epic-main")
    non_epic_head = _git(wt_path, "rev-parse", "HEAD")
    _write_gate4_receipt(
        wt_path,
        repository_sha=non_epic_head,
        status="PASS",
        profile="epic",
        gate4_complete=True,
    )
    res_non_epic = _run_sync(
        repo, "check-prereqs", "album_playback", "--allow-gate4-worktree"
    )
    assert res_non_epic.returncode == 1
    assert "playlist_core" in res_non_epic.stderr

    # 3. Secondary fixture where prerequisite worktree is checked out on refs/heads/main must fail closed
    repo_main_wt = tmp_path / "repo_prereq_main_checkout"
    wt_main, _ = _setup_stacked_epics_fixture(repo_main_wt)
    assert (
        _run_d3nexus(
            repo_main_wt,
            "full-auto",
            "on",
            "--epics",
            "playlist-core,album-playback",
            "--base",
            "main",
            "--for",
            "12",
        ).returncode
        == 0
    )
    # Move primary repo off `main` so `refs/heads/main` can be checked out inside `.worktrees/playlist_core`
    _git(repo_main_wt, "checkout", "-q", "-b", "staging-holder")
    _git(wt_main, "checkout", "-q", "main")
    main_wt_head = _git(wt_main, "rev-parse", "HEAD")
    _write_gate4_receipt(
        wt_main,
        repository_sha=main_wt_head,
        status="PASS",
        profile="epic",
        gate4_complete=True,
    )
    res_main_wt = _run_sync(
        repo_main_wt, "check-prereqs", "album_playback", "--allow-gate4-worktree"
    )
    assert res_main_wt.returncode == 1
    assert "playlist_core" in res_main_wt.stderr

    # 4. Switching primary fixture worktree back to epic/playlist-core with matching receipt passes
    _git(wt_path, "checkout", "-q", "epic/playlist-core")
    epic_head = _git(wt_path, "rev-parse", "HEAD")
    _write_gate4_receipt(
        wt_path,
        repository_sha=epic_head,
        status="PASS",
        profile="epic",
        gate4_complete=True,
    )
    res_valid = _run_sync(
        repo, "check-prereqs", "album_playback", "--allow-gate4-worktree"
    )
    assert res_valid.returncode == 0, res_valid.stderr
    assert "0 unfinished prerequisites" in res_valid.stdout
