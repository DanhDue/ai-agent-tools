"""Tier C1 integration and unit tests for Task 03: context memory and worktree ledger hardening.

Covers BDD scenarios:
- KFHM-HP-04: Compact context preserves Next Immediate Step and Repo/Task Status ahead of long decisions with truncation pointer
- KFHM-HP-05: Completing a standalone plan or spec stamps multi-line wrapped Status items without dangling lines or deleting nested sub-bullets
- KFHM-EC-04: Suppression-wins precedence ensures --no-sync-title and D3NEXUS_NO_SYNC_TITLE override --sync-title and all implicit title syncs
- KFHM-EC-05: Paused status detection matches word-bounded stop/stopped and quota, --keep-pending preserves pending decisions, and actual clearance emits single-line notice
- KFHM-ST-02: --complete untracks both committed and staged-dirty force-added gitignored state and log files via git check-ignore --no-index and git rm -f --cached
- KFHM-ST-03: Recording and revoking Gate 1 and Gate 2 inside a linked non-slot worktree leaves the parent checkout clean
- KFHM-AR-02: _untrack_if_ignored refuses to untrack non-ignored tracked files, already-untracked ignored files, or paths outside .devtool/state and .devtool/logs
- KFHM-FR-02: Multi-byte UTF-8 emoji and CJK state files (~18 KB) truncate cleanly at <= 4096 UTF-8 bytes while preserving Next Immediate Step
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
RESUME_SCRIPT = SCRIPTS_DIR / "resume_context.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _state_envelope  # noqa: E402
import resume_context  # noqa: E402

_AMBIENT_GIT_VARS: tuple[str, ...] = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
    "GIT_PREFIX",
)


def _isolated_env(
    home_dir: Path,
    workspace_root: Path,
    *,
    extra: dict[str, str] | None = None,
) -> dict[str, str]:
    home_dir.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    env.pop("AGY_PROFILE", None)
    env.pop("ANTIGRAVITY_PROFILE", None)
    env.pop("D3NEXUS_NO_SYNC_TITLE", None)
    env.update(
        {
            "HOME": str(home_dir),
            "REAL_HOME": str(home_dir),
            "WORKSPACE_ROOT": str(workspace_root),
            "USER": "testuser",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
        }
    )
    if extra:
        env.update(extra)
    return env


def _git(
    repo: Path, env: dict[str, str], *args: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )


def _init_git_repo(
    repo: Path,
    env: dict[str, str],
    *,
    gitignore: str | None = None,
    vscode_settings: str | None = None,
) -> Path:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, env, "init", "-q", "-b", "main")
    _git(repo, env, "config", "user.name", "KFHM Test")
    _git(repo, env, "config", "user.email", "kfhm@example.com")
    (repo / "README.md").write_text("# KFHM Repo\n", encoding="utf-8")
    if gitignore is not None:
        (repo / ".gitignore").write_text(gitignore, encoding="utf-8")
    if vscode_settings is not None:
        vs = repo / ".vscode" / "settings.json"
        vs.parent.mkdir(parents=True, exist_ok=True)
        vs.write_text(vscode_settings, encoding="utf-8")
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", "Initial commit")
    return repo


def _run_resume(
    cwd: Path,
    env: dict[str, str],
    *args: str,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(RESUME_SCRIPT), *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _run_resume_bytes(
    cwd: Path,
    env: dict[str, str],
    *args: str,
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, str(RESUME_SCRIPT), *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        check=False,
    )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_kfhm_hp_04_compact_preserves_next_step_with_truncation_pointer(
    tmp_path: Path,
) -> None:
    """[KFHM-HP-04] [Tier C - Integration] Compact context preserves Next Immediate Step and Repo/Task Status ahead of long decisions with an explicit truncation pointer."""
    home = tmp_path / "home"
    repo = tmp_path / "repo"
    env = _isolated_env(home, repo)
    _init_git_repo(repo, env)

    state_file = repo / ".devtool" / "state" / "demo_epic.md"
    state_file.parent.mkdir(parents=True, exist_ok=True)
    decision_bullets = "\n".join(
        f"- Decision {i:02d}: keep historical context note {i:02d}"
        for i in range(1, 15)
    )
    state_file.write_text(
        "# Active Epic: demo_epic\n"
        "- Role: programmer | Updated: 2026-12-17 05:00\n\n"
        "## Recent Decisions Locked:\n"
        f"{decision_bullets}\n\n"
        "## Repo/Task Status:\n"
        "- Implementing wave 2\n\n"
        "## Next Immediate Step:\n"
        "- Run task_04 verification\n\n"
        "## Custom Prompt / Notes:\n"
        "- Extra note after decisions\n",
        encoding="utf-8",
    )

    proc = _run_resume(
        repo,
        env,
        "--compact",
        "--no-sync-title",
        "--epic",
        "demo_epic",
    )
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
    stdout = proc.stdout
    assert len(stdout.encode("utf-8")) <= 4096

    next_idx = stdout.find("- Run task_04 verification")
    status_idx = stdout.find("- Implementing wave 2")
    dec_idx = stdout.find("- Decision 01:")
    assert next_idx != -1, stdout
    assert status_idx != -1, stdout
    assert dec_idx != -1, stdout
    assert next_idx < status_idx < dec_idx, stdout

    for heading in (
        "## Recent Decisions Locked:",
        "## Repo/Task Status:",
        "## Next Immediate Step:",
        "## Custom Prompt / Notes:",
    ):
        assert heading not in stdout

    marker_lines = [
        ln for ln in stdout.splitlines() if ln.startswith("... (truncated ")
    ]
    assert marker_lines, stdout
    assert any(".devtool/state/demo_epic.md" in ln for ln in marker_lines), marker_lines

    # Direct helper checks: fallback without ## headings, ValueError relative fallback, empty/zero max_lines, and tight max_snap preservation.
    plain_file = tmp_path / "outside" / "plain_state.md"
    plain_file.parent.mkdir(parents=True, exist_ok=True)
    plain_file.write_text(
        "\n".join(f"- Plain line {i}" for i in range(1, 12)) + "\n",
        encoding="utf-8",
    )
    plain_lines = resume_context._prioritize_state_snapshot_lines(
        plain_file, repo, max_lines=5
    )
    assert len(plain_lines) == 5
    assert plain_lines[0] == "- Plain line 1"
    assert (
        plain_lines[-1] == "... (truncated 7 lines; see .devtool/state/plain_state.md)"
    )
    assert (
        resume_context._prioritize_state_snapshot_lines(plain_file, repo, max_lines=0)
        == []
    )

    empty_file = repo / ".devtool" / "state" / "empty_epic.md"
    empty_file.write_text("\n\n", encoding="utf-8")
    assert resume_context._prioritize_state_snapshot_lines(empty_file, repo) == []

    # Tight render trimming preserves Next Immediate Step, Repo/Task Status, and truncation marker.
    full_snap = resume_context._prioritize_state_snapshot_lines(
        state_file, repo, max_lines=8
    )
    rendered_tight = resume_context._render_compact_sections(
        "demo_epic",
        repo.name,
        full_snap,
        ["- repo: ## main (clean)"],
        0,
        0,
        [],
        [],
        max_snap=4,
    )
    assert "- Run task_04 verification" in rendered_tight
    assert "- Implementing wave 2" in rendered_tight
    assert "... (truncated " in rendered_tight
    assert ".devtool/state/demo_epic.md" in rendered_tight

    rendered_no_prior_marker = resume_context._render_compact_sections(
        "demo_epic",
        repo.name,
        [
            "# Active Epic: demo_epic",
            "- Role: programmer",
            "- Step",
            "- Status",
            "- Extra 1",
            "- Extra 2",
        ],
        ["- repo: ## main (clean)"],
        0,
        0,
        [],
        [],
        max_snap=4,
    )
    assert "... (truncated 2 lines)" in rendered_no_prior_marker


def test_kfhm_hp_05_wrapped_multiline_status_stamping_preserves_sub_bullets(
    tmp_path: Path,
) -> None:
    """[KFHM-HP-05] [Tier C - Integration] Completing a standalone plan or spec stamps multi-line wrapped Status list items to Done without leaving dangling continuation lines or deleting nested sub-bullets."""
    home = tmp_path / "home"
    repo = tmp_path / "repo"
    env = _isolated_env(home, repo)
    _init_git_repo(repo, env)

    spec_path = (
        repo / "docs" / "superpowers" / "specs" / "2026-12-17-wrap-epic-design.md"
    )
    spec_path.parent.mkdir(parents=True, exist_ok=True)
    spec_path.write_text(
        "# Wrap Epic Design\n\n"
        "- **Status**: Draft (waiting on\n"
        "  upstream contract review before commit)\n"
        "  - sub note preserved\n"
        "- **PIC**: trananh\n",
        encoding="utf-8",
    )

    proc = _run_resume(
        repo,
        env,
        "--complete-standalone",
        "wrap_epic",
        "Completed wrapped status test",
        "--no-sync-title",
    )
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"

    updated_lines = spec_path.read_text(encoding="utf-8").splitlines()
    status_indices = [
        idx for idx, ln in enumerate(updated_lines) if ln.startswith("- **Status**: ")
    ]
    assert len(status_indices) == 1, updated_lines
    s_idx = status_indices[0]
    assert updated_lines[s_idx].startswith("- **Status**: Done (")
    assert "upstream contract review before commit)" not in "\n".join(updated_lines)
    assert updated_lines[s_idx + 1] == "  - sub note preserved"
    assert updated_lines[s_idx + 2] == "- **PIC**: trananh"

    # Direct edge-case tests: plain Status:, indented bold metadata, numbered list, blockquote, heading, CRLF.
    plain_doc = (
        "# Spec\n"
        "Status: Draft (line 1\n"
        "  continuation line 2\n"
        "  continuation line 3)\n"
        "  **Owner**: alice\n"
        "  1. ordered child\n"
        "  > nested quote\n"
        "  ## nested heading\n"
    )
    stamped_plain = resume_context._stamp_status_done_in_doc(plain_doc, "2026-12-17")
    assert stamped_plain == (
        "# Spec\n"
        "Status: Done (2026-12-17)\n"
        "  **Owner**: alice\n"
        "  1. ordered child\n"
        "  > nested quote\n"
        "  ## nested heading\n"
    )

    crlf_doc = (
        "# Spec\r\n"
        "> - **Status**: In Progress (\r\n"
        "  wrapped fragment)\r\n"
        "  * star child\r\n"
        "  + plus child\r\n"
    )
    stamped_crlf = resume_context._stamp_status_done_in_doc(crlf_doc, "2026-12-17")
    assert "> - **Status**: Done (2026-12-17)\r\n" in stamped_crlf
    assert "wrapped fragment)" not in stamped_crlf
    assert "  * star child\r\n" in stamped_crlf
    assert "  + plus child\r\n" in stamped_crlf

    blockquote_doc = (
        "# Spec\n"
        "> **Status**: Draft (\n"
        ">   wrapped callout continuation)\n"
        ">   - sub note\n"
        "> **PIC**: trananh\n"
        "> Next unindented callout line\n"
    )
    stamped_bq = resume_context._stamp_status_done_in_doc(blockquote_doc, "2026-12-17")
    assert stamped_bq == (
        "# Spec\n"
        "> **Status**: Done (2026-12-17)\n"
        ">   - sub note\n"
        "> **PIC**: trananh\n"
        "> Next unindented callout line\n"
    )

    blockquote_tab_doc = (
        "# Spec\n"
        "> - **Status**: In Progress\n"
        ">\ttab-indented continuation\n"
        "> Status: Draft\n"
    )
    stamped_bq_tab = resume_context._stamp_status_done_in_doc(
        blockquote_tab_doc, "2026-12-17"
    )
    assert stamped_bq_tab == (
        "# Spec\n> - **Status**: Done (2026-12-17)\n> Status: Draft\n"
    )


def test_kfhm_ec_04_title_sync_suppression_wins_precedence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[KFHM-EC-04] [Tier C - Integration] Suppression-wins precedence ensures --no-sync-title and D3NEXUS_NO_SYNC_TITLE override --sync-title and all implicit title syncs regardless of flag order."""
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    repo1 = ws / "ai-agent-tools"
    repo2 = ws / "D3Nexus"
    env = _isolated_env(home, ws)

    initial_settings = (
        json.dumps({"window.title": "ORIGINAL-SENTINEL"}, indent=2) + "\n"
    )
    _init_git_repo(repo1, env, vscode_settings=initial_settings)
    _init_git_repo(repo2, env)

    settings_file = repo1 / ".vscode" / "settings.json"
    digest_before = _sha256(settings_file)
    assert not (repo2 / ".vscode").exists()

    skip_msg = "Window title synchronization skipped (--no-sync-title or D3NEXUS_NO_SYNC_TITLE active)"

    # 1. --sync-title --no-sync-title
    p1 = _run_resume(repo1, env, "--sync-title", "--no-sync-title")
    assert p1.returncode == 0, p1.stderr
    assert skip_msg in p1.stdout

    # 2. --no-sync-title --sync-title --all-repos
    p2 = _run_resume(repo1, env, "--no-sync-title", "--sync-title", "--all-repos")
    assert p2.returncode == 0, p2.stderr
    assert skip_msg in p2.stdout

    # 3. --sync-title under D3NEXUS_NO_SYNC_TITLE=1 (and YES / true)
    for truthy in ("1", "true", "YES"):
        env_suppressed = {**env, "D3NEXUS_NO_SYNC_TITLE": truthy}
        p3 = _run_resume(repo1, env_suppressed, "--sync-title")
        assert p3.returncode == 0, p3.stderr
        assert skip_msg in p3.stdout

    # 4. --state --no-sync-title, --checkpoint --no-sync-title, --compact --no-sync-title, --full --no-sync-title, --complete --no-sync-title
    for extra_args in (
        ("--state", "--no-sync-title", "--epic", "e1", "--status", "Active"),
        ("--checkpoint", "subagent_returned", "--no-sync-title", "--epic", "e1"),
        ("--compact", "--no-sync-title", "--epic", "e1"),
        ("--full", "--no-sync-title", "--epic", "e1"),
        ("--complete", "--checkpoint", "e1", "Checkpoint summary", "--no-sync-title"),
        ("--complete", "e1", "Completed e1", "--no-sync-title"),
    ):
        proc = _run_resume(repo1, env, *extra_args)
        assert proc.returncode == 0, f"{extra_args}: {proc.stderr}"

    assert _sha256(settings_file) == digest_before
    assert not (repo2 / ".vscode").exists()

    # Defense-in-depth: direct Python sync_window_title respects D3NEXUS_NO_SYNC_TITLE without force bypass.
    monkeypatch.setenv("D3NEXUS_NO_SYNC_TITLE", "true")
    resume_context.sync_window_title(repo2, epic_slug="direct_probe")
    assert not (repo2 / ".vscode").exists()


