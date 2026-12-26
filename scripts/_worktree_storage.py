#!/usr/bin/env python3
"""Stdlib-only APFS/reflink worktree storage engine and Python isolation layer.

Provides race-safe CoW cloning with shared writer-lock guards, Spotlight no-index
suppression, two-tier disk budget checks, monorepo subproject discovery, `.venv`
fingerprinting/seeding/relinking, lockfile-gated cache seeding, subprocess Python
environment isolation, source-mtime mirroring onto seeded worktrees, base-pool warming
with a stale Cargo unit sweep, ghost worktree detection/sweeping, verified IDE
title-noise restoration, and the `bootstrap-seed` / `warm-base` / `exec` CLI subcommands.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterator, Mapping, Sequence
import contextlib
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, Overflow
import errno
import fcntl
import filecmp
import fnmatch
import functools
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import plistlib
import posixpath
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import tomllib
from typing import Any, Literal, Protocol

CloneStatus = Literal[
    "cloned",
    "copied_fallback",
    "skipped_locked",
    "skipped_unsupported_fs",
    "skipped_missing",
    "skipped_exists",
    "skipped_mismatch",
]
CloneMethod = Literal["cp_clone", "reflink", "copytree", "copy2", "none"]


@dataclass(frozen=True)
class CloneResult:
    """Outcome of a safe CoW/reflink clone or seed operation."""

    status: CloneStatus
    method: CloneMethod
    detail: str = ""


DEFAULT_MAX_FALLBACK_BYTES = 64 * 1024 * 1024
LOCK_WAIT_POLLS = 4
LOCK_POLL_INTERVAL_SEC = 0.5
SCRUB_MAX_DEPTH = 3
ACTIVE_LOCK_MARKERS: dict[str, tuple[str, ...]] = {
    "target": ("*/.cargo-lock",),
    ".venv": (".lock",),
    ".gradle": ("*/*.lock", "*/*/*.lock"),
    ".build": (".lock", "*.db-wal"),
}

DISK_WARN_GB_DEFAULT = 15.0
DISK_MIN_GB_DEFAULT = 5.0
RECLAIMABLE_CACHE_DIRS: tuple[str, ...] = (
    ".venv",
    "target",
    ".gradle",
    ".build",
    "build",
    ".dart_tool",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
)
REGENERABLE_CACHE_NAMES: frozenset[str] = frozenset(
    {
        *RECLAIMABLE_CACHE_DIRS,
        "node_modules",
        ".astro",
        ".next",
        ".nuxt",
        ".svelte-kit",
        ".turbo",
        ".vite",
        ".parcel-cache",
    }
)


@dataclass(frozen=True)
class DiskBudget:
    """Result of evaluating free volume capacity against WARN and BLOCK floors."""

    status: Literal["OK", "WARN", "BLOCK"]
    free_bytes: int
    free_gb: float
    warn_gb: float
    min_gb: float
    message: str


class DiskBudgetError(RuntimeError):
    """Raised when a DiskBudget check hits the BLOCK floor."""

    def __init__(self, budget: DiskBudget) -> None:
        super().__init__(budget.message)
        self.budget = budget


class _DiskUsageLike(Protocol):
    @property
    def free(self) -> int: ...


@dataclass(frozen=True)
class Subprojects:
    """Discovered Python and Node subproject relative directories."""

    python: tuple[str, ...]
    node: tuple[str, ...]


@dataclass(frozen=True)
class UvCommand:
    """Parsed `uv` subcommand and target project directory."""

    subcommand: str | None
    project_subdir: str


UV_VALUE_OPTIONS: frozenset[str] = frozenset(
    {
        "--directory",
        "--project",
        "--python",
        "-p",
        "--config-file",
        "--cache-dir",
        "--color",
        "--index",
        "--default-index",
        "--index-url",
        "--extra-index-url",
        "--find-links",
        "-f",
        "--with",
        "--group",
        "--extra",
        "--package",
        "--env-file",
    }
)

DESCRIPTIVE_PROJECT_KEYS: frozenset[str] = frozenset(
    {
        "description",
        "readme",
        "authors",
        "maintainers",
        "keywords",
        "classifiers",
        "urls",
        "license",
        "license-files",
    }
)

NODE_LOCKFILES: tuple[str, ...] = (
    "pnpm-lock.yaml",
    "package-lock.json",
    "yarn.lock",
    "bun.lock",
    "bun.lockb",
)

SHIM_DIR = Path(__file__).resolve().parent / "_isolation_site"

TITLE_SYNC_KEYS: tuple[str, ...] = (
    "window.title",
    "workbench.colorCustomizations",
)
MANAGED_VSCODE_COLOR_KEYS: frozenset[str] = frozenset(
    {
        "titleBar.activeBackground",
        "titleBar.inactiveBackground",
        "statusBar.background",
        "statusBar.inactiveBackground",
        "titleBar.activeForeground",
        "titleBar.inactiveForeground",
        "statusBar.foreground",
        "statusBar.inactiveForeground",
    }
)
_DART_RELINK_SKIP_SUFFIXES: frozenset[str] = frozenset(
    {
        ".dill",
        ".dylib",
        ".so",
        ".a",
        ".o",
        ".dll",
        ".exe",
        ".jar",
        ".zip",
        ".png",
        ".otf",
        ".ttf",
    }
)
_DART_RELINK_MAX_BYTES = 2 * 1024 * 1024

_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_SHELL_PUNCT_CHARS = frozenset("();<>|&`")
_CD_UNSAFE_CHARS = frozenset("$~*?[]")
_LIVE_SLOT_STATUSES: frozenset[str] = frozenset({"working", "review", "initializing"})
_MULTI_CHAR_SHELL_OPS: tuple[str, ...] = (
    ";;&",
    ";&",
    ";;",
    "&&",
    "||",
    "|&",
    "&>>",
    "&>",
    "<<-",
    "<<<",
    ">>",
    "<<",
    ">&",
    "<&",
    "<>",
)
_REDIR_SHELL_OPS: frozenset[str] = frozenset(
    {"&>>", "&>", "<<-", "<<<", ">>", "<<", ">&", "<&", "<>", ">", "<"}
)
_CASE_SHELL_OPS: frozenset[str] = frozenset({";;&", ";&", ";;"})
_PYISO_PYTHONPATH_KEY = "D3NEXUS_PYISO_PYTHONPATH"
_PYISO_PATH_KEY = "D3NEXUS_PYISO_PATH"
_PYISO_VENV_KEY = "D3NEXUS_PYISO_VENV"
_EDITABLE_REMAP_KEY = "D3NEXUS_EDITABLE_REMAP"


# ---------------------------------------------------------------------------
# Private Helpers (git, path cleanup, JSON strictness)
# ---------------------------------------------------------------------------


def _run_git(repo_dir: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", "-C", str(repo_dir), *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired, UnicodeDecodeError):
        return None


def _is_untracked_and_gitignored(repo_dir: Path, rel_path: str) -> bool:
    """Return True iff `rel_path` has zero tracked files and is gitignored."""
    inside = _run_git(repo_dir, "rev-parse", "--is-inside-work-tree")
    if inside is None or inside.returncode != 0 or inside.stdout.strip() != "true":
        return False

    tracked = _run_git(repo_dir, "ls-files", "--", rel_path)
    if tracked is None or tracked.returncode != 0 or tracked.stdout.strip():
        return False

    ignored = _run_git(repo_dir, "check-ignore", "-q", "--", rel_path)
    if ignored is not None and ignored.returncode == 0:
        return True

    target = repo_dir / rel_path
    if target.is_dir():
        ignored_dir = _run_git(
            repo_dir, "check-ignore", "-q", "--", rel_path.rstrip("/") + "/"
        )
        if ignored_dir is not None and ignored_dir.returncode == 0:
            return True
        unignored_children = _run_git(
            repo_dir, "ls-files", "--others", "--exclude-standard", "--", rel_path
        )
        ignored_children = _run_git(
            repo_dir,
            "ls-files",
            "--others",
            "--ignored",
            "--exclude-standard",
            "--",
            rel_path,
        )
        if (
            unignored_children is not None
            and unignored_children.returncode == 0
            and not unignored_children.stdout.strip()
            and ignored_children is not None
            and ignored_children.returncode == 0
            and bool(ignored_children.stdout.strip())
        ):
            return True

    return False


def _remove_path(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)
    elif path.is_dir():
        shutil.rmtree(path, ignore_errors=True)


def _normalize_safe_rel_subdir(raw: str) -> str | None:
    if not raw or "\x00" in raw or "\\" in raw:
        return None
    if PurePosixPath(raw).is_absolute():
        return None
    if ".." in raw.split("/"):
        return None
    norm = posixpath.normpath(raw)
    if norm == "." or norm == "":
        return "."
    if norm == ".." or norm.startswith(("../", "/")):
        return None
    return norm


def _join_subpath(sub: str, leaf: str) -> str:
    return leaf if sub == "." else f"{sub}/{leaf}"


def _is_executable_file(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def _reject_nonstandard_json_constant(token: str) -> Any:
    raise ValueError(f"non-standard JSON constant: {token}")


def _parse_strict_json_decimal(token: str) -> Decimal:
    try:
        value = Decimal(token)
    except (InvalidOperation, Overflow) as exc:
        raise ValueError(f"invalid JSON decimal number: {token}") from exc
    if not value.is_finite():
        raise ValueError(f"non-finite JSON number: {token}")
    return value


def _parse_strict_json_object(raw: bytes) -> dict[str, Any] | None:
    try:
        parsed = json.loads(
            raw.decode("utf-8"),
            parse_float=_parse_strict_json_decimal,
            parse_constant=_reject_nonstandard_json_constant,
        )
    except (UnicodeDecodeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _json_strict_equal(a: Any, b: Any) -> bool:
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        if set(a.keys()) != set(b.keys()):
            return False
        return all(_json_strict_equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        if len(a) != len(b):
            return False
        return all(_json_strict_equal(x, y) for x, y in zip(a, b, strict=True))
    return bool(a == b)


# ---------------------------------------------------------------------------
# Cloning, Marker Locking, and Post-Clone Scrubbing
# ---------------------------------------------------------------------------


def _release_marker_locks(held: dict[Path, tuple[int, tuple[int, int]]]) -> None:
    for fd, _ in held.values():
        with contextlib.suppress(OSError):
            fcntl.flock(fd, fcntl.LOCK_UN)
        with contextlib.suppress(OSError):
            os.close(fd)
    held.clear()


def _has_symlink_component(root: Path, path: Path) -> bool:
    """Return True if `path` is outside `root` or any component below `root` is a symlink."""
    try:
        rel = path.relative_to(root)
    except ValueError:
        return True
    cur = root
    for part in rel.parts:
        cur = cur / part
        try:
            st = cur.lstat()
        except OSError:
            return True
        if stat.S_ISLNK(st.st_mode):
            return True
    return False


def _iter_safe_marker_matches(
    root: Path,
    patterns: Sequence[str],
    *,
    suppress_errors: bool = False,
) -> list[Path]:
    """Expand relative marker glob patterns under `root` without following directory or leaf symlinks."""
    if root.is_symlink() or not root.is_dir():
        return []

    seen: set[Path] = set()
    matches: list[Path] = []
    for pattern in patterns:
        parts = [p for p in PurePosixPath(pattern).parts if p not in ("", ".")]
        if not parts:
            continue

        current_dirs: list[Path] = [root]
        for dir_pat in parts[:-1]:
            next_dirs: list[Path] = []
            for cur in current_dirs:
                try:
                    with os.scandir(cur) as it:
                        entries = sorted(it, key=lambda e: e.name)
                except FileNotFoundError:
                    continue
                except OSError:
                    if suppress_errors:
                        continue
                    raise
                for entry in entries:
                    if not fnmatch.fnmatchcase(entry.name, dir_pat):
                        continue
                    try:
                        est = entry.stat(follow_symlinks=False)
                    except FileNotFoundError:
                        continue
                    except OSError:
                        if suppress_errors:
                            continue
                        raise
                    if stat.S_ISDIR(est.st_mode):
                        next_dirs.append(Path(entry.path))
            current_dirs = next_dirs
            if not current_dirs:
                break

        leaf_pat = parts[-1]
        for cur in current_dirs:
            try:
                with os.scandir(cur) as it:
                    entries = sorted(it, key=lambda e: e.name)
            except FileNotFoundError:
                continue
            except OSError:
                if suppress_errors:
                    continue
                raise
            for entry in entries:
                if not fnmatch.fnmatchcase(entry.name, leaf_pat):
                    continue
                try:
                    est = entry.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue
                except OSError:
                    if suppress_errors:
                        continue
                    raise
                if stat.S_ISLNK(est.st_mode) or not stat.S_ISREG(est.st_mode):
                    continue
                match_path = Path(entry.path)
                if match_path not in seen:
                    seen.add(match_path)
                    matches.append(match_path)

    return matches


def _acquire_marker_locks_once(
    src: Path,
) -> tuple[Literal["ok", "busy", "error"], dict[Path, tuple[int, tuple[int, int]]]]:
    held: dict[Path, tuple[int, tuple[int, int]]] = {}
    patterns = ACTIVE_LOCK_MARKERS.get(src.name, ())
    if not patterns or src.is_symlink() or not src.is_dir():
        return "ok", held

    nofollow = int(getattr(os, "O_NOFOLLOW", 0))
    try:
        candidates = _iter_safe_marker_matches(src, patterns, suppress_errors=False)
    except OSError:
        return "error", held

    for match in candidates:
        if _has_symlink_component(src, match):
            continue
        try:
            st = match.lstat()
        except FileNotFoundError:
            continue
        except OSError:
            _release_marker_locks(held)
            return "error", held

        if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
            continue

        if match.name.endswith(".db-wal"):
            _release_marker_locks(held)
            return "busy", held

        try:
            fd = os.open(match, os.O_RDONLY | nofollow)
        except OSError:
            _release_marker_locks(held)
            return "error", held

        try:
            fst = os.fstat(fd)
            if not stat.S_ISREG(fst.st_mode):
                os.close(fd)
                continue
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            with contextlib.suppress(OSError):
                os.close(fd)
            _release_marker_locks(held)
            return "busy", held
        except OSError as exc:
            with contextlib.suppress(OSError):
                os.close(fd)
            _release_marker_locks(held)
            if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                return "busy", held
            return "error", held

        held[match] = (fd, (fst.st_dev, fst.st_ino))

    return "ok", held


def _markers_changed_during_copy(
    src: Path, held: Mapping[Path, tuple[int, tuple[int, int]]]
) -> bool:
    patterns = ACTIVE_LOCK_MARKERS.get(src.name, ())
    if not patterns or src.is_symlink() or not src.is_dir():
        return False
    try:
        for match in _iter_safe_marker_matches(src, patterns, suppress_errors=False):
            if _has_symlink_component(src, match):
                continue
            try:
                st = match.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
                continue
            if match.name.endswith(".db-wal"):
                return True
            entry = held.get(match)
            if entry is None:
                return True
            if (st.st_dev, st.st_ino) != entry[1]:
                return True
    except OSError:
        return True
    return False


def _logical_size_within_limit(src: Path, limit_bytes: int) -> bool:
    try:
        st = src.lstat()
    except OSError:
        return False
    if not stat.S_ISDIR(st.st_mode):
        return st.st_size <= limit_bytes

    total = 0
    stack: list[Path] = [src]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    est = entry.stat(follow_symlinks=False)
                    if stat.S_ISDIR(est.st_mode):
                        stack.append(Path(entry.path))
                    else:
                        total += est.st_size
                        if total > limit_bytes:
                            return False
        except OSError:
            return False
    return True


def _log_clone_skip(src: Path, dst: Path, result: CloneResult) -> CloneResult:
    if result.status in ("skipped_locked", "skipped_unsupported_fs"):
        print(
            f"_worktree_storage: {result.status} {src} -> {dst}: {result.detail}",
            file=sys.stderr,
        )
    return result


def probe_active_writer_lock(src: Path) -> bool:
    """Return True if an active writer lock or lock probe error is present on `src`."""
    state, held = _acquire_marker_locks_once(src)
    _release_marker_locks(held)
    return state != "ok"


def scrub_ephemeral_locks(dst: Path, marker_key: str) -> list[str]:
    """Remove cloned lock marker files and FIFOs/sockets within SCRUB_MAX_DEPTH."""
    if dst.is_symlink() or not dst.is_dir():
        return []

    removed: set[str] = set()
    patterns = ACTIVE_LOCK_MARKERS.get(marker_key, ())
    for match in _iter_safe_marker_matches(dst, patterns, suppress_errors=True):
        if _has_symlink_component(dst, match):
            continue
        try:
            st = match.lstat()
        except OSError:
            continue
        if stat.S_ISREG(st.st_mode):
            with contextlib.suppress(OSError):
                match.unlink(missing_ok=True)
                removed.add(match.relative_to(dst).as_posix())

    stack: list[tuple[Path, int]] = [(dst, 1)]
    while stack:
        cur, depth = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    try:
                        est = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    entry_path = Path(entry.path)
                    if stat.S_ISFIFO(est.st_mode) or stat.S_ISSOCK(est.st_mode):
                        with contextlib.suppress(OSError):
                            entry_path.unlink(missing_ok=True)
                            removed.add(entry_path.relative_to(dst).as_posix())
                    elif stat.S_ISDIR(est.st_mode) and depth < SCRUB_MAX_DEPTH:
                        stack.append((entry_path, depth + 1))
        except OSError:
            continue

    return sorted(removed)


def _drop_cargo_incremental_dirs(target: Path) -> None:
    """Delete `incremental` of every profile in a cloned `target`; the mode is off there.

    A clone that keeps the folder also keeps its blocks in use after the base deletes it."""
    for pattern in ("*/incremental", "*/*/incremental"):
        for folder in target.glob(pattern):
            if folder.is_dir() and not _has_symlink_component(target, folder):
                shutil.rmtree(folder, ignore_errors=True)


def clone_apfs_tree_safe(
    src: Path,
    dst: Path,
    *,
    max_fallback_bytes: int = DEFAULT_MAX_FALLBACK_BYTES,
    lock_wait_polls: int = LOCK_WAIT_POLLS,
    lock_poll_interval: float = LOCK_POLL_INTERVAL_SEC,
) -> CloneResult:
    """Safely CoW-clone `src` to `dst` under shared marker locks with bounded fallback."""
    if not src.exists() and not src.is_symlink():
        return CloneResult("skipped_missing", "none", "source_missing")
    if dst.exists() or dst.is_symlink():
        return CloneResult("skipped_exists", "none", "destination_exists")

    dst.parent.mkdir(parents=True, exist_ok=True)

    held: dict[Path, tuple[int, tuple[int, int]]] = {}
    for attempt in range(max(0, lock_wait_polls) + 1):
        state, held = _acquire_marker_locks_once(src)
        if state == "ok":
            break
        if state == "error":
            return _log_clone_skip(
                src, dst, CloneResult("skipped_locked", "none", "lock_probe_error")
            )
        if attempt < lock_wait_polls:
            time.sleep(lock_poll_interval)
    else:
        return _log_clone_skip(
            src, dst, CloneResult("skipped_locked", "none", "active_writer")
        )

    copied_by_cp = False
    cp_method: CloneMethod = "cp_clone" if sys.platform == "darwin" else "reflink"
    fallback_method: CloneMethod = "none"
    detail = ""

    try:
        try:
            same_dev = os.lstat(src).st_dev == os.stat(dst.parent).st_dev
        except OSError as exc:
            same_dev = False
            detail = str(exc)

        if not same_dev:
            detail = detail or "cross_device"
        else:
            cp_cmd = (
                ["cp", "-c", "-a", str(src), str(dst)]
                if sys.platform == "darwin"
                else ["cp", "--reflink=always", "-a", str(src), str(dst)]
            )
            try:
                proc = subprocess.run(
                    cp_cmd, capture_output=True, text=True, check=False
                )
                if proc.returncode == 0 and (dst.exists() or dst.is_symlink()):
                    copied_by_cp = True
                else:
                    detail = proc.stderr.strip() or f"cp_exit_{proc.returncode}"
            except OSError as exc:
                detail = str(exc)

        if not copied_by_cp:
            _remove_path(dst)
            if max_fallback_bytes > 0 and _logical_size_within_limit(
                src, max_fallback_bytes
            ):
                try:
                    if src.is_dir() and not src.is_symlink():
                        shutil.copytree(
                            src, dst, symlinks=True, ignore_dangling_symlinks=True
                        )
                        fallback_method = "copytree"
                    else:
                        shutil.copy2(src, dst, follow_symlinks=False)
                        fallback_method = "copy2"
                except (OSError, shutil.Error) as exc:
                    _remove_path(dst)
                    detail = str(exc)
            if fallback_method == "none":
                _remove_path(dst)
                return _log_clone_skip(
                    src,
                    dst,
                    CloneResult(
                        "skipped_unsupported_fs",
                        "none",
                        detail or "fallback_refused",
                    ),
                )

        if _markers_changed_during_copy(src, held):
            _remove_path(dst)
            return _log_clone_skip(
                src,
                dst,
                CloneResult("skipped_locked", "none", "writer_started_during_clone"),
            )
    finally:
        _release_marker_locks(held)

    scrub_ephemeral_locks(dst, src.name)
    if src.name == "target" and cargo_config_incremental(src.parent) is False:
        _drop_cargo_incremental_dirs(dst)
    if copied_by_cp:
        return CloneResult("cloned", cp_method, "")
    return CloneResult("copied_fallback", fallback_method, detail)


# ---------------------------------------------------------------------------
# Housekeeping: Spotlight Suppression & Disk Budget Guard
# ---------------------------------------------------------------------------


def ensure_worktrees_spotlight_noindex(worktrees_dir: Path) -> bool:
    """Atomically create `.metadata_never_index` under `worktrees_dir`."""
    worktrees_dir.mkdir(parents=True, exist_ok=True)
    marker = worktrees_dir / ".metadata_never_index"
    try:
        fd = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        return False
    os.close(fd)
    return True


def _parse_gb_threshold(raw: str | None, default: float) -> float:
    if raw is None:
        return default
    text = raw.strip()
    if not text:
        return default
    try:
        value = float(text)
    except ValueError:
        return default
    if not math.isfinite(value) or value < 0.0:
        return default
    return value


def _list_reclaimable_cache_paths(root: Path, limit: int = 10) -> list[str]:
    wt_dir = root / ".worktrees"
    if wt_dir.is_symlink() or not wt_dir.is_dir():
        return []
    found: list[str] = []
    try:
        entries = sorted(wt_dir.iterdir(), key=lambda p: p.name)
    except OSError:
        return []
    for entry in entries:
        if entry.is_symlink() or not entry.is_dir():
            continue
        for cache_name in RECLAIMABLE_CACHE_DIRS:
            candidate = entry / cache_name
            if candidate.exists() or candidate.is_symlink():
                found.append(str(candidate))
                if len(found) >= limit:
                    return found
    return found


def check_disk_budget(
    path: Path,
    *,
    env: Mapping[str, str] | None = None,
    disk_usage: Callable[[Path], _DiskUsageLike] = shutil.disk_usage,
) -> DiskBudget:
    """Measure free space on the volume containing `path` against WARN/BLOCK floors."""
    source_env: Mapping[str, str] = os.environ if env is None else env
    warn_gb = _parse_gb_threshold(
        source_env.get("D3NEXUS_DISK_WARN_GB"), DISK_WARN_GB_DEFAULT
    )
    min_gb = _parse_gb_threshold(
        source_env.get("D3NEXUS_DISK_MIN_GB"), DISK_MIN_GB_DEFAULT
    )

    probe = Path(os.path.abspath(str(path)))
    while not probe.exists():
        parent = probe.parent
        if parent == probe:
            break
        probe = parent

    free_bytes = int(disk_usage(probe).free)
    free_gb = free_bytes / float(1024**3)

    cow_note = (
        " Note: APFS CoW caches free blocks only when all clones are pruned; "
        "use `d3nexus worktree-gc --apply --prune-caches --prune-cache-dir <name>`."
    )
    if min_gb > 0.0 and free_gb < min_gb:
        msg = (
            f"BLOCK: {free_gb:.1f} GiB free (< {min_gb:g} GiB). "
            "Refusing to create worktrees or start worker waves. "
            "Run: d3nexus worktree-gc --all-repos --apply --prune-caches && d3nexus clean-cache."
            + cow_note
        )
        return DiskBudget("BLOCK", free_bytes, free_gb, warn_gb, min_gb, msg)

    if warn_gb > 0.0 and free_gb < warn_gb:
        msg = (
            f"WARN: {free_gb:.1f} GiB free (< {warn_gb:g} GiB). "
            "Reclaim space with: d3nexus worktree-gc --all-repos --prune-caches"
        )
        caches = _list_reclaimable_cache_paths(path, limit=10)
        if caches:
            msg += "; reclaimable caches: " + ", ".join(caches)
        msg += "." + cow_note
        return DiskBudget("WARN", free_bytes, free_gb, warn_gb, min_gb, msg)

    return DiskBudget("OK", free_bytes, free_gb, warn_gb, min_gb, "")


# ---------------------------------------------------------------------------
# Subproject Discovery and `uv` Command Parsing
# ---------------------------------------------------------------------------


def _parse_uv_raw(argv: Sequence[str]) -> tuple[str | None, str | None, bool]:
    """Return `(subcommand, raw_target, missing_target_value)` for a `uv` command argv."""
    if not argv or Path(argv[0]).name != "uv":
        return None, None, False

    subcommand: str | None = None
    directory_val: str | None = None
    project_val: str | None = None
    missing_target = False

    idx = 1
    total = len(argv)
    while idx < total:
        tok = argv[idx]
        if tok == "--":
            break
        if tok.startswith("--") and "=" in tok:
            opt, val = tok.split("=", 1)
            if opt == "--directory":
                directory_val = val
            elif opt == "--project":
                project_val = val
            idx += 1
            continue
        if tok in UV_VALUE_OPTIONS:
            if idx + 1 < total:
                val = argv[idx + 1]
                if tok == "--directory":
                    directory_val = val
                elif tok == "--project":
                    project_val = val
                idx += 2
            else:
                if tok in ("--directory", "--project"):
                    missing_target = True
                idx += 1
            continue
        if tok.startswith("-") and tok != "-":
            idx += 1
            continue
        if subcommand is None:
            subcommand = tok
            idx += 1
            continue
        break

    chosen = project_val if project_val is not None else directory_val
    return subcommand, chosen, missing_target


def _resolve_abs_to_worktree_subdir(raw: str, worktree_root: Path) -> str | None:
    if not raw or "\x00" in raw or "\\" in raw:
        return None
    if not PurePosixPath(raw).is_absolute():
        return None
    try:
        wt_res = worktree_root.resolve()
        target_res = Path(raw).resolve()
    except OSError:
        return None
    if not target_res.is_relative_to(wt_res):
        return None
    rel = target_res.relative_to(wt_res).as_posix()
    return "." if rel in ("", ".") else rel


def resolve_uv_command_project(
    argv: Sequence[str],
    worktree_root: Path | None = None,
    *,
    cwd: str = ".",
    shell_context: bool = False,
) -> str | None:
    """Resolve a `uv` command's `--project`/`--directory` target relative to `worktree_root`, or None if unknown/unsafe."""
    if not argv or Path(argv[0]).name != "uv":
        return None

    _, chosen, missing_target = _parse_uv_raw(argv)
    if missing_target:
        return None
    if chosen is None:
        return _normalize_safe_rel_subdir(cwd)

    if not chosen or "\x00" in chosen or "\\" in chosen:
        return None
    if shell_context and any(ch in _CD_UNSAFE_CHARS for ch in chosen):
        return None

    if PurePosixPath(chosen).is_absolute():
        if worktree_root is not None:
            return _resolve_abs_to_worktree_subdir(chosen, worktree_root)
        return chosen

    norm = _normalize_safe_rel_subdir(chosen)
    if norm is None:
        return None
    joined = posixpath.normpath(posixpath.join(cwd, norm))
    if joined == ".." or joined.startswith("../"):
        return None
    return joined


