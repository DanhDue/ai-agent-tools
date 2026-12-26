"""Tier C integration and acceptance tests for Task 04: worktree-gc DerivedData reaper, multi-clone pruning, skill docs, and verify.sh §45.

Covers BDD Scenarios:
- DWPC-EC-04: worktree-gc --prune-cache-dir rejects non-regenerable or traversal paths and preserves active working/review slots
- DWPC-AR-03: Darwin Xcode DerivedData reaper removes only orphaned .worktrees/* entries for the target repo while preserving active checkouts, sibling repos, and ModuleCache
- DWPC-FR-02: worktree-gc --apply --prune-caches reaps DerivedData of MERGED_CLEAN worktrees removed in the same GC transaction and honors active writer locks
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
GC_SCRIPT = SCRIPTS_DIR / "worktree_gc.py"
STORAGE_SCRIPT = SCRIPTS_DIR / "_worktree_storage.py"
USING_WORKTREES_SKILL = REPO_ROOT / "skills" / "using-git-worktrees" / "SKILL.md"
VERIFY_SH = SCRIPTS_DIR / "verify.sh"

SUITE_ENTRY_RE = re.compile(
    r'\(\s*"(\d+)",\s*"(unittest|pytest|script)",\s*"([^"]+)",\s*(\d+),\s*(True|False)\s*\)'
)

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _load_canonical_module(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception:
        sys.modules.pop(name, None)
        raise
    return mod


def _gc_mod() -> Any:
    return _load_canonical_module("worktree_gc", GC_SCRIPT)


def _ws_mod() -> Any:
    return _load_canonical_module("_worktree_storage", STORAGE_SCRIPT)


def _git_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("GIT_", "D3NEXUS_XCODE_DERIVED_DATA_DIR"))
    }
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_AUTHOR_NAME"] = "DWPC Test"
    env["GIT_AUTHOR_EMAIL"] = "dwpc@example.invalid"
    env["GIT_COMMITTER_NAME"] = "DWPC Test"
    env["GIT_COMMITTER_EMAIL"] = "dwpc@example.invalid"
    if extra:
        env.update(extra)
    return env


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        env=_git_env(),
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert proc.returncode == 0, (
        f"git {' '.join(args)} failed in {repo}: {proc.stderr or proc.stdout}"
    )
    return proc.stdout.strip()


def _init_repo(repo: Path, *, branch: str = "main") -> Path:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", branch)
    _git(repo, "config", "user.name", "DWPC Test")
    _git(repo, "config", "user.email", "dwpc@example.invalid")
    return repo


def _commit_all(repo: Path, message: str = "commit") -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)


def _add_worktree(
    repo: Path, wt_path: Path, branch: str, start_point: str = "HEAD"
) -> Path:
    wt_path.parent.mkdir(parents=True, exist_ok=True)
    _git(repo, "worktree", "add", "-q", "-b", branch, str(wt_path), start_point)
    return wt_path


def _write_plist(path: Path, payload: dict[str, Any], *, binary: bool = True) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fmt = plistlib.FMT_BINARY if binary else plistlib.FMT_XML
    with path.open("wb") as fh:
        plistlib.dump(payload, fh, fmt=fmt)
    return path


def _make_dd_entry(
    dd_root: Path,
    name: str,
    workspace_path: str,
    *,
    binary: bool = True,
    payload_bytes: int = 256,
) -> Path:
    entry = dd_root / name
    entry.mkdir(parents=True, exist_ok=True)
    _write_plist(entry / "info.plist", {"WorkspacePath": workspace_path}, binary=binary)
    (entry / "Build" / "Products").mkdir(parents=True, exist_ok=True)
    (entry / "Build" / "Products" / "artifact.bin").write_bytes(b"x" * payload_bytes)
    return entry


def _seed_target_cache(checkout: Path, marker: str) -> Path:
    target_dir = checkout / "target" / "debug"
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / "artifact.o").write_bytes(marker.encode("utf-8"))
    return checkout / "target"


def _write_heartbeat(
    repo: Path,
    epic_slug: str,
    *,
    updated_at: datetime,
    slots: dict[str, dict[str, Any]],
) -> Path:
    hb_path = repo / ".devtool" / "state" / f"{epic_slug}.heartbeat.json"
    hb_path.parent.mkdir(parents=True, exist_ok=True)
    hb_path.write_text(
        json.dumps(
            {
                "epic_slug": epic_slug,
                "updated_at": updated_at.isoformat(),
                "slots": slots,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return hb_path


def _isolate_home_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_home = tmp_path / "_isolated_home"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("REAL_HOME", str(fake_home))
    monkeypatch.delenv("D3NEXUS_XCODE_DERIVED_DATA_DIR", raising=False)
    monkeypatch.delenv("D3NEXUS_DERIVED_DATA_GC", raising=False)


# ---------------------------------------------------------------------------
# Covered BDD Scenarios (DWPC-AR-03, DWPC-EC-04, DWPC-FR-02) & Acceptance
# ---------------------------------------------------------------------------


class TestDwpcWorktreeGcAndAcceptance_Integration:
    """Tier C1 integration tests for worktree-gc DerivedData reaper, multi-clone pruning, skill docs, and verify.sh §45."""

    def test_dwpc_ar_03_darwin_derived_data_reaper_isolates_orphaned_worktrees(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """[DWPC-AR-03] Darwin Xcode DerivedData reaper removes only orphaned .worktrees/* entries for the target repo while preserving active checkouts, sibling repos, and ModuleCache."""
        _isolate_home_env(monkeypatch, tmp_path)
        gc = _gc_mod()

        repo_a = _init_repo(tmp_path / "repo_a", branch="main")
        (repo_a / ".gitignore").write_text(
            ".worktrees/\n.devtool/state/\n", encoding="utf-8"
        )
        (repo_a / "README.md").write_text("# Repo A\n", encoding="utf-8")
        _commit_all(repo_a, "init repo_a")

        repo_b = _init_repo(tmp_path / "repo_b", branch="main")
        (repo_b / "README.md").write_text("# Repo B\n", encoding="utf-8")
        _commit_all(repo_b, "init repo_b")

        hub = tmp_path / "D3Nexus"
        hub.mkdir(parents=True, exist_ok=True)
        (hub / "README.md").write_text("# Hub\n", encoding="utf-8")

        # Active worktree directory (unmerged epic branch) and bridge symlink inside repo_a/.worktrees
        live_wt = _add_worktree(
            repo_a, repo_a / ".worktrees" / "live_epic", "epic/live_epic"
        )
        (live_wt / "feature.txt").write_text(
            "in-progress epic work\n", encoding="utf-8"
        )
        _commit_all(live_wt, "in-progress epic commit")
        os.symlink("../../D3Nexus", repo_a / ".worktrees" / "D3Nexus")

        dd_dir = tmp_path / "DerivedData"
        dd_dir.mkdir(parents=True, exist_ok=True)

        # 1. Active root checkout (binary plist)
        runner_root = _make_dd_entry(
            dd_dir,
            "Runner-root",
            f"{repo_a.resolve()}/ios/Runner.xcworkspace",
            binary=True,
        )
        # 2. Existing worktree directory (XML plist)
        runner_livewt = _make_dd_entry(
            dd_dir,
            "Runner-livewt",
            f"{repo_a.resolve()}/.worktrees/live_epic/ios/Runner.xcworkspace",
            binary=False,
        )
        # 3. Existing bridge symlink (binary plist)
        runner_bridge = _make_dd_entry(
            dd_dir,
            "Runner-bridge",
            f"{repo_a.resolve()}/.worktrees/D3Nexus/ios/Runner.xcworkspace",
            binary=True,
        )
        # 4. Deleted worktree for repo_a (binary plist) — the ONLY orphan to reap
        runner_deadslot = _make_dd_entry(
            dd_dir,
            "Runner-deadslot",
            f"{repo_a.resolve()}/.worktrees/old_epic-slot-1/ios/Runner.xcworkspace",
            binary=True,
            payload_bytes=512,
        )
        # 5. Deleted worktree for sibling repo_b (binary plist) — must be preserved
        runner_otherrepo = _make_dd_entry(
            dd_dir,
            "Runner-otherrepo",
            f"{repo_b.resolve()}/.worktrees/deleted_other/ios/Runner.xcworkspace",
            binary=True,
        )
        # 6. Shared ModuleCache.noindex (no plist) and SymlinkedRunner (symlink to outside orphan dir)
        module_cache = dd_dir / "ModuleCache.noindex"
        module_cache.mkdir(parents=True, exist_ok=True)
        (module_cache / "cache.pcm").write_bytes(b"pcm-bytes")

        symlink_target = tmp_path / "external_runner_target"
        _write_plist(
            symlink_target / "info.plist",
            {
                "WorkspacePath": f"{repo_a.resolve()}/.worktrees/gone_via_link/ios/Runner.xcworkspace"
            },
            binary=True,
        )
        symlinked_runner = dd_dir / "SymlinkedRunner"
        os.symlink(str(symlink_target), symlinked_runner)

        # Dry-run pass
        capsys.readouterr()
        rc_dry = gc.main(
            ["--repo-root", str(repo_a), "--dry-run", "--json"],
            platform="darwin",
            derived_data_root=dd_dir,
        )
        dry_out = capsys.readouterr().out
        assert rc_dry == 0
        dry_payload = json.loads(dry_out)
        assert dry_payload["mode"] == "dry-run"
        dry_repo = dry_payload["repos"][0]
        dry_dd = dry_repo["orphaned_derived_data"]
        assert [item["name"] for item in dry_dd] == ["Runner-deadslot"]
        assert dry_dd[0]["action"] == "would_remove"
        assert dry_dd[0]["removed"] is False
        assert dry_dd[0]["logical_bytes"] >= 512
        assert runner_deadslot.is_dir()

        # Apply + prune-caches pass
        capsys.readouterr()
        rc_apply = gc.main(
            ["--repo-root", str(repo_a), "--apply", "--prune-caches", "--json"],
            platform="darwin",
            derived_data_root=dd_dir,
        )
        apply_out = capsys.readouterr().out
        assert rc_apply == 0
        apply_payload = json.loads(apply_out)
        assert apply_payload["mode"] == "apply+prune-caches"
        apply_dd = apply_payload["repos"][0]["orphaned_derived_data"]
        assert [item["name"] for item in apply_dd] == ["Runner-deadslot"]
        assert apply_dd[0]["action"] == "removed"
        assert apply_dd[0]["removed"] is True

        assert not runner_deadslot.exists()
        assert runner_root.is_dir()
        assert runner_livewt.is_dir()
        assert runner_bridge.is_dir()
        assert runner_otherrepo.is_dir()
        assert (module_cache / "cache.pcm").is_file()
        assert symlinked_runner.is_symlink()
        assert (symlink_target / "info.plist").is_file()

    def test_dwpc_ec_04_prune_cache_dir_rejects_invalid_and_preserves_live_slots(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """[DWPC-EC-04] worktree-gc --prune-cache-dir rejects non-regenerable or traversal paths and preserves active working/review slots."""
        _isolate_home_env(monkeypatch, tmp_path)
        gc = _gc_mod()

        repo = _init_repo(tmp_path / "repo", branch="main")
        (repo / ".gitignore").write_text(
            ".worktrees/\n.devtool/state/\ntarget/\nsecureFiles/\n", encoding="utf-8"
        )
        (repo / "src").mkdir(parents=True)
        (repo / "src" / "lib.rs").write_text(
            "pub fn v() -> i32 { 1 }\n", encoding="utf-8"
        )
        _commit_all(repo, "init repo")

        # Primary checkout caches: target/ and secureFiles/
        _seed_target_cache(repo, "primary-target")
        (repo / "secureFiles").mkdir(parents=True)
        (repo / "secureFiles" / "google-services.json").write_text(
            '{"secret": true}\n', encoding="utf-8"
        )

        # Idle slot worktree with stale heartbeat (> LIVE_HEARTBEAT_WINDOW_SEC) and status "idle"
        idle_slot = _add_worktree(
            repo, repo / ".worktrees" / "epic_b-slot-1", "epic/epic_b-slot-1"
        )
        _seed_target_cache(idle_slot, "idle-slot-target")
        now = datetime.now(timezone.utc)
        _write_heartbeat(
            repo,
            "epic_b",
            updated_at=now - timedelta(seconds=gc.LIVE_HEARTBEAT_WINDOW_SEC + 3600),
            slots={"slot-1": {"status": "idle", "path": str(idle_slot.resolve())}},
        )

        # Inactive unmerged worktree
        epic_old = _add_worktree(
            repo, repo / ".worktrees" / "epic_old", "epic/epic_old"
        )
        (epic_old / "src" / "old.rs").write_text("pub fn old() {}\n", encoding="utf-8")
        _commit_all(epic_old, "unmerged commit on epic_old")
        _seed_target_cache(epic_old, "epic-old-target")

        # Live working slot with active epic_a heartbeat
        live_slot = _add_worktree(
            repo, repo / ".worktrees" / "epic_a-slot-2", "epic/epic_a-slot-2"
        )
        _seed_target_cache(live_slot, "live-slot-target")
        _write_heartbeat(
            repo,
            "epic_a",
            updated_at=now,
            slots={"slot-2": {"status": "working", "path": str(live_slot.resolve())}},
        )

        dd_dir = tmp_path / "EmptyDerivedData"
        dd_dir.mkdir(parents=True, exist_ok=True)

        # Reject non-regenerable, traversal, path-separator, dot, and empty values with exit code 2
        for bad_name in ("secureFiles", "../outside", "a/b", "a\\b", ".", "..", "   "):
            capsys.readouterr()
            rc_bad = gc.main(
                [
                    "--repo-root",
                    str(repo),
                    "--prune-caches",
                    "--prune-cache-dir",
                    bad_name,
                ],
                platform="darwin",
                derived_data_root=dd_dir,
            )
            captured = capsys.readouterr()
            assert rc_bad == 2, f"expected exit 2 for {bad_name!r}, got {rc_bad}"
            assert captured.err.strip()
            assert (repo / "secureFiles" / "google-services.json").is_file()
            assert (repo / "target" / "debug" / "artifact.o").is_file()
            assert (idle_slot / "target" / "debug" / "artifact.o").is_file()
            assert (epic_old / "target" / "debug" / "artifact.o").is_file()
            assert (live_slot / "target" / "debug" / "artifact.o").is_file()

        # Valid --prune-cache-dir target with --prune-caches --json
        capsys.readouterr()
        rc_ok = gc.main(
            [
                "--repo-root",
                str(repo),
                "--quiet-hours",
                "0",
                "--prune-caches",
                "--prune-cache-dir",
                "target",
                "--json",
            ],
            platform="darwin",
            derived_data_root=dd_dir,
        )
        out = capsys.readouterr().out
        assert rc_ok == 0
        payload = json.loads(out)
        assert payload["mode"] == "prune-caches"
        repo_rep = payload["repos"][0]

        assert isinstance(repo_rep["reclaimed_bytes"], int)
        assert repo_rep["reclaimed_bytes"] >= 0
        actions = repo_rep["named_cache_actions"]
        assert "pruned:repo_root:target" in actions
        assert "pruned:epic_b-slot-1:target" in actions
        assert "pruned:epic_old:target" in actions
        assert not any("epic_a-slot-2" in act for act in actions)

        assert not (repo / "target").exists()
        assert not (idle_slot / "target").exists()
        assert not (epic_old / "target").exists()
        assert (live_slot / "target" / "debug" / "artifact.o").is_file()
        assert (repo / "secureFiles" / "google-services.json").is_file()

    def test_dwpc_fr_02_apply_prune_caches_reaps_merged_derived_data_and_honors_writer_locks(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """[DWPC-FR-02] worktree-gc --apply --prune-caches reaps DerivedData of MERGED_CLEAN worktrees removed in the same GC transaction and honors active writer locks."""
        _isolate_home_env(monkeypatch, tmp_path)
        gc = _gc_mod()
        # The test holds the writer lock itself, so it has a file open in the worktree and `lsof` would show it.
        monkeypatch.setattr(gc._worktree_usage, "in_use", lambda *a, **k: None)

        repo = _init_repo(tmp_path / "repo", branch="main")
        (repo / ".gitignore").write_text(
            ".worktrees/\n.devtool/state/\ntarget/\n", encoding="utf-8"
        )
        (repo / "src").mkdir(parents=True)
        (repo / "src" / "main.rs").write_text("fn main() {}\n", encoding="utf-8")
        _commit_all(repo, "init repo")

        # MERGED_CLEAN worktree with synthetic DerivedData pointing to it
        merged_wt = _add_worktree(
            repo, repo / ".worktrees" / "merged_epic", "epic/merged_epic"
        )
        dd_dir = tmp_path / "DerivedData"
        runner_merged = _make_dd_entry(
            dd_dir,
            "Runner-merged",
            f"{merged_wt.resolve()}/ios/Runner.xcworkspace",
            binary=True,
            payload_bytes=1024,
        )

        # INACTIVE_UNMERGED worktree with target/debug/.cargo-lock held by an exclusive flock
        paused_wt = _add_worktree(
            repo, repo / ".worktrees" / "paused_epic", "epic/paused_epic"
        )
        (paused_wt / "src" / "paused.rs").write_text(
            "pub fn p() {}\n", encoding="utf-8"
        )
        _commit_all(paused_wt, "unmerged paused commit")
        _seed_target_cache(paused_wt, "locked-paused-target")
        lock_file = paused_wt / "target" / "debug" / ".cargo-lock"
        lock_file.write_bytes(b"")

        lock_fd = os.open(lock_file, os.O_RDWR)
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

            capsys.readouterr()
            rc = gc.main(
                [
                    "--repo-root",
                    str(repo),
                    "--quiet-hours",
                    "0",
                    "--apply",
                    "--prune-caches",
                    "--prune-cache-dir",
                    "target",
                    "--json",
                ],
                platform="darwin",
                derived_data_root=dd_dir,
            )
            out = capsys.readouterr().out
        finally:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
            os.close(lock_fd)

        assert rc == 0
        payload = json.loads(out)
        assert payload["mode"] == "apply+prune-caches"
        repo_rep = payload["repos"][0]

        by_name = {entry["name"]: entry for entry in repo_rep["entries"]}
        assert by_name["merged_epic"]["bucket"] == "MERGED_CLEAN"
        assert "removed" in by_name["merged_epic"]["actions"]
        assert not merged_wt.exists()

        # DerivedData/Runner-merged reaped in the same GC transaction after apply_removals
        dd_items = repo_rep["orphaned_derived_data"]
        assert [item["name"] for item in dd_items] == ["Runner-merged"]
        assert dd_items[0]["action"] == "removed"
        assert dd_items[0]["removed"] is True
        assert not runner_merged.exists()

        # Active writer lock honored in both named_cache_actions and _prune_caches_unlocked
        assert (paused_wt / "target" / "debug" / "artifact.o").is_file()
        assert (
            "skipped:active_lock:paused_epic:target" in repo_rep["named_cache_actions"]
        )
        assert "skipped:active_lock:target" in by_name["paused_epic"]["actions"]

    def test_dwpc_prune_cache_dir_dry_run_tracked_dirty_slots_env_override_and_text_report(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """Covers --prune-cache-dir dry-run, tracked cache skip, idle untracked vs dirty tracked slots, review slot protection, env DerivedData override, and text output."""
        _isolate_home_env(monkeypatch, tmp_path)
        gc = _gc_mod()

        repo = _init_repo(tmp_path / "repo", branch="main")
        (repo / ".gitignore").write_text(
            ".worktrees/\n.devtool/state/\ntarget/\n", encoding="utf-8"
        )
        (repo / "src").mkdir(parents=True)
        (repo / "src" / "app.rs").write_text("fn app() {}\n", encoding="utf-8")
        # Tracked build/ file must never be pruned even when requested via --prune-cache-dir build
        (repo / "build").mkdir(parents=True)
        (repo / "build" / "tracked.txt").write_text("tracked\n", encoding="utf-8")
        _commit_all(repo, "init repo")
        _seed_target_cache(repo, "primary")

        now = datetime.now(timezone.utc)
        stale_ts = now - timedelta(seconds=gc.LIVE_HEARTBEAT_WINDOW_SEC + 7200)

        # Idle slot with an untracked scratch file (DIRTY_PROTECTED by untracked, but tracked files clean -> eligible!)
        idle_untracked = _add_worktree(
            repo, repo / ".worktrees" / "epic_u-slot-1", "epic/epic_u-slot-1"
        )
        (idle_untracked / "scratch.tmp").write_text("untracked\n", encoding="utf-8")
        _seed_target_cache(idle_untracked, "idle-untracked")
        _write_heartbeat(
            repo,
            "epic_u",
            updated_at=stale_ts,
            slots={"slot-1": {"status": "idle", "path": str(idle_untracked.resolve())}},
        )

        # Idle slot with a modified tracked file -> NOT eligible!
        dirty_slot = _add_worktree(
            repo, repo / ".worktrees" / "epic_d-slot-1", "epic/epic_d-slot-1"
        )
        (dirty_slot / "src" / "app.rs").write_text(
            "fn changed() {}\n", encoding="utf-8"
        )
        _seed_target_cache(dirty_slot, "dirty-tracked-slot")
        _write_heartbeat(
            repo,
            "epic_d",
            updated_at=stale_ts,
            slots={"slot-1": {"status": "idle", "path": str(dirty_slot.resolve())}},
        )

        # Review slot (even with old timestamp) -> protected by live review status!
        review_slot = _add_worktree(
            repo, repo / ".worktrees" / "epic_r-slot-1", "epic/epic_r-slot-1"
        )
        _seed_target_cache(review_slot, "review-slot")
        _write_heartbeat(
            repo,
            "epic_r",
            updated_at=stale_ts,
            slots={"slot-1": {"status": "review", "path": str(review_slot.resolve())}},
        )

        # Synthetic DerivedData wired via D3NEXUS_XCODE_DERIVED_DATA_DIR env var
        dd_dir = tmp_path / "EnvDerivedData"
        orphan_dd = _make_dd_entry(
            dd_dir,
            "Runner-env-orphan",
            f"{repo.resolve()}/.worktrees/deleted_env/ios/Runner.xcworkspace",
            binary=True,
        )

        # 1) Non-Darwin platform with derived_data_root=None and unset env skips DerivedData
        capsys.readouterr()
        rc_linux = gc.main(
            ["--repo-root", str(repo), "--dry-run", "--json"],
            platform="linux",
        )
        linux_payload = json.loads(capsys.readouterr().out)
        assert rc_linux == 0
        assert linux_payload["repos"][0]["orphaned_derived_data"] == []

        # Explicit D3NEXUS_XCODE_DERIVED_DATA_DIR override is honored on any platform
        monkeypatch.setenv("D3NEXUS_XCODE_DERIVED_DATA_DIR", str(dd_dir))
        capsys.readouterr()
        rc_linux_env = gc.main(
            ["--repo-root", str(repo), "--dry-run", "--json"],
            platform="linux",
        )
        linux_env_payload = json.loads(capsys.readouterr().out)
        assert rc_linux_env == 0
        assert [
            e["name"] for e in linux_env_payload["repos"][0]["orphaned_derived_data"]
        ] == ["Runner-env-orphan"]

        # 2) Dry-run with --prune-cache-dir target --prune-cache-dir build (text report)
        capsys.readouterr()
        rc_text = gc.main(
            [
                "--repo-root",
                str(repo),
                "--prune-cache-dir",
                "target",
                "--prune-cache-dir",
                "build",
            ],
            platform="darwin",
        )
        text_out = capsys.readouterr().out
        assert rc_text == 0
        assert "mode=dry-run" in text_out
        assert "Runner-env-orphan" in text_out
        assert "would_prune:repo_root:target" in text_out
        assert "would_prune:epic_u-slot-1:target" in text_out
        assert "epic_d-slot-1" not in text_out.split("named caches:", 1)[1]
        assert "epic_r-slot-1" not in text_out.split("named caches:", 1)[1]
        assert "would_prune:repo_root:build" not in text_out
        assert "reclaimed=" in text_out
        # Dry-run left everything untouched
        assert (repo / "target" / "debug" / "artifact.o").is_file()
        assert (idle_untracked / "target" / "debug" / "artifact.o").is_file()
        assert orphan_dd.is_dir()

        # 3) Real prune with --prune-caches --prune-cache-dir target --prune-cache-dir build
        capsys.readouterr()
        rc_prune = gc.main(
            [
                "--repo-root",
                str(repo),
                "--prune-caches",
                "--prune-cache-dir",
                "target",
                "--prune-cache-dir",
                "build",
                "--json",
            ],
            platform="darwin",
        )
        prune_payload = json.loads(capsys.readouterr().out)
        assert rc_prune == 0
        actions = prune_payload["repos"][0]["named_cache_actions"]
        assert "pruned:repo_root:target" in actions
        assert "pruned:epic_u-slot-1:target" in actions
        assert not any("build" in act for act in actions)
        assert not any("epic_d-slot-1" in act for act in actions)
        assert not any("epic_r-slot-1" in act for act in actions)

        assert not (repo / "target").exists()
        assert not (idle_untracked / "target").exists()
        assert (idle_untracked / "scratch.tmp").is_file()
        assert (dirty_slot / "target" / "debug" / "artifact.o").is_file()
        assert (review_slot / "target" / "debug" / "artifact.o").is_file()
        assert (repo / "build" / "tracked.txt").is_file()
        # Without --apply, DerivedData is reported as would_remove and preserved
        assert (
            prune_payload["repos"][0]["orphaned_derived_data"][0]["action"]
            == "would_remove"
        )
        assert orphan_dd.is_dir()

    def test_dwpc_using_git_worktrees_skill_guidance_and_frontmatter(self) -> None:
        """skills/using-git-worktrees/SKILL.md keeps strictly name + description frontmatter and documents CoW --prune-cache-dir and DerivedData GC."""
        text = USING_WORKTREES_SKILL.read_text(encoding="utf-8")
        lines = text.splitlines()
        assert lines[0] == "---"
        end_idx = lines.index("---", 1)
        fm_keys = [
            ln.split(":", 1)[0].strip()
            for ln in lines[1:end_idx]
            if ln.strip() and not ln.lstrip().startswith("#")
        ]
        assert fm_keys == ["name", "description"]

        assert "--prune-cache-dir" in text
        assert "DerivedData" in text
        assert "--apply --prune-caches" in text
        assert "BRIDGE_SYMLINK_PROTECTED" in text

    def test_dwpc_verify_sh_section_45_registration_and_epic_acceptance(self) -> None:
        """scripts/verify.sh registers all four tests/test_dwpc_*.py suites under Section 45 exactly once."""
        text = VERIFY_SH.read_text(encoding="utf-8")
        entries = SUITE_ENTRY_RE.findall(text)
        expected_sec45 = [
            (
                "45",
                "pytest",
                "tests/test_dwpc_dart_storage_and_bootstrap.py",
                "15",
                "False",
            ),
            (
                "45",
                "pytest",
                "tests/test_dwpc_clean_tree_and_headless_env.py",
                "15",
                "True",
            ),
            (
                "45",
                "pytest",
                "tests/test_dwpc_worker_pool_codegen_and_cleanup.py",
                "15",
                "False",
            ),
            (
                "45",
                "pytest",
                "tests/test_dwpc_worktree_gc_and_acceptance.py",
                "15",
                "True",
            ),
        ]
        actual_sec45 = [entry for entry in entries if entry[0] == "45"]
        assert actual_sec45 == expected_sec45

        counts = Counter(entry[2] for entry in entries)
        for _sec, _mode, suite_path, _prio, _doc in expected_sec45:
            assert counts[suite_path] == 1, (
                f"{suite_path} registered {counts[suite_path]} times"
            )
            assert (REPO_ROOT / suite_path).is_file(), (
                f"missing registered suite {suite_path}"
            )

    def test_dwpc_prune_named_cache_dirs_direct_guards_and_symlink_isolation(
        self, tmp_path: Path
    ) -> None:
        """Direct prune_named_cache_dirs enforces REGENERABLE_CACHE_NAMES, unlinks symlink caches without traversing, and revalidates live heartbeats under lock."""
        gc = _gc_mod()
        ws = _ws_mod()
        assert "target" in ws.REGENERABLE_CACHE_NAMES
        assert "secureFiles" not in ws.REGENERABLE_CACHE_NAMES

        repo = _init_repo(tmp_path / "repo", branch="main")
        (repo / ".gitignore").write_text(
            ".worktrees/\n.devtool/state/\ntarget/\n.dart_tool/\n", encoding="utf-8"
        )
        (repo / "README.md").write_text("# Direct\n", encoding="utf-8")
        _commit_all(repo, "init")

        outside_cache = tmp_path / "outside_dart_tool"
        outside_cache.mkdir(parents=True)
        (outside_cache / "keep.txt").write_text("must survive\n", encoding="utf-8")
        os.symlink(str(outside_cache), repo / ".dart_tool")

        paused = _add_worktree(
            repo, repo / ".worktrees" / "paused_toctou", "epic/paused_toctou"
        )
        (paused / "extra.txt").write_text("unmerged\n", encoding="utf-8")
        _commit_all(paused, "unmerged")
        _seed_target_cache(paused, "toctou-target")

        entries = gc.classify_worktrees(repo)
        with pytest.raises(ValueError, match="invalid --prune-cache-dir"):
            gc.prune_named_cache_dirs(repo, entries, ["secureFiles"], dry_run=False)

        # Simulate live heartbeat appearing AFTER classification (TOCTOU guard)
        _write_heartbeat(
            repo,
            "paused_toctou",
            updated_at=datetime.now(timezone.utc),
            slots={"slot-1": {"status": "working", "path": str(paused.resolve())}},
        )

        actions = gc.prune_named_cache_dirs(
            repo, entries, [".dart_tool", "target", "target"], dry_run=False
        )
        assert actions == ["pruned:repo_root:.dart_tool"]
        assert (
            not (repo / ".dart_tool").exists()
            and not (repo / ".dart_tool").is_symlink()
        )
        assert (outside_cache / "keep.txt").read_text(
            encoding="utf-8"
        ) == "must survive\n"
        assert (paused / "target" / "debug" / "artifact.o").is_file()


def test_dwpc_ar_03_darwin_derived_data_reaper_isolates_orphaned_worktrees(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[DWPC-AR-03] Module-level alias matching V1 RED node ID."""
    TestDwpcWorktreeGcAndAcceptance_Integration().test_dwpc_ar_03_darwin_derived_data_reaper_isolates_orphaned_worktrees(
        tmp_path, monkeypatch, capsys
    )
