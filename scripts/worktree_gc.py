#!/usr/bin/env python3
"""Safe multi-repo `.worktrees/*` classifier, cache pruner, and garbage collector.

Exposed via `d3nexus worktree-gc`. Classifies `.worktrees/*` entries into six
buckets (checking `is_symlink()` first so bridge symlinks are never traversed or
mutated), defaults to read-only dry-run, and re-classifies every entry under the
pool state lock immediately before mutating it.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import time
from typing import Any

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import _state_envelope  # noqa: E402
import _worktree_storage  # noqa: E402
import _worktree_usage  # noqa: E402

BUCKETS: tuple[str, ...] = (
    "BRIDGE_SYMLINK_PROTECTED",
    "GHOST_UNREGISTERED",
    "MERGED_CLEAN",
    "INACTIVE_UNMERGED",
    "DIRTY_PROTECTED",
    "IN_USE_PROTECTED",
)
PRUNABLE_CACHE_DIRS: tuple[str, ...] = _worktree_storage.RECLAIMABLE_CACHE_DIRS
LIVE_HEARTBEAT_WINDOW_SEC: int = 6 * 3600
SLOT_BRANCH_RE: re.Pattern[str] = re.compile(r"-slot-\d+$")
_LIVE_SLOT_STATUSES: frozenset[str] = frozenset({"working", "review", "initializing"})
REVIEW_WORKTREE_MARKER: str = _worktree_usage.REVIEW_WORKTREE_MARKER
_DEAD_REVIEW_WT_RE: re.Pattern[str] = _worktree_usage.REVIEW_COPY_NAME
_ASKED_BUCKETS: frozenset[str] = frozenset(
    {"GHOST_UNREGISTERED", "MERGED_CLEAN", "INACTIVE_UNMERGED"}
)


@dataclass
class WorktreeEntry:
    """Classification and action report for a single `.worktrees/*` entry."""

    name: str
    path: Path
    bucket: str
    reason: str
    registered: bool
    branch: str | None
    head: str | None
    logical_bytes: int | None = None
    actions: list[str] = field(default_factory=list)


def _run_git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired, UnicodeDecodeError):
        return None


def _resolve_main_checkout(start: Path) -> Path:
    proc = _run_git(start, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if proc is not None and proc.returncode == 0 and proc.stdout.strip():
        return Path(proc.stdout.strip()).resolve().parent.resolve()
    return start.resolve()


def resolve_integration_ref(repo_root: Path, base: str | None = None) -> str:
    """Resolve the repository integration ref (`base`, else develop > main > master > HEAD)."""
    if base:
        return base
    for candidate in ("develop", "main", "master"):
        proc = _run_git(
            repo_root, "show-ref", "--verify", "--quiet", f"refs/heads/{candidate}"
        )
        if proc is not None and proc.returncode == 0:
            return candidate
    return "HEAD"


def _load_registered_worktrees(
    repo_root: Path,
) -> dict[Path, tuple[str | None, str | None]] | None:
    """Map resolved registered worktree paths to `(branch, head)` tuples, or None on git error."""
    reg_paths = _worktree_storage.list_registered_worktrees(repo_root)
    if reg_paths is None:
        return None

    proc = _run_git(repo_root, "worktree", "list", "--porcelain")
    if proc is None or proc.returncode != 0:
        return None

    meta: dict[Path, tuple[str | None, str | None]] = {}
    cur_path: Path | None = None
    cur_branch: str | None = None
    cur_head: str | None = None
    for line in proc.stdout.splitlines() + [""]:
        if not line:
            if cur_path is not None:
                meta[cur_path.resolve()] = (cur_branch, cur_head)
            cur_path = None
            cur_branch = None
            cur_head = None
            continue
        if line.startswith("worktree "):
            raw = line[len("worktree ") :].strip()
            if raw:
                cur_path = Path(raw)
        elif line.startswith("HEAD "):
            cur_head = line[len("HEAD ") :].strip() or None
        elif line.startswith("branch "):
            raw_br = line[len("branch ") :].strip()
            cur_branch = raw_br.removeprefix("refs/heads/") if raw_br else None
        elif line == "detached":
            cur_branch = None

    if any(path not in meta for path in reg_paths):
        return None

    return {path: meta[path] for path in reg_paths}


def _parse_iso_utc(raw: object) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _has_live_heartbeat(repo_root: Path, child: Path, *, now: datetime) -> bool:
    """Return True if any heartbeat file marks `child` as live (`[SE-01]`)."""
    state_dir = repo_root / ".devtool" / "state"
    if state_dir.is_symlink() or not state_dir.is_dir():
        return False

    try:
        child_resolved = child.resolve()
    except OSError:
        return False

    wt_base_norm = SLOT_BRANCH_RE.sub("", child.name).replace("-", "_")
    now_utc = (
        now.replace(tzinfo=timezone.utc)
        if now.tzinfo is None
        else now.astimezone(timezone.utc)
    )

    try:
        hb_files = sorted(state_dir.glob("*.heartbeat.json"), key=lambda p: p.name)
    except OSError:
        return False

    for hb_file in hb_files:
        if hb_file.is_symlink() or not hb_file.is_file():
            continue
        try:
            data = json.loads(hb_file.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            continue
        if not isinstance(data, dict):
            continue

        slots = data.get("slots")
        if isinstance(slots, dict):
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
                    slot_p = Path(raw_path)
                    resolved_slot = (
                        slot_p if slot_p.is_absolute() else repo_root / slot_p
                    ).resolve()
                    if resolved_slot == child_resolved:
                        return True
                except OSError:
                    continue

        hb_stem = hb_file.name.removesuffix(".heartbeat.json")
        if hb_stem.replace("-", "_") == wt_base_norm:
            updated = _parse_iso_utc(data.get("updated_at"))
            if (
                updated is not None
                and abs((now_utc - updated).total_seconds())
                <= LIVE_HEARTBEAT_WINDOW_SEC
            ):
                return True

    return False


def _logical_tree_bytes(path: Path) -> int:
    """Compute logical byte total via `lstat` walk without following symlinks."""
    total = 0
    stack: list[Path] = [path]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for item in it:
                    try:
                        st = item.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if stat.S_ISDIR(st.st_mode):
                        stack.append(Path(item.path))
                    else:
                        total += st.st_size
        except OSError:
            continue
    return total


def _is_review_owner_pid_dead(pid: int) -> bool:
    """Return True strictly when `pid > 1`, `pid != os.getpid()`, and `os.kill(pid, 0)` raises `ProcessLookupError`."""
    if pid <= 1 or pid == os.getpid():
        return False
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, OverflowError):
        return True
    except PermissionError:
        return False
    except OSError:
        return False
    return False


def _has_review_worktree_marker(child: Path) -> bool:
    marker = child / REVIEW_WORKTREE_MARKER
    return not marker.is_symlink() and marker.is_file()


def _classify_unused(
    repo_root: Path,
    child: Path,
    *,
    registered: dict[Path, tuple[str | None, str | None]] | None,
    integration_ref: str,
    now: datetime | None = None,
    with_sizes: bool = False,
) -> WorktreeEntry:
    """Classify one `.worktrees/*` entry in strict priority order (symlinks first), without asking who uses it."""
    # (1) Bridge symlinks are checked first and never traversed or sized.
    if child.is_symlink():
        return WorktreeEntry(
            name=child.name,
            path=child,
            bucket="BRIDGE_SYMLINK_PROTECTED",
            reason="symlink",
            registered=False,
            branch=None,
            head=None,
            logical_bytes=None,
        )

    logical_bytes = _logical_tree_bytes(child) if with_sizes else None

    # (2) Registration unknown -> fail closed.
    if registered is None:
        return WorktreeEntry(
            name=child.name,
            path=child,
            bucket="DIRTY_PROTECTED",
            reason="unexpected_files",
            registered=False,
            branch=None,
            head=None,
            logical_bytes=logical_bytes,
        )

    child_resolved = child.resolve()
    is_registered = child_resolved in registered
    branch: str | None = None
    head: str | None = None
    if is_registered:
        branch, head = registered[child_resolved]
        if head is None:
            head_proc = _run_git(child, "rev-parse", "--verify", "--quiet", "HEAD")
            if (
                head_proc is not None
                and head_proc.returncode == 0
                and head_proc.stdout.strip()
            ):
                head = head_proc.stdout.strip()

    # (3) Live heartbeat -> DIRTY_PROTECTED / live_heartbeat (also protects unregistered initializing slots).
    effective_now = now if now is not None else datetime.now(timezone.utc)
    if _has_live_heartbeat(repo_root, child, now=effective_now):
        return WorktreeEntry(
            name=child.name,
            path=child,
            bucket="DIRTY_PROTECTED",
            reason="live_heartbeat",
            registered=is_registered,
            branch=branch,
            head=head,
            logical_bytes=logical_bytes,
        )

    # (3.5) Review copies (`*-review-<pid>`): only a marker that proves a dead owner makes one stale;
    # a folder of a running process stays protected, with or without a marker (`[SE-08]`).
    review_match = _DEAD_REVIEW_WT_RE.match(child.name)
    if review_match is not None:
        owner_pid = int(review_match.group(1))
        if branch is None and _worktree_usage.is_dead_review_copy(child):
            return WorktreeEntry(
                name=child.name,
                path=child,
                bucket="MERGED_CLEAN",
                reason="stale_dead_pid_review_worktree",
                registered=is_registered,
                branch=None,
                head=head,
                logical_bytes=logical_bytes,
            )
        if owner_pid > 1 and not _is_review_owner_pid_dead(owner_pid):
            return WorktreeEntry(
                name=child.name,
                path=child,
                bucket="DIRTY_PROTECTED",
                reason="live_review_worktree",
                registered=is_registered,
                branch=branch,
                head=head,
                logical_bytes=logical_bytes,
            )

    # (4) Unregistered -> ghost iff ghost_reason is non-None, else DIRTY_PROTECTED.
    if not is_registered:
        g_reason = _worktree_storage.ghost_reason(child)
        if g_reason is not None:
            return WorktreeEntry(
                name=child.name,
                path=child,
                bucket="GHOST_UNREGISTERED",
                reason=g_reason,
                registered=False,
                branch=None,
                head=None,
                logical_bytes=logical_bytes,
            )
        return WorktreeEntry(
            name=child.name,
            path=child,
            bucket="DIRTY_PROTECTED",
            reason="unexpected_files",
            registered=False,
            branch=None,
            head=None,
            logical_bytes=logical_bytes,
        )

    # (5) Working-tree cleanliness check (only empty or exact IDE settings noise passes).
    status_proc = _run_git(child, "status", "--porcelain")
    if status_proc is None or status_proc.returncode != 0:
        return WorktreeEntry(
            name=child.name,
            path=child,
            bucket="DIRTY_PROTECTED",
            reason="uncommitted_changes",
            registered=True,
            branch=branch,
            head=head,
            logical_bytes=logical_bytes,
        )
    status_lines = [line for line in status_proc.stdout.splitlines() if line]
    is_ide_noise = status_lines == [" M .vscode/settings.json"]
    if status_lines and not is_ide_noise:
        return WorktreeEntry(
            name=child.name,
            path=child,
            bucket="DIRTY_PROTECTED",
            reason="uncommitted_changes",
            registered=True,
            branch=branch,
            head=head,
            logical_bytes=logical_bytes,
        )

    # (6) Ancestry check against integration ref.
    merged = False
    if head is not None:
        anc = _run_git(repo_root, "merge-base", "--is-ancestor", head, integration_ref)
        merged = anc is not None and anc.returncode == 0
    if merged:
        return WorktreeEntry(
            name=child.name,
            path=child,
            bucket="MERGED_CLEAN",
            reason="merged_ide_title_noise" if is_ide_noise else "merged_clean",
            registered=True,
            branch=branch,
            head=head,
            logical_bytes=logical_bytes,
        )

    # (7) Unmerged clean worktree.
    return WorktreeEntry(
        name=child.name,
        path=child,
        bucket="INACTIVE_UNMERGED",
        reason="unmerged_commits",
        registered=True,
        branch=branch,
        head=head,
        logical_bytes=logical_bytes,
    )


def classify_entry(
    repo_root: Path,
    child: Path,
    *,
    registered: dict[Path, tuple[str | None, str | None]] | None,
    integration_ref: str,
    now: datetime | None = None,
    with_sizes: bool = False,
    quiet_hours: float = _worktree_usage.QUIET_HOURS,
    usage: _worktree_usage.Snapshot | None = None,
) -> WorktreeEntry:
    """Classify one entry; a removable or unmerged one that somebody uses, or that moved HEAD lately, is `IN_USE_PROTECTED`.

    The question about users comes last, so that a caller that removes right after it leaves no gap.
    """
    entry = _classify_unused(
        repo_root,
        child,
        registered=registered,
        integration_ref=integration_ref,
        now=now,
        with_sizes=with_sizes,
    )
    if (
        entry.bucket not in _ASKED_BUCKETS
        or entry.reason == "stale_dead_pid_review_worktree"
    ):
        return entry
    answer = _worktree_usage.in_use(child, usage)
    if answer is None and entry.registered:
        answer = _worktree_usage.recent_activity(
            child,
            quiet_hours,
            now=(now if now is not None else datetime.now(timezone.utc)).timestamp(),
        )
    if answer is not None:
        entry.bucket = "IN_USE_PROTECTED"
        entry.reason = answer
    return entry


def classify_worktrees(
    repo_root: Path,
    *,
    base_ref: str | None = None,
    now: datetime | None = None,
    with_sizes: bool = False,
    quiet_hours: float = _worktree_usage.QUIET_HOURS,
) -> list[WorktreeEntry]:
    """Classify all symlink and directory children under `<repo_root>/.worktrees`."""
    wt_dir = repo_root / ".worktrees"
    if wt_dir.is_symlink() or not wt_dir.is_dir():
        return []

    integration_ref = resolve_integration_ref(repo_root, base_ref)
    effective_now = now if now is not None else datetime.now(timezone.utc)
    registered = _load_registered_worktrees(repo_root)

    try:
        children = sorted(wt_dir.iterdir(), key=lambda p: p.name)
    except OSError:
        return []

    if not children:
        return []
    usage = _worktree_usage.take_snapshot()
    entries: list[WorktreeEntry] = []
    for child in children:
        if not child.is_symlink() and not child.is_dir():
            continue
        entries.append(
            classify_entry(
                repo_root,
                child,
                registered=registered,
                integration_ref=integration_ref,
                now=effective_now,
                with_sizes=with_sizes,
                quiet_hours=quiet_hours,
                usage=usage,
            )
        )
    return entries


def _reclassify_matches(
    repo_root: Path,
    entry: WorktreeEntry,
    *,
    integration_ref: str,
) -> bool:
    if not entry.path.exists() and not entry.path.is_symlink():
        return False
    fresh = classify_entry(
        repo_root,
        entry.path,
        registered=_load_registered_worktrees(repo_root),
        integration_ref=integration_ref,
        now=datetime.now(timezone.utc),
        with_sizes=False,
        quiet_hours=0,
    )
    return (
        fresh.bucket == entry.bucket
        and fresh.reason == entry.reason
        and fresh.head == entry.head
    )


def _prune_caches_unlocked(
    repo_root: Path,
    entry: WorktreeEntry,
    *,
    dry_run: bool,
    integration_ref: str,
) -> None:
    if entry.bucket != "INACTIVE_UNMERGED":
        return

    if not dry_run and not _reclassify_matches(
        repo_root, entry, integration_ref=integration_ref
    ):
        entry.actions.append("skipped:changed_since_classification")
        return

    for cache_name in PRUNABLE_CACHE_DIRS:
        target = entry.path / cache_name
        if not target.exists() and not target.is_symlink():
            continue
        tracked = _run_git(entry.path, "ls-files", "--", cache_name)
        if tracked is None or tracked.returncode != 0 or tracked.stdout.strip():
            continue
        if _worktree_storage.probe_active_writer_lock(target):
            entry.actions.append(f"skipped:active_lock:{cache_name}")
            continue
        if dry_run:
            entry.actions.append(f"would_prune:{cache_name}")
            continue
        # The question about users comes last; nothing runs between it and the removal.
        if _worktree_usage.in_use(entry.path) is not None:
            entry.actions.append(f"skipped:in_use:{cache_name}")
            continue
        try:
            if target.is_symlink():
                target.unlink()
            elif target.is_dir():
                shutil.rmtree(target)
            else:
                continue
        except OSError as exc:
            entry.actions.append(f"failed:prune:{cache_name}:{exc}")
        else:
            entry.actions.append(f"pruned:{cache_name}")


def prune_caches(
    repo_root: Path,
    entry: WorktreeEntry,
    *,
    dry_run: bool,
    base_ref: str | None = None,
) -> None:
    """Prune regenerable caches inside an `INACTIVE_UNMERGED` worktree (revalidated under lock)."""
    if entry.bucket != "INACTIVE_UNMERGED":
        return
    integration_ref = resolve_integration_ref(repo_root, base_ref)
    if dry_run:
        _prune_caches_unlocked(
            repo_root, entry, dry_run=True, integration_ref=integration_ref
        )
        return
    with _state_envelope._state_lock((repo_root / ".devtool").resolve()):
        _prune_caches_unlocked(
            repo_root, entry, dry_run=False, integration_ref=integration_ref
        )


def _validate_prune_cache_dirs(
    raw_dirs: Sequence[str],
) -> tuple[list[str], str | None]:
    """Validate and deduplicate repeatable `--prune-cache-dir` names against REGENERABLE_CACHE_NAMES."""
    validated: list[str] = []
    seen: set[str] = set()
    allowed = _worktree_storage.REGENERABLE_CACHE_NAMES
    for raw in raw_dirs:
        name = raw.strip()
        if (
            not name
            or "/" in name
            or "\\" in name
            or name in {".", ".."}
            or name not in allowed
        ):
            allowed_list = ", ".join(sorted(allowed))
            return (
                [],
                f"worktree-gc: invalid --prune-cache-dir {raw!r}: "
                f"must be a regenerable cache directory name ({allowed_list})",
            )
        if name not in seen:
            seen.add(name)
            validated.append(name)
    return validated, None


def _has_dirty_tracked_files(checkout: Path) -> bool:
    """Return True if tracked files are modified/staged/deleted (or on git error)."""
    proc = _run_git(checkout, "status", "--porcelain", "--untracked-files=no")
    if proc is None or proc.returncode != 0:
        return True
    return any(line for line in proc.stdout.splitlines() if line)


def _is_eligible_for_named_cache_prune(
    repo_root: Path,
    entry: WorktreeEntry,
    *,
    now: datetime,
    integration_ref: str,
    dry_run: bool,
) -> bool:
    """Return True when `entry` is a safe target for `--prune-cache-dir` multi-clone pruning."""
    if (
        entry.bucket == "BRIDGE_SYMLINK_PROTECTED"
        or entry.path.is_symlink()
        or not entry.path.is_dir()
    ):
        return False
    if _has_live_heartbeat(repo_root, entry.path, now=now):
        return False
    if entry.bucket == "IN_USE_PROTECTED":
        return False
    if entry.bucket in ("INACTIVE_UNMERGED", "MERGED_CLEAN"):
        eligible = dry_run or _reclassify_matches(
            repo_root, entry, integration_ref=integration_ref
        )
    else:
        eligible = (
            entry.registered
            and SLOT_BRANCH_RE.search(entry.name) is not None
            and not _has_dirty_tracked_files(entry.path)
        )
    return eligible and _worktree_usage.in_use(entry.path) is None


def _prune_named_cache_dirs_unlocked(
    repo_root: Path,
    entries: Sequence[WorktreeEntry],
    cache_names: Sequence[str],
    *,
    dry_run: bool,
    integration_ref: str,
    now: datetime | None = None,
) -> list[str]:
    validated, err = _validate_prune_cache_dirs(cache_names)
    if err is not None:
        raise ValueError(err)
    if not validated:
        return []

    effective_now = now if now is not None else datetime.now(timezone.utc)
    targets: list[tuple[str, Path]] = [("repo_root", repo_root)]
    for entry in entries:
        if _is_eligible_for_named_cache_prune(
            repo_root,
            entry,
            now=effective_now,
            integration_ref=integration_ref,
            dry_run=dry_run,
        ):
            targets.append((entry.name, entry.path))

    actions: list[str] = []
    for checkout_label, checkout_path in targets:
        for cache_name in validated:
            target = checkout_path / cache_name
            if not target.exists() and not target.is_symlink():
                continue
            tracked = _run_git(checkout_path, "ls-files", "--", cache_name)
            if tracked is None or tracked.returncode != 0 or tracked.stdout.strip():
                continue
            if _worktree_storage.probe_active_writer_lock(target):
                actions.append(f"skipped:active_lock:{checkout_label}:{cache_name}")
                continue
            if dry_run:
                actions.append(f"would_prune:{checkout_label}:{cache_name}")
                continue
            # The caller works in the checkout of the repository, so only the worktrees are asked.
            if (
                checkout_path is not repo_root
                and _worktree_usage.in_use(checkout_path) is not None
            ):
                actions.append(f"skipped:in_use:{checkout_label}:{cache_name}")
                continue
            try:
                if target.is_symlink():
                    target.unlink()
                elif target.is_dir():
                    shutil.rmtree(target)
                else:
                    continue
            except OSError as exc:
                actions.append(f"failed:prune:{checkout_label}:{cache_name}:{exc}")
            else:
                actions.append(f"pruned:{checkout_label}:{cache_name}")
    return actions


def prune_named_cache_dirs(
    repo_root: Path,
    entries: Sequence[WorktreeEntry],
    cache_names: Sequence[str],
    *,
    dry_run: bool,
    base_ref: str | None = None,
    now: datetime | None = None,
) -> list[str]:
    """Prune named regenerable cache directories across `repo_root` and safe worktrees."""
    if not cache_names:
        return []
    integration_ref = resolve_integration_ref(repo_root, base_ref)
    if dry_run:
        return _prune_named_cache_dirs_unlocked(
            repo_root,
            entries,
            cache_names,
            dry_run=True,
            integration_ref=integration_ref,
            now=now,
        )
    with _state_envelope._state_lock((repo_root / ".devtool").resolve()):
        return _prune_named_cache_dirs_unlocked(
            repo_root,
            entries,
            cache_names,
            dry_run=False,
            integration_ref=integration_ref,
            now=now,
        )


def _last_rust_build(target: Path) -> float:
    """The newest change of a folder that Cargo writes to when it builds, in seconds since the epoch."""
    newest = 0.0
    for pattern in ("*", "*/deps", "*/.fingerprint", "*/*/deps", "*/*/.fingerprint"):
        for folder in target.glob(pattern):
            if folder.is_dir():
                newest = max(newest, folder.lstat().st_mtime)
    return newest


def sweep_merged_rust_targets(
    repo_root: Path, *, keep: Path | None = None
) -> list[str]:
    """Delete the Cargo `target/` of merged, clean worktrees that nobody used for `QUIET_HOURS`; return their names.

    `integrate_branch.py land` does this for the branch that it lands and for its slots. This is the safety net for
    every other worktree. `keep` is a worktree that is being set up: without a commit of its own it counts as merged.
    """
    wt_dir = repo_root / ".worktrees"
    if wt_dir.is_symlink() or not wt_dir.is_dir():
        return []
    oldest_allowed = time.time() - _worktree_usage.QUIET_HOURS * 3600
    kept = keep.resolve() if keep is not None else None
    idle = [
        child
        for child in sorted(wt_dir.iterdir(), key=lambda p: p.name)
        if not child.is_symlink()
        and child.resolve() != kept
        and not (child / "target").is_symlink()
        and (child / "target" / "CACHEDIR.TAG").is_file()
        and _last_rust_build(child / "target") < oldest_allowed
    ]
    if not idle:
        return []
    integration_ref = resolve_integration_ref(repo_root)
    removed: list[str] = []
    with _state_envelope._state_lock((repo_root / ".devtool").resolve()):
        registered = _load_registered_worktrees(repo_root)
        for child in idle:
            target = child / "target"
            if not _worktree_storage._is_untracked_and_gitignored(child, "target"):
                continue
            if _worktree_storage.probe_active_writer_lock(target):
                continue
            # The question about users comes last in the classification; nothing runs between it and the removal.
            entry = classify_entry(
                repo_root,
                child,
                registered=registered,
                integration_ref=integration_ref,
            )
            if entry.bucket != "MERGED_CLEAN":
                continue
            shutil.rmtree(target)
            removed.append(child.name)
    return removed


def _apply_removals_unlocked(
    repo_root: Path,
    entries: Sequence[WorktreeEntry],
    *,
    integration_ref: str,
) -> None:
    for entry in entries:
        if entry.bucket not in ("GHOST_UNREGISTERED", "MERGED_CLEAN"):
            continue

        if not _reclassify_matches(repo_root, entry, integration_ref=integration_ref):
            entry.actions.append("skipped:changed_since_classification")
            continue

        if entry.bucket == "GHOST_UNREGISTERED":
            try:
                shutil.rmtree(entry.path)
            except OSError as exc:
                entry.actions.append(f"failed:remove:{exc}")
            else:
                entry.actions.append("removed")
            continue

        if entry.reason == "stale_dead_pid_review_worktree":
            if _worktree_usage.remove_review_copy(
                entry.path, lambda *args: _run_git(repo_root, *args)
            ):
                entry.actions.append("removed")
            else:
                entry.actions.append("failed:remove:still_there")
            continue

        if entry.reason == "merged_ide_title_noise":
            if not _worktree_storage.restore_ide_title_noise(entry.path):
                entry.actions.append("failed:restore_ide_title_noise")
                continue
            # The restore runs git, so the question about users is asked again right before the removal.
            if _worktree_usage.in_use(entry.path) is not None:
                entry.actions.append("skipped:changed_since_classification")
                continue

        rm_proc = _run_git(repo_root, "worktree", "remove", str(entry.path))
        if rm_proc is None or rm_proc.returncode != 0:
            detail = (
                rm_proc.stderr.strip()
                or rm_proc.stdout.strip()
                or f"exit_{rm_proc.returncode}"
                if rm_proc is not None
                else "git_error"
            )
            entry.actions.append(f"failed:worktree_remove:{detail}")
            continue
        entry.actions.append("removed")

        if entry.branch and SLOT_BRANCH_RE.search(entry.branch):
            anc = _run_git(
                repo_root,
                "merge-base",
                "--is-ancestor",
                f"refs/heads/{entry.branch}",
                integration_ref,
            )
            if anc is not None and anc.returncode == 0:
                br_proc = _run_git(repo_root, "branch", "-D", entry.branch)
                if br_proc is not None and br_proc.returncode == 0:
                    entry.actions.append(f"branch_deleted:{entry.branch}")
                else:
                    detail = (
                        br_proc.stderr.strip()
                        or br_proc.stdout.strip()
                        or f"exit_{br_proc.returncode}"
                        if br_proc is not None
                        else "git_error"
                    )
                    entry.actions.append(
                        f"failed:branch_delete:{entry.branch}:{detail}"
                    )
            else:
                entry.actions.append(f"skipped:branch_not_merged:{entry.branch}")

    _run_git(repo_root, "worktree", "prune")


def apply_removals(
    repo_root: Path,
    entries: Sequence[WorktreeEntry],
    *,
    dry_run: bool,
    base_ref: str | None = None,
) -> None:
    """Remove `GHOST_UNREGISTERED` and `MERGED_CLEAN` worktrees (revalidated under lock)."""
    if dry_run:
        for entry in entries:
            if entry.bucket in ("GHOST_UNREGISTERED", "MERGED_CLEAN"):
                entry.actions.append("would_remove")
        return

    integration_ref = resolve_integration_ref(repo_root, base_ref)
    with _state_envelope._state_lock((repo_root / ".devtool").resolve()):
        _apply_removals_unlocked(repo_root, entries, integration_ref=integration_ref)


def discover_repos(workspace_root: Path) -> list[Path]:
    """Return sorted immediate child git checkouts under `workspace_root` holding `.worktrees/`."""
    if workspace_root.is_symlink() or not workspace_root.is_dir():
        return []
    try:
        children = sorted(workspace_root.iterdir(), key=lambda p: p.name)
    except OSError:
        return []
    repos: list[Path] = []
    for child in children:
        if child.is_symlink() or not child.is_dir():
            continue
        git_entry = child / ".git"
        wt_dir = child / ".worktrees"
        if (
            (git_entry.exists() or git_entry.is_symlink())
            and not wt_dir.is_symlink()
            and wt_dir.is_dir()
        ):
            repos.append(child.resolve())
    return repos


def _format_size(logical_bytes: int | None) -> str:
    if logical_bytes is None:
        return "-"
    gib = logical_bytes / float(1024**3)
    if gib >= 1.0:
        return f"{gib:.2f} GiB"
    mib = logical_bytes / float(1024**2)
    if mib >= 1.0:
        return f"{mib:.1f} MiB"
    kib = logical_bytes / 1024.0
    if kib >= 1.0:
        return f"{kib:.1f} KiB"
    return f"{logical_bytes} B"


def _serialize_entry(entry: WorktreeEntry) -> dict[str, Any]:
    return {
        "name": entry.name,
        "path": str(entry.path),
        "bucket": entry.bucket,
        "reason": entry.reason,
        "registered": entry.registered,
        "branch": entry.branch,
        "logical_bytes": entry.logical_bytes,
        "actions": list(entry.actions),
    }


def _print_text_report(mode: str, repo_reports: Sequence[dict[str, Any]]) -> None:
    print(f"worktree-gc mode={mode} repos={len(repo_reports)}")
    for rep in repo_reports:
        print(f"repo: {rep['repo_root']} (base={rep['integration_ref']})")
        for entry in rep["entries"]:
            size_str = _format_size(entry["logical_bytes"])
            suffix = (
                f" actions={','.join(entry['actions'])}" if entry["actions"] else ""
            )
            print(
                f"  {entry['bucket']} {entry['name']} {entry['reason']} {size_str}{suffix}"
            )
        for dd in rep.get("orphaned_derived_data", ()):
            size_str = _format_size(dd.get("logical_bytes"))
            print(
                f"  DERIVED_DATA {dd['name']} {dd['action']} {size_str} "
                f"({dd['workspace_path']})"
            )
        named = rep.get("named_cache_actions", ())
        if named:
            print(f"  named caches: {', '.join(named)}")
        before_gb = rep["free_bytes_before"] / float(1024**3)
        after_gb = rep["free_bytes_after"] / float(1024**3)
        reclaimed = int(rep.get("reclaimed_bytes", 0))
        reclaimed_str = _format_size(reclaimed)
        print(
            f"  free space: before={before_gb:.2f} GiB ({rep['free_bytes_before']} B), "
            f"after={after_gb:.2f} GiB ({rep['free_bytes_after']} B), "
            f"reclaimed={reclaimed_str} ({reclaimed} B)"
        )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="worktree-gc",
        description="Inspect and safely reclaim git worktrees and regenerable caches.",
    )
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument(
        "--repo-root",
        default=None,
        help="Target repository root (default: main checkout of current directory).",
    )
    scope.add_argument(
        "--all-repos",
        action="store_true",
        help="Scan all sibling git repositories with `.worktrees/` under --workspace-root.",
    )
    parser.add_argument(
        "--workspace-root",
        default=None,
        help="Workspace directory containing sibling repositories for --all-repos.",
    )
    parser.add_argument(
        "--base",
        default=None,
        help="Integration ref override (default: develop > main > master > HEAD).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report actions without mutating the filesystem or git state.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Remove GHOST_UNREGISTERED and MERGED_CLEAN worktrees (plus merged slot branches).",
    )
    parser.add_argument(
        "--prune-caches",
        action="store_true",
        help="Prune regenerable caches inside INACTIVE_UNMERGED worktrees.",
    )
    parser.add_argument(
        "--prune-cache-dir",
        action="append",
        default=[],
        dest="prune_cache_dirs",
        metavar="NAME",
        help=(
            "Repeatable regenerable cache directory name (e.g. target, .dart_tool) "
            "to prune across the primary checkout and idle/inactive worktrees."
        ),
    )
    parser.add_argument(
        "--sweep-merged-targets",
        default=None,
        metavar="KEEP",
        help=(
            "Only delete the Cargo target/ of merged, clean worktrees unused for 6 hours, except in the worktree "
            "KEEP, and print their names. The setup of a new worktree runs this."
        ),
    )
    parser.add_argument(
        "--quiet-hours",
        type=float,
        default=_worktree_usage.QUIET_HOURS,
        metavar="N",
        help=(
            "A worktree whose HEAD moved less than N hours ago counts as in use "
            "(default: 6; 0 turns the quiet period off)."
        ),
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit structured JSON output.",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    platform: str | None = None,
    derived_data_root: Path | None = None,
) -> int:
    """CLI entrypoint for `d3nexus worktree-gc`."""
    parser = _build_parser()
    ns = parser.parse_args(list(argv) if argv is not None else None)

    if ns.sweep_merged_targets is not None:
        repo = _resolve_main_checkout(Path(ns.repo_root or "."))
        keep = Path(ns.sweep_merged_targets)
        print(
            f"MERGED_TARGETS_REMOVED={','.join(sweep_merged_rust_targets(repo, keep=keep))}"
        )
        return 0

    prune_cache_dirs, validation_err = _validate_prune_cache_dirs(ns.prune_cache_dirs)
    if validation_err is not None:
        print(validation_err, file=sys.stderr)
        return 2

    is_dry_run = bool(ns.dry_run or (not ns.apply and not ns.prune_caches))
    if is_dry_run:
        mode = "dry-run"
    elif ns.apply and ns.prune_caches:
        mode = "apply+prune-caches"
    elif ns.apply:
        mode = "apply"
    else:
        mode = "prune-caches"

    eff_platform = platform if platform is not None else sys.platform
    eff_dd_root: Path | None = derived_data_root
    if eff_dd_root is None and eff_platform == "darwin":
        env_dd = (os.environ.get("D3NEXUS_XCODE_DERIVED_DATA_DIR") or "").strip()
        if env_dd:
            eff_dd_root = Path(env_dd).expanduser()

    if ns.all_repos:
        ws_root = (
            Path(ns.workspace_root).resolve()
            if ns.workspace_root
            else _resolve_main_checkout(Path.cwd()).parent
        )
        repos = discover_repos(ws_root)
    else:
        target = Path(ns.repo_root) if ns.repo_root else Path.cwd()
        if not target.is_dir():
            print(
                f"worktree-gc: --repo-root is not a directory: {target}",
                file=sys.stderr,
            )
            return 2
        repos = [_resolve_main_checkout(target)]

    repo_reports: list[dict[str, Any]] = []
    any_failed = False
    dd_dry_run = not (not is_dry_run and ns.apply and ns.prune_caches)

    for repo in repos:
        free_before = int(shutil.disk_usage(repo).free)
        integration_ref = resolve_integration_ref(repo, ns.base)
        entries = classify_worktrees(
            repo, base_ref=ns.base, with_sizes=True, quiet_hours=ns.quiet_hours
        )
        named_actions: list[str] = []
        dd_entries: list[_worktree_storage.DerivedDataReclaimEntry] = []

        if is_dry_run:
            if ns.apply:
                apply_removals(repo, entries, dry_run=True, base_ref=ns.base)
            if prune_cache_dirs:
                named_actions = prune_named_cache_dirs(
                    repo,
                    entries,
                    prune_cache_dirs,
                    dry_run=True,
                    base_ref=ns.base,
                )
            if ns.prune_caches:
                for entry in entries:
                    prune_caches(repo, entry, dry_run=True, base_ref=ns.base)
            dd_entries = _worktree_storage.reap_orphaned_xcode_derived_data(
                repo,
                dry_run=True,
                derived_data_root=eff_dd_root,
                platform=eff_platform,
            )
        else:
            with _state_envelope._state_lock((repo / ".devtool").resolve()):
                if ns.apply:
                    apply_removals(repo, entries, dry_run=False, base_ref=ns.base)
                if prune_cache_dirs:
                    named_actions = prune_named_cache_dirs(
                        repo,
                        entries,
                        prune_cache_dirs,
                        dry_run=False,
                        base_ref=ns.base,
                    )
                if ns.prune_caches:
                    for entry in entries:
                        prune_caches(repo, entry, dry_run=False, base_ref=ns.base)
                dd_entries = _worktree_storage.reap_orphaned_xcode_derived_data(
                    repo,
                    dry_run=dd_dry_run,
                    derived_data_root=eff_dd_root,
                    platform=eff_platform,
                )
                wt_dir = repo / ".worktrees"
                if not wt_dir.is_symlink():
                    _worktree_storage.ensure_worktrees_spotlight_noindex(wt_dir)

        free_after = int(shutil.disk_usage(repo).free)
        reclaimed_bytes = max(0, free_after - free_before)
        serialized_entries = [_serialize_entry(e) for e in entries]
        serialized_dd = [asdict(e) for e in dd_entries]
        for item in serialized_entries:
            if any(act.startswith("failed:") for act in item["actions"]):
                any_failed = True
        if any(act.startswith("failed:") for act in named_actions):
            any_failed = True
        if any(e.action == "remove_failed" for e in dd_entries):
            any_failed = True

        repo_reports.append(
            {
                "repo_root": str(repo),
                "integration_ref": integration_ref,
                "free_bytes_before": free_before,
                "free_bytes_after": free_after,
                "reclaimed_bytes": reclaimed_bytes,
                "entries": serialized_entries,
                "orphaned_derived_data": serialized_dd,
                "named_cache_actions": named_actions,
            }
        )

    if ns.json_output:
        print(json.dumps({"mode": mode, "repos": repo_reports}, indent=2))
    else:
        _print_text_report(mode, repo_reports)

    return 1 if any_failed else 0


if __name__ == "__main__":
    sys.exit(main())