def test_kfhm_ec_05_paused_status_keep_pending_and_clearance_notice(
    tmp_path: Path,
) -> None:
    """[KFHM-EC-05] [Tier C - Integration] Paused status detection matches word-bounded stop/stopped and quota, --keep-pending preserves pending decisions, and actual clearance emits a single-line notice."""
    home = tmp_path / "home"
    repo = tmp_path / "repo"
    env = _isolated_env(home, repo)
    _init_git_repo(repo, env)

    # Unit checks for word-bounded stop/stopped and quota
    for paused_text in (
        "Stopped on quota_low",
        "stop immediately",
        "Hard STOP reached",
        "Quota exhausted",
        "paused for review",
        "quota_low",
        "low_quota_stop",
        "low-quota mode",
    ):
        assert resume_context._is_paused_status(paused_text) is True, paused_text
    for active_text in (
        "Working nonstop",
        "unstoppable progress",
        "In progress",
        "",
        "Implemented quota-check fix",
        "Updated quota_check helper",
        "Updated quotation parser",
        "Fixed stop-loss calc",
        "Working non-stop",
    ):
        assert resume_context._is_paused_status(active_text) is False, active_text

    # Seed active pending decision for quota_epic
    p_seed = _run_resume(
        repo,
        env,
        "--pending-decision",
        "Need quota decision",
        "--epic",
        "quota_epic",
    )
    assert p_seed.returncode == 0, p_seed.stderr
    pd_path = repo / ".devtool" / "state" / "pending_decision.json"
    assert pd_path.is_file()

    def _has_active_quota_epic() -> bool:
        data = json.loads(pd_path.read_text(encoding="utf-8"))
        decisions = data.get("decisions") or {}
        entry = decisions.get("quota_epic")
        return isinstance(entry, dict) and entry.get("active") is True

    assert _has_active_quota_epic()

    # 1. Paused status ("Stopped on quota_low") preserves pending decision
    c1 = _run_resume(
        repo,
        env,
        "--state",
        "--no-sync-title",
        "--epic",
        "quota_epic",
        "--status",
        "Stopped on quota_low",
    )
    assert c1.returncode == 0, c1.stderr
    assert c1.stdout.splitlines() == ["Recorded state for epic 'quota_epic'"]
    assert _has_active_quota_epic()

    # 2. Non-paused status with --keep-pending preserves pending decision
    c2 = _run_resume(
        repo,
        env,
        "--state",
        "--no-sync-title",
        "--epic",
        "quota_epic",
        "--status",
        "Working nonstop",
        "--keep-pending",
    )
    assert c2.returncode == 0, c2.stderr
    assert c2.stdout.splitlines() == ["Recorded state for epic 'quota_epic'"]
    assert _has_active_quota_epic()

    # 3. Non-paused status without --keep-pending clears pending decision with 1-line inline notice
    c3 = _run_resume(
        repo,
        env,
        "--state",
        "--no-sync-title",
        "--epic",
        "quota_epic",
        "--status",
        "Working nonstop",
    )
    assert c3.returncode == 0, c3.stderr
    assert c3.stdout.splitlines() == [
        "Recorded state for epic 'quota_epic' (cleared pending decision; pass --keep-pending to retain)"
    ]
    assert not _has_active_quota_epic()

    # 4. Subsequent non-paused status with no pending decision left prints standard 1-line notice
    c4 = _run_resume(
        repo,
        env,
        "--state",
        "--no-sync-title",
        "--epic",
        "quota_epic",
        "--status",
        "Working nonstop",
    )
    assert c4.returncode == 0, c4.stderr
    assert c4.stdout.splitlines() == ["Recorded state for epic 'quota_epic'"]

    # Legacy top-level pending_decision.json format triggers cleared=True once, and unrelated epic triggers False.
    _state_envelope.atomic_write_json(
        pd_path,
        {
            "schema_version": 1,
            "generation": 10,
            "active": True,
            "epic": "legacy_epic",
            "decision_id": "dec-legacy",
            "decisions": {},
        },
    )
    assert (
        resume_context.write_epic_state(
            repo, "other_epic", status="Active", sync_title=False
        )
        is False
    )
    assert (
        resume_context.write_epic_state(
            repo, "legacy_epic", status="Active", sync_title=False
        )
        is True
    )
    assert (
        resume_context.write_epic_state(
            repo, "legacy_epic", status="Active", sync_title=False
        )
        is False
    )


