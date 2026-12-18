"""Create and remove the detached worktree a negative proof runs in.

The proof never runs in the candidate worktree. It runs in
`<primary checkout>/.worktrees/<name>-proof`, detached at the candidate's HEAD, with its
build caches seeded by the worker pool's `link_shared_caches`. The worktree is removed on
every exit path. This module has no command-line interface and never changes `source_wt`.
"""

from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import manage_worker_pool  # noqa: E402

KIT_ROOT = Path(__file__).resolve().parents[4]
NAME_PATTERN = re.compile(r"[A-Za-z0-9_.-]+")
AMBIENT_GIT = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
COLD_WARNING = "warning: proof cache seed is cold"


class ProofBlocked(Exception):
    """The proof cannot start; `reason` says why."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class ProofWorkspace:
    path: Path
    head_sha: str
    cache_seed: str  # "seeded" | "cold"
    cache_mounts: tuple[str, ...]


def _load_worktree_storage() -> Any:
    existing = sys.modules.get("_worktree_storage")
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(
        "_worktree_storage", KIT_ROOT / "scripts" / "_worktree_storage.py"
    )
    if spec is None or spec.loader is None:
        raise ImportError("cannot load scripts/_worktree_storage.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["_worktree_storage"] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop("_worktree_storage", None)
        raise
    return module


def _git(cwd: Path, *args: str, check: bool = True) -> str:
    """Run git without the ambient repository variables a hook leaves set; stripped stdout."""
    env = {k: v for k, v in os.environ.items() if k not in AMBIENT_GIT}
    done = subprocess.run(
        ["git", *args], cwd=cwd, env=env, capture_output=True, text=True, check=False
    )
    if check and done.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout.strip()


def _registered_paths(primary: Path) -> set[Path]:
    listing = _git(primary, "worktree", "list", "--porcelain")
    return {
        Path(line.removeprefix("worktree ")).resolve()
        for line in listing.splitlines()
        if line.startswith("worktree ")
    }


def _replace_stale(primary: Path, path: Path) -> None:
    """Remove what a crashed run left at `path`."""
    if path.resolve() in _registered_paths(primary):
        _git(primary, "worktree", "remove", "--force", str(path))
    else:
        shutil.rmtree(path)
    _git(primary, "worktree", "prune")


def _seed_caches(source_wt: Path, path: Path) -> tuple[str, tuple[str, ...]]:
    try:
        mounts = manage_worker_pool.link_shared_caches(source_wt, path)
    except Exception:
        mounts = []
    if mounts:
        return "seeded", tuple(mounts)
    print(COLD_WARNING, file=sys.stderr)
    return "cold", ()


@contextmanager
def proof_worktree(source_wt: Path, name: str) -> Iterator[ProofWorkspace]:
    """Yield a detached worktree at the HEAD of `source_wt`; remove it on every exit path."""
    if NAME_PATTERN.fullmatch(name) is None:
        raise ValueError(f"invalid proof worktree name: {name!r}")
    common_dir = _git(
        source_wt, "rev-parse", "--path-format=absolute", "--git-common-dir"
    )
    primary = Path(common_dir).parent
    if _load_worktree_storage().check_disk_budget(primary).status == "BLOCK":
        raise ProofBlocked("disk budget")
    path = primary / ".worktrees" / f"{name}-proof"
    if path.exists():
        _replace_stale(primary, path)
    head_sha = _git(source_wt, "rev-parse", "HEAD")
    try:
        _git(primary, "worktree", "add", "--detach", str(path), head_sha)
        cache_seed, cache_mounts = _seed_caches(source_wt, path)
        yield ProofWorkspace(path, head_sha, cache_seed, cache_mounts)
    finally:
        _git(primary, "worktree", "remove", "--force", str(path), check=False)
        shutil.rmtree(path, ignore_errors=True)
        _git(primary, "worktree", "prune", check=False)


def _is_cache_mount_status_line(line: str, mounts: set[str]) -> bool:
    if not mounts or not line.startswith("?? "):
        return False
    rel = line[3:].strip().strip('"').replace("\\", "/").rstrip("/")
    return rel in mounts or any(rel.startswith(f"{mount}/") for mount in mounts)


@contextmanager
def review_worktree(
    source_wt: Path,
    name: str,
    *,
    sha: str | None = None,
    seed_caches: bool = False,
) -> Iterator[ProofWorkspace]:
    """Yield a PID-salted detached worktree pinned to `sha` (or `source_wt` HEAD)."""
    safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "-", name).strip("-") or "review"
    common_dir = _git(
        source_wt, "rev-parse", "--path-format=absolute", "--git-common-dir"
    )
    primary = Path(common_dir).parent
    target_sha = (sha or _git(source_wt, "rev-parse", "HEAD")).strip()
    if _load_worktree_storage().check_disk_budget(primary).status == "BLOCK":
        raise ProofBlocked("disk budget")
    path = primary / ".worktrees" / f"{safe_name}-review-{os.getpid()}"
    if path.exists():
        _replace_stale(primary, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        _git(primary, "worktree", "add", "--detach", str(path), target_sha)
        if seed_caches:
            cache_seed, cache_mounts = _seed_caches(source_wt, path)
        else:
            cache_seed, cache_mounts = "cold", ()
        yield ProofWorkspace(path, target_sha, cache_seed, cache_mounts)
    finally:
        _git(primary, "worktree", "remove", "--force", str(path), check=False)
        shutil.rmtree(path, ignore_errors=True)
        _git(primary, "worktree", "prune", check=False)


def reset_detached_worktree(
    wt_path: Path, target_sha: str, cache_mounts: tuple[str, ...] = ()
) -> None:
    """Restore a detached worktree to `target_sha` and clean untracked files except `cache_mounts`."""
    expected_sha = target_sha.strip()
    _git(wt_path, "checkout", "--detach", "--force", expected_sha)
    _git(wt_path, "reset", "--hard", expected_sha)
    exclude_args = [arg for mount in cache_mounts for arg in ("-e", mount)]
    _git(wt_path, "clean", "-ffd", *exclude_args)
    actual_head = _git(wt_path, "rev-parse", "HEAD")
    if actual_head != expected_sha:
        raise RuntimeError(
            f"detached worktree HEAD mismatch after reset: expected {expected_sha}, got {actual_head}"
        )
    mounts = {
        m.strip().replace("\\", "/").strip("/") for m in cache_mounts if m.strip("/")
    }
    status = _git(wt_path, "status", "--porcelain", "-uall")
    dirty_lines = [
        line
        for line in status.splitlines()
        if line and not _is_cache_mount_status_line(line, mounts)
    ]
    if dirty_lines:
        raise RuntimeError(
            f"detached worktree still dirty after reset: {', '.join(dirty_lines)}"
        )