def parse_uv_command(argv: Sequence[str]) -> UvCommand:
    """Parse a `uv` command argv into its subcommand and normalized project subdir."""
    subcommand, chosen, _ = _parse_uv_raw(argv)
    norm = _normalize_safe_rel_subdir(chosen) if chosen is not None else "."
    return UvCommand(subcommand=subcommand, project_subdir=norm or ".")


def _load_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _iter_manifest_commands(obj: Any) -> Iterator[list[str]]:
    if isinstance(obj, list):
        if obj and all(isinstance(x, str) for x in obj):
            yield list(obj)
            return
        for item in obj:
            yield from _iter_manifest_commands(item)
    elif isinstance(obj, dict):
        cmd = obj.get("command")
        if isinstance(cmd, list) and cmd and all(isinstance(x, str) for x in cmd):
            yield list(cmd)
        else:
            for val in obj.values():
                yield from _iter_manifest_commands(val)


def _node_subdirs_from_command(argv: Sequence[str]) -> list[str]:
    if not argv:
        return []
    tool = Path(argv[0]).name
    flags: tuple[str, ...]
    if tool == "npm":
        flags = ("--prefix",)
    elif tool == "pnpm":
        flags = ("--dir", "-C")
    elif tool == "yarn":
        flags = ("--cwd",)
    else:
        return []

    found: list[str] = []
    idx = 1
    total = len(argv)
    while idx < total:
        tok = argv[idx]
        if tok == "--":
            break
        matched = False
        for flag in flags:
            if tok == flag and idx + 1 < total:
                found.append(argv[idx + 1])
                idx += 2
                matched = True
                break
            if flag.startswith("--") and tok.startswith(flag + "="):
                found.append(tok.split("=", 1)[1])
                idx += 1
                matched = True
                break
        if not matched:
            idx += 1
    return found


def _order_subprojects(
    candidates: set[str], root: Path, manifest: str
) -> tuple[str, ...]:
    valid: set[str] = set()
    for raw in candidates:
        norm = _normalize_safe_rel_subdir(raw)
        if norm is None:
            continue
        if (root / norm / manifest).is_file():
            valid.add(norm)
    ordered: list[str] = []
    if "." in valid:
        ordered.append(".")
        valid.remove(".")
    ordered.extend(sorted(valid))
    return tuple(ordered)


def discover_subprojects(root: Path) -> Subprojects:
    """Discover valid Python and Node subprojects from manifests and pool_mounts."""
    py_candidates: set[str] = set()
    node_candidates: set[str] = set()

    if (root / "pyproject.toml").is_file():
        py_candidates.add(".")
    if (root / "package.json").is_file():
        node_candidates.add(".")

    qdir = root / ".agents" / "quality"

    py_manifest = _load_json_dict(qdir / "python-quality.json")
    if py_manifest is not None:
        for key in ("bootstrap", "capabilities"):
            for cmd in _iter_manifest_commands(py_manifest.get(key)):
                if cmd and Path(cmd[0]).name == "uv":
                    proj = resolve_uv_command_project(cmd, root)
                    if proj is not None:
                        py_candidates.add(proj)

    web_manifest = _load_json_dict(qdir / "web-quality.json")
    if web_manifest is not None:
        for key in ("bootstrap", "capabilities"):
            for cmd in _iter_manifest_commands(web_manifest.get(key)):
                node_candidates.update(_node_subdirs_from_command(cmd))

    check_manifest = _load_json_dict(qdir / "check_quality.json")
    if check_manifest is not None and isinstance(
        check_manifest.get("pool_mounts"), list
    ):
        for entry in check_manifest["pool_mounts"]:
            raw_path = entry.get("path") if isinstance(entry, dict) else None
            if not isinstance(raw_path, str) or any(ch in raw_path for ch in "*?["):
                continue
            norm = _normalize_safe_rel_subdir(raw_path)
            if norm is None:
                continue
            parts = PurePosixPath(norm).parts
            if not parts:
                continue
            parent = posixpath.dirname(norm) or "."
            if parts[-1] == ".venv":
                py_candidates.add(parent)
            elif parts[-1] == "node_modules":
                node_candidates.add(parent)

    return Subprojects(
        python=_order_subprojects(py_candidates, root, "pyproject.toml"),
        node=_order_subprojects(node_candidates, root, "package.json"),
    )


def default_python_project(root: Path) -> str | None:
    """Return '.' if root pyproject.toml exists, else sole discovered Python subproject."""
    if (root / "pyproject.toml").is_file():
        return "."
    py_subs = discover_subprojects(root).python
    if len(py_subs) == 1:
        return py_subs[0]
    return None


# ---------------------------------------------------------------------------
# Fingerprinting, `.venv` Seeding & Relinking, and Cache Seeding
# ---------------------------------------------------------------------------


def dependency_fingerprint(project_dir: Path) -> str | None:
    """Compute a deterministic SHA-256 over uv.lock and installation pyproject sections."""
    uv_lock = project_dir / "uv.lock"
    pyproject = project_dir / "pyproject.toml"
    if not uv_lock.is_file() or not pyproject.is_file():
        return None
    try:
        lock_bytes = uv_lock.read_bytes()
        toml_data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None

    raw_project = toml_data.get("project")
    project_section: dict[str, Any] | None = (
        {k: v for k, v in raw_project.items() if k not in DESCRIPTIVE_PROJECT_KEYS}
        if isinstance(raw_project, dict)
        else None
    )
    raw_tool = toml_data.get("tool")
    tool_uv = raw_tool.get("uv", None) if isinstance(raw_tool, dict) else None

    payload = {
        "build-system": toml_data.get("build-system", None),
        "project": project_section,
        "dependency-groups": toml_data.get("dependency-groups", None),
        "tool.uv": tool_uv,
    }
    meta = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), default=str
    ).encode("utf-8")
    return hashlib.sha256(lock_bytes + b"\0" + meta).hexdigest()


def _parent_inside_venv(target: Path, venv_resolved: Path) -> bool:
    try:
        return target.parent.resolve().is_relative_to(venv_resolved)
    except OSError:
        return False


def _atomic_replace_venv_file(target: Path, content: bytes) -> bool:
    try:
        mode = stat.S_IMODE(os.stat(target).st_mode)
    except OSError:
        return False

    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".relink.", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(tmp_fd, "wb") as handle:
            handle.write(content)
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, target)
    except OSError:
        with contextlib.suppress(OSError):
            tmp_path.unlink()
        return False
    return True


