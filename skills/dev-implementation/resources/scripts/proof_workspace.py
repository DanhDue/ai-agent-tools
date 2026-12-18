"""Create and remove the detached worktree a negative proof runs in.

The proof never runs in the candidate worktree. It runs in
`<primary checkout>/.worktrees/<name>-proof`, detached at the candidate's HEAD, with its
build caches seeded by the worker pool's `link_shared_caches`. The worktree is removed on
every exit path. This module has no command-line interface and never changes `source_wt`.
"""

from __future__ import annotations

import contextlib
import fcntl
import importlib.util
import json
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
REVIEW_WORKTREE_MARKER = ".d3nexus_review_worktree"
REVIEW_GC_LOCK = ".worktrees/.review-gc.lock"
_DEAD_REVIEW_WT_RE = re.compile(r"^.+?-review-(\d+)$")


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


def _registered_worktrees(primary: Path) -> dict[Path, str | None] | None:
    """Map resolved registered worktree paths to branch name (or None if detached), or None on git error."""
    env = {k: v for k, v in os.environ.items() if k not in AMBIENT_GIT}
    done = subprocess.run(
        ["git", "worktree", "list", "--porcelain"],
        cwd=primary,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        return None
    result: dict[Path, str | None] = {}
    cur_path: Path | None = None
    cur_branch: str | None = None
    for line in done.stdout.splitlines() + [""]:
        if not line:
            if cur_path is not None:
                result[cur_path.resolve()] = cur_branch
            cur_path = None
            cur_branch = None
            continue
        if line.startswith("worktree "):
            raw = line.removeprefix("worktree ").strip()
            if raw:
                cur_path = Path(raw)
        elif line.startswith("branch "):
            raw_br = line.removeprefix("branch ").strip()
            cur_branch = raw_br.removeprefix("refs/heads/") if raw_br else None
        elif line == "detached":
            cur_branch = None
    return result


def _is_pid_dead(pid: int) -> bool:
    """Return True strictly when `pid > 1`, `pid != os.getpid()`, and `os.kill(pid, 0)` raises `ProcessLookupError`."""
    if pid <= 1 or pid == os.getpid():
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    except OSError:
        return False
    return False


def _ensure_excluded(common_dir: Path, *patterns: str) -> None:
    """Idempotently add `patterns` to `<git-common-dir>/info/exclude`; best-effort."""
    exclude_path = common_dir / "info" / "exclude"
    try:
        exclude_path.parent.mkdir(parents=True, exist_ok=True)
        existing = (
            exclude_path.read_text(encoding="utf-8") if exclude_path.is_file() else ""
        )
        missing = [p for p in patterns if p not in existing.splitlines()]
        if not missing:
            return
        prefix = "" if not existing or existing.endswith("\n") else "\n"
        with exclude_path.open("a", encoding="utf-8") as fh:
            fh.write(prefix + "".join(f"{p}\n" for p in missing))
    except OSError:
        pass


def _git_common_dir(repo: Path) -> Path | None:
    """Absolute git common dir of `repo` (primary or linked worktree), or None."""
    try:
        out = _git(
            repo, "rev-parse", "--path-format=absolute", "--git-common-dir", check=False
        )
    except OSError:
        return None
    return Path(out) if out else None


def prune_dead_review_worktrees(primary: Path) -> list[Path]:
    """Prune dead-PID detached or marker-owned `*-review-<dead_pid>` worktrees under `<primary>/.worktrees`."""
    wt_dir = primary / ".worktrees"
    if wt_dir.is_symlink() or not wt_dir.is_dir():
        return []

    common_dir = _git_common_dir(primary)
    if common_dir is not None:
        _ensure_excluded(common_dir, REVIEW_GC_LOCK)

    lock_path = primary / REVIEW_GC_LOCK
    lock_fd: int | None = None
    try:
        flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_CLOEXEC", 0)
        lock_fd = os.open(str(lock_path), flags, 0o600)
        os.set_inheritable(lock_fd, False)
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        if lock_fd is not None:
            with contextlib.suppress(OSError):
                os.close(lock_fd)
        return []

    removed: list[Path] = []
    try:
        registered = _registered_worktrees(primary)
        if registered is None:
            return []
        try:
            children = sorted(wt_dir.iterdir(), key=lambda p: p.name)
        except OSError:
            return []
        for entry in children:
            if entry.is_symlink() or not entry.is_dir():
                continue
            match = _DEAD_REVIEW_WT_RE.match(entry.name)
            if match is None:
                continue
            try:
                owner_pid = int(match.group(1))
            except ValueError:
                continue
            if not _is_pid_dead(owner_pid):
                continue
            try:
                resolved = entry.resolve()
            except OSError:
                continue
            if resolved in registered:
                registered_branch = registered[resolved]
                if registered_branch is not None:
                    continue
                _git(primary, "worktree", "remove", "--force", str(entry), check=False)
                if entry.exists():
                    shutil.rmtree(entry, ignore_errors=True)
                if not entry.exists():
                    removed.append(entry)
            else:
                marker = entry / REVIEW_WORKTREE_MARKER
                if marker.is_symlink() or not marker.is_file():
                    continue
                try:
                    shutil.rmtree(entry)
                except OSError:
                    continue
                removed.append(entry)
        if removed:
            _git(primary, "worktree", "prune", check=False)
        return removed
    finally:
        if lock_fd is not None:
            with contextlib.suppress(OSError):
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
            with contextlib.suppress(OSError):
                os.close(lock_fd)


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
    prune_dead_review_worktrees(primary)
    target_sha = (sha or _git(source_wt, "rev-parse", "HEAD")).strip()
    if _load_worktree_storage().check_disk_budget(primary).status == "BLOCK":
        raise ProofBlocked("disk budget")
    path = primary / ".worktrees" / f"{safe_name}-review-{os.getpid()}"
    if path.exists():
        _replace_stale(primary, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        _git(primary, "worktree", "add", "--detach", str(path), target_sha)
        _ensure_excluded(Path(common_dir), REVIEW_WORKTREE_MARKER)
        (path / REVIEW_WORKTREE_MARKER).write_text(
            json.dumps({"owner_pid": os.getpid(), "kind": "review_worktree"}) + "\n",
            encoding="utf-8",
        )
        if seed_caches:
            cache_seed, cache_mounts = _seed_caches(source_wt, path)
        else:
            cache_seed, cache_mounts = "cold", ()
        yield ProofWorkspace(path, target_sha, cache_seed, cache_mounts)
    finally:
        with contextlib.suppress(OSError):
            (path / REVIEW_WORKTREE_MARKER).unlink(missing_ok=True)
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