def test_kfhm_st_02_complete_untracks_force_added_committed_and_staged_dirty_ignored_files(
    tmp_path: Path,
) -> None:
    """[KFHM-ST-02] [Tier C - Integration] --complete untracks both committed and staged-dirty force-added gitignored state and log files via git check-ignore --no-index and git rm -f --cached."""
    home = tmp_path / "home"
    repo = tmp_path / "repo"
    env = _isolated_env(home, repo)
    _init_git_repo(repo, env, gitignore=".devtool/state/\n.devtool/logs/\n")

    state_file = repo / ".devtool" / "state" / "idx_epic.md"
    events_file = repo / ".devtool" / "logs" / "events_idx_epic.jsonl"
    state_file.parent.mkdir(parents=True, exist_ok=True)
    events_file.parent.mkdir(parents=True, exist_ok=True)

    state_file.write_text(
        "# Active Epic: idx_epic\n- Role: programmer\n\n## Repo/Task Status:\n- v1\n",
        encoding="utf-8",
    )
    events_file.write_text('{"event":"v1"}\n', encoding="utf-8")
    _git(
        repo,
        env,
        "add",
        "-f",
        ".devtool/state/idx_epic.md",
        ".devtool/logs/events_idx_epic.jsonl",
    )
    _git(repo, env, "commit", "-q", "-m", "Force-add ignored runtime files")

    # Stage v2 into index, then overwrite working tree with v3
    state_file.write_text(
        "# Active Epic: idx_epic\n- Role: programmer\n\n## Repo/Task Status:\n- v2\n",
        encoding="utf-8",
    )
    _git(repo, env, "add", "-f", ".devtool/state/idx_epic.md")
    state_file.write_text(
        "# Active Epic: idx_epic\n- Role: programmer\n\n## Repo/Task Status:\n- v3\n",
        encoding="utf-8",
    )

    proc = _run_resume(
        repo,
        env,
        "--complete",
        "idx_epic",
        "Untrack ignored index ghosts",
        "--no-sync-title",
    )
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"

    archive_dir = repo / ".devtool" / "archive"
    archived_states = sorted(archive_dir.glob("state_idx_epic_*.md"))
    archived_events = sorted(archive_dir.glob("events_idx_epic_*.jsonl"))
    assert len(archived_states) == 1
    assert len(archived_events) == 1
    assert "- v3" in archived_states[0].read_text(encoding="utf-8")
    assert '{"event":"v1"}' in archived_events[0].read_text(encoding="utf-8")

    ls_ignored = _git(repo, env, "ls-files", "--", ".devtool/state/", ".devtool/logs/")
    assert ls_ignored.stdout.strip() == ""
    ls_readme = _git(repo, env, "ls-files", "--", "README.md")
    assert ls_readme.stdout.strip() == "README.md"