def relink_venv_paths(venv: Path, old_root: Path, new_root: Path) -> list[str]:
    """Relink editable pointers, direct URLs, and launcher headers inside a cloned venv."""
    venv_resolved = venv.resolve()
    old_forms = sorted({str(old_root), str(old_root.resolve())}, key=len, reverse=True)
    old_forms = [f for f in old_forms if f]
    if not old_forms:
        return []

    new_str = str(new_root.resolve())
    alternation = "|".join(re.escape(form) for form in old_forms)
    pattern = re.compile(
        rf"(?<![A-Za-z0-9_./-])({alternation})(?=/|$|[\"\'\s:;,)\]])",
        re.MULTILINE,
    )

    modified: set[str] = set()

    # 1. site-packages/*.pth and __editable__*finder.py (whole text)
    text_targets: list[Path] = []
    for glob_pat in (
        "lib/python*/site-packages/*.pth",
        "lib/python*/site-packages/__editable__*finder.py",
    ):
        text_targets.extend(sorted(venv.glob(glob_pat)))

    for target in text_targets:
        if not _parent_inside_venv(target, venv_resolved):
            continue
        if not target.is_file():
            continue
        try:
            text = target.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        rewritten = pattern.sub(lambda _m: new_str, text)
        if rewritten != text:
            if _atomic_replace_venv_file(target, rewritten.encode("utf-8")):
                modified.add(target.relative_to(venv).as_posix())

    # 2. *.dist-info/direct_url.json (JSON url field)
    for target in sorted(
        venv.glob("lib/python*/site-packages/*.dist-info/direct_url.json")
    ):
        if not _parent_inside_venv(target, venv_resolved):
            continue
        if not target.is_file():
            continue
        try:
            data = json.loads(target.read_bytes().decode("utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        url = data.get("url")
        if not isinstance(url, str):
            continue
        new_url: str | None = None
        for old in old_forms:
            prefix = f"file://{old}"
            if url == prefix:
                new_url = f"file://{new_str}"
                break
            if url.startswith(prefix + "/"):
                new_url = f"file://{new_str}" + url[len(prefix) :]
                break
        if new_url is not None and new_url != url:
            data["url"] = new_url
            encoded = (json.dumps(data, indent=2) + "\n").encode("utf-8")
            if _atomic_replace_venv_file(target, encoded):
                modified.add(target.relative_to(venv).as_posix())

    # 3. bin/* launchers starting with b"#!" (first three lines only)
    bin_dir = venv / "bin"
    if bin_dir.is_dir() and _parent_inside_venv(bin_dir / "x", venv_resolved):
        for entry in sorted(bin_dir.iterdir(), key=lambda p: p.name):
            if not entry.is_file():
                continue
            try:
                raw = entry.read_bytes()
            except OSError:
                continue
            if not raw.startswith(b"#!"):
                continue
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                continue
            lines = text.splitlines(keepends=True)
            head = "".join(lines[:3])
            tail = "".join(lines[3:])
            new_head = pattern.sub(lambda _m: new_str, head)
            if new_head != head:
                if _atomic_replace_venv_file(entry, (new_head + tail).encode("utf-8")):
                    modified.add(entry.relative_to(venv).as_posix())

    return sorted(modified)


def _compile_dart_relink_pattern(
    src_root: Path, dst_root: Path
) -> tuple[re.Pattern[str] | None, str]:
    old_forms = sorted(
        {str(src_root).rstrip("/"), str(src_root.resolve()).rstrip("/")},
        key=len,
        reverse=True,
    )
    old_forms = [form for form in old_forms if form]
    dst_forms = sorted(
        {str(dst_root).rstrip("/"), str(dst_root.resolve()).rstrip("/")},
        key=len,
        reverse=True,
    )
    dst_forms = [form for form in dst_forms if form]
    dst_resolved = str(dst_root.resolve()).rstrip("/")
    if not old_forms or not dst_resolved:
        return None, dst_resolved

    dst_set = set(dst_forms)
    branches: list[str] = []
    for old in old_forms:
        if old in dst_set:
            continue
        lookaheads: list[str] = []
        old_prefix = old + "/"
        for df in dst_forms:
            if df.startswith(old_prefix):
                suffix = df[len(old) :]
                lookaheads.append(rf"(?!{re.escape(suffix)}(?=/|$|[\"\'\s:;,)\]]))")
        branches.append(re.escape(old) + "".join(lookaheads))
    if not branches:
        return None, dst_resolved

    alternation = "|".join(branches)
    pattern = re.compile(
        rf"(?<![A-Za-z0-9_./-])(?P<scheme>file://)?(?:{alternation})(?=/|$|[\"\'\s:;,)\]])",
        re.MULTILINE,
    )
    return pattern, dst_resolved


def _iter_dart_relink_targets(
    dst_dart_tool: Path, dart_tool_resolved: Path
) -> Iterator[Path]:
    native_assets = dst_dart_tool / "native_assets.yaml"
    if (
        not native_assets.is_symlink()
        and native_assets.is_file()
        and _parent_inside_venv(native_assets, dart_tool_resolved)
    ):
        yield native_assets

    hooks_dir = dst_dart_tool / "hooks_runner"
    if hooks_dir.is_symlink() or not hooks_dir.is_dir():
        return
    for dirpath, dirnames, filenames in os.walk(hooks_dir, followlinks=False):
        dir_path = Path(dirpath)
        dirnames[:] = sorted(
            name for name in dirnames if not (dir_path / name).is_symlink()
        )
        for filename in sorted(filenames):
            target = dir_path / filename
            if (
                target.is_symlink()
                or _has_symlink_component(dst_dart_tool, target)
                or not _parent_inside_venv(target, dart_tool_resolved)
            ):
                continue
            yield target


def relink_dart_tool_paths(
    dst_dart_tool: Path, src_root: Path, dst_root: Path
) -> list[str]:
    """Scrub `flutter_build/` and atomically relink UTF-8 metadata paths under `.dart_tool`."""
    if dst_dart_tool.is_symlink() or not dst_dart_tool.is_dir():
        return []

    modified: set[str] = set()
    flutter_build = dst_dart_tool / "flutter_build"
    if os.path.lexists(flutter_build):
        try:
            if flutter_build.is_symlink() or flutter_build.is_file():
                flutter_build.unlink()
            elif flutter_build.is_dir():
                shutil.rmtree(flutter_build)
            modified.add("flutter_build")
        except OSError:
            pass

    pattern, dst_resolved = _compile_dart_relink_pattern(src_root, dst_root)
    if pattern is None:
        return sorted(modified)

    dart_tool_resolved = dst_dart_tool.resolve()
    for target in _iter_dart_relink_targets(dst_dart_tool, dart_tool_resolved):
        if target.suffix.lower() in _DART_RELINK_SKIP_SUFFIXES:
            continue
        try:
            st = os.lstat(target)
        except OSError:
            continue
        if not stat.S_ISREG(st.st_mode) or st.st_size >= _DART_RELINK_MAX_BYTES:
            continue
        try:
            raw = target.read_bytes()
        except OSError:
            continue
        if b"\x00" in raw:
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        rewritten = pattern.sub(
            lambda m: f"{m.group('scheme') or ''}{dst_resolved}", text
        )
        if rewritten != text and _atomic_replace_venv_file(
            target, rewritten.encode("utf-8")
        ):
            modified.add(target.relative_to(dst_dart_tool).as_posix())

    return sorted(modified)


def venv_path_relocatable(project_dir: Path) -> bool:
    """Return True when `<project_dir>/.venv/bin/python` fits a portable `#!` line."""
    new_python = str(project_dir.resolve() / ".venv" / "bin" / "python")
    return (
        not any(ch.isspace() for ch in new_python)
        and len(("#!" + new_python).encode("utf-8")) <= 127
    )


def seed_python_venv(
    repo_root: Path,
    worktree: Path,
    *,
    project_subdir: str = ".",
) -> CloneResult:
    """CoW-seed a matching `.venv` from `repo_root` to `worktree` and relink pointers."""
    src_dir = repo_root / project_subdir
    dst_dir = worktree / project_subdir

    if src_dir.resolve() == dst_dir.resolve():
        return CloneResult("skipped_exists", "none", "self")

    dst_venv = dst_dir / ".venv"
    if dst_venv.exists() or dst_venv.is_symlink():
        return CloneResult("skipped_exists", "none", "destination_exists")

    src_venv = src_dir / ".venv"
    if src_venv.is_symlink() or not src_venv.is_dir():
        return CloneResult("skipped_mismatch", "none", "source_not_real_dir")

    src_fp = dependency_fingerprint(src_dir)
    dst_fp = dependency_fingerprint(dst_dir)
    if src_fp is None or dst_fp is None or src_fp != dst_fp:
        return CloneResult("skipped_mismatch", "none", "fingerprint")

    if not _is_executable_file(src_venv / "bin" / "python"):
        return CloneResult("skipped_missing", "none", "python_not_executable")

    if not venv_path_relocatable(dst_dir):
        return CloneResult("skipped_mismatch", "none", "nonrelocatable_path")

    result = clone_apfs_tree_safe(src_venv, dst_venv, max_fallback_bytes=0)
    if result.status == "cloned":
        relink_venv_paths(dst_venv, src_dir, dst_dir)
    return result


def _files_equal_bytes(a: Path, b: Path) -> bool:
    if not a.is_file() or not b.is_file():
        return False
    try:
        return a.read_bytes() == b.read_bytes()
    except OSError:
        return False


def _node_lockfiles_match(src_sub: Path, dst_sub: Path) -> bool:
    any_present = False
    for name in NODE_LOCKFILES:
        src_lf = src_sub / name
        dst_lf = dst_sub / name
        src_exists = src_lf.is_file()
        dst_exists = dst_lf.is_file()
        if src_exists != dst_exists:
            return False
        if src_exists:
            if not _files_equal_bytes(src_lf, dst_lf):
                return False
            any_present = True
    return any_present


def seed_build_caches(repo_root: Path, worktree: Path) -> dict[str, CloneResult]:
    """Seed gitignored build and dependency caches from `repo_root` to `worktree`."""
    candidates: list[str] = ["target", ".gradle", "secureFiles"]

    if _files_equal_bytes(repo_root / "pubspec.lock", worktree / "pubspec.lock"):
        candidates.append(".dart_tool")
        for pkg in sorted(_dart_package_dirs(repo_root)):
            if not pkg or not (worktree / pkg).is_dir():
                continue
            pkg_dart_tool = f"{pkg}/.dart_tool"
            if pkg_dart_tool not in candidates:
                candidates.append(pkg_dart_tool)

    subprojects = discover_subprojects(repo_root)
    for sub in subprojects.node:
        if _node_lockfiles_match(repo_root / sub, worktree / sub):
            candidates.append(_join_subpath(sub, "node_modules"))

    # mypy revalidates each cached module by size, mtime, then content hash, so a cache
    # seeded from another checkout path is safe and turns a cold strict run warm.
    for sub in subprojects.python:
        candidates.append(_join_subpath(sub, ".mypy_cache"))

    results: dict[str, CloneResult] = {}
    for rel in candidates:
        src = repo_root / rel
        dst = worktree / rel
        if not src.exists():
            continue
        if dst.exists() or dst.is_symlink():
            continue
        if not _is_untracked_and_gitignored(repo_root, rel):
            continue
        res = clone_apfs_tree_safe(src, dst)
        results[rel] = res
        if (rel == ".dart_tool" or rel.endswith("/.dart_tool")) and res.status in (
            "cloned",
            "copied_fallback",
        ):
            relink_dart_tool_paths(dst, repo_root, worktree)
    return results


# ---------------------------------------------------------------------------
# Source mtime mirroring & base-pool warming
# ---------------------------------------------------------------------------

WARM_STAMP_REL = "target/.d3nexus-warm.json"
SCCACHE_CACHE_SIZE_DEFAULT = "20G"
_CARGO_INCREMENTAL_ENV_KEYS = ("CARGO_INCREMENTAL", "CARGO_BUILD_INCREMENTAL")
WARM_STAMP_RELS: dict[str, str] = {
    "rust": WARM_STAMP_REL,
    "dart": ".dart_tool/.d3nexus-codegen-warm.json",
}
FLUTTER_MANIFEST_REL = ".agents/quality/flutter-quality.json"
WARM_STAMP_SCHEMA = 1
WARM_BRANCH_DEFAULT = "develop"
WarmStep = tuple[tuple[str, ...], bool]
WarmCapture = Callable[[tuple[str, ...], Path], tuple[int, str]]
WARM_STEPS: dict[str, tuple[WarmStep, ...]] = {
    "rust": (
        (("cargo", "fetch", "--locked"), True),
        (("cargo", "build", "--workspace", "--all-targets"), True),
        (("cargo", "test", "--workspace", "--no-run"), True),
        (
            ("cargo", "clippy", "--workspace", "--all-targets", "--", "-D", "warnings"),
            False,
        ),
    ),
}


@dataclass(frozen=True)
class MirrorResult:
    """Outcome of mirroring base-checkout mtimes onto a worktree."""

    status: str
    mirrored: int = 0
    skipped: int = 0


@dataclass(frozen=True)
class SweepResult:
    """Outcome of one stale Cargo unit sweep: `swept`, `dry_run`, `disabled` or `skipped`."""

    status: str
    detail: str = ""
    entries: int = 0
    bytes_freed: int = 0


@dataclass(frozen=True)
class WarmResult:
    """Outcome of one base-pool warm run; `sweep` is set only for a warmed `rust` stack."""

    status: str
    detail: str = ""
    sweep: SweepResult | None = None


def _git_stdout(repo_dir: Path, *args: str) -> str | None:
    proc = _run_git(repo_dir, *args)
    if proc is None or proc.returncode != 0:
        return None
    return proc.stdout.strip()


def _git_z_paths(repo_dir: Path, *args: str) -> set[str] | None:
    proc = _run_git(repo_dir, *args)
    if proc is None or proc.returncode != 0:
        return None
    return {p for p in proc.stdout.split("\0") if p}


def _git_dirty_paths(repo_dir: Path) -> set[str] | None:
    """Return tracked paths with staged or unstaged changes, both sides of renames."""
    proc = _run_git(repo_dir, "status", "--porcelain=v1", "-z", "--untracked-files=no")
    if proc is None or proc.returncode != 0:
        return None
    out: set[str] = set()
    tokens = proc.stdout.split("\0")
    idx = 0
    while idx < len(tokens):
        entry = tokens[idx]
        idx += 1
        if len(entry) < 4:
            continue
        out.add(entry[3:])
        if "R" in entry[:2] or "C" in entry[:2]:
            if idx < len(tokens) and tokens[idx]:
                out.add(tokens[idx])
            idx += 1
    return out


def mirror_source_mtimes(repo_root: Path, worktree: Path) -> MirrorResult:
    """Copy base-checkout mtimes onto content-identical tracked files in `worktree`.

    A CoW-seeded `target/` keeps the base build's mtimes while `git worktree add` stamps
    every source with checkout time, so Cargo marks every workspace crate stale. Mirroring
    the base file mtimes makes mtime-keyed caches judge the worktree exactly as they judge
    `repo_root`; files that differ (committed since base HEAD, or dirty on either side)
    keep their checkout mtime and rebuild normally.
    """
    base_head = _git_stdout(repo_root, "rev-parse", "HEAD")
    wt_head = _git_stdout(worktree, "rev-parse", "HEAD")
    if not base_head or not wt_head:
        return MirrorResult("skipped_git")
    tracked = _git_z_paths(worktree, "ls-files", "-z")
    committed = _git_z_paths(worktree, "diff", "--name-only", "-z", base_head, wt_head)
    base_dirty = _git_dirty_paths(repo_root)
    wt_dirty = _git_dirty_paths(worktree)
    if tracked is None or committed is None or base_dirty is None or wt_dirty is None:
        return MirrorResult("skipped_git")

    excluded = committed | base_dirty | wt_dirty
    mirrored = 0
    skipped = 0
    for rel in tracked:
        if rel in excluded:
            skipped += 1
            continue
        try:
            st = os.lstat(repo_root / rel)
            os.utime(
                worktree / rel,
                ns=(st.st_atime_ns, st.st_mtime_ns),
                follow_symlinks=False,
            )
        except (OSError, NotImplementedError):
            skipped += 1
            continue
        mirrored += 1
    _mirror_folder_mtimes(repo_root, worktree, tracked)
    return MirrorResult("mirrored", mirrored, skipped)


def _mirror_folder_mtimes(repo_root: Path, worktree: Path, tracked: set[str]) -> None:
    """Copy the mtime of each source folder that lists the same names on both sides.

    A build script with `rerun-if-changed=migrations` makes Cargo look at the folder itself. A folder with a file
    more or less keeps its checkout time, so a new migration still rebuilds the crate.
    """
    for folder in {Path(rel).parent for rel in tracked}:
        source, copy = repo_root / folder, worktree / folder
        try:
            if source.is_symlink() or copy.is_symlink():
                continue
            if sorted(os.listdir(source)) != sorted(os.listdir(copy)):
                continue
            st = source.stat()
            os.utime(copy, ns=(st.st_atime_ns, st.st_mtime_ns))
        except OSError:
            continue


_RUST_DEPS_EXE_RE = re.compile(r"^(?P<stem>[^./\\]+)-(?P<hash>[0-9a-f]{16})$")
_RUST_FP_DIR_RE = re.compile(r"^(?P<pkg>.+)-(?P<hash>[0-9a-f]{16})$")


def _collect_fingerprint_unit_signatures(
    fp_dir: Path, hashes: set[str]
) -> dict[str, tuple[tuple[str, str], ...]]:
    """Map candidate metadata hashes to sorted `(package, unit_json)` tuples from `.fingerprint`."""
    if not fp_dir.is_dir() or not hashes:
        return {}
    by_hash: dict[str, list[tuple[str, str]]] = {}
    with contextlib.suppress(OSError):
        for entry in fp_dir.iterdir():
            match = _RUST_FP_DIR_RE.match(entry.name)
            if match is None or match.group("hash") not in hashes or not entry.is_dir():
                continue
            pkg = match.group("pkg")
            hash_hex = match.group("hash")
            for json_file in sorted(entry.glob("*.json")):
                by_hash.setdefault(hash_hex, []).append((pkg, json_file.name))
    return {k: tuple(sorted(v)) for k, v in by_hash.items()}


def _live_parent_binary_identities(
    debug_dir: Path, stems: set[str]
) -> set[tuple[int, int]]:
    """Return `(st_dev, st_ino)` identities of active top-level binaries in `target/debug`."""
    live: set[tuple[int, int]] = set()
    for stem in stems:
        cand = debug_dir / stem
        with contextlib.suppress(OSError):
            st = os.lstat(cand)
            if stat.S_ISREG(st.st_mode):
                live.add((st.st_dev, st.st_ino))
    return live


def prune_duplicate_rust_test_binaries(deps_dir: Path) -> list[str]:
    """Remove superseded multi-hash executable binaries (and matching `.d` files) in `deps_dir`.

    Only extensionless regular executable files matching `<stem>-<16hex>` are considered,
    so `.rlib`, `.rmeta`, proc-macro `.dylib`/`.so`, object files, and directories remain
    untouched. When `deps_dir.parent / ".fingerprint"` exists, distinct Cargo units that
    share `<stem>` (e.g. `bin-<crate>`, `test-lib-<crate>`, `test-bin-<crate>`) are
    grouped separately so live targets never prune one another.
    """
    if not deps_dir.is_dir():
        return []

    by_stem: dict[str, list[tuple[Path, os.stat_result, str]]] = {}
    with contextlib.suppress(OSError):
        for entry in deps_dir.iterdir():
            match = _RUST_DEPS_EXE_RE.match(entry.name)
            if match is None:
                continue
            try:
                st = os.lstat(entry)
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode) or (st.st_mode & 0o111) == 0:
                continue
            by_stem.setdefault(match.group("stem"), []).append(
                (entry, st, match.group("hash"))
            )

    dup_stems = {stem: items for stem, items in by_stem.items() if len(items) >= 2}
    if not dup_stems:
        return []

    candidate_hashes = {h for items in dup_stems.values() for _, _, h in items}
    debug_dir = deps_dir.parent
    fp_sigs = _collect_fingerprint_unit_signatures(
        debug_dir / ".fingerprint", candidate_hashes
    )
    live_inodes = _live_parent_binary_identities(debug_dir, set(dup_stems))

    grouped: dict[
        tuple[str, tuple[tuple[str, str], ...]], list[tuple[Path, os.stat_result]]
    ] = {}
    for stem, items in dup_stems.items():
        for entry, st, hash_hex in items:
            grouped.setdefault((stem, fp_sigs.get(hash_hex, ())), []).append(
                (entry, st)
            )

    pruned: list[str] = []
    for group_items in grouped.values():
        if len(group_items) < 2:
            continue
        keeper_entry, _ = max(
            group_items, key=lambda pair: (pair[1].st_mtime_ns, pair[0].name)
        )
        for entry, st in group_items:
            if entry == keeper_entry or (st.st_dev, st.st_ino) in live_inodes:
                continue
            try:
                entry.unlink()
            except OSError:
                continue
            pruned.append(entry.name)
            dep_file = deps_dir / f"{entry.name}.d"
            with contextlib.suppress(OSError):
                if stat.S_ISREG(os.lstat(dep_file).st_mode):
                    dep_file.unlink()
    return sorted(pruned)


# ---------------------------------------------------------------------------
# Stale Cargo unit sweep for the base `target/debug` (`warm-base --stack rust`)
# ---------------------------------------------------------------------------

WARM_SWEEP_ENV = "D3NEXUS_WARM_SWEEP"
DEFAULT_RUST_PROFILE_MAX_AGE_DAYS = 14.0
DEFAULT_WARM_TARGET_MAX_GB = 25.0
DEFAULT_WARM_MAX_AGE_DAYS = 7.0
WARM_TARGET_MAX_GB_ENV = "D3NEXUS_WARM_TARGET_MAX_GB"
WARM_MAX_AGE_DAYS_ENV = "D3NEXUS_WARM_MAX_AGE_DAYS"
_RUST_PROFILE_SKIP_NAMES = frozenset({"debug", "criterion"})
CARGO_ARTIFACT_FLAG = "--message-format=json-render-diagnostics"
_CARGO_ARTIFACT_SUBCOMMANDS = frozenset({"build", "check", "clippy", "test"})
_RUST_UNIT_HASH_RE = re.compile(r"-([0-9a-f]{16})(?=\.|$)")
_RUST_HASHED_SUBDIRS = ("deps", "examples", "build")
_RUST_BUILD_TOOL_RE = re.compile(
    r"(?:^|/)(?:cargo[^/ ]*|rustc|rustdoc|clippy-driver)(?: |$)"
)
_SWEEP_WINDOW_SLACK_SEC = 1.0
_FileId = tuple[int, int]


def _rust_unit_hash(name: str) -> str | None:
    match = _RUST_UNIT_HASH_RE.search(name)
    return match.group(1) if match else None


def _scan_real_dir(path: str | Path) -> list[os.DirEntry[str]]:
    """List `path` without following it when it is a symlink; missing means empty."""
    if os.path.islink(path):
        return []
    try:
        with os.scandir(path) as entries:
            return list(entries)
    except OSError:
        return []


def _file_stats_under(path: str | Path) -> list[os.stat_result]:
    """Return `lstat` results for `path` itself, or for every non-directory below it."""
    try:
        top = os.lstat(path)
    except OSError:
        return []
    if not stat.S_ISDIR(top.st_mode):
        return [top]
    found: list[os.stat_result] = []
    for dirpath, _dirnames, filenames in os.walk(path):
        for name in filenames:
            with contextlib.suppress(OSError):
                found.append(os.lstat(os.path.join(dirpath, name)))
    return found


def _read_cargo_artifacts(
    artifact_logs: Sequence[str], debug: Path
) -> tuple[set[str], list[list[Path]]] | str:
    """Read Cargo's JSON messages into the unit hashes reported under `debug`.

    Returns the hashes plus, for each unit whose paths carry no hash, those paths; or
    the reason the messages cannot be trusted as a complete list.
    """
    if not artifact_logs:
        return "no cargo artifact messages were captured"
    roots = {f"{root}{os.sep}" for root in (str(debug), os.path.realpath(debug))}
    hashes: set[str] = set()
    unhashed: list[list[Path]] = []
    for log in artifact_logs:
        finished = False
        for line in log.splitlines():
            if not line.startswith("{"):
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                return "a cargo step printed an unreadable artifact message"
            reason = msg.get("reason")
            if reason == "build-finished":
                finished = msg.get("success") is True
                continue
            if reason == "compiler-artifact":
                raw = [*(msg.get("filenames") or ()), msg.get("executable")]
            elif reason == "build-script-executed":
                raw = [msg.get("out_dir")]
            else:
                continue
            rels = [
                item[len(root) :]
                for item in raw
                if isinstance(item, str)
                for root in roots
                if item.startswith(root)
            ]
            found = {
                unit_hash
                for rel in rels
                for part in rel.split(os.sep)
                if (unit_hash := _rust_unit_hash(part)) is not None
            }
            if found:
                hashes |= found
            elif rels:
                unhashed.append([debug / rel for rel in rels])
        if not finished:
            return "a cargo step did not finish successfully"
    if not hashes:
        return "cargo reported no hashed artifact under target/debug"
    return hashes, unhashed


def _same_file_content(left: Path, right: Path) -> bool:
    try:
        st_left, st_right = os.lstat(left), os.lstat(right)
        if not (stat.S_ISREG(st_left.st_mode) and stat.S_ISREG(st_right.st_mode)):
            return False
        if os.path.samestat(st_left, st_right):
            return True
        return st_left.st_size == st_right.st_size and filecmp.cmp(
            left, right, shallow=False
        )
    except OSError:
        return False


def _uplifted_unit_hashes(
    paths: Sequence[Path], debug: Path, names: dict[Path, list[str]]
) -> set[str] | None:
    """Find the hashed twins of a unit Cargo reported only by its uplifted paths.

    Cargo copies a root binary, example, proc-macro or static library out of `deps`
    under a hash-less name, so the twin is the `<stem>-<hash><ext>` file with the same
    bytes. An empty set means the `deps` file itself has no hash (a `cdylib`, reported
    uplifted or in place); None means no twin was found.
    """
    deps = debug / "deps"
    for path in paths:
        stem, dot, ext = path.name.partition(".")
        # Uplifted names keep the target's hyphens; `deps` uses the crate name.
        twin_re = re.compile(
            rf"^{re.escape(stem.replace('-', '_'))}-([0-9a-f]{{16}})"
            rf"{re.escape(dot + ext)}$"
        )
        found: set[str] = set()
        for folder in dict.fromkeys((deps, path.parent)):
            if folder not in names:
                names[folder] = [entry.name for entry in _scan_real_dir(folder)]
            for name in names[folder]:
                match = twin_re.match(name)
                if match and _same_file_content(path, folder / name):
                    found.add(match.group(1))
        if found:
            return found
        if _same_file_content(path, deps / path.name):
            return set()
    return None


def _fingerprint_windows(
    fp_dir: str, is_stale: bool, windows: dict[str, list[tuple[float, float, bool]]]
) -> None:
    """Index one fingerprint dir's compile window under every crate name it could mean.

    The window runs from `invoked.timestamp` to the fingerprint file `<kind>-<target>`
    Cargo writes after rustc exits; each `_`-separated suffix of that name is a key.
    """
    started: float | None = None
    finished: list[tuple[str, float]] = []
    for entry in _scan_real_dir(fp_dir):
        try:
            mtime = entry.stat(follow_symlinks=False).st_mtime
        except OSError:
            continue
        if entry.name == "invoked.timestamp":
            started = mtime
        elif not entry.name.endswith(".json") and not entry.name.startswith(
            ("dep-", "output-")
        ):
            finished.append((entry.name.replace("-", "_"), mtime))
    if started is None:
        return
    for name, ended in finished:
        for idx, char in enumerate(name):
            if char == "_":
                windows.setdefault(name[idx + 1 :], []).append(
                    (started, ended, is_stale)
                )


def _plan_stale_rust_units(debug: Path, live: set[str]) -> list[Path]:
    """Return the entries of `debug` that belong to no unit hash in `live`."""
    doomed: list[Path] = []
    stale_hashes: set[str] = set()
    kept_files: set[_FileId] = set()
    stale_files: set[_FileId] = set()
    for sub in _RUST_HASHED_SUBDIRS:
        for entry in _scan_real_dir(debug / sub):
            unit_hash = _rust_unit_hash(entry.name)
            is_stale = unit_hash is not None and unit_hash not in live
            if unit_hash is not None and is_stale:
                doomed.append(Path(entry.path))
                stale_hashes.add(unit_hash)
            children = (
                _scan_real_dir(entry.path)
                if sub == "build" and entry.is_dir(follow_symlinks=False)
                else [entry]
            )
            for child in children:
                with contextlib.suppress(OSError):
                    if child.is_file(follow_symlinks=False):
                        st = child.stat(follow_symlinks=False)
                        (stale_files if is_stale else kept_files).add(
                            (st.st_dev, st.st_ino)
                        )

    # A fingerprint dir goes only together with a hashed artifact of the same unit: a
    # unit whose outputs carry no hash (cdylib) leaves nothing that proves it stale.
    windows: dict[str, list[tuple[float, float, bool]]] = {}
    for entry in _scan_real_dir(debug / ".fingerprint"):
        if not entry.is_dir(follow_symlinks=False):
            continue
        match = _RUST_FP_DIR_RE.match(entry.name)
        is_stale = match is not None and match.group("hash") in stale_hashes
        if is_stale:
            doomed.append(Path(entry.path))
        _fingerprint_windows(entry.path, is_stale, windows)

    # An incremental dir is useful only to the unit that last wrote it. Hard links to
    # that unit's objects or metadata identify it exactly; a dir without any (check-mode
    # bin and test units) is matched by the compile window its mtime falls into.
    for entry in _scan_real_dir(debug / "incremental"):
        if not entry.is_dir(follow_symlinks=False):
            continue
        files = {(st.st_dev, st.st_ino) for st in _file_stats_under(entry.path)}
        if files & kept_files:
            continue
        if files & stale_files:
            doomed.append(Path(entry.path))
            continue
        try:
            written = entry.stat(follow_symlinks=False).st_mtime
        except OSError:
            continue
        writers = [
            is_stale
            for started, ended, is_stale in windows.get(
                entry.name.rpartition("-")[0], ()
            )
            if started - _SWEEP_WINDOW_SLACK_SEC
            <= written
            <= ended + _SWEEP_WINDOW_SLACK_SEC
        ]
        if writers and all(writers):
            doomed.append(Path(entry.path))
    return doomed


def _list_process_commands() -> list[str] | None:
    try:
        proc = subprocess.run(
            ["ps", "-axww", "-o", "command="],
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
    except OSError:
        return None
    return proc.stdout.splitlines() if proc.returncode == 0 else None


def _active_rust_tool_in_target(
    target_dir: Path,
    list_processes: Callable[[], Sequence[str] | None] | None,
) -> str | None:
    """Return skip detail if process scan fails or a Rust build tool references `target_dir`."""
    commands = (list_processes or _list_process_commands)()
    if commands is None:
        return "process scan failed"
    needles = {
        f"{root}{os.sep}" for root in (str(target_dir), os.path.realpath(target_dir))
    }
    for command in commands:
        if _RUST_BUILD_TOOL_RE.search(command) and any(n in command for n in needles):
            return f"Rust tool running in target: {command[:160]}"
    return None


def _rust_profile_markers_and_locks(cand: Path) -> tuple[bool, list[Path]]:
    """Inspect `cand` up to depth 2 (no symlinks) for Cargo `.cargo-lock`/`.fingerprint` markers."""
    has_marker = False
    locks: list[Path] = []
    for entry in _scan_real_dir(cand):
        if entry.is_symlink():
            continue
        if entry.name == ".cargo-lock" and entry.is_file(follow_symlinks=False):
            has_marker = True
            locks.append(Path(entry.path))
        elif entry.name == ".fingerprint" and entry.is_dir(follow_symlinks=False):
            has_marker = True
        elif entry.is_dir(follow_symlinks=False):
            for sub in _scan_real_dir(entry.path):
                if sub.is_symlink():
                    continue
                if sub.name == ".cargo-lock" and sub.is_file(follow_symlinks=False):
                    has_marker = True
                    locks.append(Path(sub.path))
                elif sub.name == ".fingerprint" and sub.is_dir(follow_symlinks=False):
                    has_marker = True
    return has_marker, locks


def _newest_profile_mtime(cand: Path) -> float | None:
    """Return newest mtime among non-symlink files under `cand`, falling back to dir mtimes."""
    newest_file: float | None = None
    newest_dir: float | None = None
    for dirpath, _dirnames, filenames in os.walk(cand, followlinks=False):
        try:
            dst = os.lstat(dirpath)
        except OSError:
            continue
        if not stat.S_ISLNK(dst.st_mode):
            if newest_dir is None or dst.st_mtime > newest_dir:
                newest_dir = dst.st_mtime
        for name in filenames:
            try:
                fst = os.lstat(os.path.join(dirpath, name))
            except OSError:
                continue
            if stat.S_ISREG(fst.st_mode):
                if newest_file is None or fst.st_mtime > newest_file:
                    newest_file = fst.st_mtime
    return newest_file if newest_file is not None else newest_dir


def sweep_stale_rust_profiles(
    target_dir: Path,
    *,
    max_age_days: float = DEFAULT_RUST_PROFILE_MAX_AGE_DAYS,
    dry_run: bool = False,
    list_processes: Callable[[], Sequence[str] | None] | None = None,
) -> SweepResult:
    """Evict unlocked, non-symlink, non-`debug` Cargo profile subdirs older than `max_age_days`."""
    if target_dir.is_symlink() or not target_dir.is_dir():
        return SweepResult("skipped", "no target directory")
    if not math.isfinite(max_age_days) or max_age_days < 0:
        return SweepResult("skipped", "invalid max_age_days")
    busy = _active_rust_tool_in_target(target_dir, list_processes)
    if busy is not None:
        return SweepResult("skipped", busy)

    now = time.time()
    max_age_sec = max_age_days * 86400.0
    entries = 0
    failed = 0
    links: dict[_FileId, list[int]] = {}

    for entry in _scan_real_dir(target_dir):
        if entry.name in _RUST_PROFILE_SKIP_NAMES or entry.name.startswith("."):
            continue
        if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
            continue
        cand = Path(entry.path)
        has_marker, lock_paths = _rust_profile_markers_and_locks(cand)
        if not has_marker:
            continue

        held_fhs: list[Any] = []
        locked_ok = True
        try:
            for lock_path in lock_paths:
                try:
                    fh = lock_path.open("r+", encoding="utf-8")
                    held_fhs.append(fh)
                    fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    locked_ok = False
                    break
            if not locked_ok:
                continue

            newest = _newest_profile_mtime(cand)
            if newest is None or now - newest <= max_age_sec:
                continue

            inventory = _file_stats_under(cand)
            if not dry_run:
                _remove_path(cand)
                if os.path.lexists(cand):
                    failed += 1
                    continue
            entries += 1
            for st in inventory:
                record = links.setdefault(
                    (st.st_dev, st.st_ino), [st.st_nlink, 0, st.st_blocks * 512]
                )
                record[1] += 1
        finally:
            for fh in held_fhs:
                with contextlib.suppress(OSError):
                    fcntl.flock(fh, fcntl.LOCK_UN)
                with contextlib.suppress(OSError):
                    fh.close()

    freed = sum(size for nlink, removed, size in links.values() if removed >= nlink)
    detail = f"{failed} entries could not be removed" if failed else ""
    return SweepResult("dry_run" if dry_run else "swept", detail, entries, freed)


def _combine_rust_sweeps(
    unit_sweep: SweepResult, profile_sweep: SweepResult
) -> SweepResult:
    """Merge `target/debug` unit sweep and non-`debug` profile sweep outcomes."""
    details = list(
        dict.fromkeys(d for d in (unit_sweep.detail, profile_sweep.detail) if d)
    )
    detail = "; ".join(details)
    if unit_sweep.status == "skipped" or profile_sweep.status == "skipped":
        entries = (0 if unit_sweep.status == "skipped" else unit_sweep.entries) + (
            0 if profile_sweep.status == "skipped" else profile_sweep.entries
        )
        freed = (0 if unit_sweep.status == "skipped" else unit_sweep.bytes_freed) + (
            0 if profile_sweep.status == "skipped" else profile_sweep.bytes_freed
        )
        return SweepResult("skipped", detail, entries, freed)
    return SweepResult(
        unit_sweep.status,
        detail,
        unit_sweep.entries + profile_sweep.entries,
        unit_sweep.bytes_freed + profile_sweep.bytes_freed,
    )


def _parse_float_env(env: Mapping[str, str], key: str, default: float) -> float:
    raw = (env.get(key) or "").strip()
    if not raw:
        return default
    try:
        parsed = float(raw)
    except ValueError:
        return default
    return parsed if math.isfinite(parsed) else default


def _tree_size_exceeds_no_follow(root: Path, limit_bytes: float) -> bool:
    """Return True as soon as non-symlink regular-file bytes under `root` exceed `limit_bytes`."""
    if limit_bytes < 0 or root.is_symlink() or not root.is_dir():
        return False
    total = 0
    for dirpath, _dirnames, filenames in os.walk(root, followlinks=False):
        for filename in filenames:
            try:
                st = os.lstat(os.path.join(dirpath, filename))
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode):
                total += st.st_size
                if total > limit_bytes:
                    return True
    return False


def _rust_warm_stamp_needs_rewarm(
    repo_root: Path,
    stamp: Mapping[str, Any],
    head_sha: str | None,
    *,
    max_age_days: float,
    max_target_gb: float,
) -> bool:
    """Return True when a HEAD-matching Rust warm stamp is stale by age or target size."""
    finished_at = stamp.get("finished_at")
    if (
        max_age_days > 0
        and not isinstance(finished_at, bool)
        and isinstance(finished_at, (int, float))
        and math.isfinite(finished_at)
        and time.time() - finished_at > max_age_days * 86400.0
    ):
        return True

    if max_target_gb > 0 and stamp.get("size_triggered_sha") != head_sha:
        limit_bytes = max_target_gb * (1024**3)
        stamped_bytes = stamp.get("target_bytes")
        if (
            not isinstance(stamped_bytes, bool)
            and isinstance(stamped_bytes, (int, float))
            and math.isfinite(stamped_bytes)
        ):
            if stamped_bytes > limit_bytes:
                return True
        elif _tree_size_exceeds_no_follow(repo_root / "target", limit_bytes):
            return True
    return False


def sweep_stale_rust_units(
    target_dir: Path,
    artifact_logs: Sequence[str],
    *,
    dry_run: bool = False,
    list_processes: Callable[[], Sequence[str] | None] | None = None,
) -> SweepResult:
    """Delete `target_dir/debug` entries of Cargo units the given builds did not use.

    `artifact_logs` holds the stdout of each Cargo step run with `CARGO_ARTIFACT_FLAG`.
    Cargo names every unit of a build there, fresh or rebuilt, so their unit hashes are
    the live set, whatever the files' age. Entries of `deps`, `examples`, `build` and
    `.fingerprint` under any other hash are removed, with the `incremental` dirs those
    units wrote. Nothing is removed unless every step finished, every reported unit maps
    to a hash, Cargo's build lock is free and no Rust tool runs in `target_dir`.

    `bytes_freed` counts allocated blocks once per inode, and only for inodes whose
    every link was removed.
    """
    debug = target_dir / "debug"
    if debug.is_symlink() or not debug.is_dir():
        return SweepResult("skipped", "no target/debug directory")
    parsed = _read_cargo_artifacts(artifact_logs, debug)
    if isinstance(parsed, str):
        return SweepResult("skipped", parsed)
    live, uplifted = parsed
    try:
        lock_fh = (debug / ".cargo-lock").open("r+", encoding="utf-8")
    except OSError:
        return SweepResult("skipped", "no Cargo build lock in target/debug")
    with lock_fh:
        try:
            fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return SweepResult("skipped", "Cargo holds the build lock")
        busy = _active_rust_tool_in_target(target_dir, list_processes)
        if busy is not None:
            return SweepResult("skipped", busy)

        names: dict[Path, list[str]] = {}
        for paths in uplifted:
            twins = _uplifted_unit_hashes(paths, debug, names)
            if twins is None:
                return SweepResult(
                    "skipped", f"cannot match {paths[0].name} to a unit in deps"
                )
            live |= twins

        entries = 0
        failed = 0
        links: dict[_FileId, list[int]] = {}
        for path in _plan_stale_rust_units(debug, live):
            inventory = _file_stats_under(path)
            if not dry_run:
                _remove_path(path)
                if os.path.lexists(path):
                    failed += 1
                    continue
            entries += 1
            for st in inventory:
                record = links.setdefault(
                    (st.st_dev, st.st_ino), [st.st_nlink, 0, st.st_blocks * 512]
                )
                record[1] += 1
    freed = sum(size for nlink, removed, size in links.values() if removed >= nlink)
    detail = f"{failed} entries could not be removed" if failed else ""
    return SweepResult("dry_run" if dry_run else "swept", detail, entries, freed)


def _warm_real_home(env: Mapping[str, str]) -> Path:
    explicit = (env.get("REAL_HOME") or "").strip()
    if explicit:
        return Path(explicit)
    home = (env.get("HOME") or "").strip() or str(Path.home())
    return Path(home.split("/antigravity_homes/", 1)[0])


def d3nexus_cache_root(env: Mapping[str, str] | None = None) -> Path:
    """Return the cross-profile build cache root (outside any per-profile HOME)."""
    active = os.environ if env is None else env
    explicit = (active.get("D3NEXUS_CACHE_ROOT") or "").strip()
    if explicit:
        return Path(explicit)
    return _warm_real_home(active) / ".cache" / "d3nexus"


def _repo_slug(repo_root: Path) -> str:
    digest = hashlib.sha1(str(repo_root.resolve()).encode("utf-8")).hexdigest()[:10]
    return f"{repo_root.resolve().name}-{digest}"


def warm_lock_path(
    repo_root: Path, stack: str, env: Mapping[str, str] | None = None
) -> Path:
    """Return the per-repo warm lock path under the shared cache root."""
    return d3nexus_cache_root(env) / stack / "warm" / f"{_repo_slug(repo_root)}.lock"


def read_warm_stamp(repo_root: Path, stack: str = "rust") -> dict[str, Any] | None:
    """Return the warm stamp `warm-base --stack <stack>` stored in `repo_root`, or None."""
    try:
        raw = json.loads(
            (repo_root / WARM_STAMP_RELS[stack]).read_text(encoding="utf-8")
        )
    except (KeyError, OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return raw if isinstance(raw, dict) else None


def _manifest_codegen_steps(repo_root: Path) -> tuple[WarmStep, ...] | None:
    """Return the project's `codegen` capability from flutter-quality.json as warm steps."""
    try:
        data = json.loads(
            (repo_root / FLUTTER_MANIFEST_REL).read_text(encoding="utf-8")
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    caps = data.get("capabilities") if isinstance(data, dict) else None
    cap = caps.get("codegen") if isinstance(caps, dict) else None
    cmd = cap.get("command") if isinstance(cap, dict) else cap
    if isinstance(cmd, list) and cmd and all(isinstance(part, str) for part in cmd):
        return ((tuple(cmd), True),)
    return None


def _resolve_warm_steps(repo_root: Path, stack: str) -> Sequence[WarmStep] | None:
    if stack == "dart":
        return _manifest_codegen_steps(repo_root)
    return WARM_STEPS.get(stack)


def _warm_blockers(repo_root: Path, stack: str, dirty: set[str] | None) -> str | None:
    """Return why the base cannot be warmed for `stack`, or None when it can."""
    if dirty is None:
        return "git status failed"
    if stack != "dart":
        return "tracked changes present" if dirty else None
    untracked = _git_untracked_paths(repo_root)
    if untracked is None:
        return "git status failed"
    stale = _codegen_stale_packages(dirty | untracked, _dart_package_dirs(repo_root))
    if stale:
        return "codegen inputs changed in: " + ",".join(p or "." for p in sorted(stale))
    return None


def _run_warm_step(
    argv: tuple[str, ...], cwd: Path, *, capture: bool
) -> tuple[int, str]:
    print(f"$ {' '.join(argv)}", flush=True)
    env = dict(os.environ)
    if cargo_config_incremental(cwd, env) is not None:
        # Units differ by mode: a shell override here would make every seeded slot rebuild.
        for key in _CARGO_INCREMENTAL_ENV_KEYS:
            env.pop(key, None)
    try:
        proc = subprocess.run(
            ["nice", "-n", "10", *argv],
            cwd=cwd,
            check=False,
            stdout=subprocess.PIPE if capture else None,
            text=True,
            errors="replace",
            env=build_toolchain_env(env, job_limits=False, cwd=cwd),
        )
    except OSError as exc:
        print(f"warm-base: cannot run {argv[0]}: {exc}", file=sys.stderr)
        return 127, ""
    return proc.returncode, proc.stdout or ""


def _default_warm_runner(argv: tuple[str, ...], cwd: Path) -> int:
    return _run_warm_step(argv, cwd, capture=False)[0]


def _default_warm_capture(argv: tuple[str, ...], cwd: Path) -> tuple[int, str]:
    """Run one warm step and return its stdout; stderr still reaches the warm log."""
    return _run_warm_step(argv, cwd, capture=True)


def _write_warm_stamp(repo_root: Path, payload: Mapping[str, Any], rel: str) -> None:
    stamp_path = repo_root / rel
    stamp_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = stamp_path.with_name(f"{stamp_path.name}.{os.getpid()}.tmp")
    tmp_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_path, stamp_path)


def scrub_stale_dart_build_artifacts(
    checkout_root: Path, *, keep_newest_flutter_build: bool = False
) -> list[str]:
    """Delete stale root `build/*.cache.dill.track.dill` files and prune `.dart_tool/flutter_build/*`."""
    removed: list[str] = []

    build_dir = checkout_root / "build"
    if not build_dir.is_symlink() and build_dir.is_dir():
        with contextlib.suppress(OSError):
            for entry in sorted(build_dir.iterdir(), key=lambda p: p.name):
                if not entry.name.endswith(".cache.dill.track.dill"):
                    continue
                try:
                    st = os.lstat(entry)
                except OSError:
                    continue
                if not stat.S_ISREG(st.st_mode):
                    continue
                try:
                    entry.unlink()
                except OSError:
                    continue
                removed.append(entry.relative_to(checkout_root).as_posix())

    dart_tool_dir = checkout_root / ".dart_tool"
    fb_dir = dart_tool_dir / "flutter_build"
    if not dart_tool_dir.is_symlink() and not fb_dir.is_symlink() and fb_dir.is_dir():
        subdirs: list[tuple[Path, int]] = []
        with contextlib.suppress(OSError):
            for entry in sorted(fb_dir.iterdir(), key=lambda p: p.name):
                try:
                    st = os.lstat(entry)
                except OSError:
                    continue
                if stat.S_ISDIR(st.st_mode):
                    subdirs.append((entry, st.st_mtime_ns))
        keeper: Path | None = None
        if keep_newest_flutter_build and subdirs:
            keeper = max(subdirs, key=lambda pair: (pair[1], pair[0].name))[0]
        for entry, _ in subdirs:
            if entry == keeper:
                continue
            try:
                shutil.rmtree(entry)
            except OSError:
                continue
            removed.append(entry.relative_to(checkout_root).as_posix())

    return sorted(removed)


def _stamp_file_mtime_if_older(path: Path, target_ns: int) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if not stat.S_ISREG(st.st_mode) or st.st_mtime_ns >= target_ns:
        return False
    try:
        os.utime(path, ns=(target_ns, target_ns), follow_symlinks=False)
    except (OSError, NotImplementedError):
        return False
    return True


def normalize_dart_pub_mtimes(worktree: Path) -> int:
    """Stamp clean `pubspec.lock` and `.dart_tool/package_config.json` >= max(`pubspec.yaml`) + 1s."""
    root_pubspec = worktree / "pubspec.yaml"
    if root_pubspec.is_symlink() or not root_pubspec.is_file():
        return 0

    packages = _dart_package_dirs(worktree)
    yaml_mtimes: list[int] = []
    for pkg in packages:
        yaml_path = (
            worktree / pkg / "pubspec.yaml" if pkg else worktree / "pubspec.yaml"
        )
        if yaml_path.is_symlink() or not yaml_path.is_file():
            continue
        try:
            st = os.lstat(yaml_path)
        except OSError:
            continue
        if stat.S_ISREG(st.st_mode):
            yaml_mtimes.append(st.st_mtime_ns)
    if not yaml_mtimes:
        return 0

    target_ns = max(yaml_mtimes) + 1_000_000_000
    dirty_paths = _git_dirty_paths(worktree) or set()
    restamped = 0

    if "pubspec.lock" not in dirty_paths and _stamp_file_mtime_if_older(
        worktree / "pubspec.lock", target_ns
    ):
        restamped += 1

    for pkg in packages:
        cfg_path = (
            worktree / pkg / ".dart_tool" / "package_config.json"
            if pkg
            else worktree / ".dart_tool" / "package_config.json"
        )
        if not _has_symlink_component(
            worktree, cfg_path
        ) and _stamp_file_mtime_if_older(cfg_path, target_ns):
            restamped += 1

    return restamped


def _warm_locked(
    repo_root: Path,
    stack: str,
    branch: str,
    steps: Sequence[WarmStep],
    runner: Callable[[tuple[str, ...], Path], int],
    capture: WarmCapture | None,
    sweep_mode: str | None,
    max_target_gb: float = DEFAULT_WARM_TARGET_MAX_GB,
) -> WarmResult:
    if _git_stdout(repo_root, "rev-parse", "--abbrev-ref", "HEAD") != branch:
        return WarmResult("skipped_branch", f"repo is not on {branch}")
    dirty_before = _git_dirty_paths(repo_root)
    blocker = _warm_blockers(repo_root, stack, dirty_before)
    if blocker is not None:
        return WarmResult("skipped_dirty", blocker)
    sha = _git_stdout(repo_root, "rev-parse", "HEAD") or ""
    stamp_rel = WARM_STAMP_RELS[stack]

    with contextlib.suppress(FileNotFoundError):
        (repo_root / stamp_rel).unlink()
    started_at = time.time()
    optional_failures: list[str] = []
    succeeded_artifact_logs: list[str] = []
    for argv, required in steps:
        if (
            capture is not None
            and argv[:1] == ("cargo",)
            and argv[1:2]
            and argv[1] in _CARGO_ARTIFACT_SUBCOMMANDS
        ):
            rc, stdout = capture((*argv[:2], CARGO_ARTIFACT_FLAG, *argv[2:]), repo_root)
            if rc == 0:
                succeeded_artifact_logs.append(stdout)
        else:
            rc = runner(argv, repo_root)
        if rc == 0:
            continue
        if required:
            return WarmResult("failed", f"{' '.join(argv)} exited {rc}")
        optional_failures.append(" ".join(argv))

    if (
        _git_stdout(repo_root, "rev-parse", "HEAD") != sha
        or _git_dirty_paths(repo_root) != dirty_before
    ):
        return WarmResult("skipped_moved", "HEAD or tracked files changed during warm")
    if stack == "dart":
        scrub_stale_dart_build_artifacts(repo_root, keep_newest_flutter_build=True)
    sweep: SweepResult | None = None
    if sweep_mode == "0":
        sweep = SweepResult("disabled", f"{WARM_SWEEP_ENV}=0")
    elif sweep_mode is not None:
        dry_run = sweep_mode == "dry-run"
        unit_sweep = sweep_stale_rust_units(
            repo_root / "target", succeeded_artifact_logs, dry_run=dry_run
        )
        profile_sweep = sweep_stale_rust_profiles(repo_root / "target", dry_run=dry_run)
        sweep = _combine_rust_sweeps(unit_sweep, profile_sweep)
    stamp_payload: dict[str, Any] = {
        "schema_version": WARM_STAMP_SCHEMA,
        "stack": stack,
        "branch": branch,
        "sha": sha,
        "started_at": started_at,
        "finished_at": time.time(),
        "optional_failures": optional_failures,
    }
    if stack == "rust":
        target_bytes = _tree_size_no_follow(repo_root / "target")
        stamp_payload["target_bytes"] = target_bytes
        if sweep is not None:
            stamp_payload["sweep_status"] = sweep.status
            stamp_payload["sweep_detail"] = sweep.detail
        if max_target_gb > 0 and target_bytes > max_target_gb * (1024**3):
            stamp_payload["size_triggered_sha"] = sha
    _write_warm_stamp(
        repo_root,
        stamp_payload,
        stamp_rel,
    )
    return WarmResult("warmed", sha, sweep)


def warm_base(
    repo_root: Path,
    *,
    stack: str = "rust",
    branch: str = WARM_BRANCH_DEFAULT,
    steps: Sequence[WarmStep] | None = None,
    env: Mapping[str, str] | None = None,
    runner: Callable[[tuple[str, ...], Path], int] | None = None,
    capture: WarmCapture | None = None,
) -> WarmResult:
    """Rebuild the base checkout's build tree on a clean `branch` and stamp its SHA.

    `rust` runs the built-in Cargo steps and requires no tracked changes at all. `dart`
    runs the project's `codegen` capability from flutter-quality.json and requires only
    that no codegen input is changed or untracked; a step that modifies a tracked file
    leaves the base unstamped.

    A warmed `rust` base then has its stale Cargo units swept, still under the warm
    lock (see `sweep_stale_rust_units`). The build, check, clippy and test steps run
    through `capture` with `CARGO_ARTIFACT_FLAG` so the sweep knows the live units; with
    an injected `runner` and no `capture` nothing is captured and nothing is swept.
    `D3NEXUS_WARM_SWEEP=0` turns the sweep off and `=dry-run` (or `dry_run`, any case)
    only reports; every other value sweeps.
    """
    if stack not in WARM_STAMP_RELS:
        return WarmResult("unsupported_stack", stack)
    active_steps = _resolve_warm_steps(repo_root, stack) if steps is None else steps
    if active_steps is None:
        return WarmResult("unsupported_stack", f"{stack}: no steps configured")
    active = os.environ if env is None else env
    sweep_mode = (
        (active.get(WARM_SWEEP_ENV) or "").strip().lower().replace("_", "-")
        if stack == "rust"
        else None
    )
    if sweep_mode in (None, "0"):
        capture = None
    elif capture is None and runner is None:
        capture = _default_warm_capture
    lock_path = warm_lock_path(repo_root, stack, env)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a", encoding="utf-8") as lock_fh:
        try:
            fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EACCES):
                return WarmResult("skipped_running", str(lock_path))
            return WarmResult("skipped_lock_unsupported", str(exc))
        return _warm_locked(
            repo_root,
            stack,
            branch,
            active_steps,
            runner or _default_warm_runner,
            capture,
            sweep_mode,
            max_target_gb=_parse_float_env(
                active, WARM_TARGET_MAX_GB_ENV, DEFAULT_WARM_TARGET_MAX_GB
            ),
        )


def _spawn_detached(argv: list[str], cwd: Path, log_path: Path) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as log_fh:
        subprocess.Popen(  # noqa: S603 - fixed argv built from this module's own path
            argv,
            cwd=str(cwd),
            stdin=subprocess.DEVNULL,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
        )


def maybe_trigger_warm_base(
    repo_root: Path,
    *,
    env: Mapping[str, str] | None = None,
    spawn: Callable[[list[str], Path, Path], None] | None = None,
) -> str:
    """Start detached Rust/Dart `warm-base` runs when eligible base stamps lag HEAD."""
    active = os.environ if env is None else env
    flag = (active.get("D3NEXUS_WARM_BASE") or "").strip()
    if flag == "0" or (active.get("PYTEST_CURRENT_TEST") and flag != "1"):
        return "disabled"

    eligible: list[str] = []
    if (repo_root / "Cargo.toml").is_file():
        eligible.append("rust")
    if (repo_root / "pubspec.yaml").is_file() and _manifest_codegen_steps(
        repo_root
    ) is not None:
        eligible.append("dart")
    if not eligible:
        return "not_rust"

    branch = (active.get("D3NEXUS_WARM_BRANCH") or "").strip() or WARM_BRANCH_DEFAULT
    if _git_stdout(repo_root, "rev-parse", "--abbrev-ref", "HEAD") != branch:
        return "skipped_branch"

    head_sha = _git_stdout(repo_root, "rev-parse", "HEAD")
    max_target_gb = _parse_float_env(
        active, WARM_TARGET_MAX_GB_ENV, DEFAULT_WARM_TARGET_MAX_GB
    )
    max_age_days = _parse_float_env(
        active, WARM_MAX_AGE_DAYS_ENV, DEFAULT_WARM_MAX_AGE_DAYS
    )
    lagging: list[str] = []
    for stack in eligible:
        stamp = read_warm_stamp(repo_root, stack)
        if (
            stamp is None
            or stamp.get("sha") != head_sha
            or (
                stack == "rust"
                and _rust_warm_stamp_needs_rewarm(
                    repo_root,
                    stamp,
                    head_sha,
                    max_age_days=max_age_days,
                    max_target_gb=max_target_gb,
                )
            )
        ):
            lagging.append(stack)
    if not lagging:
        return "fresh"

    spawn_fn = spawn or _spawn_detached
    spawned_count = 0
    for stack in lagging:
        argv = [
            sys.executable,
            str(Path(__file__).resolve()),
            "warm-base",
            "--repo-root",
            str(repo_root),
            "--stack",
            stack,
            "--branch",
            branch,
        ]
        log_path = warm_lock_path(repo_root, stack, active).with_suffix(".log")
        try:
            spawn_fn(argv, repo_root, log_path)
            spawned_count += 1
        except OSError:
            continue
    return "spawned" if spawned_count > 0 else "spawn_failed"


# ---------------------------------------------------------------------------
# Dart Codegen Output Seeding
# ---------------------------------------------------------------------------

CODEGEN_SUFFIXES: tuple[str, ...] = (
    ".g.dart",
    ".freezed.dart",
    ".gr.dart",
    ".config.dart",
    ".mocks.dart",
    ".gen.dart",
)
CODEGEN_DIR_NAME = "generated"
CODEGEN_PATHSPECS: tuple[str, ...] = (
    *(f":(glob)**/*{suffix}" for suffix in CODEGEN_SUFFIXES),
    f":(glob)**/{CODEGEN_DIR_NAME}/**",
)
CODEGEN_SKIP_SEGMENTS = frozenset(
    {
        "build",
        ".dart_tool",
        ".worktrees",
        ".fvm",
        "Pods",
        ".gradle",
        "node_modules",
        ".symlinks",
    }
)
CODEGEN_INPUT_DIRS = frozenset(
    {"lib", "test", "assets", "integration_test", "test_driver"}
)
CODEGEN_INPUT_FILES = frozenset(
    {"pubspec.yaml", "build.yaml", "slang.yaml", "l10n.yaml", "pubspec.lock"}
)


@dataclass(frozen=True)
class CodegenSeedResult:
    """Outcome of seeding gitignored Dart codegen outputs into a worktree."""

    status: str
    seeded: int = 0
    stale_packages: tuple[str, ...] = ()


def _git_untracked_paths(repo_dir: Path) -> set[str] | None:
    return _git_z_paths(repo_dir, "ls-files", "-z", "--others", "--exclude-standard")


def _dart_package_dirs(repo_dir: Path) -> list[str]:
    """Return tracked pubspec.yaml directories ("" is the root), longest first."""
    pubspecs = (
        _git_z_paths(repo_dir, "ls-files", "-z", "--", ":(glob)**/pubspec.yaml")
        or set()
    )
    dirs = {posixpath.dirname(p) for p in pubspecs}
    dirs = {d for d in dirs if not CODEGEN_SKIP_SEGMENTS & set(d.split("/"))}
    return sorted(dirs | {""}, key=len, reverse=True)


def _owning_package(rel: str, packages: Sequence[str]) -> str:
    for pkg in packages:
        if not pkg or rel.startswith(pkg + "/"):
            return pkg
    return ""


def _is_codegen_input(rel: str, pkg: str) -> bool:
    inner = rel[len(pkg) + 1 :] if pkg else rel
    head, _, _ = inner.partition("/")
    return head in CODEGEN_INPUT_DIRS or inner in CODEGEN_INPUT_FILES


def _is_codegen_output(rel: str) -> bool:
    parts = rel.split("/")
    if CODEGEN_SKIP_SEGMENTS & set(parts[:-1]):
        return False
    return rel.endswith(CODEGEN_SUFFIXES) or CODEGEN_DIR_NAME in parts[:-1]


def _codegen_stale_packages(changed: set[str], packages: Sequence[str]) -> set[str]:
    """Return packages whose codegen inputs appear in `changed`; a lockfile change hits all."""
    stale: set[str] = set()
    for rel in changed:
        if rel == "pubspec.lock":
            stale.update(packages)
            continue
        pkg = _owning_package(rel, packages)
        if _is_codegen_input(rel, pkg):
            stale.add(pkg)
    return stale


def _list_gitignored_codegen_outputs(checkout: Path) -> set[str] | None:
    return _git_z_paths(
        checkout,
        "ls-files",
        "-z",
        "--others",
        "--ignored",
        "--exclude-standard",
        "--",
        *CODEGEN_PATHSPECS,
    )


def _purge_package_codegen_outputs(
    checkout: Path,
    outputs: set[str],
    packages: Sequence[str],
    target_packages: set[str],
) -> int:
    removed = 0
    for rel in sorted(outputs):
        if not _is_codegen_output(rel):
            continue
        if _owning_package(rel, packages) not in target_packages:
            continue
        target = checkout / rel
        if _has_symlink_component(checkout, target.parent):
            continue
        if target.is_symlink() or target.is_file():
            try:
                target.unlink()
            except OSError:
                continue
            removed += 1
    return removed


def seed_codegen_outputs(
    repo_root: Path, worktree: Path, *, replace_existing: bool = False
) -> CodegenSeedResult:
    """Copy gitignored Dart codegen outputs from `repo_root` into a worktree.

    `git worktree add` never brings generated `*.g.dart`, `*.freezed.dart`, `*.gr.dart`,
    `*.config.dart` or `generated/` files, so analyze and tests fail until a full codegen
    pass runs. Outputs are copied per package (directory with `pubspec.yaml`) only when
    none of that package's codegen inputs differ between the base checkout (HEAD, dirty
    or untracked) and the worktree; a root `pubspec.lock` change marks every package
    stale. When `replace_existing=False` (default), existing worktree files are never
    overwritten; when `replace_existing=True`, pre-existing gitignored codegen outputs
    in non-stale packages are deleted before copying fresh outputs from `repo_root`.
    """
    if not (repo_root / "pubspec.yaml").is_file():
        return CodegenSeedResult("not_dart")
    base_head = _git_stdout(repo_root, "rev-parse", "HEAD")
    wt_head = _git_stdout(worktree, "rev-parse", "HEAD")
    if not base_head or not wt_head:
        return CodegenSeedResult("skipped_git")
    committed = _git_z_paths(worktree, "diff", "--name-only", "-z", base_head, wt_head)
    base_dirty = _git_dirty_paths(repo_root)
    base_untracked = _git_untracked_paths(repo_root)
    wt_dirty = _git_dirty_paths(worktree)
    outputs = _list_gitignored_codegen_outputs(repo_root)
    if (
        committed is None
        or base_dirty is None
        or base_untracked is None
        or wt_dirty is None
        or outputs is None
    ):
        return CodegenSeedResult("skipped_git")

    packages = _dart_package_dirs(repo_root)
    changed = committed | base_dirty | base_untracked | wt_dirty
    stale = _codegen_stale_packages(changed, packages)

    if replace_existing:
        wt_outputs = _list_gitignored_codegen_outputs(worktree)
        if wt_outputs is None:
            return CodegenSeedResult("skipped_git")
        fresh_packages = set(packages) - stale
        _purge_package_codegen_outputs(worktree, wt_outputs, packages, fresh_packages)

    seeded = 0
    for rel in sorted(outputs):
        if not _is_codegen_output(rel) or _owning_package(rel, packages) in stale:
            continue
        src = repo_root / rel
        dst = worktree / rel
        if src.is_symlink() or not src.is_file() or dst.exists() or dst.is_symlink():
            continue
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        except OSError:
            continue
        seeded += 1
    return CodegenSeedResult("seeded", seeded, tuple(sorted(stale)))


@dataclass(frozen=True)
class CodegenMergeSyncResult:
    """Outcome of propagating or regenerating Dart codegen outputs after a slot merge."""

    status: str
    propagated_packages: tuple[str, ...] = ()
    collided_packages: tuple[str, ...] = ()
    copied_files: int = 0
    removed_files: int = 0
    codegen_ran: bool = False
    codegen_rc: int = 0


def _run_codegen_step(argv: tuple[str, ...], cwd: Path) -> int:
    try:
        return subprocess.run(
            list(argv),
            cwd=cwd,
            check=False,
            env=build_toolchain_env(os.environ, job_limits=False, cwd=cwd),
        ).returncode
    except OSError:
        return 127


def sync_merged_slot_codegen(
    slot_wt: Path,
    main_wt: Path,
    *,
    pre_merge_head: str,
    merge_base_sha: str | None,
    post_merge_head: str,
    run_codegen_on_collision: bool = True,
    runner: Callable[[tuple[str, ...], Path], int] | None = None,
) -> CodegenMergeSyncResult:
    """Propagate slot Dart codegen outputs into `main_wt` or regenerate on 3-way collisions."""
    if not (main_wt / "pubspec.yaml").is_file():
        return CodegenMergeSyncResult("not_dart")

    slot_changed = _git_z_paths(
        main_wt, "diff", "--name-only", "-z", pre_merge_head, post_merge_head
    )
    if slot_changed is None:
        return CodegenMergeSyncResult("skipped_git")

    main_changed: set[str] = set()
    if merge_base_sha and merge_base_sha != pre_merge_head:
        diff_main = _git_z_paths(
            main_wt, "diff", "--name-only", "-z", merge_base_sha, pre_merge_head
        )
        if diff_main is None:
            return CodegenMergeSyncResult("skipped_git")
        main_changed = diff_main

    packages = sorted(
        set(_dart_package_dirs(main_wt)) | set(_dart_package_dirs(slot_wt)),
        key=len,
        reverse=True,
    )
    slot_packages = _codegen_stale_packages(slot_changed, packages)
    if not slot_packages:
        return CodegenMergeSyncResult("unchanged")

    main_packages = _codegen_stale_packages(main_changed, packages)
    collided = slot_packages & main_packages
    propagated = slot_packages - collided

    main_outputs = _list_gitignored_codegen_outputs(main_wt)
    slot_outputs = _list_gitignored_codegen_outputs(slot_wt) if propagated else set()
    if main_outputs is None or slot_outputs is None:
        return CodegenMergeSyncResult("skipped_git")

    removed_files = _purge_package_codegen_outputs(
        main_wt, main_outputs, packages, propagated | collided
    )

    copied_files = 0
    for rel in sorted(slot_outputs):
        if (
            not _is_codegen_output(rel)
            or _owning_package(rel, packages) not in propagated
        ):
            continue
        src = slot_wt / rel
        dst = main_wt / rel
        if src.is_symlink() or not src.is_file() or dst.exists() or dst.is_symlink():
            continue
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        except OSError:
            continue
        copied_files += 1

    codegen_ran = False
    codegen_rc = 0
    if collided and run_codegen_on_collision:
        steps = _manifest_codegen_steps(main_wt)
        if steps:
            step_runner = runner or _run_codegen_step
            codegen_ran = True
            for argv, _required in steps:
                rc = step_runner(argv, main_wt)
                if rc != 0:
                    codegen_rc = rc
                    break

    if collided:
        if codegen_ran:
            status = "regenerated" if codegen_rc == 0 else "codegen_failed"
        else:
            status = "collided_evicted"
    else:
        status = "propagated"

    return CodegenMergeSyncResult(
        status=status,
        propagated_packages=tuple(sorted(propagated)),
        collided_packages=tuple(sorted(collided)),
        copied_files=copied_files,
        removed_files=removed_files,
        codegen_ran=codegen_ran,
        codegen_rc=codegen_rc,
    )


# ---------------------------------------------------------------------------
# Rust Build Environment (job limits, shared homes, sccache)
# ---------------------------------------------------------------------------

RUST_JOB_LIMIT_DEFAULTS: tuple[tuple[str, int], ...] = (
    ("CARGO_BUILD_JOBS", 6),
    ("RUST_TEST_THREADS", 4),
    ("NEXTEST_TEST_THREADS", 4),
)


def apply_rust_job_limits(env: Mapping[str, str]) -> dict[str, str]:
    """Default per-process Cargo and test parallelism so concurrent slots share the host.

    Explicit values win; `D3NEXUS_RUST_JOB_LIMITS=0` opts out. Defaults are capped at
    the CPU count so small hosts are never oversubscribed by the defaults themselves.
    """
    out = dict(env)
    if out.get("D3NEXUS_RUST_JOB_LIMITS") == "0":
        return out
    cpus = os.cpu_count() or 1
    for key, cap in RUST_JOB_LIMIT_DEFAULTS:
        if not (out.get(key) or "").strip():
            out[key] = str(max(1, min(cap, cpus)))
    return out


def _same_path(raw: str, target: Path) -> bool:
    try:
        return os.path.realpath(raw) == os.path.realpath(target)
    except (OSError, ValueError):
        return False


RUST_SHARED_HOMES: tuple[tuple[str, str], ...] = (
    ("CARGO_HOME", ".cargo"),
    ("RUSTUP_HOME", ".rustup"),
)
FLUTTER_SHARED_HOMES: tuple[tuple[str, str], ...] = (
    ("PUB_CACHE", ".pub-cache"),
    ("FVM_CACHE_PATH", "fvm"),
    ("GRADLE_USER_HOME", ".gradle"),
    ("ANDROID_HOME", "Library/Android/sdk"),
    ("ANDROID_SDK_ROOT", "Library/Android/sdk"),
    ("CP_HOME_DIR", ".cocoapods"),
)
PYTHON_SHARED_HOMES: tuple[tuple[str, str], ...] = (
    ("UV_CACHE_DIR", ".cache/uv"),
    ("HF_HOME", ".cache/huggingface"),
    ("TORCH_HOME", ".cache/torch"),
    ("UV_PYTHON_INSTALL_DIR", ".local/share/uv/python"),
)
# Quality-check only (never agy_dispatch): 2 heavy slots x 4 xdist workers x 2 threads
# stays near the core count, and unit suites must not reach the model hub.
PYTHON_QUALITY_ENV_DEFAULTS: tuple[tuple[str, str], ...] = (
    ("OMP_NUM_THREADS", "2"),
    ("VECLIB_MAXIMUM_THREADS", "2"),
    ("MKL_NUM_THREADS", "2"),
    ("TOKENIZERS_PARALLELISM", "false"),
    ("HF_HUB_OFFLINE", "1"),
    ("TRANSFORMERS_OFFLINE", "1"),
)


def _pin_shared_homes(out: dict[str, str], pairs: Sequence[tuple[str, str]]) -> None:
    """Pin each `key` to `$REAL_HOME/<rel>` in place.

    A per-profile symlink spelling of the same directory is replaced and an unset key is
    filled when the directory exists; a value pointing anywhere else is a deliberate
    override and is kept. Absolute paths written into lockfiles and caches (pub's
    package_config.json, sccache keys) then match across agy profiles.
    """
    real_home = _warm_real_home(out)
    for key, rel in pairs:
        canonical = real_home / rel
        current = (out.get(key) or "").strip()
        if current and not _same_path(current, canonical):
            continue
        if current or canonical.is_dir():
            out[key] = str(canonical)


@functools.lru_cache(maxsize=1)
def _system_java_home() -> str | None:
    """Return macOS's default JDK (`/usr/libexec/java_home`), the one ~/.zshrc exports."""
    tool = Path("/usr/libexec/java_home")
    if not tool.exists():
        return None
    try:
        found = subprocess.run(
            [str(tool)], capture_output=True, text=True, check=False, timeout=10
        ).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None
    return found if found and Path(found).is_dir() else None


NON_INTERACTIVE_PAGER_DEFAULTS: tuple[tuple[str, str], ...] = (
    ("PAGER", "cat"),
    ("GIT_PAGER", "cat"),
    ("NEXTEST_PAGER", "cat"),
    ("MANPAGER", "cat"),
    ("SYSTEMD_PAGER", "cat"),
)


def apply_non_interactive_cli_defaults(env: Mapping[str, str]) -> dict[str, str]:
    """Fill unset/blank pager variables with `cat` unless `D3NEXUS_PAGER_GUARD=0`."""
    out = dict(env)
    if (out.get("D3NEXUS_PAGER_GUARD") or "").strip() == "0":
        return out
    for key, value in NON_INTERACTIVE_PAGER_DEFAULTS:
        if not (out.get(key) or "").strip():
            out[key] = value
    return out


def build_flutter_cache_env(env: Mapping[str, str]) -> dict[str, str]:
    """Return a child env with shared Flutter, Android and iOS toolchain homes.

    Pins `PUB_CACHE`, `FVM_CACHE_PATH`, `GRADLE_USER_HOME`, `ANDROID_HOME`,
    `ANDROID_SDK_ROOT` and `CP_HOME_DIR` to their REAL_HOME locations (see
    `_pin_shared_homes`), so `pub get` in a profile shell writes the same
    package_config.json paths as the IDE, fills an unset `JAVA_HOME` with the
    system default JDK so Gradle daemons stay compatible across shells,
    suppresses interactive Flutter analytics prompts, and pins non-interactive pagers.
    """
    out = dict(env)
    _pin_shared_homes(out, FLUTTER_SHARED_HOMES)
    if not (out.get("JAVA_HOME") or "").strip():
        java_home = _system_java_home()
        if java_home:
            out["JAVA_HOME"] = java_home
    if not (out.get("FLUTTER_SUPPRESS_ANALYTICS") or "").strip():
        out["FLUTTER_SUPPRESS_ANALYTICS"] = "true"
    return apply_non_interactive_cli_defaults(out)


def build_python_cache_env(env: Mapping[str, str]) -> dict[str, str]:
    """Return a child env with shared uv, Hugging Face, Torch and uv-Python homes.

    Pins `UV_CACHE_DIR`, `HF_HOME`, `TORCH_HOME` and `UV_PYTHON_INSTALL_DIR` to their
    REAL_HOME locations (see `_pin_shared_homes`), so a non-interactive profile shell,
    which never reads ~/.zshrc, still shares one wheel cache and one model cache.
    """
    out = dict(env)
    _pin_shared_homes(out, PYTHON_SHARED_HOMES)
    return out


def apply_python_quality_limits(env: Mapping[str, str]) -> dict[str, str]:
    """Default Python thread caps and offline model hubs for quality-check children.

    Explicit values win; `D3NEXUS_PY_QUALITY_LIMITS=0` opts out. Applied only to
    quality capabilities and task-check rows, never to agent launch envs, so real
    inference keeps every core and can still download models.
    """
    out = dict(env)
    if out.get("D3NEXUS_PY_QUALITY_LIMITS") == "0":
        return out
    for key, value in PYTHON_QUALITY_ENV_DEFAULTS:
        if not (out.get(key) or "").strip():
            out[key] = value
    return out


WORKTREE_TOKEN_KEYS: tuple[str, ...] = ("D3NEXUS_WORKTREE_ID", "D3NEXUS_SLOT")
_SLOT_DIR_RE = re.compile(r"-slot-(\d+)$")


def worktree_tokens(path: Path) -> dict[str, str]:
    """Return the isolation tokens of the working tree that contains `path`.

    `D3NEXUS_WORKTREE_ID` is unique per working tree on the host. `D3NEXUS_SLOT` is
    present only inside a pool slot worktree (`<epic_dir>-slot-<n>`). Test fixtures key
    shared run-time state (schemas, ports, temp paths) on these values.
    """
    try:
        current = Path(os.path.realpath(path))
    except (OSError, ValueError):
        return {}
    top = current
    for candidate in (current, *current.parents):
        if (candidate / ".git").exists():
            top = candidate
            break
    tokens = {"D3NEXUS_WORKTREE_ID": hashlib.sha256(os.fsencode(top)).hexdigest()[:8]}
    match = _SLOT_DIR_RE.search(top.name)
    if match is not None:
        tokens["D3NEXUS_SLOT"] = match.group(1)
    return tokens


def apply_worktree_tokens(env: Mapping[str, str], path: Path) -> dict[str, str]:
    """Return `env` with the tokens of `path`'s working tree; inherited tokens are dropped."""
    out = {key: value for key, value in env.items() if key not in WORKTREE_TOKEN_KEYS}
    out.update(worktree_tokens(path))
    return out


def _resolve_gitfile_common_parent(checkout_dir: Path, git_file: Path) -> Path:
    """Resolve the shared ancestor directory of a linked git worktree and its primary repo."""
    try:
        first_line = git_file.read_text(
            encoding="utf-8", errors="replace"
        ).splitlines()[0]
    except (IndexError, OSError):
        return checkout_dir
    if not first_line.startswith("gitdir:"):
        return checkout_dir
    raw_gitdir = first_line.partition(":")[2].strip()
    if not raw_gitdir:
        return checkout_dir
    gitdir_path = Path(raw_gitdir)
    if not gitdir_path.is_absolute():
        gitdir_path = checkout_dir / gitdir_path
    try:
        resolved_gitdir = gitdir_path.resolve()
        if (
            resolved_gitdir.parent.name == "worktrees"
            and resolved_gitdir.parent.parent.name == ".git"
        ):
            primary_repo = resolved_gitdir.parent.parent.parent.resolve()
            return Path(os.path.commonpath([primary_repo, checkout_dir]))
    except (OSError, ValueError):
        return checkout_dir
    return checkout_dir


def _derive_sccache_basedirs(cwd: Path | None, env: Mapping[str, str]) -> str | None:
    """Derive a stable common `SCCACHE_BASEDIRS` prefix across a repo and `.worktrees/*`.

    Never add a worktree path: sccache then serves one worktree's library to another, with
    the wrong `env!("CARGO_MANIFEST_DIR")` inside (tests/test_rbc_rust_build_mode.py).
    """
    raw_path: Path | None = cwd
    if raw_path is None:
        pwd = (env.get("PWD") or "").strip()
        raw_path = Path(pwd) if pwd else None
    if raw_path is None:
        return None
    try:
        probe = raw_path.resolve()
    except OSError:
        return None

    anchor = Path(probe.anchor)
    lineage = (probe, *probe.parents)
    for anc in lineage:
        if anc.name == ".worktrees" and anc.parent != anchor:
            return str(anc.parent)
    for anc in lineage:
        git_marker = anc / ".git"
        if git_marker.is_dir() and anc != anchor:
            return str(anc)
        if git_marker.is_file():
            common = _resolve_gitfile_common_parent(anc, git_marker)
            return str(common) if common != anchor else None
    cargo_roots = [
        anc for anc in lineage if (anc / "Cargo.toml").is_file() and anc != anchor
    ]
    if cargo_roots:
        return str(cargo_roots[-1])
    return None


def build_toolchain_env(
    env: Mapping[str, str],
    *,
    job_limits: bool = True,
    cwd: Path | None = None,
) -> dict[str, str]:
    """Return a child env with every shared toolchain setting (Rust, Flutter, Python)."""
    return build_python_cache_env(
        build_flutter_cache_env(
            build_rust_cache_env(env, job_limits=job_limits, cwd=cwd)
        )
    )


def _config_file_incremental(path: Path) -> bool | None:
    try:
        build = tomllib.loads(path.read_text(encoding="utf-8")).get("build")
    except (OSError, ValueError):
        return None
    value = build.get("incremental") if isinstance(build, dict) else None
    return value if isinstance(value, bool) else None


def cargo_config_incremental(
    cwd: Path, env: Mapping[str, str] | None = None
) -> bool | None:
    """Return `build.incremental` as Cargo resolves it from `cwd`, or None when unset.

    The nearest `.cargo/config.toml` wins, then the parents', then `CARGO_HOME`."""
    try:
        start = cwd.resolve()
    except OSError:
        return None
    folders = [folder / ".cargo" for folder in (start, *start.parents)]
    cargo_home = ((os.environ if env is None else env).get("CARGO_HOME") or "").strip()
    if cargo_home:
        folders.append(Path(cargo_home))
    for folder in folders:
        for name in ("config", "config.toml"):
            value = _config_file_incremental(folder / name)
            if value is not None:
                return value
    return None


def _cargo_runs_non_incremental(env: Mapping[str, str], cwd: Path | None) -> bool:
    """Return True when Cargo compiles without incremental mode; the environment wins."""
    override = (env.get("CARGO_INCREMENTAL") or "").strip()
    if override:
        return override == "0"
    override = (env.get("CARGO_BUILD_INCREMENTAL") or "").strip()
    if override:
        return override == "false"
    folder = cwd or Path((env.get("PWD") or "").strip() or ".")
    return cargo_config_incremental(folder, env) is False


def build_rust_cache_env(
    env: Mapping[str, str],
    *,
    job_limits: bool = True,
    cwd: Path | None = None,
) -> dict[str, str]:
    """Return a child env with shared Rust homes, opt-in sccache wiring and job limits.

    `CARGO_HOME`/`RUSTUP_HOME` are pinned to the REAL_HOME spelling (a per-profile
    symlink path is replaced; a deliberately different home is kept) so absolute
    registry paths match across agy profiles. Because Cargo defaults dev/test builds to
    incremental compilation (which `sccache` rejects while APFS CoW `target/` already
    warms slots), `RUSTC_WRAPPER=sccache` is injected only when explicitly opted in via
    `D3NEXUS_SCCACHE=1` (which also defaults `CARGO_INCREMENTAL=0`) or when the caller
    already runs non-incrementally (`CARGO_INCREMENTAL=0`, or `build.incremental = false`
    in `.cargo/config.toml`). `D3NEXUS_SCCACHE=0` always opts out. When `sccache` is active, `SCCACHE_DIR`, `SCCACHE_CACHE_SIZE`, and a shared
    `SCCACHE_BASEDIRS` prefix (derived from `cwd` or `PWD`) are populated if unset.
    """
    out = dict(env)
    _pin_shared_homes(out, RUST_SHARED_HOMES)

    sccache_mode = (out.get("D3NEXUS_SCCACHE") or "").strip()
    if sccache_mode != "0":
        wrapper = (out.get("RUSTC_WRAPPER") or "").strip()
        cargo_inc = (out.get("CARGO_INCREMENTAL") or "").strip()
        explicit_opt_in = sccache_mode == "1"
        non_incremental = _cargo_runs_non_incremental(out, cwd)

        if not wrapper and (explicit_opt_in or non_incremental):
            found = shutil.which("sccache", path=out.get("PATH"))
            if found:
                out["RUSTC_WRAPPER"] = wrapper = found

        if wrapper and Path(wrapper).name == "sccache":
            if explicit_opt_in and not cargo_inc:
                out["CARGO_INCREMENTAL"] = "0"
            if not (out.get("SCCACHE_DIR") or "").strip():
                out["SCCACHE_DIR"] = str(d3nexus_cache_root(out) / "rust" / "sccache")
            out.setdefault("SCCACHE_CACHE_SIZE", SCCACHE_CACHE_SIZE_DEFAULT)
            if not (out.get("SCCACHE_BASEDIRS") or "").strip():
                basedirs = _derive_sccache_basedirs(cwd, out)
                if basedirs:
                    out["SCCACHE_BASEDIRS"] = basedirs

    return apply_rust_job_limits(out) if job_limits else out


# ---------------------------------------------------------------------------
# Subprocess Python Environment Isolation
# ---------------------------------------------------------------------------


def _prepend_path_entries(existing: str, prepend: Sequence[str]) -> str:
    prep_unique: list[str] = []
    prep_set: set[str] = set()
    for item in prepend:
        if item and item not in prep_set:
            prep_set.add(item)
            prep_unique.append(item)
    tail = [
        item for item in existing.split(os.pathsep) if item and item not in prep_set
    ]
    return os.pathsep.join([*prep_unique, *tail])


def strip_isolation_env(env: Mapping[str, str]) -> dict[str, str]:
    """Remove previously injected isolation variables and prepended path entries."""
    out = dict(env)

    rm_pp = {p for p in out.get(_PYISO_PYTHONPATH_KEY, "").split(os.pathsep) if p}
    if "PYTHONPATH" in out and rm_pp:
        remaining_pp = [
            p for p in out["PYTHONPATH"].split(os.pathsep) if p and p not in rm_pp
        ]
        if remaining_pp:
            out["PYTHONPATH"] = os.pathsep.join(remaining_pp)
        else:
            out.pop("PYTHONPATH", None)

    rm_path = {p for p in out.get(_PYISO_PATH_KEY, "").split(os.pathsep) if p}
    if "PATH" in out and rm_path:
        remaining_path = [
            p for p in out["PATH"].split(os.pathsep) if p and p not in rm_path
        ]
        out["PATH"] = os.pathsep.join(remaining_path)

    prev_venv = out.get(_PYISO_VENV_KEY)
    if prev_venv:
        if out.get("UV_PROJECT_ENVIRONMENT") == prev_venv:
            out.pop("UV_PROJECT_ENVIRONMENT", None)
        if out.get("VIRTUAL_ENV") == prev_venv:
            out.pop("VIRTUAL_ENV", None)

    for key in (
        _EDITABLE_REMAP_KEY,
        _PYISO_PYTHONPATH_KEY,
        _PYISO_PATH_KEY,
        _PYISO_VENV_KEY,
    ):
        out.pop(key, None)
    return out


def _inject_python_env(
    base_env: Mapping[str, str],
    root: Path,
    proj: Path,
    venv_dir: Path,
    *,
    shared: bool,
    worktree_root: Path,
) -> dict[str, str]:
    env = strip_isolation_env(base_env)
    venv_str = str(venv_dir)
    env["UV_PROJECT_ENVIRONMENT"] = venv_str
    env["VIRTUAL_ENV"] = venv_str

    src_dir = proj / "src"
    src_entry = str(src_dir) if src_dir.is_dir() else str(proj)

    path_prepend = [str(venv_dir / "bin")]
    env["PATH"] = _prepend_path_entries(env.get("PATH", ""), path_prepend)

    if shared:
        env["UV_NO_SYNC"] = "1"
        py_prepend = [src_entry, str(SHIM_DIR)]
        registered = list_registered_worktrees(worktree_root)
        foreign_paths: list[Path] = []
        if registered is not None:
            foreign_paths = sorted(p for p in registered if p != root)
        else:
            owner = venv_dir.parent.resolve()
            if owner != root:
                foreign_paths = [owner]
        if foreign_paths:
            env[_EDITABLE_REMAP_KEY] = os.pathsep.join(
                f"{p}={root}" for p in foreign_paths
            )
    else:
        env.setdefault("UV_NO_SYNC", "1")
        py_prepend = [src_entry]

    env["PYTHONPATH"] = _prepend_path_entries(env.get("PYTHONPATH", ""), py_prepend)
    env[_PYISO_PYTHONPATH_KEY] = os.pathsep.join(py_prepend)
    env[_PYISO_PATH_KEY] = os.pathsep.join(path_prepend)
    env[_PYISO_VENV_KEY] = venv_str
    return env


def build_isolated_python_env(
    worktree_root: Path,
    base_env: Mapping[str, str] | None = None,
    *,
    project_subdir: str | None = None,
) -> dict[str, str]:
    """Build a deterministic isolated Python environment without mutating `os.environ`."""
    env = dict(os.environ if base_env is None else base_env)
    sub = (
        project_subdir
        if project_subdir is not None
        else default_python_project(worktree_root)
    )
    if sub is None:
        return env

    root = worktree_root.resolve()
    proj = (root / sub).resolve()
    venv = worktree_root / sub / ".venv"

    # (a) Symlinked .venv
    if venv.is_symlink():
        target = venv.resolve()
        if not _is_executable_file(target / "bin" / "python"):
            return env
        return _inject_python_env(
            env, root, proj, target, shared=True, worktree_root=worktree_root
        )

    # (b) Real directory .venv
    if venv.is_dir():
        if not _is_executable_file(venv / "bin" / "python"):
            return env
        return _inject_python_env(
            env, root, proj, venv.resolve(), shared=False, worktree_root=worktree_root
        )

    # (c) Absent .venv in a linked git worktree
    if not venv.exists():
        common = _run_git(
            worktree_root, "rev-parse", "--path-format=absolute", "--git-common-dir"
        )
        if common is None or common.returncode != 0 or not common.stdout.strip():
            return env
        main_root = Path(common.stdout.strip()).resolve().parent.resolve()
        if main_root == root:
            return env
        main_proj = (main_root / sub).resolve()
        main_venv = main_proj / ".venv"
        if not _is_executable_file(main_venv / "bin" / "python"):
            return env
        wt_fp = dependency_fingerprint(proj)
        main_fp = dependency_fingerprint(main_proj)
        if wt_fp is None or main_fp is None or wt_fp != main_fp:
            return env
        return _inject_python_env(
            env,
            root,
            proj,
            main_venv.resolve(),
            shared=True,
            worktree_root=worktree_root,
        )

    return env


def _split_shell_punct_token(tok: str) -> list[str]:
    out: list[str] = []
    idx = 0
    total = len(tok)
    while idx < total:
        matched = False
        for op in _MULTI_CHAR_SHELL_OPS:
            if tok.startswith(op, idx):
                out.append(op)
                idx += len(op)
                matched = True
                break
        if not matched:
            out.append(tok[idx])
            idx += 1
    return out


def _tokenize_shell_items(command: str) -> list[tuple[str, bool]] | None:
    try:
        lex = shlex.shlex(command, posix=True, punctuation_chars="();<>|&`")
        lex.whitespace_split = True
        raw_tokens = list(lex)
    except ValueError:
        return None

    items: list[tuple[str, bool]] = []
    for tok in raw_tokens:
        if tok and set(tok) <= _SHELL_PUNCT_CHARS:
            for op in _split_shell_punct_token(tok):
                if op in _CASE_SHELL_OPS:
                    return None
                items.append((op, True))
        else:
            items.append((tok, False))
    return items


def _split_top_level(
    items: Sequence[tuple[str, bool]],
    separators: frozenset[str],
) -> list[tuple[list[tuple[str, bool]], str | None]] | None:
    chunks: list[tuple[list[tuple[str, bool]], str | None]] = []
    current: list[tuple[str, bool]] = []
    paren_depth = 0
    in_backtick = False

    for tok, is_op in items:
        if is_op:
            if tok == "`":
                in_backtick = not in_backtick
                current.append((tok, True))
                continue
            if not in_backtick:
                if tok == "(":
                    paren_depth += 1
                    current.append((tok, True))
                    continue
                if tok == ")":
                    if paren_depth == 0:
                        return None
                    paren_depth -= 1
                    current.append((tok, True))
                    continue
                if paren_depth == 0 and tok in separators:
                    chunks.append((current, tok))
                    current = []
                    continue
        current.append((tok, is_op))

    if paren_depth != 0 or in_backtick:
        return None
    if current:
        chunks.append((current, None))
    return chunks


def _eval_shell_stage(
    stage: Sequence[tuple[str, bool]],
    cwd: str,
    cwd_unknown: bool,
    *,
    in_subshell: bool,
    worktree_root: Path | None,
    projects: list[str],
    seen_projects: set[str],
) -> tuple[str, bool] | None:
    seg: list[str] = []
    idx = 0
    total = len(stage)
    while idx < total:
        tok, is_op = stage[idx]
        if is_op:
            if tok in _REDIR_SHELL_OPS:
                idx += 1
                if idx < total and not stage[idx][1]:
                    idx += 1
                continue
            if tok == "(":
                depth = 1
                in_bt = False
                end = idx + 1
                while end < total and depth > 0:
                    t_i, op_i = stage[end]
                    if op_i:
                        if t_i == "`":
                            in_bt = not in_bt
                        elif not in_bt:
                            if t_i == "(":
                                depth += 1
                            elif t_i == ")":
                                depth -= 1
                    end += 1
                if depth != 0 or in_bt:
                    return None
                inner = stage[idx + 1 : end - 1]
                inner_res = _eval_shell_list(
                    inner,
                    cwd,
                    cwd_unknown,
                    in_subshell=True,
                    worktree_root=worktree_root,
                    projects=projects,
                    seen_projects=seen_projects,
                )
                if inner_res is None:
                    return None
                if seg and seg[-1] == "$":
                    seg.append("$()")
                idx = end
                continue
            if tok == "`":
                end = idx + 1
                while end < total and not (stage[end][1] and stage[end][0] == "`"):
                    end += 1
                if end >= total:
                    return None
                inner = stage[idx + 1 : end]
                inner_res = _eval_shell_list(
                    inner,
                    cwd,
                    cwd_unknown,
                    in_subshell=True,
                    worktree_root=worktree_root,
                    projects=projects,
                    seen_projects=seen_projects,
                )
                if inner_res is None:
                    return None
                seg.append("$()")
                idx = end + 1
                continue
            return None
        seg.append(tok)
        idx += 1

    body_idx = 0
    while body_idx < len(seg) and _ENV_ASSIGN_RE.match(seg[body_idx]):
        body_idx += 1
    body = seg[body_idx:]
    if not body:
        return cwd, cwd_unknown

    cmd_name = body[0]
    if cmd_name in ("pushd", "popd"):
        cwd_unknown = True
    elif cmd_name == "cd":
        if in_subshell or len(body) != 2:
            cwd_unknown = True
        else:
            arg = body[1]
            if (
                not arg
                or arg.startswith(("-", "/"))
                or any(ch in _CD_UNSAFE_CHARS for ch in arg)
            ):
                cwd_unknown = True
            elif not cwd_unknown:
                next_cwd = posixpath.normpath(posixpath.join(cwd, arg))
                if next_cwd == ".." or next_cwd.startswith("../"):
                    cwd_unknown = True
                else:
                    cwd = next_cwd

    for tok_idx, tok in enumerate(seg):
        if Path(tok).name == "uv":
            if cwd_unknown:
                return None
            resolved = resolve_uv_command_project(
                seg[tok_idx:],
                worktree_root=worktree_root,
                cwd=cwd,
                shell_context=True,
            )
            if resolved is None:
                return None
            if resolved not in seen_projects:
                seen_projects.add(resolved)
                projects.append(resolved)

    return cwd, cwd_unknown


def _eval_shell_pipeline(
    chunk: Sequence[tuple[str, bool]],
    cwd: str,
    cwd_unknown: bool,
    *,
    in_subshell: bool,
    worktree_root: Path | None,
    projects: list[str],
    seen_projects: set[str],
) -> tuple[str, bool] | None:
    stages = _split_top_level(chunk, frozenset({"|", "|&"}))
    if stages is None:
        return None
    if len(stages) > 1 or (len(stages) == 1 and stages[0][1] is not None):
        if stages[-1][1] is not None or any(not stage for stage, _ in stages):
            return None
        for stage, _ in stages:
            if (
                _eval_shell_stage(
                    stage,
                    cwd,
                    cwd_unknown,
                    in_subshell=True,
                    worktree_root=worktree_root,
                    projects=projects,
                    seen_projects=seen_projects,
                )
                is None
            ):
                return None
        return cwd, cwd_unknown
    if not stages:
        return cwd, cwd_unknown
    return _eval_shell_stage(
        stages[0][0],
        cwd,
        cwd_unknown,
        in_subshell=in_subshell,
        worktree_root=worktree_root,
        projects=projects,
        seen_projects=seen_projects,
    )


def _eval_shell_and_or(
    chunk: Sequence[tuple[str, bool]],
    cwd: str,
    cwd_unknown: bool,
    *,
    in_subshell: bool,
    worktree_root: Path | None,
    projects: list[str],
    seen_projects: set[str],
) -> tuple[str, bool] | None:
    pipelines = _split_top_level(chunk, frozenset({"&&", "||"}))
    if pipelines is None:
        return None
    for pipeline, _ in pipelines:
        res = _eval_shell_pipeline(
            pipeline,
            cwd,
            cwd_unknown,
            in_subshell=in_subshell,
            worktree_root=worktree_root,
            projects=projects,
            seen_projects=seen_projects,
        )
        if res is None:
            return None
        cwd, cwd_unknown = res
    return cwd, cwd_unknown


def _eval_shell_list(
    items: Sequence[tuple[str, bool]],
    cwd: str,
    cwd_unknown: bool,
    *,
    in_subshell: bool,
    worktree_root: Path | None,
    projects: list[str],
    seen_projects: set[str],
) -> tuple[str, bool] | None:
    chunks = _split_top_level(items, frozenset({";", "&"}))
    if chunks is None:
        return None
    for chunk, term in chunks:
        if term == "&":
            if (
                _eval_shell_and_or(
                    chunk,
                    cwd,
                    cwd_unknown,
                    in_subshell=True,
                    worktree_root=worktree_root,
                    projects=projects,
                    seen_projects=seen_projects,
                )
                is None
            ):
                return None
            continue
        res = _eval_shell_and_or(
            chunk,
            cwd,
            cwd_unknown,
            in_subshell=in_subshell,
            worktree_root=worktree_root,
            projects=projects,
            seen_projects=seen_projects,
        )
        if res is None:
            return None
        cwd, cwd_unknown = res
    return cwd, cwd_unknown


def uv_projects_in_shell(
    command: str,
    *,
    worktree_root: Path | None = None,
) -> tuple[str, ...] | None:
    """Return start directories for each `uv` invocation in a Bash command, or None when ambiguous."""
    items = _tokenize_shell_items(command)
    if items is None:
        return None

    projects: list[str] = []
    seen_projects: set[str] = set()
    res = _eval_shell_list(
        items,
        ".",
        False,
        in_subshell=False,
        worktree_root=worktree_root,
        projects=projects,
        seen_projects=seen_projects,
    )
    if res is None:
        return None
    return tuple(projects)


def _resolve_command_project_entry(worktree_root: Path, entry: str) -> str | None:
    if not entry or "\x00" in entry or "\\" in entry:
        return None
    if PurePosixPath(entry).is_absolute():
        return _resolve_abs_to_worktree_subdir(entry, worktree_root)
    return _normalize_safe_rel_subdir(entry)


def _nearest_pyproject_subdir(worktree_root: Path, rel_dir: str) -> str | None:
    norm = _normalize_safe_rel_subdir(rel_dir)
    if norm is None:
        return None
    cur = norm
    while True:
        if (worktree_root / cur / "pyproject.toml").is_file():
            return cur
        if cur == ".":
            return None
        parent = posixpath.dirname(cur)
        cur = parent if parent else "."


def _ambiguous_fallback_env(
    worktree_root: Path, env: Mapping[str, str], py_subs: tuple[str, ...]
) -> dict[str, str]:
    fallback = strip_isolation_env(env)
    if any((worktree_root / sub / ".venv").is_symlink() for sub in py_subs):
        fallback["UV_NO_SYNC"] = "1"
    else:
        fallback.setdefault("UV_NO_SYNC", "1")
    return fallback


def build_command_python_env(
    worktree_root: Path,
    base_env: Mapping[str, str] | None = None,
    *,
    command_projects: Sequence[str] | None = (),
) -> tuple[dict[str, str], str]:
    """Select and build a per-command Python isolation env with an outcome label."""
    env = dict(os.environ if base_env is None else base_env)
    py_subs = discover_subprojects(worktree_root).python

    if command_projects is None:
        if not py_subs:
            return env, "none"
        return _ambiguous_fallback_env(worktree_root, env, py_subs), "ambiguous"

    named: list[str] = []
    seen_named: set[str] = set()
    for raw_dir in command_projects:
        rel_dir = _resolve_command_project_entry(worktree_root, raw_dir)
        if rel_dir is None:
            if not py_subs:
                return env, "none"
            return _ambiguous_fallback_env(worktree_root, env, py_subs), "ambiguous"
        owner = _nearest_pyproject_subdir(worktree_root, rel_dir)
        if owner is not None and owner not in seen_named:
            seen_named.add(owner)
            named.append(owner)

    if len(named) == 1:
        return (
            build_isolated_python_env(worktree_root, env, project_subdir=named[0]),
            "explicit",
        )

    if not named:
        sub = default_python_project(worktree_root)
        if sub is not None:
            return (
                build_isolated_python_env(worktree_root, env, project_subdir=sub),
                "auto",
            )
        if not py_subs:
            return env, "none"

    return _ambiguous_fallback_env(worktree_root, env, py_subs), "ambiguous"


# ---------------------------------------------------------------------------
# Ghost Worktree Detection, Sweeping, and IDE Title-Noise Restoration
# ---------------------------------------------------------------------------


def ghost_reason(path: Path) -> str | None:
    """Classify an unregistered worktree directory as a safe ghost, or None if non-ghost."""
    if path.is_symlink() or not path.is_dir():
        return None

    has_nonempty_cache = False
    stack: list[tuple[Path, bool]] = [(path, False)]
    while stack:
        cur, in_devtool = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    try:
                        st = entry.stat(follow_symlinks=False)
                    except OSError:
                        return None
                    if stat.S_ISLNK(st.st_mode):
                        return None
                    entry_path = Path(entry.path)
                    if in_devtool:
                        if stat.S_ISDIR(st.st_mode):
                            stack.append((entry_path, True))
                        elif not stat.S_ISREG(st.st_mode):
                            return None
                        continue

                    if stat.S_ISDIR(st.st_mode):
                        if entry.name in REGENERABLE_CACHE_NAMES:
                            try:
                                with os.scandir(entry.path) as cache_it:
                                    if any(True for _ in cache_it):
                                        has_nonempty_cache = True
                            except OSError:
                                return None
                        elif entry.name == ".devtool":
                            stack.append((entry_path, True))
                        else:
                            stack.append((entry_path, False))
                    elif stat.S_ISREG(st.st_mode):
                        if entry.name not in (".DS_Store", ".metadata_never_index"):
                            return None
                    else:
                        return None
        except OSError:
            return None

    return "regenerable_cache_only" if has_nonempty_cache else "metadata_only"


def is_ghost_worktree_dir(path: Path) -> bool:
    """Return True iff `ghost_reason(path)` is not None."""
    return ghost_reason(path) is not None


def list_registered_worktrees(repo_root: Path) -> set[Path] | None:
    """Return resolved checkout paths registered in `git worktree list`, or None on error."""
    proc = _run_git(repo_root, "worktree", "list", "--porcelain")
    if proc is None or proc.returncode != 0:
        return None
    registered: set[Path] = set()
    for line in proc.stdout.splitlines():
        if line.startswith("worktree "):
            raw_path = line[len("worktree ") :].strip()
            if raw_path:
                registered.add(Path(raw_path).resolve())
    return registered


def find_ghost_worktrees(repo_root: Path) -> list[Path]:
    """List unregistered ghost directories under `<repo_root>/.worktrees` (symlinks skipped)."""
    wt_root = repo_root / ".worktrees"
    if wt_root.is_symlink() or not wt_root.is_dir():
        return []
    registered = list_registered_worktrees(repo_root)
    if registered is None:
        return []
    ghosts: list[Path] = []
    try:
        children = sorted(wt_root.iterdir(), key=lambda p: p.name)
    except OSError:
        return []
    for child in children:
        if child.is_symlink():
            continue
        if not child.is_dir():
            continue
        if child.resolve() in registered:
            continue
        if ghost_reason(child) is not None:
            ghosts.append(child)
    return ghosts


def _live_heartbeat_slot_paths(repo_root: Path) -> set[Path]:
    """Return resolved paths claimed by live heartbeat slot entries (working/review/initializing)."""
    state_dir = repo_root / ".devtool" / "state"
    if state_dir.is_symlink() or not state_dir.is_dir():
        return set()
    claimed: set[Path] = set()
    try:
        hb_files = sorted(state_dir.glob("*.heartbeat.json"), key=lambda p: p.name)
    except OSError:
        return claimed
    for hb_file in hb_files:
        if hb_file.is_symlink() or not hb_file.is_file():
            continue
        data = _load_json_dict(hb_file)
        if data is None:
            continue
        slots = data.get("slots")
        if not isinstance(slots, dict):
            continue
        for slot_info in slots.values():
            if not isinstance(slot_info, dict):
                continue
            status_val = slot_info.get("status")
            if (
                not isinstance(status_val, str)
                or status_val.strip().lower() not in _LIVE_SLOT_STATUSES
            ):
                continue
            raw_path = slot_info.get("path")
            if not isinstance(raw_path, str) or not raw_path.strip():
                continue
            try:
                p = Path(raw_path)
                claimed.add((p if p.is_absolute() else repo_root / p).resolve())
            except OSError:
                continue
    return claimed


def sweep_ghost_worktrees(
    repo_root: Path,
    *,
    reclaimable_paths: Sequence[Path] = (),
    keep: Callable[[Path], object] | None = None,
) -> list[str]:
    """Re-verify and remove ghost directories under `<repo_root>/.worktrees`, preserving live heartbeat slots.

    `keep(ghost)` is asked right before the removal; a true answer keeps the folder.
    """
    reclaimable: set[Path] = set()
    for path in reclaimable_paths:
        with contextlib.suppress(OSError):
            reclaimable.add(path.resolve())

    removed: list[str] = []
    for ghost in find_ghost_worktrees(repo_root):
        if ghost.is_symlink() or ghost_reason(ghost) is None:
            continue
        try:
            ghost_resolved = ghost.resolve()
        except OSError:
            continue
        if ghost_resolved not in reclaimable:
            if ghost_resolved in _live_heartbeat_slot_paths(repo_root):
                continue
        if keep is not None and keep(ghost):
            continue
        try:
            shutil.rmtree(ghost)
        except OSError:
            continue
        removed.append(ghost.name)
    return sorted(removed)


def ensure_worktree_hub_bridges(repo_root: Path) -> list[str]:
    """Create `.worktrees/<hub> -> ../../<hub>` symlinks for tracked `../<hub>/...` symlinks."""
    proc = _run_git(repo_root, "ls-files", "-s", "-z")
    if proc is None or proc.returncode != 0:
        return []

    repo_resolved = repo_root.resolve()
    parent_dir = repo_resolved.parent
    wt_dir = repo_resolved / ".worktrees"
    seen_hubs: set[str] = set()
    created: list[str] = []

    for record in proc.stdout.split("\0"):
        if not record or "\t" not in record:
            continue
        meta, rel = record.split("\t", 1)
        if meta.split(" ", 1)[0] != "120000":
            continue
        link_path = repo_resolved / rel
        if not link_path.is_symlink():
            continue
        try:
            raw_target = os.readlink(link_path)
        except OSError:
            continue
        if os.path.isabs(raw_target):
            continue
        norm_target = posixpath.normpath(raw_target)
        depth = rel.count("/")
        prefix = "../" * (depth + 1)
        if not norm_target.startswith(prefix):
            continue
        hub = norm_target[len(prefix) :].split("/", 1)[0]
        if not hub or hub in (".", "..") or "\\" in hub or "\x00" in hub:
            continue
        if hub in seen_hubs:
            continue
        seen_hubs.add(hub)
        if not (parent_dir / hub).is_dir():
            continue
        bridge = wt_dir / hub
        if os.path.lexists(bridge):
            continue
        try:
            wt_dir.mkdir(parents=True, exist_ok=True)
            os.symlink(f"../../{hub}", bridge)
        except OSError:
            continue
        created.append(hub)

    return sorted(created)


def _tree_size_no_follow(root: Path) -> int:
    """Return total regular-file bytes under `root` without following symlinks."""
    if root.is_symlink() or not root.is_dir():
        return 0
    total = 0
    for dirpath, _dirnames, filenames in os.walk(root, followlinks=False):
        for filename in filenames:
            try:
                st = os.lstat(os.path.join(dirpath, filename))
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode):
                total += st.st_size
    return total


