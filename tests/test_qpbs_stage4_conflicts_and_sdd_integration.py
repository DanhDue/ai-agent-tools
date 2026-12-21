"""Tier C integration tests for Task 04: Stage 4 integration safety, multi-surface conflict audit, and SDD anchoring.

Covers: QPBS-HP-04, QPBS-EC-04, QPBS-ST-04, QPBS-AR-04, QPBS-FR-04.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
INTEGRATE_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "finishing-a-development-branch"
    / "resources"
    / "scripts"
    / "integrate_branch.py"
)
SYNC_SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
SYNC_SCRIPT = SYNC_SCRIPTS_DIR / "sync_task_status.py"
SDD_WORKSPACE_SCRIPT = (
    REPO_ROOT / "skills" / "subagent-driven-development" / "scripts" / "sdd-workspace"
)

if str(SYNC_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SYNC_SCRIPTS_DIR))

import sync_task_status as sts  # noqa: E402

GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "QPBS Dev",
    "GIT_AUTHOR_EMAIL": "qpbs@example.com",
    "GIT_COMMITTER_NAME": "QPBS Dev",
    "GIT_COMMITTER_EMAIL": "qpbs@example.com",
}


def _env(extra: dict[str, str] | None = None) -> dict[str, str]:
    merged = {**os.environ, **GIT_ENV}
    merged.pop("SDD_WORKSPACE", None)
    if extra:
        merged.update(extra)
    return merged


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
        env=_env(),
    )
    return proc.stdout.strip()


def _commit_file(cwd: Path, rel_path: str, content: str, message: str) -> str:
    target = cwd / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    _git(cwd, "add", rel_path)
    _git(cwd, "commit", "-q", "-m", message)
    return _git(cwd, "rev-parse", "HEAD")


def _init_repo_with_worktree(
    tmp_path: Path,
    branch_name: str = "epic/batch-2b",
    wt_rel: str = ".worktrees/epic-b",
) -> tuple[Path, Path]:
    main_repo = tmp_path / "repo"
    main_repo.mkdir(parents=True, exist_ok=True)
    _git(main_repo, "init", "-q", "-b", "main")
    _commit_file(main_repo, "README.md", "# Demo\n", "Initial commit")
    wt = main_repo / wt_rel
    wt.parent.mkdir(parents=True, exist_ok=True)
    _git(main_repo, "worktree", "add", "-q", str(wt), "-b", branch_name, "main")
    return main_repo, wt


def _run_integrate(cwd: Path, *args: str) -> tuple[int, dict[str, Any] | None, str]:
    proc = subprocess.run(
        [sys.executable, str(INTEGRATE_SCRIPT), *args, "--format", "json"],
        cwd=cwd,
        capture_output=True,
        text=True,
        env=_env(),
    )
    payload = json.loads(proc.stdout) if proc.stdout.strip() else None
    return proc.returncode, payload, proc.stderr


def _run_sdd_workspace(
    cwd: Path, plan_arg: str, *, extra_env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SDD_WORKSPACE_SCRIPT), plan_arg],
        cwd=cwd,
        capture_output=True,
        text=True,
        env=_env(extra_env),
    )


def _write_task(
    repo: Path,
    epic_dir: str,
    task_id: str,
    *,
    epic_slug: str,
    status: str,
    allowed_files: list[str],
    extra_body: str = "",
    mirror_in_features: bool = True,
) -> None:
    ep_path = repo / ".devtool" / "epic" / epic_dir
    ep_path.mkdir(parents=True, exist_ok=True)
    allowed_lines = "\n".join(f"- `{pat}`" for pat in allowed_files)
    content = (
        f'---\nid: "{task_id}"\nstatus: "{status}"\nepic: "{epic_slug}"\n---\n\n'
        f"# {task_id}\n\n"
        f"{extra_body}\n\n"
        f"## Files\n\nAllowed files:\n{allowed_lines}\n"
    )
    (ep_path / f"{task_id}.md").write_text(content, encoding="utf-8")
    if mirror_in_features:
        feat_dir = (
            repo / ".devtool" / "features" / "done"
            if status == "done"
            else repo / ".devtool" / "features"
        )
        feat_dir.mkdir(parents=True, exist_ok=True)
        (feat_dir / f"{task_id}.md").write_text(content, encoding="utf-8")


def test_qpbs_hp_04_hyphen_title_changed_tests_and_sdd_anchoring(
    tmp_path: Path,
) -> None:
    """Scenario: [QPBS-HP-04] [Tier C - Integration] integrate_branch accepts hyphenated scope titles and emits changed_test_files while sdd-workspace anchors main and linked worktrees to one directory."""
    main_repo, wt = _init_repo_with_worktree(tmp_path)

    _commit_file(wt, "src/mod.py", "def value() -> int:\n    return 1\n", "Add module")
    verified_sha = _commit_file(
        wt,
        "tests/test_new_feature.py",
        "def test_ok() -> None:\n    assert True\n",
        "Add feature test",
    )

    rc_vt, vt_data, vt_err = _run_integrate(wt, "verify-tier", "--base", "main")
    assert rc_vt == 0, vt_err
    assert vt_data is not None
    assert vt_data["changed_test_files"] == ["tests/test_new_feature.py"]

    rc_land, land_data, land_err = _run_integrate(
        wt,
        "land",
        "--base",
        "main",
        "--verified",
        verified_sha,
        "--title",
        "[BATCH-2B] Land feature",
    )
    assert rc_land == 0, land_err
    assert land_data is not None
    merge_sha = land_data["merge_commit"]
    assert _git(main_repo, "rev-parse", f"{merge_sha}^2") == verified_sha
    assert (
        _git(main_repo, "log", "-1", "--format=%s", merge_sha)
        == "[BATCH-2B] Land feature"
    )

    plan_rel = "docs/plans/demo.md"
    for checkout in (main_repo, wt):
        p = checkout / plan_rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# Demo plan\n", encoding="utf-8")

    res_main = _run_sdd_workspace(main_repo, plan_rel)
    res_wt = _run_sdd_workspace(wt, plan_rel)
    assert res_main.returncode == 0, res_main.stderr
    assert res_wt.returncode == 0, res_wt.stderr
    expected_dir = str((main_repo / ".superpowers" / "sdd" / "demo").resolve())
    assert res_main.stdout.strip() == expected_dir
    assert res_wt.stdout.strip() == expected_dir
    assert (main_repo / ".superpowers" / "sdd" / ".gitignore").read_text(
        encoding="utf-8"
    ) == "*\n"


def test_qpbs_ec_04_preflight_warns_sha_pinned_refs_ignoring_vi_mirrors(
    tmp_path: Path,
) -> None:
    """Scenario: [QPBS-EC-04] [Tier C - Integration] integrate_branch preflight warns on abbreviated and full SHA-pinned refs in GATE_LEDGER.md and handoff.md while ignoring *.vi.md mirrors."""
    main_repo, wt = _init_repo_with_worktree(tmp_path)

    sha1 = _commit_file(wt, "src/one.py", "ONE = 1\n", "Commit one")
    sha2 = _commit_file(wt, "src/two.py", "TWO = 2\n", "Commit two")
    sha3 = _commit_file(wt, "src/three.py", "THREE = 3\n", "Commit three")
    _commit_file(main_repo, "src/upstream.py", "UP = 1\n", "Upstream advance")

    (wt / ".devtool").mkdir(parents=True, exist_ok=True)
    (wt / ".devtool" / "GATE_LEDGER.md").write_text(
        f"| demo | PASS | {sha1[:8]} |\n", encoding="utf-8"
    )
    epic_dir = wt / ".devtool" / "epic" / "demo"
    epic_dir.mkdir(parents=True, exist_ok=True)
    (epic_dir / "handoff.md").write_text(
        f"Verified head commit: `{sha2}`\n", encoding="utf-8"
    )
    (epic_dir / "handoff.vi.md").write_text(
        f"Bản dịch tham chiếu: `{sha3}`\n", encoding="utf-8"
    )

    rc, data, stderr = _run_integrate(wt, "preflight", "--base", "main")
    assert rc == 0, stderr
    assert data is not None
    refs = data["sha_pinned_refs"]
    assert {"file": ".devtool/GATE_LEDGER.md", "sha": sha1[:8]} in refs
    assert {"file": ".devtool/epic/demo/handoff.md", "sha": sha2} in refs
    assert all(not entry["file"].endswith(".vi.md") for entry in refs)
    assert all(entry["sha"] != sha3 for entry in refs)
    assert any("--strategy merge" in w for w in data["warnings"])


def test_qpbs_st_04_rebase_strategy_merge_preserves_shas_across_verify_and_land(
    tmp_path: Path,
) -> None:
    """Scenario: [QPBS-ST-04] [Tier C - Integration] integrate_branch rebase --strategy merge preserves branch commit SHAs across merge, verify-tier, and land."""
    main_repo, wt = _init_repo_with_worktree(tmp_path)

    _commit_file(
        wt,
        "tests/test_preserved.py",
        "def test_keep_sha() -> None:\n    assert 1 == 1\n",
        "Add preserved test",
    )
    orig_sha = _commit_file(
        wt,
        ".devtool/epic/demo/handoff.md",
        "Pinned prior commit placeholder\n",
        "Record handoff",
    )
    # Pin orig_sha in handoff.md in a follow-up commit so orig_sha is a branch commit SHA
    _commit_file(
        wt,
        ".devtool/epic/demo/handoff.md",
        f"Pinned commit: {orig_sha}\n",
        "Pin orig_sha in handoff",
    )
    _commit_file(main_repo, "src/main_only.py", "MAIN = True\n", "Main advance")

    rc_merge, merge_data, merge_err = _run_integrate(
        wt, "rebase", "--base", "main", "--strategy", "merge"
    )
    assert rc_merge == 0, merge_err
    assert merge_data is not None
    assert merge_data["result"] == "complete"
    merged_head = merge_data["head"]

    # orig_sha must still be an ancestor of merged_head (zero history rewrite)
    anc = subprocess.run(
        ["git", "merge-base", "--is-ancestor", orig_sha, merged_head],
        cwd=wt,
        env=_env(),
    )
    assert anc.returncode == 0

    rc_vt, vt_data, vt_err = _run_integrate(wt, "verify-tier", "--base", "main")
    assert rc_vt == 0, vt_err
    assert vt_data is not None
    assert vt_data["tier"] == "clean"
    assert vt_data["candidate_sha"] == merged_head
    assert vt_data["changed_test_files"] == ["tests/test_preserved.py"]

    rc_land, land_data, land_err = _run_integrate(
        wt,
        "land",
        "--base",
        "main",
        "--verified",
        merged_head,
        "--title",
        "[BATCH-2B] Merge preserving SHAs",
    )
    assert rc_land == 0, land_err
    assert land_data is not None
    assert _git(main_repo, "rev-parse", "main^{tree}") == _git(
        wt, "rev-parse", f"{merged_head}^{{tree}}"
    )
    assert (main_repo / "tests" / "test_preserved.py").is_file()
    assert (main_repo / "src" / "main_only.py").is_file()


def test_qpbs_ar_04_check_epic_file_conflicts_contract_and_analyze_isolation(
    tmp_path: Path,
) -> None:
    """Scenario: [QPBS-AR-04] [Tier C - Integration] check_epic_file_conflicts preserves its exact dict[str, list[str]] contract while analyze_epic_conflicts isolates extended diagnostics."""
    repo = tmp_path / "repo"
    repo.mkdir(parents=True, exist_ok=True)

    _write_task(
        repo,
        "epic_target",
        "task_01_target",
        epic_slug="epic_target",
        status="backlog",
        allowed_files=["src/app.py"],
    )
    _write_task(
        repo,
        "epic_other",
        "task_01_other",
        epic_slug="epic_other",
        status="in-progress",
        allowed_files=["src/app.py"],
    )
    plans_dir = repo / "docs" / "superpowers" / "plans"
    plans_dir.mkdir(parents=True, exist_ok=True)
    (plans_dir / "p2.md").write_text(
        "# Plan 2\n\n- Touch `src/app.py`\n", encoding="utf-8"
    )

    legacy = sts.check_epic_file_conflicts(repo, "epic_target")
    assert legacy == {"epic_other": ["src/app.py"]}

    analysis = sts.analyze_epic_conflicts(repo, "epic_target")
    assert analysis["active_conflicts"] == {"epic_other": ["src/app.py"]}
    assert analysis["off_board_overlaps"] == {
        "docs/superpowers/plans/p2.md": ["src/app.py"]
    }
    assert "skipped_backlog_epics" in analysis
    assert "sibling_ordering_notes" in analysis
    assert "runtime_surface_warnings" in analysis

    _git(repo, "init", "-q", "-b", "main")
    cli_res = subprocess.run(
        [sys.executable, str(SYNC_SCRIPT), "check-conflicts", "epic_target", "--json"],
        cwd=repo,
        capture_output=True,
        text=True,
        env=_env(),
    )
    assert cli_res.returncode == 1
    cli_data = json.loads(cli_res.stdout)
    assert cli_data["active_conflicts"] == {"epic_other": ["src/app.py"]}
    assert cli_data["off_board_overlaps"] == {
        "docs/superpowers/plans/p2.md": ["src/app.py"]
    }


def test_qpbs_fr_04_rebase_strategy_merge_conflict_refuses_verify_and_aborts_cleanly(
    tmp_path: Path,
) -> None:
    """Scenario: [QPBS-FR-04] [Tier C - Integration] integrate_branch rebase --strategy merge stops with exit 2 on merge conflicts, refuses verify-tier mid-merge, and restores backup cleanly on --abort."""
    main_repo, wt = _init_repo_with_worktree(tmp_path)

    _commit_file(main_repo, "src/conflict.py", "VAL = 'base'\n", "Add conflict base")
    _git(wt, "merge", "-q", "--ff-only", "main")

    epic_head = _commit_file(
        wt, "src/conflict.py", "VAL = 'epic'\n", "Epic edit conflict.py"
    )
    _commit_file(
        main_repo, "src/conflict.py", "VAL = 'main'\n", "Main edit conflict.py"
    )

    rc_m, m_data, _ = _run_integrate(
        wt, "rebase", "--base", "main", "--strategy", "merge"
    )
    assert rc_m == 2
    assert m_data is not None
    assert m_data["result"] == "stopped"
    assert m_data["conflicts"] == [{"path": "src/conflict.py", "tag": "review"}]

    # Preflight reports merge-in-progress
    rc_pf, pf_data, _ = _run_integrate(wt, "preflight", "--base", "main")
    assert rc_pf == 0
    assert pf_data is not None
    assert pf_data["predicted_tier"] == "merge-in-progress"

    # verify-tier refuses with exit 3 mid-merge
    rc_vt, _, vt_err = _run_integrate(wt, "verify-tier", "--base", "main")
    assert rc_vt == 3
    assert "merge is in progress" in vt_err

    # land also refuses with exit 3 mid-merge
    rc_land, _, land_err = _run_integrate(
        wt,
        "land",
        "--base",
        "main",
        "--verified",
        epic_head,
        "--title",
        "[BATCH-2B] Should refuse mid-merge",
    )
    assert rc_land == 3
    assert "merge is in progress" in land_err

    # --abort exits 0 restoring HEAD to backup/<branch> with a clean tree
    rc_ab, ab_data, ab_err = _run_integrate(wt, "rebase", "--base", "main", "--abort")
    assert rc_ab == 0, ab_err
    assert ab_data is not None
    assert ab_data["result"] == "aborted"
    assert ab_data["restored_to_backup"] is True
    assert _git(wt, "rev-parse", "HEAD") == epic_head
    assert _git(wt, "rev-parse", "backup/epic/batch-2b") == epic_head
    assert _git(wt, "status", "--porcelain") == ""


def test_rebase_strategy_merge_conflict_continue_and_verify_conflicts_tier(
    tmp_path: Path,
) -> None:
    """Resolving a --strategy merge conflict and running --continue completes the merge and classifies verify-tier as conflicts."""
    main_repo, wt = _init_repo_with_worktree(tmp_path)

    _commit_file(main_repo, "src/conflict.py", "VAL = 'base'\n", "Add conflict base")
    _git(wt, "merge", "-q", "--ff-only", "main")

    _commit_file(wt, "src/conflict.py", "VAL = 'epic'\n", "Epic edit")
    _commit_file(
        wt,
        "tests/test_conflict.py",
        "def test_c() -> None:\n    assert True\n",
        "Add conflict test",
    )
    _commit_file(main_repo, "src/conflict.py", "VAL = 'main'\n", "Main edit")

    rc_m, _, _ = _run_integrate(wt, "rebase", "--base", "main", "--strategy", "merge")
    assert rc_m == 2

    (wt / "src" / "conflict.py").write_text("VAL = 'both'\n", encoding="utf-8")
    _git(wt, "add", "src/conflict.py")

    rc_cont, cont_data, cont_err = _run_integrate(
        wt, "rebase", "--base", "main", "--continue"
    )
    assert rc_cont == 0, cont_err
    assert cont_data is not None
    assert cont_data["result"] == "complete"

    rc_vt, vt_data, vt_err = _run_integrate(wt, "verify-tier", "--base", "main")
    assert rc_vt == 0, vt_err
    assert vt_data is not None
    assert vt_data["tier"] == "conflicts"
    assert vt_data["changed_test_files"] == ["tests/test_conflict.py"]


def test_analyze_epic_conflicts_off_board_sentinel_exclusions_and_cli_json(
    tmp_path: Path,
) -> None:
    """analyze_epic_conflicts reports off-board plan/state overlaps while excluding sentinels, locks, jsonl, *.vi.md, and on-board epic state files."""
    repo = tmp_path / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")

    _write_task(
        repo,
        "epic_a",
        "task_01_a",
        epic_slug="epic_a",
        status="todo",
        allowed_files=["src/shared.py"],
    )

    plans_dir = repo / "docs" / "superpowers" / "plans"
    plans_dir.mkdir(parents=True, exist_ok=True)
    (plans_dir / "p1.md").write_text(
        "# Off-board Plan\n\n- Edit `src/shared.py`\n", encoding="utf-8"
    )
    (plans_dir / "p1.vi.md").write_text(
        "# Vietnamese mirror\n\n- `src/shared.py`\n", encoding="utf-8"
    )

    state_dir = repo / ".devtool" / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "scratch_work.md").write_text(
        "Currently modifying `src/shared.py`.\n", encoding="utf-8"
    )
    # All of these MUST be excluded:
    for ignored_name in (
        "quality_active.json",
        "review_runtime.json",
        "pending_decision.json",
        "full_auto_mode.json",
        "gate_ledger.jsonl",
        "worker.heartbeat.json",
        "run.pipeline.json",
        "run.lock",
        "draft.tmp",
        ".tmp-scratch.md",
        "epic_a.md",
        "scratch_work.vi.md",
    ):
        (state_dir / ignored_name).write_text(
            '{"file": "src/shared.py"}\n', encoding="utf-8"
        )

    proc = subprocess.run(
        [sys.executable, str(SYNC_SCRIPT), "check-conflicts", "epic_a", "--json"],
        cwd=repo,
        capture_output=True,
        text=True,
        env=_env(),
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["active_conflicts"] == {}
    assert data["off_board_overlaps"] == {
        ".devtool/state/scratch_work.md": ["src/shared.py"],
        "docs/superpowers/plans/p1.md": ["src/shared.py"],
    }


def test_analyze_epic_conflicts_sibling_ordering_backlog_and_runtime_surfaces(
    tmp_path: Path,
) -> None:
    """check-conflicts --json reports skipped backlog epics, sibling HLD ordering notes with Status, and shared runtime-surface warnings while ignoring *.vi.md."""
    repo = tmp_path / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")

    _write_task(
        repo,
        "epic_a",
        "task_01_a",
        epic_slug="epic_a",
        status="todo",
        allowed_files=["lib/features/player/player_sheet.dart"],
        extra_body="Contract: dismiss the open sheet on swipe.",
    )
    (repo / ".devtool" / "epic" / "epic_a" / "epic_a.md").write_text(
        "# Epic A\n\n- **Status**: In Progress\n", encoding="utf-8"
    )

    _write_task(
        repo,
        "epic_b",
        "task_01_b",
        epic_slug="epic_b",
        status="backlog",
        allowed_files=["lib/features/settings/theme.dart"],
    )
    (repo / ".devtool" / "epic" / "epic_b" / "epic_b.md").write_text(
        "# Epic B\n\n- **Status**: Packaged (queued)\n\n"
        "Queue note: epic_a must rebase on epic_b before landing.\n",
        encoding="utf-8",
    )
    (repo / ".devtool" / "epic" / "epic_b" / "epic_b.vi.md").write_text(
        "# Epic B VI\n\n- **Status**: Packaged (queued)\n\n"
        "epic_a must rebase on epic_b (vi mirror)\n",
        encoding="utf-8",
    )

    _write_task(
        repo,
        "epic_c",
        "task_01_c",
        epic_slug="epic_c",
        status="in-progress",
        allowed_files=["lib/features/player/player_header.dart"],
        extra_body="Uses navigator to pop the current modal when header closes.",
    )
    (repo / ".devtool" / "epic" / "epic_c" / "epic_c.md").write_text(
        "# Epic C\n\n- **Status**: In Progress\n", encoding="utf-8"
    )

    proc = subprocess.run(
        [sys.executable, str(SYNC_SCRIPT), "check-conflicts", "epic_a", "--json"],
        cwd=repo,
        capture_output=True,
        text=True,
        env=_env(),
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["active_conflicts"] == {}
    assert data["skipped_backlog_epics"] == ["epic_b"]
    assert any(
        n["epic"] == "epic_b"
        and n["status"] == "Packaged (queued)"
        and "epic_a must rebase on epic_b" in n["note"]
        and not n["file"].endswith(".vi.md")
        for n in data["sibling_ordering_notes"]
    )
    assert any(
        w["epic"] == "epic_c"
        and "lib/features/player" in w["shared_dirs"]
        and "navigator" in w["surfaces"]
        and "sheet" in w["surfaces"]
        for w in data["runtime_surface_warnings"]
    )


def test_sdd_workspace_env_override_per_slug_isolation_and_error_handling(
    tmp_path: Path,
) -> None:
    """sdd-workspace honors SDD_WORKSPACE as a base dir appending /<slug>, works in non-worktree repos, and exits 2 on missing plans."""
    repo = tmp_path / "plain_repo"
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    plan_a = repo / "docs" / "plan-a.md"
    plan_b = repo / "docs" / "plan-b.md"
    plan_a.parent.mkdir(parents=True, exist_ok=True)
    plan_a.write_text("# Plan A\n", encoding="utf-8")
    plan_b.write_text("# Plan B\n", encoding="utf-8")

    # Missing plan fails with exit 2
    res_missing = _run_sdd_workspace(repo, str(tmp_path / "nonexistent.md"))
    assert res_missing.returncode == 2
    assert "no such plan file" in res_missing.stderr

    # Non-worktree repo resolves to <repo>/.superpowers/sdd/<slug>
    res_plain = _run_sdd_workspace(repo, str(plan_a))
    assert res_plain.returncode == 0, res_plain.stderr
    assert res_plain.stdout.strip() == str(
        (repo / ".superpowers" / "sdd" / "plan-a").resolve()
    )
    assert (repo / ".superpowers" / "sdd" / ".gitignore").is_file()

    # SDD_WORKSPACE env override preserves per-slug isolation
    custom_base = tmp_path / "custom_sdd"
    res_a = _run_sdd_workspace(
        repo, str(plan_a), extra_env={"SDD_WORKSPACE": str(custom_base)}
    )
    res_b = _run_sdd_workspace(
        repo, str(plan_b), extra_env={"SDD_WORKSPACE": str(custom_base)}
    )
    assert res_a.returncode == 0, res_a.stderr
    assert res_b.returncode == 0, res_b.stderr
    assert res_a.stdout.strip() == str((custom_base / "plan-a").resolve())
    assert res_b.stdout.strip() == str((custom_base / "plan-b").resolve())
    assert res_a.stdout.strip() != res_b.stdout.strip()