def test_kfhm_st_03_linked_worktree_gate1_and_gate2_keep_parent_clean(
    tmp_path: Path,
) -> None:
    """[KFHM-ST-03] [Tier C - Integration] Recording and revoking Gate 1 and Gate 2 inside a linked non-slot worktree leaves the parent checkout clean."""
    home = tmp_path / "home"
    primary = tmp_path / "primary"
    wt_epic = tmp_path / "wt_epic"
    env = _isolated_env(home, primary)
    _init_git_repo(
        primary,
        env,
        gitignore=".devtool/state/\n.devtool/logs/\n.devtool/.memory.lock\n",
    )
    _git(
        primary,
        env,
        "worktree",
        "add",
        "-q",
        "-b",
        "epic/wt_test",
        str(wt_epic),
        "main",
    )

    # Record Gate 1, Gate 2, then revoke Gate 2 from inside the linked worktree
    p_g1 = _run_resume(
        wt_epic,
        env,
        "--gate",
        "1",
        "--epic",
        "wt_test",
        "--approved",
        "Spec approved for wt_test",
        "--confirm-text",
        "Approve Gate 1 spec",
    )
    assert p_g1.returncode == 0, f"stdout={p_g1.stdout}\nstderr={p_g1.stderr}"

    p_g2 = _run_resume(
        wt_epic,
        env,
        "--gate",
        "2",
        "--epic",
        "wt_test",
        "--approved",
        "Tasks confirmed",
    )
    assert p_g2.returncode == 0, f"stdout={p_g2.stdout}\nstderr={p_g2.stderr}"

    p_rev = _run_resume(
        wt_epic,
        env,
        "--revoke-gate",
        "2",
        "--epic",
        "wt_test",
    )
    assert p_rev.returncode == 0, f"stdout={p_rev.stdout}\nstderr={p_rev.stderr}"

    # Primary repository working tree must remain completely clean
    primary_status = _git(primary, env, "status", "--porcelain", "-uall")
    assert primary_status.stdout == "", f"Primary dirtied: {primary_status.stdout!r}"
    assert not (primary / ".devtool" / "GATE_LEDGER.md").exists()

    # Worktree GATE_LEDGER.md records Gate 1 and revokes Gate 2
    wt_ledger = wt_epic / ".devtool" / "GATE_LEDGER.md"
    assert wt_ledger.is_file()
    wt_ledger_text = wt_ledger.read_text(encoding="utf-8")
    assert "Spec approved for wt_test" in wt_ledger_text
    assert "REVOKED:" in wt_ledger_text

    # Gate 1 passes --check-gate from both worktree and primary; revoked Gate 2 fails from both
    for cwd_target in (wt_epic, primary):
        chk1 = _run_resume(cwd_target, env, "--check-gate", "1", "--epic", "wt_test")
        assert chk1.returncode == 0, f"cwd={cwd_target}: {chk1.stderr}"
        rec1 = json.loads(chk1.stdout.strip())
        assert rec1["gate"] == 1
        assert rec1["approved"] == "Spec approved for wt_test"

        chk2 = _run_resume(cwd_target, env, "--check-gate", "2", "--epic", "wt_test")
        assert chk2.returncode == 1, f"cwd={cwd_target}: Gate 2 should be revoked"