@dataclass(frozen=True)
class DerivedDataReclaimEntry:
    """One orphaned Xcode DerivedData directory discovered or reaped for a repo."""

    name: str
    path: str
    workspace_path: str
    logical_bytes: int
    action: str
    removed: bool


def _extract_orphaned_worktree_name(
    workspace_path: str, repo_resolved: Path
) -> str | None:
    if not workspace_path or not PurePosixPath(workspace_path).is_absolute():
        return None
    norm_ws = posixpath.normpath(workspace_path)
    marker = "/.worktrees/"
    if marker not in norm_ws:
        return None
    base_part, tail_part = norm_ws.split(marker, 1)
    if not base_part or not tail_part:
        return None
    try:
        if Path(base_part).resolve() != repo_resolved:
            return None
    except OSError:
        return None
    wt_name = tail_part.split("/", 1)[0]
    if not wt_name or wt_name in (".", ".."):
        return None
    return wt_name


def reap_orphaned_xcode_derived_data(
    repo_root: Path,
    *,
    dry_run: bool = True,
    derived_data_root: Path | None = None,
    platform: str = sys.platform,
) -> list[DerivedDataReclaimEntry]:
    """Discover or delete Xcode DerivedData folders for deleted `.worktrees/*` checkouts."""
    if (os.environ.get("D3NEXUS_DERIVED_DATA_GC") or "").strip() == "0":
        return []

    env_dd = (os.environ.get("D3NEXUS_XCODE_DERIVED_DATA_DIR") or "").strip()
    dd_root: Path | None
    try:
        if derived_data_root is not None:
            dd_root = derived_data_root
        elif env_dd:
            dd_root = Path(env_dd).expanduser()
        elif platform == "darwin":
            dd_root = Path.home() / "Library" / "Developer" / "Xcode" / "DerivedData"
        else:
            dd_root = None
    except Exception:
        return []

    if dd_root is None:
        return []

    try:
        if dd_root.is_symlink() or not dd_root.is_dir():
            return []
        entries = sorted(dd_root.iterdir(), key=lambda p: p.name)
    except Exception:
        return []

    try:
        repo_resolved = repo_root.resolve()
    except OSError:
        return []
    worktrees_root = repo_resolved / ".worktrees"
    reclaimed: list[DerivedDataReclaimEntry] = []

    for entry in entries:
        try:
            if entry.is_symlink() or not entry.is_dir():
                continue
            plist_path: Path | None = None
            for candidate_name in ("info.plist", "Info.plist"):
                cand = entry / candidate_name
                if not cand.is_symlink() and cand.is_file():
                    plist_path = cand
                    break
            if plist_path is None:
                continue
            with plist_path.open("rb") as fh:
                plist_data = plistlib.load(fh)
        except Exception:
            continue
        if not isinstance(plist_data, dict):
            continue
        ws_path = plist_data.get("WorkspacePath")
        if not isinstance(ws_path, str) or not ws_path.strip():
            continue
        wt_name = _extract_orphaned_worktree_name(ws_path, repo_resolved)
        if wt_name is None:
            continue
        try:
            if os.path.lexists(worktrees_root / wt_name):
                continue
            logical_bytes = _tree_size_no_follow(entry)
        except Exception:
            continue
        if dry_run:
            reclaimed.append(
                DerivedDataReclaimEntry(
                    name=entry.name,
                    path=str(entry),
                    workspace_path=ws_path,
                    logical_bytes=logical_bytes,
                    action="would_remove",
                    removed=False,
                )
            )
        else:
            try:
                shutil.rmtree(entry)
                action = "removed"
                removed = True
            except OSError:
                action = "remove_failed"
                removed = False
            reclaimed.append(
                DerivedDataReclaimEntry(
                    name=entry.name,
                    path=str(entry),
                    workspace_path=ws_path,
                    logical_bytes=logical_bytes,
                    action=action,
                    removed=removed,
                )
            )

    return reclaimed


