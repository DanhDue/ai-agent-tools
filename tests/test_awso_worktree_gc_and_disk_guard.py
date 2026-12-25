"""Tier C1 integration and unit tests for Task 04: worktree-gc, pool sweep, and disk guard."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import ModuleType, SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
LIFECYCLE_SCRIPTS = REPO_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"
D3NEXUS_BIN = REPO_ROOT / "bin" / "d3nexus"
POOL_SCRIPT = DEV_IMPL_SCRIPTS / "manage_worker_pool.py"
GC_SCRIPT = SCRIPTS_DIR / "worktree_gc.py"

for _p in (str(SCRIPTS_DIR), str(DEV_IMPL_SCRIPTS), str(LIFECYCLE_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _load_canonical_module(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    if not path.is_file():
        pytest.fail(f"expected module missing: {path}")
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


def _load_worktree_gc() -> ModuleType:
    return _load_canonical_module("worktree_gc", GC_SCRIPT)


def _load_state_envelope() -> ModuleType:
    return _load_canonical_module("_state_envelope", SCRIPTS_DIR / "_state_envelope.py")


def _load_pool_module() -> ModuleType:
    return _load_canonical_module("manage_worker_pool", POOL_SCRIPT)


def _load_lifecycle_runner() -> ModuleType:
    return _load_canonical_module(
        "lifecycle_runner", LIFECYCLE_SCRIPTS / "lifecycle_runner.py"
    )


def _clean_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("D3NEXUS_PYISO_", "D3NEXUS_EDITABLE_REMAP", "GIT_"))
        and k
        not in (
            "UV_NO_SYNC",
            "UV_PROJECT_ENVIRONMENT",
            "VIRTUAL_ENV",
            "PYTHONPATH",
            "D3NEXUS_DISK_MIN_GB",
            "D3NEXUS_DISK_WARN_GB",
        )
    }
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_AUTHOR_NAME"] = "AWSO Test"
    env["GIT_AUTHOR_EMAIL"] = "awso@example.invalid"
    env["GIT_COMMITTER_NAME"] = "AWSO Test"
    env["GIT_COMMITTER_EMAIL"] = "awso@example.invalid"
    if extra:
        env.update(extra)
    return env


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        env=_clean_env(),
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert proc.returncode == 0, (
        f"git {' '.join(args)} failed in {repo}: {proc.stderr or proc.stdout}"
    )
    return proc


def _init_repo(repo: Path, *, branch: str = "main") -> Path:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", branch)
    _git(repo, "config", "user.name", "AWSO Test")
    _git(repo, "config", "user.email", "awso@example.invalid")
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


def _run_gc(
    *args: str,
    cwd: Path | None = None,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    # The test worktrees are minutes old, so the quiet period of 6 hours is turned off.
    return subprocess.run(
        [sys.executable, str(D3NEXUS_BIN), "worktree-gc", "--quiet-hours", "0", *args],
        cwd=str(cwd) if cwd is not None else None,
        env=_clean_env(extra_env),
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def _snapshot_tree(root: Path) -> list[tuple[str, str]]:
    if not root.exists():
        return []
    rows: list[tuple[str, str]] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        filenames.sort()
        base = Path(dirpath)
        for name in dirnames:
            p = base / name
            kind = "symlink" if p.is_symlink() else "dir"
            rows.append((p.relative_to(root).as_posix(), kind))
        for name in filenames:
            p = base / name
            kind = "symlink" if p.is_symlink() else "file"
            rows.append((p.relative_to(root).as_posix(), kind))
    return sorted(rows)


def _build_hp08_fixture(repo: Path, *, include_vscode_settings: bool = False) -> Path:
    _init_repo(repo, branch="main")
    (repo / ".gitignore").write_text(
        ".worktrees/\n.devtool/state/\n.devtool/logs/\n", encoding="utf-8"
    )
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    if include_vscode_settings:
        (repo / ".vscode").mkdir(parents=True)
        (repo / ".vscode" / "settings.json").write_text(
            json.dumps({"window.title": "base", "editor.tabSize": 4}, indent=2) + "\n",
            encoding="utf-8",
        )
    _commit_all(repo, "initial commit")

    ghost = repo / ".worktrees" / "ghost_a"
    (ghost / ".devtool" / "epic" / "x").mkdir(parents=True)
    (ghost / ".devtool" / "epic" / "x" / "review_results.md").write_text(
        "# stale\n", encoding="utf-8"
    )
    (ghost / ".DS_Store").write_bytes(b"\x00\x00\x00\x01")

    _add_worktree(repo, repo / ".worktrees" / "merged_epic", "epic/merged_epic")

    paused = _add_worktree(
        repo, repo / ".worktrees" / "paused_epic", "epic/paused_epic"
    )
    (paused / "src" / "paused.py").write_text("PAUSED = True\n", encoding="utf-8")
    _commit_all(paused, "unmerged paused commit")

    dirty = _add_worktree(repo, repo / ".worktrees" / "dirty_epic", "epic/dirty_epic")
    (dirty / "src" / "app.py").write_text("VALUE = 999\n", encoding="utf-8")
    return repo


def _copy_dev_impl_scripts(repo_dir: Path) -> None:
    dst = repo_dir / "skills" / "dev-implementation" / "resources" / "scripts"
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


def _make_stage3_repo(repo: Path, epic: str = "demo_epic") -> Path:
    _init_repo(repo, branch="main")
    _copy_dev_impl_scripts(repo)
    (repo / ".gitignore").write_text(
        ".devtool/state/\n.devtool/logs/\n.worktrees/\nbuild/\n", encoding="utf-8"
    )
    (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "a.py").write_text("A = 1\n", encoding="utf-8")
    epic_dir = repo / ".devtool" / "epic" / epic
    epic_dir.mkdir(parents=True, exist_ok=True)
    (epic_dir / f"{epic}.md").write_text("# HLD\n", encoding="utf-8")
    features = repo / ".devtool" / "features"
    features.mkdir(parents=True, exist_ok=True)
    (features / "task_01_a.md").write_text(
        f'---\nid: "task_01_a"\nstatus: "todo"\npriority: "high"\n'
        f'epic: "{epic}"\nlabels: []\n---\n\n'
        "# Task 01\n\n## Dependencies & Blockers\n\nNone.\n\n"
        "## Files\n\nAllowed files:\n- `src/a.py`\n",
        encoding="utf-8",
    )
    _commit_all(repo, "seed stage 3")
    _git(repo, "branch", f"epic/{epic}")
    slug_branch = f"epic/{epic.replace('_', '-')}"
    if slug_branch != f"epic/{epic}":
        _git(repo, "branch", slug_branch)
    return repo


# ---------------------------------------------------------------------------
# Covered BDD Scenarios (10)
# ---------------------------------------------------------------------------


class TestAwsoWorktreeGcAndDiskGuard_Integration:
    """Tier C1 integration scenarios for Task 04 (worktree-gc, pool sweep, and disk guard)."""

    def test_awso_hp_08_dry_run_classifies_four_buckets(self, tmp_path: Path) -> None:
        """[AWSO-HP-08] worktree-gc dry-run classifies the four worktree buckets with zero filesystem or git mutations."""
        repo = _build_hp08_fixture(tmp_path / "repo")

        wt_listing_before = _snapshot_tree(repo / ".worktrees")
        wt_porcelain_before = _git(repo, "worktree", "list", "--porcelain").stdout
        branches_before = _git(repo, "branch", "--list").stdout

        proc = _run_gc("--repo-root", str(repo), "--json")
        assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"

        payload = json.loads(proc.stdout)
        assert payload["mode"] == "dry-run"
        assert len(payload["repos"]) == 1
        repo_rep = payload["repos"][0]
        assert isinstance(repo_rep["free_bytes_before"], int)
        assert repo_rep["free_bytes_before"] > 0
        assert isinstance(repo_rep["free_bytes_after"], int)
        assert repo_rep["integration_ref"] == "main"

        by_name = {entry["name"]: entry for entry in repo_rep["entries"]}
        assert by_name["ghost_a"]["bucket"] == "GHOST_UNREGISTERED"
        assert by_name["ghost_a"]["reason"] == "metadata_only"
        assert by_name["ghost_a"]["registered"] is False
        assert by_name["merged_epic"]["bucket"] == "MERGED_CLEAN"
        assert by_name["merged_epic"]["reason"] == "merged_clean"
        assert by_name["paused_epic"]["bucket"] == "INACTIVE_UNMERGED"
        assert by_name["paused_epic"]["reason"] == "unmerged_commits"
        assert by_name["dirty_epic"]["bucket"] == "DIRTY_PROTECTED"
        assert by_name["dirty_epic"]["reason"] == "uncommitted_changes"

        assert _snapshot_tree(repo / ".worktrees") == wt_listing_before
        assert (
            _git(repo, "worktree", "list", "--porcelain").stdout == wt_porcelain_before
        )
        assert _git(repo, "branch", "--list").stdout == branches_before
        assert not (repo / ".worktrees" / ".metadata_never_index").exists()

    def test_awso_hp_09_apply_removes_ghosts_merged_clean_and_slot_branches(
        self,
        tmp_path: Path,
    ) -> None:
        """[AWSO-HP-09] worktree-gc --apply removes only ghost and merged-clean worktrees plus merged slot branches."""
        repo = _build_hp08_fixture(tmp_path / "repo", include_vscode_settings=True)
        slot1 = _add_worktree(
            repo, repo / ".worktrees" / "demo-slot-1", "epic/demo-slot-1"
        )
        (slot1 / ".vscode" / "settings.json").write_text(
            json.dumps({"window.title": "demo-slot-1", "editor.tabSize": 4}, indent=2)
            + "\n",
            encoding="utf-8",
        )

        proc = _run_gc("--repo-root", str(repo), "--apply", "--json")
        assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"

        payload = json.loads(proc.stdout)
        assert payload["mode"] == "apply"
        by_name = {entry["name"]: entry for entry in payload["repos"][0]["entries"]}
        assert by_name["demo-slot-1"]["bucket"] == "MERGED_CLEAN"
        assert by_name["demo-slot-1"]["reason"] == "merged_ide_title_noise"
        assert "removed" in by_name["demo-slot-1"]["actions"]
        assert "branch_deleted:epic/demo-slot-1" in by_name["demo-slot-1"]["actions"]

        assert not (repo / ".worktrees" / "ghost_a").exists()
        assert not (repo / ".worktrees" / "merged_epic").exists()
        assert not (repo / ".worktrees" / "demo-slot-1").exists()
        assert _git(repo, "branch", "--list", "epic/demo-slot-1").stdout.strip() == ""
        assert (
            "epic/merged_epic"
            in _git(repo, "branch", "--list", "epic/merged_epic").stdout
        )

        assert (repo / ".worktrees" / "paused_epic").is_dir()
        assert (repo / ".worktrees" / "dirty_epic").is_dir()
        assert (repo / ".worktrees" / "dirty_epic" / "src" / "app.py").read_text(
            encoding="utf-8"
        ) == "VALUE = 999\n"

        porcelain = _git(repo, "worktree", "list", "--porcelain").stdout
        for removed_name in ("ghost_a", "merged_epic", "demo-slot-1"):
            assert removed_name not in porcelain
        assert (repo / ".worktrees" / ".metadata_never_index").is_file()

    def test_awso_ec_07_prune_caches_removes_only_regenerable_and_honours_dry_run(
        self,
        tmp_path: Path,
    ) -> None:
        """[AWSO-EC-07] worktree-gc --prune-caches removes only regenerable caches and honours --dry-run."""
        repo = _init_repo(tmp_path / "repo", branch="main")
        (repo / ".gitignore").write_text(
            ".worktrees/\n.devtool/state/\n.venv\ntarget\n.pytest_cache\n.mypy_cache\n",
            encoding="utf-8",
        )
        (repo / "src").mkdir(parents=True)
        (repo / "src" / "app.py").write_text("APP = 1\n", encoding="utf-8")
        (repo / "build").mkdir(parents=True)
        (repo / "build" / "README.md").write_text(
            "tracked build doc\n", encoding="utf-8"
        )
        _commit_all(repo, "base commit")

        paused = _add_worktree(
            repo, repo / ".worktrees" / "paused_epic", "epic/paused_epic"
        )
        (paused / "src" / "feature.py").write_text("FEAT = 1\n", encoding="utf-8")
        _commit_all(paused, "unmerged feature")
        tip_sha = _git(paused, "rev-parse", "HEAD").stdout.strip()

        (paused / ".venv" / "lib").mkdir(parents=True)
        (paused / ".venv" / "lib" / "x.py").write_text("X = 1\n", encoding="utf-8")
        (paused / "target" / "debug").mkdir(parents=True)
        (paused / "target" / "debug" / "a").write_bytes(b"bin")
        (paused / ".pytest_cache").mkdir(parents=True)
        (paused / ".pytest_cache" / "v").write_text("cache\n", encoding="utf-8")

        outside = tmp_path / "outside_mypy"
        outside.mkdir(parents=True)
        (outside / "keep.txt").write_text("keep me\n", encoding="utf-8")
        os.symlink(str(outside), paused / ".mypy_cache")

        dry_proc = _run_gc(
            "--repo-root", str(repo), "--prune-caches", "--dry-run", "--json"
        )
        assert dry_proc.returncode == 0, dry_proc.stderr
        dry_payload = json.loads(dry_proc.stdout)
        assert dry_payload["mode"] == "dry-run"
        dry_entry = next(
            e for e in dry_payload["repos"][0]["entries"] if e["name"] == "paused_epic"
        )
        for cache_name in (".venv", "target", ".pytest_cache", ".mypy_cache"):
            assert f"would_prune:{cache_name}" in dry_entry["actions"]
        assert "would_prune:build" not in dry_entry["actions"]
        assert (paused / ".venv" / "lib" / "x.py").is_file()
        assert (paused / "target" / "debug" / "a").is_file()
        assert (paused / ".pytest_cache" / "v").is_file()
        assert (paused / ".mypy_cache").is_symlink()

        real_proc = _run_gc("--repo-root", str(repo), "--prune-caches", "--json")
        assert real_proc.returncode == 0, real_proc.stderr
        real_payload = json.loads(real_proc.stdout)
        assert real_payload["mode"] == "prune-caches"
        repo_rep = real_payload["repos"][0]
        assert isinstance(repo_rep["free_bytes_before"], int)
        assert isinstance(repo_rep["free_bytes_after"], int)
        real_entry = next(e for e in repo_rep["entries"] if e["name"] == "paused_epic")
        for cache_name in (".venv", "target", ".pytest_cache", ".mypy_cache"):
            assert f"pruned:{cache_name}" in real_entry["actions"]

        assert not (paused / ".venv").exists()
        assert not (paused / "target").exists()
        assert not (paused / ".pytest_cache").exists()
        assert (
            not (paused / ".mypy_cache").exists()
            and not (paused / ".mypy_cache").is_symlink()
        )
        assert (outside / "keep.txt").read_text(encoding="utf-8") == "keep me\n"
        assert (paused / "build" / "README.md").read_text(
            encoding="utf-8"
        ) == "tracked build doc\n"
        assert (paused / "src" / "app.py").read_text(encoding="utf-8") == "APP = 1\n"
        assert (
            str(paused.resolve())
            in _git(repo, "worktree", "list", "--porcelain").stdout
        )
        assert _git(paused, "rev-parse", "HEAD").stdout.strip() == tip_sha

    def test_awso_ec_08_all_repos_scans_git_with_worktrees_and_ghost_reasons(
        self,
        tmp_path: Path,
    ) -> None:
        """[AWSO-EC-08] worktree-gc --all-repos scans only git checkouts with .worktrees and recognises metadata-only and regenerable-cache-only ghosts."""
        ws = tmp_path / "ws"
        ws.mkdir()

        repo_a = _init_repo(ws / "repo_a", branch="main")
        (repo_a / "README.md").write_text("# A\n", encoding="utf-8")
        _commit_all(repo_a, "init a")
        wt_a = repo_a / ".worktrees"
        wt_a.mkdir()
        (wt_a / ".metadata_never_index").write_bytes(b"")

        g1 = wt_a / "g1"
        (g1 / "nested").mkdir(parents=True)
        (g1 / ".metadata_never_index").write_bytes(b"")

        g2 = wt_a / "g2"
        (g2 / "apps" / "learning-web" / ".astro").mkdir(parents=True)
        (g2 / "apps" / "learning-web" / ".astro" / "types.d.ts").write_text(
            "export {};\n", encoding="utf-8"
        )
        (g2 / "apps" / "learning-web" / "node_modules" / ".vite" / "deps").mkdir(
            parents=True
        )
        (
            g2 / "apps" / "learning-web" / "node_modules" / ".vite" / "deps" / "x.js"
        ).write_text("export default 1;\n", encoding="utf-8")

        repo_b = _init_repo(ws / "repo_b", branch="main")
        (repo_b / "README.md").write_text("# B\n", encoding="utf-8")
        _commit_all(repo_b, "init b")

        notes = ws / "notes"
        (notes / ".worktrees" / "fake").mkdir(parents=True)

        proc = _run_gc("--all-repos", "--workspace-root", str(ws), "--json")
        assert proc.returncode == 0, proc.stderr

        payload = json.loads(proc.stdout)
        assert len(payload["repos"]) == 1
        repo_rep = payload["repos"][0]
        assert repo_rep["repo_root"].endswith("repo_a")

        by_name = {entry["name"]: entry for entry in repo_rep["entries"]}
        assert ".metadata_never_index" not in by_name
        assert by_name["g1"]["bucket"] == "GHOST_UNREGISTERED"
        assert by_name["g1"]["reason"] == "metadata_only"
        assert by_name["g2"]["bucket"] == "GHOST_UNREGISTERED"
        assert by_name["g2"]["reason"] == "regenerable_cache_only"

    def test_awso_st_03_cleanup_slots_restores_verified_ide_noise_only(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[AWSO-ST-03] cleanup_slots_report restores verified IDE title noise on merged slots but preserves real edits."""
        monkeypatch.setenv("D3NEXUS_DISK_MIN_GB", "0")
        monkeypatch.setenv("D3NEXUS_DISK_WARN_GB", "0")
        pool_mod = _load_pool_module()

        repo = _init_repo(tmp_path / "repo", branch="main")
        (repo / ".gitignore").write_text(
            ".worktrees/\n.devtool/state/\n", encoding="utf-8"
        )
        (repo / ".vscode").mkdir(parents=True)
        base_settings = {
            "window.title": "orig",
            "workbench.colorCustomizations": {"titleBar.activeBackground": "#111111"},
            "editor.tabSize": 2,
        }
        (repo / ".vscode" / "settings.json").write_text(
            json.dumps(base_settings, indent=2) + "\n", encoding="utf-8"
        )
        (repo / "src").mkdir(parents=True)
        (repo / "src" / "app.py").write_text("X = 1\n", encoding="utf-8")
        _commit_all(repo, "base")
        _add_worktree(repo, repo / ".worktrees" / "demo", "epic/demo")

        slots = pool_mod.init_slots(repo, "demo", "demo", pool_size=3)
        slot1, slot2, slot3 = slots

        # Slot 1: only window.title + workbench.colorCustomizations changed
        s1_settings = dict(base_settings)
        s1_settings["window.title"] = "slot-1-title"
        s1_settings["workbench.colorCustomizations"] = {
            "titleBar.activeBackground": "#222222"
        }
        (slot1 / ".vscode" / "settings.json").write_text(
            json.dumps(s1_settings, indent=2) + "\n", encoding="utf-8"
        )

        # Slot 2: editor.tabSize changed
        s2_settings = dict(base_settings)
        s2_settings["editor.tabSize"] = 4
        s2_bytes = (json.dumps(s2_settings, indent=2) + "\n").encode("utf-8")
        (slot2 / ".vscode" / "settings.json").write_bytes(s2_bytes)

        # Slot 3: window.title change + src/app.py change
        s3_settings = dict(base_settings)
        s3_settings["window.title"] = "slot-3-title"
        s3_bytes = (json.dumps(s3_settings, indent=2) + "\n").encode("utf-8")
        (slot3 / ".vscode" / "settings.json").write_bytes(s3_bytes)
        (slot3 / "src" / "app.py").write_text("X = 3\n", encoding="utf-8")

        report = pool_mod.cleanup_slots_report(repo, "demo", "demo", pool_size=3)
        assert "epic/demo-slot-1" in report["removed"]
        assert report["preserved_dirty"] == ["epic/demo-slot-2", "epic/demo-slot-3"]
        assert not slot1.exists()
        assert (slot2 / ".vscode" / "settings.json").read_bytes() == s2_bytes
        assert (slot3 / ".vscode" / "settings.json").read_bytes() == s3_bytes
        assert (slot3 / "src" / "app.py").read_text(encoding="utf-8") == "X = 3\n"
        assert "ghosts_removed" in report

    def test_awso_st_04_init_slots_sweeps_ghost_before_creating_slot(
        self,
        tmp_path: Path,
    ) -> None:
        """[AWSO-ST-04] init_slots sweeps a ghost occupying the slot path before creating the real slot worktree."""
        repo = _init_repo(tmp_path / "repo", branch="main")
        (repo / ".gitignore").write_text(
            ".worktrees/\n.devtool/state/\n", encoding="utf-8"
        )
        (repo / "README.md").write_text("# Tracked Readme\n", encoding="utf-8")
        _commit_all(repo, "base")
        _add_worktree(repo, repo / ".worktrees" / "demo", "epic/demo")

        ghost_slot = repo / ".worktrees" / "demo-slot-1"
        (ghost_slot / ".devtool" / "features" / "done").mkdir(parents=True)
        assert not (repo / ".worktrees" / ".metadata_never_index").exists()

        proc = subprocess.run(
            [sys.executable, str(POOL_SCRIPT), "init", "demo", "--pool-size", "1"],
            cwd=str(repo),
            env=_clean_env({"D3NEXUS_DISK_MIN_GB": "0", "D3NEXUS_DISK_WARN_GB": "0"}),
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"

        porcelain = _git(repo, "worktree", "list", "--porcelain").stdout
        assert "demo-slot-1" in porcelain
        assert "branch refs/heads/epic/demo-slot-1" in porcelain
        assert (ghost_slot / "README.md").read_text(
            encoding="utf-8"
        ) == "# Tracked Readme\n"
        assert not (ghost_slot / ".devtool" / "features" / "done").exists()
        assert (repo / ".worktrees" / ".metadata_never_index").is_file()

    def test_awso_st_06_worktree_gc_revalidates_before_mutating(
        self, tmp_path: Path
    ) -> None:
        """[AWSO-ST-06] worktree-gc revalidates each worktree immediately before mutating it."""
        gc = _load_worktree_gc()
        repo = _init_repo(tmp_path / "repo", branch="main")
        (repo / ".gitignore").write_text(
            ".worktrees/\n.devtool/state/\ntarget/\n", encoding="utf-8"
        )
        (repo / "src").mkdir(parents=True)
        (repo / "src" / "app.py").write_text("V = 1\n", encoding="utf-8")
        _commit_all(repo, "base")

        merged = _add_worktree(
            repo, repo / ".worktrees" / "merged_epic", "epic/merged_epic"
        )
        paused = _add_worktree(
            repo, repo / ".worktrees" / "paused_epic", "epic/paused_epic"
        )
        (paused / "src" / "paused.py").write_text("P = 1\n", encoding="utf-8")
        _commit_all(paused, "unmerged")
        (paused / "target" / "debug").mkdir(parents=True)
        (paused / "target" / "debug" / "a").write_bytes(b"artifact")

        entries = gc.classify_worktrees(repo, quiet_hours=0)
        by_name = {e.name: e for e in entries}
        assert by_name["merged_epic"].bucket == "MERGED_CLEAN"
        assert by_name["paused_epic"].bucket == "INACTIVE_UNMERGED"

        # Mutate both worktrees after initial classification
        (merged / "src" / "app.py").write_text("V = 2\n", encoding="utf-8")
        hb_path = repo / ".devtool" / "state" / "active.heartbeat.json"
        hb_path.parent.mkdir(parents=True, exist_ok=True)
        hb_path.write_text(
            json.dumps(
                {
                    "epic_slug": "active",
                    "slots": {
                        "slot-1": {"status": "working", "path": str(paused.resolve())}
                    },
                }
            ),
            encoding="utf-8",
        )

        gc.apply_removals(repo, entries, dry_run=False)
        gc.prune_caches(repo, by_name["paused_epic"], dry_run=False)

        assert merged.is_dir()
        assert (merged / "src" / "app.py").read_text(encoding="utf-8") == "V = 2\n"
        assert (paused / "target" / "debug" / "a").is_file()
        assert "skipped:changed_since_classification" in by_name["merged_epic"].actions
        assert "skipped:changed_since_classification" in by_name["paused_epic"].actions

    def test_awso_st_07_pool_serialization_and_no_force_on_late_edit(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[AWSO-ST-07] Pool slot creation and cleanup are serialized with worktree-gc and never force-remove a late-edited slot."""
        monkeypatch.setenv("D3NEXUS_DISK_MIN_GB", "0")
        monkeypatch.setenv("D3NEXUS_DISK_WARN_GB", "0")
        gc = _load_worktree_gc()
        pool_mod = _load_pool_module()
        envelope = _load_state_envelope()

        repo = _init_repo(tmp_path / "repo", branch="main")
        (repo / ".gitignore").write_text(
            ".worktrees/\n.devtool/state/\n", encoding="utf-8"
        )
        (repo / "README.md").write_text("# Original\n", encoding="utf-8")
        _commit_all(repo, "base")
        _git(repo, "branch", "epic/demo")
        assert not list((repo / ".devtool" / "state").glob("*.heartbeat.json"))

        seen_classifications: list[Any] = []
        real_link = pool_mod.link_shared_caches

        def _wrapped_link(source_root: Path, slot_root: Path) -> Any:
            entries = gc.classify_worktrees(repo, quiet_hours=0)
            gc.apply_removals(repo, entries, dry_run=False)
            seen_classifications.extend(entries)
            return real_link(source_root, slot_root)

        monkeypatch.setattr(pool_mod, "link_shared_caches", _wrapped_link)
        pool_mod.init_slots(repo, "demo", "demo", pool_size=1)

        slot_entries = [e for e in seen_classifications if e.name == "demo-slot-1"]
        assert slot_entries, "expected worktree-gc to observe demo-slot-1 during init"
        assert slot_entries[0].bucket == "DIRTY_PROTECTED"
        assert slot_entries[0].reason == "live_heartbeat"

        slot1 = repo / ".worktrees" / "demo-slot-1"
        assert (
            str(slot1.resolve()) in _git(repo, "worktree", "list", "--porcelain").stdout
        )
        assert (slot1 / "README.md").read_text(encoding="utf-8") == "# Original\n"
        hb = envelope.read_epic_heartbeat(repo, "demo")
        assert hb["slots"]["slot-1"]["status"] == "idle"

        # Intercept git worktree remove: mutate README.md right before first removal
        real_sub_run = pool_mod.subprocess.run
        remove_argvs: list[list[str]] = []

        def _intercept_run(cmd: Any, *args: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd[:3] == ["git", "worktree", "remove"]:
                remove_argvs.append(list(cmd))
                if len(remove_argvs) == 1:
                    (slot1 / "README.md").write_text("# Late Edit\n", encoding="utf-8")
            return real_sub_run(cmd, *args, **kwargs)

        monkeypatch.setattr(pool_mod.subprocess, "run", _intercept_run)

        rep1 = pool_mod.cleanup_slots_report(repo, "demo", "demo", pool_size=1)
        assert len(remove_argvs) == 1
        assert "--force" not in remove_argvs[0]
        assert "epic/demo-slot-1" in rep1["preserved_dirty"]
        assert (slot1 / "README.md").read_text(encoding="utf-8") == "# Late Edit\n"

        rep2 = pool_mod.cleanup_slots_report(
            repo, "demo", "demo", pool_size=1, discard_unmerged=True
        )
        assert len(remove_argvs) == 2
        assert "--force" in remove_argvs[1]
        assert "epic/demo-slot-1" in rep2["removed"]
        assert not slot1.exists()

    def test_awso_ar_04_symlinks_checked_first_and_protected_never_deleted(
        self,
        tmp_path: Path,
    ) -> None:
        """[AWSO-AR-04] worktree-gc checks symlinks first, never traverses bridge symlinks, and never deletes protected worktrees."""
        hub = _init_repo(tmp_path / "Hub", branch="main")
        (hub / "README.md").write_text("# Hub\n", encoding="utf-8")
        _commit_all(hub, "hub init")
        (hub / "target" / "debug").mkdir(parents=True)
        (hub / "target" / "debug" / "app.bin").write_bytes(b"hub-bin")
        (hub / ".worktrees" / "old" / ".devtool").mkdir(parents=True)
        (hub / ".worktrees" / "old" / ".devtool" / "stale.md").write_text(
            "old\n", encoding="utf-8"
        )

        repo = _init_repo(tmp_path / "Repo", branch="main")
        (repo / ".gitignore").write_text(
            ".worktrees/\n.devtool/state/\n", encoding="utf-8"
        )
        (repo / "README.md").write_text("# Repo\n", encoding="utf-8")
        _commit_all(repo, "repo init")

        # (a) unregistered scratch with user file
        scratch = repo / ".worktrees" / "scratch"
        scratch.mkdir(parents=True)
        (scratch / "notes.txt").write_text("user notes\n", encoding="utf-8")

        # (b) registered merged worktree with untracked non-ignored file
        untracked = _add_worktree(
            repo, repo / ".worktrees" / "untracked_epic", "epic/untracked_epic"
        )
        (untracked / "tests").mkdir(parents=True)
        (untracked / "tests" / "new_test.py").write_text(
            "def test_ok(): pass\n", encoding="utf-8"
        )

        # (c) registered merged slot with live heartbeat slot status "working"
        slot2 = _add_worktree(
            repo, repo / ".worktrees" / "demo-slot-2", "epic/demo-slot-2"
        )
        hb_path = repo / ".devtool" / "state" / "demo.heartbeat.json"
        hb_path.parent.mkdir(parents=True, exist_ok=True)
        hb_path.write_text(
            json.dumps(
                {
                    "epic_slug": "demo",
                    "updated_at": "2020-01-01T00:00:00+00:00",
                    "slots": {
                        "slot-2": {"status": "working", "path": str(slot2.resolve())}
                    },
                }
            ),
            encoding="utf-8",
        )

        # (d) bridge symlink to sibling Hub repo
        bridge = repo / ".worktrees" / "Hub"
        os.symlink("../../Hub", bridge)

        proc = _run_gc("--repo-root", str(repo), "--apply", "--prune-caches", "--json")
        assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"

        payload = json.loads(proc.stdout)
        assert payload["mode"] == "apply+prune-caches"
        by_name = {entry["name"]: entry for entry in payload["repos"][0]["entries"]}

        assert by_name["scratch"]["bucket"] == "DIRTY_PROTECTED"
        assert by_name["scratch"]["reason"] == "unexpected_files"
        assert (scratch / "notes.txt").read_text(encoding="utf-8") == "user notes\n"

        assert by_name["untracked_epic"]["bucket"] == "DIRTY_PROTECTED"
        assert by_name["untracked_epic"]["reason"] == "uncommitted_changes"
        assert (untracked / "tests" / "new_test.py").is_file()

        assert by_name["demo-slot-2"]["bucket"] == "DIRTY_PROTECTED"
        assert by_name["demo-slot-2"]["reason"] == "live_heartbeat"
        assert slot2.is_dir()

        assert by_name["Hub"]["bucket"] == "BRIDGE_SYMLINK_PROTECTED"
        assert by_name["Hub"]["reason"] == "symlink"
        assert by_name["Hub"]["logical_bytes"] is None
        assert bridge.is_symlink()
        assert os.readlink(bridge) == "../../Hub"
        assert (hub / "target" / "debug" / "app.bin").is_file()
        assert (hub / ".worktrees" / "old" / ".devtool" / "stale.md").is_file()

    def test_awso_fr_04_disk_block_halts_pool_and_runner_while_warn_continues(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """[AWSO-FR-04] Disk BLOCK halts pool init and the lifecycle runner with a remediation decision, including a BLOCK raised inside init_slots, while WARN continues."""
        fake_home = tmp_path / "_isolated_home"
        fake_home.mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv("HOME", str(fake_home))
        monkeypatch.setenv("REAL_HOME", str(fake_home))
        for var in ("AGY_PROFILE", "ANTIGRAVITY_PROFILE"):
            monkeypatch.delenv(var, raising=False)

        envelope = _load_state_envelope()
        lr = _load_lifecycle_runner()
        epic = "demo_epic"

        # (a) BLOCK: D3NEXUS_DISK_MIN_GB="1000000"
        repo_a = _make_stage3_repo(tmp_path / "repo_a", epic)
        cli_block = subprocess.run(
            [sys.executable, str(POOL_SCRIPT), "init", epic, "--pool-size", "1"],
            cwd=str(repo_a),
            env=_clean_env(
                {"D3NEXUS_DISK_MIN_GB": "1000000", "D3NEXUS_DISK_WARN_GB": "15"}
            ),
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert cli_block.returncode == 3
        assert not (repo_a / ".worktrees" / f"{epic}-slot-1").exists()
        assert "d3nexus worktree-gc --all-repos --apply --prune-caches" in (
            cli_block.stdout + cli_block.stderr
        )

        monkeypatch.setenv("D3NEXUS_DISK_MIN_GB", "1000000")
        monkeypatch.setenv("D3NEXUS_DISK_WARN_GB", "15")
        runner_a = lr.LifecycleRunner(root=repo_a, epic_slug=epic)
        runner_a.quota_gate = lambda *_a, **_kw: 0
        assert runner_a.step_implementation() is False
        assert runner_a.state.halt_reason == "LOW_DISK_SPACE"
        hb_a = envelope.read_epic_heartbeat(repo_a, epic)
        assert hb_a["checkpoint"]["event"] == "low_disk_space"
        pd_a = envelope.read_json_safe(
            repo_a / ".devtool" / "state" / "pending_decision.json", {}
        )["decisions"][epic]
        assert pd_a["kind"] == "blocker"
        assert (
            "d3nexus worktree-gc --all-repos --apply --prune-caches" in pd_a["reason"]
        )
        assert "d3nexus clean-cache" in pd_a["reason"]
        assert not (repo_a / ".worktrees" / f"{epic}-slot-1").exists()

        # (b) WARN: D3NEXUS_DISK_MIN_GB="0", D3NEXUS_DISK_WARN_GB="1000000"
        repo_b_cli = _make_stage3_repo(tmp_path / "repo_b_cli", epic)
        cli_warn = subprocess.run(
            [sys.executable, str(POOL_SCRIPT), "init", epic, "--pool-size", "1"],
            cwd=str(repo_b_cli),
            env=_clean_env(
                {"D3NEXUS_DISK_MIN_GB": "0", "D3NEXUS_DISK_WARN_GB": "1000000"}
            ),
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert cli_warn.returncode == 0, cli_warn.stderr
        assert (repo_b_cli / ".worktrees" / f"{epic}-slot-1").is_dir()
        assert "WARN" in (cli_warn.stdout + cli_warn.stderr)

        repo_b_runner = _make_stage3_repo(tmp_path / "repo_b_runner", epic)
        monkeypatch.setenv("D3NEXUS_DISK_MIN_GB", "0")
        monkeypatch.setenv("D3NEXUS_DISK_WARN_GB", "1000000")
        capsys.readouterr()
        runner_b = lr.LifecycleRunner(root=repo_b_runner, epic_slug=epic)
        runner_b.quota_gate = lambda *_a, **_kw: 0

        def _ok_dispatch(
            self_disp: Any, cli: str, args: list[str], prompt: str, **_kw: Any
        ) -> tuple[int, str, str]:
            return 0, "done", ""

        with patch.object(
            lr.ModelDispatcher, "dispatch", autospec=True, side_effect=_ok_dispatch
        ):
            assert runner_b.step_implementation() is True
        assert runner_b.state.halt_reason is None
        captured_b = capsys.readouterr()
        assert "WARN" in (captured_b.out + captured_b.err)

        # (c) Mid-transition BLOCK raised inside init_slots
        repo_c = _make_stage3_repo(tmp_path / "repo_c", epic)
        monkeypatch.setenv("D3NEXUS_DISK_MIN_GB", "5")
        monkeypatch.setenv("D3NEXUS_DISK_WARN_GB", "15")
        ws_mod = lr._worktree_storage()
        real_check = ws_mod.check_disk_budget
        call_count = 0

        def _two_step_check(path: Path, **kwargs: Any) -> Any:
            nonlocal call_count
            call_count += 1
            gib = 20 if call_count == 1 else 1
            kwargs["disk_usage"] = lambda _p, _b=gib * (1024**3): SimpleNamespace(
                free=_b
            )
            return real_check(path, **kwargs)

        monkeypatch.setattr(ws_mod, "check_disk_budget", _two_step_check)
        runner_c = lr.LifecycleRunner(root=repo_c, epic_slug=epic)
        runner_c.quota_gate = lambda *_a, **_kw: 0
        assert runner_c.step_implementation() is False
        assert call_count >= 2
        assert runner_c.state.halt_reason == "LOW_DISK_SPACE"
        hb_c = envelope.read_epic_heartbeat(repo_c, epic)
        assert hb_c["checkpoint"]["event"] == "low_disk_space"
        pd_c = envelope.read_json_safe(
            repo_c / ".devtool" / "state" / "pending_decision.json", {}
        )["decisions"][epic]
        assert pd_c["kind"] == "blocker"
        assert "during worker pool init" in pd_c["reason"]
        assert not (repo_c / ".worktrees" / f"{epic}-slot-1").exists()


def test_awso_hp_08_dry_run_classifies_four_buckets(tmp_path: Path) -> None:
    """[AWSO-HP-08] Module-level alias matching V1 RED node ID."""
    TestAwsoWorktreeGcAndDiskGuard_Integration().test_awso_hp_08_dry_run_classifies_four_buckets(
        tmp_path
    )


# ---------------------------------------------------------------------------
# Focused Edge-Case & Contract Coverage Tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("branches", "base", "expected"),
    [
        (("develop", "main"), None, "develop"),
        (("main", "master"), None, "main"),
        (("master",), None, "master"),
        (("topic",), None, "HEAD"),
        (("develop", "main"), "custom-ref", "custom-ref"),
    ],
)
def test_resolve_integration_ref_precedence(
    tmp_path: Path, branches: tuple[str, ...], base: str | None, expected: str
) -> None:
    """resolve_integration_ref honours explicit base, then develop > main > master > HEAD."""
    gc = _load_worktree_gc()
    repo = _init_repo(tmp_path / "repo", branch=branches[0])
    (repo / "f.txt").write_text("x\n", encoding="utf-8")
    _commit_all(repo, "init")
    for extra in branches[1:]:
        _git(repo, "branch", extra)
    assert gc.resolve_integration_ref(repo, base) == expected


def test_worktree_gc_cli_text_output_failed_exit_and_usage_error(
    tmp_path: Path,
) -> None:
    """worktree-gc prints readable text output, exits 1 when any action fails, and exits 2 on invalid flags."""
    repo = _build_hp08_fixture(tmp_path / "repo", include_vscode_settings=True)
    # Add a merged worktree whose .vscode/settings.json edits editor.tabSize (not title noise)
    bad_ide = _add_worktree(repo, repo / ".worktrees" / "bad_ide", "epic/bad_ide")
    (bad_ide / ".vscode" / "settings.json").write_text(
        json.dumps({"window.title": "base", "editor.tabSize": 8}, indent=2) + "\n",
        encoding="utf-8",
    )

    text_proc = _run_gc("--repo-root", str(repo))
    assert text_proc.returncode == 0, text_proc.stderr
    assert "GHOST_UNREGISTERED" in text_proc.stdout
    assert "MERGED_CLEAN" in text_proc.stdout
    assert "DIRTY_PROTECTED" in text_proc.stdout
    assert "free" in text_proc.stdout.lower()

    fail_proc = _run_gc("--repo-root", str(repo), "--apply", "--json")
    assert fail_proc.returncode == 1
    payload = json.loads(fail_proc.stdout)
    bad_entry = next(
        e for e in payload["repos"][0]["entries"] if e["name"] == "bad_ide"
    )
    assert any(a.startswith("failed:") for a in bad_entry["actions"])
    assert bad_ide.is_dir()

    usage_proc = _run_gc("--repo-root", str(repo), "--all-repos")
    assert usage_proc.returncode == 2


def test_worktree_gc_unknown_registration_and_heartbeat_stem_window(
    tmp_path: Path,
) -> None:
    """classify_entry fails closed when registration is None and applies the 6-hour stem heartbeat window."""
    gc = _load_worktree_gc()
    repo = _init_repo(tmp_path / "repo", branch="main")
    (repo / ".gitignore").write_text(".worktrees/\n.devtool/state/\n", encoding="utf-8")
    (repo / "README.md").write_text("hi\n", encoding="utf-8")
    _commit_all(repo, "init")
    wt = _add_worktree(
        repo, repo / ".worktrees" / "my-epic-slot-1", "epic/my-epic-slot-1"
    )

    now = datetime(2026, 11, 29, 12, 0, 0, tzinfo=timezone.utc)
    unknown = gc.classify_entry(
        repo,
        wt,
        registered=None,
        integration_ref="main",
        now=now,
        with_sizes=False,
    )
    assert unknown.bucket == "DIRTY_PROTECTED"
    assert unknown.reason == "unexpected_files"

    # Fresh heartbeat with underscore stem matching hyphen worktree name (minus -slot-1)
    hb_path = repo / ".devtool" / "state" / "my_epic.heartbeat.json"
    hb_path.parent.mkdir(parents=True, exist_ok=True)
    hb_path.write_text(
        json.dumps(
            {
                "epic_slug": "my_epic",
                "updated_at": (now - timedelta(hours=1)).isoformat(),
                "slots": {},
            }
        ),
        encoding="utf-8",
    )
    fresh_entries = gc.classify_worktrees(repo, now=now, quiet_hours=0)
    assert fresh_entries[0].bucket == "DIRTY_PROTECTED"
    assert fresh_entries[0].reason == "live_heartbeat"

    # Stale heartbeat (> 6h old) does not protect a clean merged slot
    hb_path.write_text(
        json.dumps(
            {
                "epic_slug": "my_epic",
                "updated_at": (now - timedelta(hours=7)).isoformat(),
                "slots": {},
            }
        ),
        encoding="utf-8",
    )
    stale_entries = gc.classify_worktrees(repo, now=now, quiet_hours=0)
    assert stale_entries[0].bucket == "MERGED_CLEAN"
    assert stale_entries[0].reason == "merged_clean"


def test_worktree_gc_apply_dry_run_and_runner_before_wave_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """worktree-gc --apply --dry-run records would_remove without deleting, and LifecycleRunner halts on a per-wave disk BLOCK."""
    repo = _build_hp08_fixture(tmp_path / "repo_dry")
    proc = _run_gc("--repo-root", str(repo), "--apply", "--dry-run", "--json")
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["mode"] == "dry-run"
    by_name = {e["name"]: e for e in payload["repos"][0]["entries"]}
    assert "would_remove" in by_name["ghost_a"]["actions"]
    assert "would_remove" in by_name["merged_epic"]["actions"]
    assert not by_name["paused_epic"]["actions"]
    assert (repo / ".worktrees" / "ghost_a").is_dir()
    assert (repo / ".worktrees" / "merged_epic").is_dir()

    missing_proc = _run_gc("--repo-root", str(tmp_path / "does_not_exist"))
    assert missing_proc.returncode == 2

    fake_home = tmp_path / "_home_wave"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("REAL_HOME", str(fake_home))
    monkeypatch.setenv("D3NEXUS_DISK_MIN_GB", "5")
    monkeypatch.setenv("D3NEXUS_DISK_WARN_GB", "15")

    lr = _load_lifecycle_runner()
    envelope = _load_state_envelope()
    epic = "wave_disk"
    repo_w = _make_stage3_repo(tmp_path / "repo_wave", epic)
    (repo_w / ".devtool" / "features" / "task_02_b.md").write_text(
        f'---\nid: "task_02_b"\nstatus: "todo"\npriority: "high"\n'
        f'epic: "{epic}"\nlabels: []\n---\n\n'
        "# Task 02\n\n## Dependencies & Blockers\n\n"
        "Blocked by [task_01_a](task_01_a.md).\n\n"
        "## Files\n\nAllowed files:\n- `src/a.py`\n",
        encoding="utf-8",
    )
    _commit_all(repo_w, "add wave 2 task")
    _git(repo_w, "branch", "-f", f"epic/{epic}")
    _git(repo_w, "branch", "-f", f"epic/{epic.replace('_', '-')}")

    ws_mod = lr._worktree_storage()
    real_check = ws_mod.check_disk_budget
    # Calls: 1=pre-init, 2=inside init_slots, 3=before wave 1, 4=before wave 2 (BLOCK)
    calls = 0

    def _drop_at_wave2(path: Path, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        gib = 20 if calls <= 3 else 1
        kwargs["disk_usage"] = lambda _p, _b=gib * (1024**3): SimpleNamespace(free=_b)
        return real_check(path, **kwargs)

    monkeypatch.setattr(ws_mod, "check_disk_budget", _drop_at_wave2)
    runner = lr.LifecycleRunner(root=repo_w, epic_slug=epic)
    runner.quota_gate = lambda *_a, **_kw: 0

    def _ok_dispatch(
        self_disp: Any, cli: str, args: list[str], prompt: str, **_kw: Any
    ) -> tuple[int, str, str]:
        return 0, "done", ""

    with patch.object(
        lr.ModelDispatcher, "dispatch", autospec=True, side_effect=_ok_dispatch
    ):
        assert runner.step_implementation() is False

    assert calls == 4
    assert runner.state.halt_reason == "LOW_DISK_SPACE"
    hb = envelope.read_epic_heartbeat(repo_w, epic)
    assert hb["checkpoint"]["event"] == "low_disk_space"
    pd = envelope.read_json_safe(
        repo_w / ".devtool" / "state" / "pending_decision.json", {}
    )["decisions"][epic]
    assert pd["kind"] == "blocker"
    assert "before wave 2" in pd["reason"]


def test_unregistered_initializing_slot_protected_in_gc_and_pool_sweep(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Unregistered directories claimed by a live heartbeat are DIRTY_PROTECTED in worktree-gc and preserved during init_slots."""
    monkeypatch.setenv("D3NEXUS_DISK_MIN_GB", "0")
    monkeypatch.setenv("D3NEXUS_DISK_WARN_GB", "0")
    gc = _load_worktree_gc()
    pool_mod = _load_pool_module()

    repo = _init_repo(tmp_path / "repo", branch="main")
    (repo / ".gitignore").write_text(".worktrees/\n.devtool/state/\n", encoding="utf-8")
    (repo / "README.md").write_text("# Base\n", encoding="utf-8")
    _commit_all(repo, "init")
    _git(repo, "branch", "epic/beta")

    # Unregistered initializing directory for epic alpha (not yet registered in git worktree list).
    alpha_slot = repo / ".worktrees" / "alpha-slot-1"
    alpha_slot.mkdir(parents=True)
    alpha_hb = repo / ".devtool" / "state" / "alpha.heartbeat.json"
    alpha_hb.parent.mkdir(parents=True, exist_ok=True)
    alpha_hb.write_text(
        json.dumps(
            {
                "epic_slug": "alpha",
                "updated_at": "2020-01-01T00:00:00+00:00",
                "slots": {
                    "slot-1": {
                        "status": "initializing",
                        "path": str(alpha_slot.resolve()),
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    # Also test stale-classification revalidation: a ghost directory that gains an initializing heartbeat before apply.
    raced_slot = repo / ".worktrees" / "gamma-slot-1"
    (raced_slot / ".devtool").mkdir(parents=True)

    entries = gc.classify_worktrees(repo, quiet_hours=0)
    by_name = {e.name: e for e in entries}
    assert by_name["alpha-slot-1"].bucket == "DIRTY_PROTECTED"
    assert by_name["alpha-slot-1"].reason == "live_heartbeat"
    assert by_name["alpha-slot-1"].registered is False
    assert by_name["gamma-slot-1"].bucket == "GHOST_UNREGISTERED"

    gamma_hb = repo / ".devtool" / "state" / "gamma.heartbeat.json"
    gamma_hb.write_text(
        json.dumps(
            {
                "epic_slug": "gamma",
                "updated_at": "2020-01-01T00:00:00+00:00",
                "slots": {
                    "slot-1": {
                        "status": "initializing",
                        "path": str(raced_slot.resolve()),
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    gc.apply_removals(repo, entries, dry_run=False)
    assert alpha_slot.is_dir()
    assert raced_slot.is_dir()
    assert "skipped:changed_since_classification" in by_name["gamma-slot-1"].actions

    # CLI --apply also protects the unregistered initializing directory.
    proc = _run_gc("--repo-root", str(repo), "--apply", "--json")
    assert proc.returncode == 0, proc.stderr
    cli_by_name = {e["name"]: e for e in json.loads(proc.stdout)["repos"][0]["entries"]}
    assert cli_by_name["alpha-slot-1"]["bucket"] == "DIRTY_PROTECTED"
    assert cli_by_name["alpha-slot-1"]["reason"] == "live_heartbeat"
    assert alpha_slot.is_dir()

    # init_slots for epic beta still reclaims a ghost occupying its OWN slot path (even with a prior slot heartbeat),
    # while preserving alpha's live initializing slot directory.
    beta_ghost = repo / ".worktrees" / "beta-slot-1"
    (beta_ghost / ".devtool" / "features").mkdir(parents=True)
    beta_hb = repo / ".devtool" / "state" / "beta.heartbeat.json"
    beta_hb.write_text(
        json.dumps(
            {
                "epic_slug": "beta",
                "slots": {
                    "slot-1": {
                        "status": "initializing",
                        "path": str(beta_ghost.resolve()),
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    pool_mod.init_slots(repo, "beta", "beta", pool_size=1)
    assert alpha_slot.is_dir()
    assert (beta_ghost / "README.md").read_text(encoding="utf-8") == "# Base\n"
    assert not (beta_ghost / ".devtool" / "features").exists()
    assert (
        str(beta_ghost.resolve())
        in _git(repo, "worktree", "list", "--porcelain").stdout
    )