def test_kfhm_ar_02_untrack_if_ignored_negative_guards(tmp_path: Path) -> None:
    """[KFHM-AR-02] [Tier C - Integration] _untrack_if_ignored refuses to untrack non-ignored tracked files, already-untracked ignored files, or paths outside .devtool/state and .devtool/logs."""
    home = tmp_path / "home"
    repo = tmp_path / "repo"
    env = _isolated_env(home, repo)
    _init_git_repo(repo, env, gitignore=".devtool/state/\n.devtool/logs/\n")

    ledger = repo / ".devtool" / "PROJECT_LEDGER.md"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_text("# Ledger\n", encoding="utf-8")
    _git(repo, env, "add", ".devtool/PROJECT_LEDGER.md")
    _git(repo, env, "commit", "-q", "-m", "Track PROJECT_LEDGER.md")

    untracked_state = repo / ".devtool" / "state" / "untracked_epic.md"
    untracked_state.parent.mkdir(parents=True, exist_ok=True)
    untracked_state.write_text("# Active Epic: untracked_epic\n", encoding="utf-8")

    assert resume_context._untrack_if_ignored(repo, repo / "README.md") is False
    assert resume_context._untrack_if_ignored(repo, ledger) is False
    assert resume_context._untrack_if_ignored(repo, untracked_state) is False
    assert (
        resume_context._untrack_if_ignored(
            repo, repo / ".devtool" / "state" / "missing.md"
        )
        is False
    )

    # Non-git directory and non-ignored tracked file inside .devtool/state/
    non_git = tmp_path / "non_git"
    ng_state = non_git / ".devtool" / "state" / "a.md"
    ng_state.parent.mkdir(parents=True, exist_ok=True)
    ng_state.write_text("x\n", encoding="utf-8")
    assert resume_context._untrack_if_ignored(non_git, ng_state) is False

    repo_no_ignore = tmp_path / "repo_no_ignore"
    _init_git_repo(repo_no_ignore, env)
    tracked_state = repo_no_ignore / ".devtool" / "state" / "kept.md"
    tracked_state.parent.mkdir(parents=True, exist_ok=True)
    tracked_state.write_text("tracked non-ignored\n", encoding="utf-8")
    _git(repo_no_ignore, env, "add", ".devtool/state/kept.md")
    _git(repo_no_ignore, env, "commit", "-q", "-m", "Track state without gitignore")
    assert resume_context._untrack_if_ignored(repo_no_ignore, tracked_state) is False

    tracked_files = set(_git(repo, env, "ls-files").stdout.splitlines())
    assert "README.md" in tracked_files
    assert ".devtool/PROJECT_LEDGER.md" in tracked_files