def _strip_managed_vscode_settings(obj: Mapping[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {k: v for k, v in obj.items() if k != "window.title"}
    colors = cleaned.get("workbench.colorCustomizations")
    if isinstance(colors, dict):
        remaining = {
            k: v for k, v in colors.items() if k not in MANAGED_VSCODE_COLOR_KEYS
        }
        if remaining:
            cleaned["workbench.colorCustomizations"] = remaining
        else:
            cleaned.pop("workbench.colorCustomizations", None)
    return cleaned


def restore_ide_title_noise(worktree: Path) -> bool:
    """Restore `.vscode/settings.json` iff only `window.title` and managed bar colors changed."""
    status_proc = _run_git(
        worktree, "status", "--porcelain", "--", ".vscode/settings.json"
    )
    if status_proc is None or status_proc.returncode != 0:
        return False
    lines = [line for line in status_proc.stdout.splitlines() if line]
    if lines != [" M .vscode/settings.json"]:
        return False

    settings_path = worktree / ".vscode" / "settings.json"
    if settings_path.is_symlink() or not settings_path.is_file():
        return False
    try:
        cur_bytes = settings_path.read_bytes()
    except OSError:
        return False

    head_proc = _run_git(worktree, "show", "HEAD:.vscode/settings.json")
    if head_proc is None or head_proc.returncode != 0:
        return False

    head_obj = _parse_strict_json_object(head_proc.stdout.encode("utf-8"))
    cur_obj = _parse_strict_json_object(cur_bytes)
    if head_obj is None or cur_obj is None:
        return False

    head_stripped = _strip_managed_vscode_settings(head_obj)
    cur_stripped = _strip_managed_vscode_settings(cur_obj)
    if not _json_strict_equal(head_stripped, cur_stripped):
        return False

    restore_proc = _run_git(
        worktree,
        "-c",
        "core.hooksPath=/dev/null",
        "checkout",
        "--",
        ".vscode/settings.json",
    )
    return restore_proc is not None and restore_proc.returncode == 0


# ---------------------------------------------------------------------------
# CLI Entrypoint (`bootstrap-seed`, `warm-base`, `restore-ide-title`, `exec`)
# ---------------------------------------------------------------------------


def _all_dart_tool_packages_seeded(
    repo_root: Path, worktree: Path, seeded_paths: Sequence[str]
) -> bool:
    seeded_set = set(seeded_paths)
    if (
        ".dart_tool" not in seeded_set
        or not (worktree / ".dart_tool" / "package_config.json").is_file()
    ):
        return False
    for pkg in _dart_package_dirs(repo_root):
        src_cfg = (
            repo_root / pkg / ".dart_tool" / "package_config.json"
            if pkg
            else repo_root / ".dart_tool" / "package_config.json"
        )
        if not src_cfg.is_file():
            continue
        rel_dt = f"{pkg}/.dart_tool" if pkg else ".dart_tool"
        dst_cfg = (
            worktree / pkg / ".dart_tool" / "package_config.json"
            if pkg
            else worktree / ".dart_tool" / "package_config.json"
        )
        if rel_dt not in seeded_set or not dst_cfg.is_file():
            return False
    return True


def _cmd_bootstrap_seed(ns: argparse.Namespace) -> int:
    repo_raw = Path(ns.repo_root)
    wt_raw = Path(ns.worktree)
    if not repo_raw.is_dir():
        print(
            f"_worktree_storage: --repo-root is not a directory: {repo_raw}",
            file=sys.stderr,
        )
        return 2
    if not wt_raw.is_dir():
        print(
            f"_worktree_storage: --worktree is not a directory: {wt_raw}",
            file=sys.stderr,
        )
        return 2

    repo_root = repo_raw.resolve()
    worktree = wt_raw.resolve()

    budget = check_disk_budget(repo_root)
    print(f"DISK_STATUS={budget.status}")
    if budget.status == "BLOCK":
        print(budget.message, file=sys.stderr)
        return 3
    if budget.status == "WARN":
        print(budget.message, file=sys.stderr)

    if worktree.parent == (repo_root / ".worktrees").resolve():
        ensure_worktrees_spotlight_noindex(worktree.parent)
        ensure_worktree_hub_bridges(repo_root)

    subs = discover_subprojects(repo_root)
    print(f"PYTHON_SUBPROJECTS={','.join(subs.python)}")
    print(f"NODE_SUBPROJECTS={','.join(subs.node)}")

    seeded_python: list[str] = []
    for sub in subs.python:
        res = seed_python_venv(repo_root, worktree, project_subdir=sub)
        if res.status == "cloned":
            seeded_python.append(sub)

    print(f"PYTHON_SEEDED_PROJECTS={','.join(seeded_python)}")
    print(f"PYTHON_VENV_SEEDED={1 if seeded_python else 0}")

    seeded_paths = [_join_subpath(sub, ".venv") for sub in seeded_python]
    if repo_root != worktree:
        cache_results = seed_build_caches(repo_root, worktree)
        for rel, res in cache_results.items():
            if res.status in ("cloned", "copied_fallback"):
                seeded_paths.append(rel)

    print(f"SEEDED_PATHS={','.join(seeded_paths)}")
    needs_mtime_mirror = any(
        p in ("target", ".dart_tool") or p.endswith(("/target", "/.dart_tool"))
        for p in seeded_paths
    )
    if needs_mtime_mirror and os.environ.get("D3NEXUS_MTIME_MIRROR") != "0":
        mirror = mirror_source_mtimes(repo_root, worktree)
        print(f"MTIME_MIRROR_STATUS={mirror.status}")
        print(f"MTIME_MIRRORED_FILES={mirror.mirrored}")
    if repo_root != worktree:
        normalize_dart_pub_mtimes(worktree)
    if (worktree / "pubspec.yaml").is_file():
        dart_seeded = _all_dart_tool_packages_seeded(repo_root, worktree, seeded_paths)
        print(f"DART_TOOL_SEEDED={1 if dart_seeded else 0}")
    if repo_root != worktree and os.environ.get("D3NEXUS_CODEGEN_SEED") != "0":
        codegen = seed_codegen_outputs(repo_root, worktree)
        if codegen.status != "not_dart":
            print(f"CODEGEN_SEED_STATUS={codegen.status}")
            print(f"CODEGEN_SEEDED_FILES={codegen.seeded}")
            print(
                f"CODEGEN_STALE_PACKAGES={','.join(p or '.' for p in codegen.stale_packages)}"
            )
            stamp = read_warm_stamp(repo_root, "dart")
            base_head = _git_stdout(repo_root, "rev-parse", "HEAD")
            fresh = stamp is not None and stamp.get("sha") == base_head
            print(f"CODEGEN_BASE_FRESH={1 if fresh else 0}")
    rust_stamp = read_warm_stamp(repo_root, "rust")
    if rust_stamp is not None and rust_stamp.get("sweep_status") == "skipped":
        sweep_detail = (
            str(rust_stamp.get("sweep_detail") or "").replace("\n", " ").strip()
            or "rust warm sweep was skipped"
        )
        print(f"WARM_SWEEP_WARNING={sweep_detail}")
    print(f"WARM_BASE_TRIGGER={maybe_trigger_warm_base(repo_root)}")
    return 0


def _cmd_restore_ide_title(ns: argparse.Namespace) -> int:
    worktree = Path(ns.worktree)
    if not worktree.is_dir():
        print(
            f"_worktree_storage: --worktree is not a directory: {worktree}",
            file=sys.stderr,
        )
        return 2
    restored = restore_ide_title_noise(worktree.resolve())
    print(f"RESTORED={1 if restored else 0}")
    return 0


def _cmd_exec(ns: argparse.Namespace) -> int:
    worktree = Path(ns.worktree)
    if not worktree.is_dir():
        print(
            f"_worktree_storage: --worktree is not a directory: {worktree}",
            file=sys.stderr,
        )
        return 2

    cmd = list(ns.cmd)
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        print("_worktree_storage: exec requires a command after --", file=sys.stderr)
        return 2

    projects: Sequence[str] | None
    if ns.project is not None:
        projects = (ns.project,)
    elif Path(cmd[0]).name == "uv":
        uv_proj = resolve_uv_command_project(cmd, worktree)
        projects = (uv_proj,) if uv_proj is not None else None
    else:
        projects = ()

    env, outcome = build_command_python_env(
        worktree, dict(os.environ), command_projects=projects
    )
    if outcome == "ambiguous":
        print(
            "_worktree_storage: python isolation not applied (ambiguous project); pass --project",
            file=sys.stderr,
        )

    try:
        os.execvpe(cmd[0], cmd, env)
    except OSError as exc:
        print(f"_worktree_storage: exec failed: {exc}", file=sys.stderr)
        return 127


def _cmd_warm_base(ns: argparse.Namespace) -> int:
    repo_root = Path(ns.repo_root)
    if not repo_root.is_dir():
        print(
            f"_worktree_storage: --repo-root is not a directory: {repo_root}",
            file=sys.stderr,
        )
        return 2
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
    print(f"WARM_STARTED={stamp} repo={repo_root.resolve()}", flush=True)
    result = warm_base(repo_root.resolve(), stack=ns.stack, branch=ns.branch)
    print(f"WARM_STATUS={result.status}")
    print(f"WARM_DETAIL={result.detail}")
    if result.sweep is not None:
        print(f"WARM_SWEEP_STATUS={result.sweep.status}")
        print(f"WARM_SWEEP_ENTRIES={result.sweep.entries}")
        print(f"WARM_SWEEP_BYTES={result.sweep.bytes_freed}")
        print(f"WARM_SWEEP_DETAIL={result.sweep.detail}")
    return 1 if result.status == "failed" else 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="_worktree_storage.py",
        description="APFS/reflink worktree storage engine and Python isolation CLI.",
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_seed = sub.add_parser(
        "bootstrap-seed",
        help="Check disk budget, seed matching .venv and build caches into a worktree.",
    )
    p_seed.add_argument(
        "--repo-root", required=True, help="Primary repository checkout."
    )
    p_seed.add_argument("--worktree", required=True, help="Target worktree checkout.")

    p_warm = sub.add_parser(
        "warm-base",
        help="Rebuild the base checkout's build tree on a clean branch and stamp its SHA.",
        description=(
            "Rebuild the base checkout's build tree on a clean branch and stamp its SHA. "
            "With --stack rust, a successful warm then removes the target/debug entries "
            "of Cargo units the warm steps did not use and prints WARM_SWEEP_STATUS, "
            "WARM_SWEEP_ENTRIES, WARM_SWEEP_BYTES and WARM_SWEEP_DETAIL. Set "
            f"{WARM_SWEEP_ENV}=0 to skip the sweep, or {WARM_SWEEP_ENV}=dry-run to "
            "report what it would remove without deleting anything."
        ),
    )
    p_warm.add_argument(
        "--repo-root", required=True, help="Primary repository checkout."
    )
    p_warm.add_argument("--stack", choices=sorted(WARM_STAMP_RELS), default="rust")
    p_warm.add_argument(
        "--branch",
        default=os.environ.get("D3NEXUS_WARM_BRANCH") or WARM_BRANCH_DEFAULT,
        help="Only warm when the base checkout is on this branch.",
    )

    p_restore = sub.add_parser(
        "restore-ide-title",
        help="Restore `.vscode/settings.json` iff only `window.title` / managed bar colors changed.",
    )
    p_restore.add_argument(
        "--worktree", required=True, help="Target worktree checkout."
    )

    p_exec = sub.add_parser(
        "exec",
        help="Execute a command with isolated Python environment for a worktree.",
    )
    p_exec.add_argument("--worktree", required=True, help="Target worktree checkout.")
    p_exec.add_argument(
        "--project", default=None, help="Explicit Python subproject directory."
    )
    p_exec.add_argument(
        "cmd", nargs=argparse.REMAINDER, help="Command and arguments after --."
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for `bootstrap-seed`, `warm-base`, `restore-ide-title`, and `exec`."""
    parser = _build_parser()
    ns = parser.parse_args(list(argv) if argv is not None else None)
    if ns.subcommand == "bootstrap-seed":
        return _cmd_bootstrap_seed(ns)
    if ns.subcommand == "restore-ide-title":
        return _cmd_restore_ide_title(ns)
    if ns.subcommand == "exec":
        return _cmd_exec(ns)
    if ns.subcommand == "warm-base":
        return _cmd_warm_base(ns)
    return 2


if __name__ == "__main__":
    sys.exit(main())