def test_kfhm_fr_02_multibyte_utf8_truncation_preserves_next_step(
    tmp_path: Path,
) -> None:
    """[KFHM-FR-02] [Tier C - Integration] Multi-byte UTF-8 emoji and CJK state files (~18 KB) truncate cleanly at <= 4096 UTF-8 bytes without split codepoints while preserving Next Immediate Step."""
    home = tmp_path / "home"
    repo = tmp_path / "repo"
    env = _isolated_env(home, repo)
    _init_git_repo(repo, env)

    state_file = repo / ".devtool" / "state" / "utf8_epic.md"
    state_file.parent.mkdir(parents=True, exist_ok=True)
    heavy_unit = "🚀🔥🧪日本語テスト漢字" * 16
    decision_lines = "\n".join(f"- {i:03d} {heavy_unit}" for i in range(40))
    content = (
        "# Active Epic: utf8_epic\n"
        "- Role: programmer | Updated: 2026-12-17 05:00\n\n"
        "## Recent Decisions Locked:\n"
        f"{decision_lines}\n\n"
        "## Repo/Task Status:\n"
        "- Đang kiểm thử UTF-8\n\n"
        "## Next Immediate Step:\n"
        "- Kiểm tra bước kế tiếp 🚀\n"
    )
    assert len(content.encode("utf-8")) >= 18_000
    state_file.write_text(content, encoding="utf-8")

    proc = _run_resume_bytes(
        repo,
        env,
        "--compact",
        "--no-sync-title",
        "--epic",
        "utf8_epic",
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", errors="replace")
    assert len(proc.stdout) <= 4096
    decoded = proc.stdout.decode("utf-8", errors="strict")
    assert "- Kiểm tra bước kế tiếp 🚀" in decoded
    assert ".devtool/state/utf8_epic.md" in decoded

    # Force byte-cap codepoint boundary truncation directly via build_compact_context
    tight = resume_context.build_compact_context(
        repo,
        workspace_base=repo,
        epic_slug="utf8_epic",
        max_bytes=350,
    )
    tight_bytes = tight.encode("utf-8")
    assert len(tight_bytes) <= 350
    assert tight_bytes.decode("utf-8", errors="strict") == tight
    assert "- Kiểm tra bước kế tiếp 🚀" in tight


def test_complete_untracks_only_active_tree_skipping_sibling_repos_and_other_worktrees(
    tmp_path: Path,
) -> None:
    """Completing an epic untracks ignored state files only in the active git tree, never in sibling REPOS checkouts, primary checkouts, or other linked worktrees."""
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    env = _isolated_env(home, ws)

    # Case 1: Sibling REPOS isolation (ws/ai-agent-tools vs ws/D3Nexus and nested ai-agent-tools/nexus)
    active_repo = ws / "ai-agent-tools"
    sibling_repo = ws / "D3Nexus"
    nested_repo = active_repo / "nexus"

    _init_git_repo(
        active_repo,
        env,
        gitignore=".devtool/state/\n.devtool/logs/\nnexus/\n",
    )
    _init_git_repo(
        sibling_repo,
        env,
        gitignore=".devtool/state/\n.devtool/logs/\n",
    )
    _init_git_repo(
        nested_repo,
        env,
        gitignore=".devtool/state/\n.devtool/logs/\n",
    )

    for repo_path in (active_repo, sibling_repo, nested_repo):
        state_file = repo_path / ".devtool" / "state" / "sib_epic.md"
        state_file.parent.mkdir(parents=True, exist_ok=True)
        state_file.write_text(
            "# Active Epic: sib_epic\n- Role: programmer\n\n## Repo/Task Status:\n- active\n",
            encoding="utf-8",
        )
        _git(repo_path, env, "add", "-f", ".devtool/state/sib_epic.md")
        _git(repo_path, env, "commit", "-q", "-m", "Force-add ignored state file")

    p_ws = _run_resume(
        active_repo,
        env,
        "--workspace-root",
        str(ws),
        "--repo",
        "ai-agent-tools",
        "--complete",
        "sib_epic",
        "Complete active repo only",
        "--no-sync-title",
    )
    assert p_ws.returncode == 0, f"stdout={p_ws.stdout}\nstderr={p_ws.stderr}"

    p_direct = _run_resume(
        active_repo,
        env,
        "--complete",
        "sib_epic",
        "Complete active repo directly",
        "--no-sync-title",
    )
    assert p_direct.returncode == 0, (
        f"stdout={p_direct.stdout}\nstderr={p_direct.stderr}"
    )

    assert (
        _git(active_repo, env, "ls-files", "--", ".devtool/state/").stdout.strip() == ""
    )
    for untouched_repo in (sibling_repo, nested_repo):
        assert (
            _git(untouched_repo, env, "diff", "--cached", "--name-only").stdout.strip()
            == ""
        )
        assert (
            _git(
                untouched_repo,
                env,
                "ls-files",
                "--",
                ".devtool/state/sib_epic.md",
            ).stdout.strip()
            == ".devtool/state/sib_epic.md"
        )

    # Case 2: Primary checkout & other linked worktree isolation when completing inside an active linked worktree
    primary = tmp_path / "primary_iso"
    env_wt = _isolated_env(home, primary)
    _init_git_repo(
        primary,
        env_wt,
        gitignore=(
            ".devtool/state/\n"
            ".devtool/logs/\n"
            ".devtool/archive/\n"
            ".devtool/.memory.lock\n"
            ".worktrees/\n"
        ),
    )
    wt_active = primary / ".worktrees" / "wt_iso"
    wt_other = primary / ".worktrees" / "wt_other"
    _git(
        primary,
        env_wt,
        "worktree",
        "add",
        "-q",
        "-b",
        "epic/wt_iso",
        str(wt_active),
        "main",
    )
    _git(
        primary,
        env_wt,
        "worktree",
        "add",
        "-q",
        "-b",
        "epic/wt_other",
        str(wt_other),
        "main",
    )

    for wt_path in (primary, wt_active, wt_other):
        wt_state = wt_path / ".devtool" / "state" / "wt_iso.md"
        wt_state.parent.mkdir(parents=True, exist_ok=True)
        wt_state.write_text(
            "# Active Epic: wt_iso\n- Role: programmer\n\n## Repo/Task Status:\n- active\n",
            encoding="utf-8",
        )
        _git(wt_path, env_wt, "add", "-f", ".devtool/state/wt_iso.md")
        _git(wt_path, env_wt, "commit", "-q", "-m", "Force-add ignored wt_iso state")

    p_wt = _run_resume(
        wt_active,
        env_wt,
        "--complete",
        "wt_iso",
        "Complete inside wt_active",
        "--no-sync-title",
    )
    assert p_wt.returncode == 0, f"stdout={p_wt.stdout}\nstderr={p_wt.stderr}"

    assert (
        _git(
            wt_active, env_wt, "ls-files", "--", ".devtool/state/wt_iso.md"
        ).stdout.strip()
        == ""
    )
    for isolated_tree in (primary, wt_other):
        assert (
            _git(
                isolated_tree, env_wt, "diff", "--cached", "--name-only"
            ).stdout.strip()
            == ""
        )
        assert (
            _git(
                isolated_tree, env_wt, "ls-files", "--", ".devtool/state/wt_iso.md"
            ).stdout.strip()
            == ".devtool/state/wt_iso.md"
        )


def test_stamp_status_done_earliest_bold_offset_and_quoted_plain_exclusion(
    tmp_path: Path,
) -> None:
    """Earliest bold Status metadata wins by document offset across top-level and blockquoted headers, while unbolded quoted Status prose is never stamped."""
    home = tmp_path / "home"
    repo = tmp_path / "repo"
    env = _isolated_env(home, repo)
    _init_git_repo(repo, env)

    # 1. End-to-end --complete-standalone: early top-level wrapped '- **Status**:' followed later by blockquoted '> **Status**:'
    spec_path = (
        repo / "docs" / "superpowers" / "specs" / "2026-12-17-offset-order-design.md"
    )
    spec_path.parent.mkdir(parents=True, exist_ok=True)
    spec_path.write_text(
        "# Offset Order Design\n\n"
        "- **Status**: Draft (\n"
        "  wrapped header)\n"
        "  - header sub note\n\n"
        "## Quoted Callout Example\n\n"
        "> **Status**: Quoted example (\n"
        ">   quoted continuation)\n",
        encoding="utf-8",
    )
    proc = _run_resume(
        repo,
        env,
        "--complete-standalone",
        "offset_order",
        "Verify earliest status offset precedence",
        "--no-sync-title",
    )
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
    stamped_spec = spec_path.read_text(encoding="utf-8")
    assert "- **Status**: Done (" in stamped_spec
    assert "wrapped header)" not in stamped_spec
    assert "  - header sub note\n" in stamped_spec
    assert "> **Status**: Quoted example (\n>   quoted continuation)\n" in stamped_spec

    # 2. Direct helper check for exact deterministic output on header-before-quote
    header_then_quote = (
        "# Spec\n\n"
        "- **Status**: Draft (\n"
        "  wrapped header)\n\n"
        "> **Status**: Quoted example (\n"
        ">   quoted continuation)\n"
    )
    assert resume_context._stamp_status_done_in_doc(
        header_then_quote, "2026-12-17"
    ) == (
        "# Spec\n\n"
        "- **Status**: Done (2026-12-17)\n\n"
        "> **Status**: Quoted example (\n"
        ">   quoted continuation)\n"
    )

    # 3. Symmetric inverse: early top-of-file '> **Status**:' callout header followed later by body '- **Status**:' example
    quote_header_then_body = (
        "# Spec\n\n"
        "> **Status**: Draft (\n"
        ">   wrapped callout header)\n\n"
        "## Body Example\n\n"
        "- **Status**: Body example (\n"
        "  body continuation)\n"
    )
    assert resume_context._stamp_status_done_in_doc(
        quote_header_then_body, "2026-12-17"
    ) == (
        "# Spec\n\n"
        "> **Status**: Done (2026-12-17)\n\n"
        "## Body Example\n\n"
        "- **Status**: Body example (\n"
        "  body continuation)\n"
    )

    # 4. Red-Team Risk #2: unbolded '> Status:' in quoted body prose is ignored (inserts '- **Status**: Done' after H1)
    quoted_plain_only = (
        "# Spec Without Header\n\n"
        "Body paragraph quoting upstream output:\n\n"
        "> Status: Pending upstream review\n"
        ">   indented quoted detail\n"
    )
    assert resume_context._stamp_status_done_in_doc(
        quoted_plain_only, "2026-12-17"
    ) == (
        "# Spec Without Header\n\n"
        "- **Status**: Done (2026-12-17)\n\n"
        "Body paragraph quoting upstream output:\n\n"
        "> Status: Pending upstream review\n"
        ">   indented quoted detail\n"
    )
