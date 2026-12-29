#!/usr/bin/env python3
"""Manage 2-Slot Ephemeral Worker Pool for Parallel Task Execution.

Provides isolated ephemeral git worktrees for sub-agents executing independent
Kanban tasks in parallel within the same topological layer, while sharing build
caches and gitignored workspace configs via PoolWorkspaceStrategy (symlink +
APFS/copytree COW mounts) and running suffix-scoped Tier 1 triage via
TriageSurfaceRegistry.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterator, Mapping, Sequence
import contextlib
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

REPO_ROOT = Path(__file__).resolve().parents[4]
KIT_SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(KIT_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(KIT_SCRIPTS_DIR))

from _stack_lifecycle_registry import (  # noqa: E402
    DEFAULT_SYMLINK_MOUNTS,
    TIER1_TRIGGER_ORDER,
    PoolWorkspaceStrategy,
    TriageSurfaceRegistry,
    _strip_command_wrappers,
)
import _slot_snapshot as _ss  # noqa: E402
import _worker_records as _wr  # noqa: E402
import _worktree_storage as _ws  # noqa: E402
import _worktree_usage as _wu  # noqa: E402

_STATE_ENVELOPE: Any | None = None
try:
    import _state_envelope as _imported_state_envelope  # noqa: E402

    _STATE_ENVELOPE = _imported_state_envelope
except ImportError:
    _STATE_ENVELOPE = None

_PERSONA_CONFIG: Any | None = None
try:
    import persona_config as _imported_persona_config  # noqa: E402

    _PERSONA_CONFIG = _imported_persona_config
except ImportError:
    _PERSONA_CONFIG = None

CACHE_DIR_CANDIDATES: list[str] = list(DEFAULT_SYMLINK_MOUNTS)

SLOT_SYNC_STATUSES = ("working", "review", "idle", "failed")
VALID_SLOT_STATUSES = SLOT_SYNC_STATUSES
ACTIVE_SLOT_STATUSES = frozenset(("working", "review"))
RESETTABLE_SLOT_STATUSES = frozenset(("idle", "working", "review", "initializing"))
HARD_CAP_EXIT_CODE: int = 2
NON_TEST_DIFF_LINE_CAP: int = 30
FINALIZE_MODES = ("pass1-approved", "tier2-short-circuit", "pass2-complete")
TIER2_RISK_LEVELS = ("LOW", "MEDIUM", "HIGH")
OBSERVATION_DISPOSITIONS = ("FIX_NOW", "DEFER", "DISMISS")
_FAIL_OPEN_OBS_RE = re.compile(
    r"\b(?:fail[- ]open|skipped\s+verification|unverified\s+fallback|silent(?:ly)?\s+(?:pass|skips?))\b",
    re.IGNORECASE,
)

_FALLBACK_LOCK_GUARD = threading.Lock()
_FALLBACK_INPROC_LOCKS: dict[Path, threading.RLock] = {}
_FALLBACK_ACTIVE_FLOCKS: dict[Path, tuple[int, Any]] = {}

_COVERS_LINE_RE = re.compile(r"^\s*(?:[-*]\s+)?\**Covers\**\s*:\**\s*(.*)$")
_ID_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9-])[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*-[0-9]+(?![A-Za-z0-9])"
)


class HardCapExceededError(RuntimeError):
    """Raised when slot synchronization violates review/fix caps or preconditions."""

    def __init__(self, message: str, code: str | None = None) -> None:
        if code is None:
            prefix, _, _ = message.partition(":")
            code = prefix.strip() or "HARD_CAP_EXCEEDED"
        self.code = code
        super().__init__(message)


class PoolError(RuntimeError):
    """Raised when worker pool invariants, slug authority, merge, or observation checks fail."""

    def __init__(self, message: str, code: str | None = None) -> None:
        if code is None:
            prefix, _, _ = message.partition(":")
            code = prefix.strip() or "POOL_ERROR"
        self.code = code
        super().__init__(message)


def _collect_other_active_tasks(
    existing_slots: dict[str, dict[str, Any]],
    slot: int,
    slot_key: str,
) -> set[str]:
    """Collect active task IDs held by sibling slots in working or review state."""
    excluded_keys = {slot_key, str(slot)}
    return {
        str(info["task_id"])
        for key, info in existing_slots.items()
        if key not in excluded_keys
        and isinstance(info, dict)
        and str(info.get("status") or "").strip().lower() in ACTIVE_SLOT_STATUSES
        and info.get("task_id")
    }


def resolve_repo_root(path: Path) -> Path:
    """Resolve the primary git repository root from any checkout or linked worktree."""
    if path.is_dir():
        res = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=path,
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0:
            raw_common = res.stdout.strip()
            if raw_common:
                common_path = Path(raw_common)
                if not common_path.is_absolute():
                    common_path = path / common_path
                repo_dir = common_path.resolve().parent
                if path.resolve() == repo_dir:
                    return path
                if (
                    path.parent.name == ".worktrees"
                    and path.parent.parent.resolve() == repo_dir
                ):
                    return path.parent.parent
                return repo_dir

    if path.parent.name == ".worktrees":
        return path.parent.parent
    return path


def resolve_pool_roots(start_path: Path, epic_dir: str) -> tuple[Path, Path]:
    """Return (primary_repo_root, epic_worktree_root) without nesting .worktrees."""
    repo_root = resolve_repo_root(start_path)
    default_wt = repo_root / ".worktrees" / epic_dir
    if default_wt.is_dir():
        return repo_root, default_wt
    if start_path.resolve() != repo_root.resolve() and start_path.is_dir():
        return repo_root, start_path
    return repo_root, default_wt


def get_slot_path(root: Path, epic_dir: str, slot: int) -> Path:
    """Return the worktree filesystem path for a pool slot under primary repo root."""
    repo_root = resolve_repo_root(root)
    return repo_root / ".worktrees" / f"{epic_dir}-slot-{slot}"


def get_slot_branch(epic_slug: str, slot: int) -> str:
    """Return the git branch name for a pool slot."""
    return f"epic/{epic_slug}-slot-{slot}"


prune_duplicate_rust_test_binaries = _ws.prune_duplicate_rust_test_binaries


def link_shared_caches(main_wt: Path, slot_wt: Path) -> list[str]:
    """Materialize symlink caches and APFS/copytree COW mounts from main worktree to slot."""
    if not main_wt.is_dir() or not slot_wt.is_dir():
        return []
    preexisting_dart_tools = {
        rel
        for pkg in _ws._dart_package_dirs(main_wt)
        for rel in (f"{pkg}/.dart_tool" if pkg else ".dart_tool",)
        if (slot_wt / rel).exists() and not (slot_wt / rel).is_symlink()
    }
    materialized = PoolWorkspaceStrategy.materialize_mounts(main_wt, slot_wt)
    cow_mounts = materialized.get("cow_copy") or []
    for rel in cow_mounts:
        if rel == "target" or rel.endswith("/target"):
            prune_duplicate_rust_test_binaries(slot_wt / rel / "debug" / "deps")
        elif (
            rel == ".dart_tool" or rel.endswith("/.dart_tool")
        ) and rel not in preexisting_dart_tools:
            _ws.relink_dart_tool_paths(slot_wt / rel, main_wt, slot_wt)
    if os.environ.get("D3NEXUS_MTIME_MIRROR") != "0":
        if cow_mounts:
            _ws.mirror_source_mtimes(main_wt, slot_wt)
        if (slot_wt / "pubspec.yaml").is_file():
            _ws.normalize_dart_pub_mtimes(slot_wt)
    if os.environ.get("D3NEXUS_CODEGEN_SEED") != "0":
        _ws.seed_codegen_outputs(main_wt, slot_wt, replace_existing=True)
    return sorted({*materialized.get("symlink", ()), *cow_mounts})


def _resolve_main_wt_for_slot(
    slot_path: Path, epic_dir: str, main_wt: Path | None = None
) -> Path:
    """Resolve the main epic worktree (or repo root) associated with a slot worktree."""
    if main_wt is not None and main_wt.is_dir():
        return main_wt
    repo_root, default_wt = resolve_pool_roots(slot_path, epic_dir)
    if default_wt.is_dir():
        return default_wt
    return repo_root if repo_root.is_dir() else slot_path


def _is_tracked_in_head(repo_dir: Path, rel_path: str) -> bool:
    res = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", "HEAD", "--", rel_path],
        cwd=repo_dir,
        capture_output=True,
        text=True,
        check=False,
    )
    return res.returncode == 0 and bool(res.stdout.strip())


def _get_excluded_mounts(main_wt: Path, slot_path: Path) -> list[str]:
    """Return active materialized mount exclusions for slot_path (never tracked files)."""
    excluded = set(PoolWorkspaceStrategy.get_excluded_relpaths(main_wt, slot_path))
    if (
        main_wt.is_dir()
        and slot_path.is_dir()
        and main_wt.resolve() != slot_path.resolve()
    ):
        for rel in PoolWorkspaceStrategy.get_excluded_relpaths(main_wt, main_wt):
            candidate = slot_path / rel
            if (
                candidate.exists() or candidate.is_symlink()
            ) and not _is_tracked_in_head(slot_path, rel):
                excluded.add(rel)
    return sorted(excluded)


def _safe_epic_slug(epic_slug: str, repo_root: Path | None = None) -> str:
    if _STATE_ENVELOPE is not None:
        if repo_root is not None and hasattr(
            _STATE_ENVELOPE, "resolve_epic_envelope_slug"
        ):
            return str(_STATE_ENVELOPE.resolve_epic_envelope_slug(repo_root, epic_slug))
        return str(_STATE_ENVELOPE._sanitize_epic_slug(epic_slug))
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", epic_slug.strip()).strip("-.")
    return cleaned or "general"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _heartbeat_path(repo_root: Path, epic_slug: str) -> Path:
    return (
        repo_root
        / ".devtool"
        / "state"
        / f"{_safe_epic_slug(epic_slug, repo_root)}.heartbeat.json"
    )


@contextlib.contextmanager
def _devtool_memory_lock(repo_root: Path) -> Iterator[None]:
    """Acquire a reentrant thread+process exclusive flock on `<repo_root>/.devtool/.memory.lock`."""
    devtool_dir = repo_root / ".devtool"
    devtool_dir.mkdir(parents=True, exist_ok=True)
    lock_file = (devtool_dir / ".memory.lock").resolve()
    with _FALLBACK_LOCK_GUARD:
        rlock = _FALLBACK_INPROC_LOCKS.setdefault(lock_file, threading.RLock())
    rlock.acquire()
    try:
        active = _FALLBACK_ACTIVE_FLOCKS.get(lock_file)
        if active is None:
            handle = lock_file.open("a+", encoding="utf-8")
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            except BaseException:
                with contextlib.suppress(OSError):
                    handle.close()
                raise
            _FALLBACK_ACTIVE_FLOCKS[lock_file] = (1, handle)
        else:
            depth, handle = active
            _FALLBACK_ACTIVE_FLOCKS[lock_file] = (depth + 1, handle)
        try:
            yield
        finally:
            cur_depth, cur_handle = _FALLBACK_ACTIVE_FLOCKS[lock_file]
            if cur_depth > 1:
                _FALLBACK_ACTIVE_FLOCKS[lock_file] = (cur_depth - 1, cur_handle)
            else:
                _FALLBACK_ACTIVE_FLOCKS.pop(lock_file, None)
                with contextlib.suppress(OSError):
                    fcntl.flock(cur_handle.fileno(), fcntl.LOCK_UN)
                with contextlib.suppress(OSError):
                    cur_handle.close()
    finally:
        rlock.release()


@contextlib.contextmanager
def _pool_state_lock(repo_root: Path) -> Iterator[None]:
    if _STATE_ENVELOPE is not None:
        with _STATE_ENVELOPE._state_lock((repo_root / ".devtool").resolve()):
            yield
        return
    with _devtool_memory_lock(repo_root):
        yield


def _read_json_file_safe(path: Path) -> dict[str, Any]:
    try:
        if not path.is_file():
            return {}
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return {}
        parsed = json.loads(raw)
        return dict(parsed) if isinstance(parsed, dict) else {}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}


def _atomic_write_json_file(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(dict(payload), indent=2, ensure_ascii=False) + "\n"
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            with contextlib.suppress(OSError):
                tmp_path.unlink()


def _active_tasks_from_heartbeat(
    repo_root: Path, epic_slug: str
) -> dict[str, dict[str, Any]]:
    if _STATE_ENVELOPE is not None and hasattr(_STATE_ENVELOPE, "read_epic_heartbeat"):
        data = _STATE_ENVELOPE.read_epic_heartbeat(repo_root, epic_slug)
        primary_data = _read_json_file_safe(_heartbeat_path(repo_root, epic_slug))
        if (
            primary_data
            and isinstance(primary_data.get("slots"), dict)
            and int(primary_data.get("generation") or 0)
            >= int((data.get("generation") if isinstance(data, dict) else 0) or 0)
        ):
            merged_slots = (
                dict(data["slots"])
                if isinstance(data, dict) and isinstance(data.get("slots"), dict)
                else {}
            )
            merged_slots.update(primary_data["slots"])
            return merged_slots
    elif _STATE_ENVELOPE is None:
        data = _read_json_file_safe(_heartbeat_path(repo_root, epic_slug))
    else:
        fallback: dict[str, Any] = {}
        data = _STATE_ENVELOPE.read_json_safe(
            _heartbeat_path(repo_root, epic_slug), fallback
        )
    slots = data.get("slots") if isinstance(data, dict) else None
    return dict(slots) if isinstance(slots, dict) else {}


def _sanitize_path_component(value: str, fallback: str = "unknown") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", value.strip()).strip("-.")
    return cleaned or fallback


def _pool_review_state_path(repo_root: Path, epic_slug: str, task_id: str) -> Path:
    """Return the git-clean-exempt Pass 1 observations finalization journal path."""
    return (
        repo_root
        / ".devtool"
        / "state"
        / "pool_review_state"
        / _sanitize_path_component(epic_slug, "general")
        / f"{_sanitize_path_component(task_id, 'task')}.json"
    )


def _write_pool_review_state_journal(
    repo_root: Path,
    epic_slug: str,
    task_id: str,
    pass1_observations: Sequence[Any],
    *,
    slot: int | None = None,
) -> Path:
    target = _pool_review_state_path(repo_root, epic_slug, task_id)
    payload: dict[str, Any] = {
        "task_id": task_id,
        "epic_slug": epic_slug,
        "slot": slot,
        "pass1_observations": [
            dict(item) if isinstance(item, Mapping) else item
            for item in pass1_observations
        ],
        "updated_at": _utc_now_iso(),
    }
    _atomic_write_json_file(target, payload)
    return target


def _read_pool_review_state_journal(
    repo_root: Path,
    epic_slug: str,
    task_ids: Sequence[str],
) -> tuple[list[Any], Path | None]:
    for tid in dict.fromkeys(t.strip() for t in task_ids if t and t.strip()):
        cand = _pool_review_state_path(repo_root, epic_slug, tid)
        data = _read_json_file_safe(cand)
        raw_obs = data.get("pass1_observations")
        if isinstance(raw_obs, list):
            return [
                dict(item) if isinstance(item, Mapping) else item for item in raw_obs
            ], cand
    return [], None


def _unlink_pool_review_state_journal(
    repo_root: Path,
    epic_slug: str,
    task_ids: Sequence[str],
) -> None:
    for tid in dict.fromkeys(t.strip() for t in task_ids if t and t.strip()):
        cand = _pool_review_state_path(repo_root, epic_slug, tid)
        if cand.exists() or cand.is_symlink():
            with contextlib.suppress(OSError):
                cand.unlink()


def _review_state_relpath(epic_dir: str, task_id: str) -> Path:
    return (
        Path(".devtool")
        / "epic"
        / epic_dir
        / "evidence"
        / "pool"
        / f"{task_id}.review_state.json"
    )


def _write_durable_task_review_state(
    slot_path: Path,
    epic_dir: str,
    slot: int,
    task_id: str,
    counters: Mapping[str, Any],
) -> Path:
    target = slot_path / _review_state_relpath(epic_dir, task_id)
    raw_blockers = counters.get("pass1_blockers")
    raw_observations = counters.get("pass1_observations")
    raw_triage = counters.get("last_triage")
    if raw_triage is None:
        raw_triage = counters.get("triage_fix")
    payload: dict[str, Any] = {
        "slot": slot,
        "task_id": task_id,
        "pass1_tree_sha": counters.get("pass1_tree_sha"),
        "pass1_head_sha": counters.get("pass1_head_sha"),
        "pass1_blockers": [dict(b) for b in raw_blockers if isinstance(b, Mapping)]
        if isinstance(raw_blockers, list)
        else [],
        "pass1_observations": [
            dict(o) if isinstance(o, Mapping) else o for o in raw_observations
        ]
        if isinstance(raw_observations, list)
        else [],
        "review_passes_used": int(counters.get("review_passes_used") or 0),
        "fix_passes_used": int(counters.get("fix_passes_used") or 0),
        "triage_fix": dict(raw_triage) if isinstance(raw_triage, Mapping) else None,
        "updated_at": _utc_now_iso(),
    }
    _atomic_write_json_file(target, payload)
    return target


def _read_durable_task_review_state(
    slot_path: Path,
    main_wt: Path,
    repo_root: Path,
    epic_dir: str,
    slot: int,
    task_id: str | None,
) -> dict[str, Any]:
    roots = list(dict.fromkeys([slot_path, main_wt, repo_root]))
    if task_id:
        rel = _review_state_relpath(epic_dir, task_id)
        for base in roots:
            cand = base / rel
            data = _read_json_file_safe(cand)
            if data:
                return data
        return {}

    pool_ev_rel = Path(".devtool") / "epic" / epic_dir / "evidence" / "pool"
    for base in roots:
        pool_dir = base / pool_ev_rel
        if not pool_dir.is_dir():
            continue
        matches: list[dict[str, Any]] = []
        for cand in sorted(pool_dir.glob("*.review_state.json")):
            data = _read_json_file_safe(cand)
            if data and int(data.get("slot") or 0) == slot:
                matches.append(data)
        if len(matches) == 1:
            return matches[0]
    return {}


def _restore_counters_from_durable(
    counters: dict[str, Any], durable: Mapping[str, Any]
) -> bool:
    if not durable:
        return False
    restored = False
    dur_tree = durable.get("pass1_tree_sha")
    if not counters.get("pass1_tree_sha") and isinstance(dur_tree, str) and dur_tree:
        counters["pass1_tree_sha"] = dur_tree
        restored = True
    dur_head = durable.get("pass1_head_sha")
    if not counters.get("pass1_head_sha") and isinstance(dur_head, str) and dur_head:
        counters["pass1_head_sha"] = dur_head
        restored = True
    dur_blockers = durable.get("pass1_blockers")
    if (
        not counters.get("pass1_blockers")
        and isinstance(dur_blockers, list)
        and dur_blockers
    ):
        counters["pass1_blockers"] = [
            dict(b) for b in dur_blockers if isinstance(b, Mapping)
        ]
        restored = True
    dur_obs = durable.get("pass1_observations")
    if not counters.get("pass1_observations") and isinstance(dur_obs, list) and dur_obs:
        counters["pass1_observations"] = [
            dict(o) if isinstance(o, Mapping) else o for o in dur_obs
        ]
        restored = True
    dur_rev = int(durable.get("review_passes_used") or 0)
    if int(counters.get("review_passes_used") or 0) < dur_rev:
        counters["review_passes_used"] = dur_rev
        restored = True
    dur_fix = int(durable.get("fix_passes_used") or 0)
    if int(counters.get("fix_passes_used") or 0) < dur_fix:
        counters["fix_passes_used"] = dur_fix
        restored = True
    dur_triage = durable.get("triage_fix") or durable.get("last_triage")
    if counters.get("last_triage") is None and isinstance(dur_triage, Mapping):
        counters["last_triage"] = dict(dur_triage)
        restored = True
    return restored


def _emit_pool_heartbeat(
    root: Path,
    repo_root: Path,
    epic_slug: str,
    **kwargs: Any,
) -> None:
    clear_pending = bool(kwargs.pop("clear_pending", False))
    if _STATE_ENVELOPE is not None:
        extra_dirs = _STATE_ENVELOPE.resolve_shared_devtool_dirs(root)
        _STATE_ENVELOPE.update_epic_heartbeat(
            repo_root,
            epic_slug,
            extra_devtool_dirs=extra_dirs,
            **kwargs,
        )
        if clear_pending:
            _STATE_ENVELOPE.clear_pending_decision(
                repo_root,
                epic_slug,
                extra_devtool_dirs=extra_dirs,
            )
        return

    with _devtool_memory_lock(repo_root):
        hb_path = _heartbeat_path(repo_root, epic_slug)
        state = _read_json_file_safe(hb_path)
        if not state:
            state = {
                "schema_version": 1,
                "generation": 0,
                "epic_slug": epic_slug,
                "stage": "",
                "sub_step": "",
                "sub_step_detail": "",
                "review_state": None,
                "active_wave": None,
                "active_tasks": [],
                "slots": {},
                "last_event": "",
                "events": [],
                "updated_at": _utc_now_iso(),
            }
        state["epic_slug"] = epic_slug
        state["generation"] = int(state.get("generation") or 0) + 1
        state["updated_at"] = _utc_now_iso()
        if kwargs.get("active_wave") is not None:
            state["active_wave"] = kwargs["active_wave"]
        if kwargs.get("active_tasks") is not None:
            state["active_tasks"] = list(kwargs["active_tasks"])
        if kwargs.get("last_event") is not None:
            state["last_event"] = kwargs["last_event"]

        raw_slots = state.get("slots")
        slots: dict[str, Any] = dict(raw_slots) if isinstance(raw_slots, dict) else {}
        slot_updates = kwargs.get("slot_updates")
        if isinstance(slot_updates, Mapping):
            for k, v in slot_updates.items():
                if v is None:
                    slots.pop(str(k), None)
                else:
                    slots[str(k)] = dict(v)
        remove_slots = kwargs.get("remove_slots")
        if remove_slots:
            for k in remove_slots:
                slots.pop(str(k), None)
        state["slots"] = slots

        _atomic_write_json_file(hb_path, state)
        if (
            root.resolve() != repo_root.resolve()
            and (root / ".devtool").is_dir()
            and not (
                root.parent.name == ".worktrees" and re.search(r"-slot-\d+$", root.name)
            )
        ):
            _atomic_write_json_file(_heartbeat_path(root, epic_slug), state)


def _default_slot_counters() -> dict[str, Any]:
    return {
        "review_passes_used": 0,
        "fix_passes_used": 0,
        "pass1_tree_sha": None,
        "pass1_head_sha": None,
        "pass1_blockers": [],
        "pass1_observations": [],
        "last_triage": None,
        "preserved_failed": False,
    }


def _carry_forward_slot_counters(prev_entry: Mapping[str, Any]) -> dict[str, Any]:
    raw_blockers = prev_entry.get("pass1_blockers")
    raw_observations = prev_entry.get("pass1_observations")
    raw_triage = prev_entry.get("last_triage")
    raw_tree = prev_entry.get("pass1_tree_sha")
    raw_head = prev_entry.get("pass1_head_sha")
    return {
        "review_passes_used": int(prev_entry.get("review_passes_used") or 0),
        "fix_passes_used": int(prev_entry.get("fix_passes_used") or 0),
        "pass1_tree_sha": str(raw_tree) if raw_tree else None,
        "pass1_head_sha": str(raw_head) if raw_head else None,
        "pass1_blockers": [dict(b) for b in raw_blockers if isinstance(b, Mapping)]
        if isinstance(raw_blockers, list)
        else [],
        "pass1_observations": [
            dict(o) if isinstance(o, Mapping) else o for o in raw_observations
        ]
        if isinstance(raw_observations, list)
        else [],
        "last_triage": dict(raw_triage) if isinstance(raw_triage, Mapping) else None,
        "preserved_failed": bool(prev_entry.get("preserved_failed", False)),
    }


def _resolve_task_review_limits(repo_root: Path) -> tuple[int, int]:
    if _PERSONA_CONFIG is not None and hasattr(
        _PERSONA_CONFIG, "resolve_task_review_limits"
    ):
        max_rev, max_fix = _PERSONA_CONFIG.resolve_task_review_limits(repo_root)
        return int(max_rev), int(max_fix)
    return 2, 1


def _git_head_sha(cwd: Path) -> str | None:
    res = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode == 0 and res.stdout.strip():
        return res.stdout.strip()
    return None


def _is_non_blocking_finding(item: Any) -> bool:
    if isinstance(item, Mapping):
        for key in ("severity", "type", "category", "tag", "summary"):
            if "NON_BLOCKING_OBSERVATION" in str(item.get(key) or "").upper():
                return True
        return False
    return "NON_BLOCKING_OBSERVATION" in str(item).upper()


def _normalize_blocker_entry(item: Any, index: int) -> dict[str, Any]:
    if isinstance(item, Mapping):
        entry = dict(item)
        entry.setdefault("id", f"BLK-{index}")
        entry.setdefault("category", "LEGACY_FINDING")
        if "summary" not in entry:
            entry["summary"] = str(item)
        return entry
    return {
        "id": f"BLK-{index}",
        "category": "LEGACY_FINDING",
        "summary": str(item),
    }


def normalize_task_review_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize Pass 1/Pass 2 task-reviewer JSON and enforce the Coercion Guard."""
    if not isinstance(payload, Mapping):
        return {
            "valid": False,
            "verdict": "UNPARSEABLE",
            "done_gate": "FAIL",
            "blockers": [],
            "observations": [],
            "coerced_from_non_blocking": False,
            "task_id": None,
            "pass": None,
            "head_sha": None,
        }

    raw_verdict = payload.get("verdict")
    verdict_token = raw_verdict.strip().upper() if isinstance(raw_verdict, str) else ""
    verdict_map = {
        "APPROVED": "APPROVED",
        "PASS": "APPROVED",
        "CHANGES_REQUESTED": "CHANGES_REQUESTED",
        "FAIL": "CHANGES_REQUESTED",
    }
    normalized_verdict = verdict_map.get(verdict_token)
    if normalized_verdict is None:
        return {
            "valid": False,
            "verdict": "UNPARSEABLE",
            "done_gate": str(payload.get("done_gate") or "FAIL").strip().upper(),
            "blockers": [],
            "observations": [],
            "coerced_from_non_blocking": False,
            "task_id": payload.get("task_id"),
            "pass": payload.get("pass"),
            "head_sha": payload.get("head_sha"),
        }

    raw_done_gate = payload.get("done_gate")
    done_gate = raw_done_gate.strip().upper() if isinstance(raw_done_gate, str) else ""

    raw_observations = payload.get("observations")
    observations: list[Any] = (
        list(raw_observations) if isinstance(raw_observations, list) else []
    )

    blockers_key_present = "blockers" in payload and payload.get("blockers") is not None
    raw_blockers = payload.get("blockers")
    blockers: list[dict[str, Any]] = []
    if blockers_key_present and isinstance(raw_blockers, list):
        blockers = [
            _normalize_blocker_entry(item, idx)
            for idx, item in enumerate(raw_blockers, start=1)
        ]
    elif not blockers_key_present:
        raw_findings = payload.get("findings")
        if isinstance(raw_findings, list) and raw_findings:
            blk_idx = 1
            for item in raw_findings:
                if _is_non_blocking_finding(item):
                    observations.append(item)
                else:
                    blockers.append(_normalize_blocker_entry(item, blk_idx))
                    blk_idx += 1

    coerced = False
    if done_gate == "FAIL":
        if not blockers:
            blockers = [
                {
                    "id": "BLK-GATE",
                    "category": "RUNTIME_SAFETY",
                    "summary": "done_gate reported FAIL",
                }
            ]
        normalized_verdict = "CHANGES_REQUESTED"
    elif normalized_verdict == "APPROVED" and blockers:
        normalized_verdict = "CHANGES_REQUESTED"
    elif (
        normalized_verdict == "CHANGES_REQUESTED"
        and not blockers
        and done_gate == "PASS"
    ):
        normalized_verdict = "APPROVED"
        coerced = True

    return {
        "valid": True,
        "verdict": normalized_verdict,
        "done_gate": done_gate,
        "blockers": blockers,
        "observations": observations,
        "coerced_from_non_blocking": coerced,
        "task_id": payload.get("task_id"),
        "pass": payload.get("pass"),
        "head_sha": payload.get("head_sha"),
    }


def capture_slot_tree_sha(
    slot_path: Path,
    epic_dir: str,
    *,
    main_wt: Path | None = None,
) -> str:
    """Snapshot the slot working tree using a temporary GIT_INDEX_FILE without mutating HEAD or index."""
    idx_res = subprocess.run(
        ["git", "rev-parse", "--git-path", "index"],
        cwd=slot_path,
        capture_output=True,
        text=True,
        check=True,
    )
    raw_index = idx_res.stdout.strip()
    real_index = Path(raw_index)
    if not real_index.is_absolute():
        real_index = slot_path / real_index

    resolved_main_wt = _resolve_main_wt_for_slot(slot_path, epic_dir, main_wt)
    excluded_mounts = _get_excluded_mounts(resolved_main_wt, slot_path)
    exclude_paths = [
        *excluded_mounts,
        f".devtool/epic/{epic_dir}/evidence",
        f".devtool/epic/{epic_dir}/review_audit_notes*",
    ]

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_index = Path(tmp_dir) / "index"
        if real_index.is_file():
            shutil.copy2(real_index, tmp_index)
        env = {**os.environ, "GIT_INDEX_FILE": str(tmp_index)}
        subprocess.run(
            ["git", "add", "-A"],
            cwd=slot_path,
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        subprocess.run(
            [
                "git",
                "rm",
                "-r",
                "-q",
                "--cached",
                "--ignore-unmatch",
                "--",
                *exclude_paths,
            ],
            cwd=slot_path,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        tree_res = subprocess.run(
            ["git", "write-tree"],
            cwd=slot_path,
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        return tree_res.stdout.strip()


# Largest patch attached to a reviewer prompt; agy keeps prompts of this size whole.
REVIEW_DELTA_MAX_PATCH_BYTES = 100_000


def _review_delta_pathspecs(main_wt: Path, slot_path: Path, epic_dir: str) -> list[str]:
    """Pathspecs shared by triage-fix and review deltas: the tree minus mounts, evidence, notes, state."""
    return [
        ".",
        *(f":(exclude){rel}" for rel in _get_excluded_mounts(main_wt, slot_path)),
        f":(exclude).devtool/epic/{epic_dir}/evidence",
        f":(exclude).devtool/epic/{epic_dir}/review_audit_notes*",
        ":(exclude).devtool/state",
    ]


def review_delta(
    slot_path: Path,
    epic_dir: str,
    base: str,
    *,
    main_wt: Path | None = None,
    max_patch_bytes: int = REVIEW_DELTA_MAX_PATCH_BYTES,
) -> dict[str, Any]:
    """Return what changed in `slot_path` since `base`, as triage-fix measures it, read-only.

    `head_tree` is the slot's current tree from `capture_slot_tree_sha`. `patch` is None when the
    unified diff exceeds `max_patch_bytes`; `files` always lists every change. Raises
    `subprocess.CalledProcessError` when git cannot read `base` or the slot.
    """
    registry_root = _resolve_main_wt_for_slot(slot_path, epic_dir, main_wt)
    head_tree = capture_slot_tree_sha(slot_path, epic_dir, main_wt=registry_root)
    diff = [
        "git",
        "-c",
        "core.quotePath=false",
        "diff",
        "--no-ext-diff",
        "--no-color",
        "--no-renames",
    ]
    span = [
        base,
        head_tree,
        "--",
        *_review_delta_pathspecs(registry_root, slot_path, epic_dir),
    ]
    names = (
        subprocess.run(
            [*diff, "--name-status", "-z", *span],
            cwd=slot_path,
            capture_output=True,
            check=True,
        )
        .stdout.decode("utf-8", "replace")
        .split("\0")
    )
    patch = subprocess.run(
        [*diff, *span], cwd=slot_path, capture_output=True, check=True
    ).stdout
    return {
        "worktree": str(slot_path),
        "base": base,
        "head_sha": _git_head_sha(slot_path),
        "head_tree": head_tree,
        "files": [
            f"{status}\t{path}"
            for status, path in zip(names[0::2], names[1::2])
            if status
        ],
        "patch_bytes": len(patch),
        "patch_sha256": hashlib.sha256(patch).hexdigest(),
        "max_patch_bytes": max_patch_bytes,
        "patch": patch.decode("utf-8", "replace")
        if len(patch) <= max_patch_bytes
        else None,
    }


def _ref_exists(repo_root: Path, ref: str) -> bool:
    return (
        subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
            cwd=repo_root,
            capture_output=True,
            check=False,
        ).returncode
        == 0
    )


def _is_ancestor(repo_root: Path, branch: str, target_ref: str) -> bool:
    return (
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", branch, target_ref],
            cwd=repo_root,
            capture_output=True,
            check=False,
        ).returncode
        == 0
    )


def _list_worktrees_by_branch(repo_root: Path) -> dict[str, Path]:
    res = subprocess.run(
        ["git", "worktree", "list", "--porcelain"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        return {}
    mapping: dict[str, Path] = {}
    current: dict[str, str] = {}
    for line in res.stdout.splitlines() + [""]:
        if line:
            key, _, val = line.partition(" ")
            current[key] = val
            continue
        br = current.get("branch", "")
        wt = current.get("worktree", "")
        if br.startswith("refs/heads/") and wt:
            mapping[br.removeprefix("refs/heads/")] = Path(wt)
        current = {}
    return mapping


def _discover_epic_slot_branches(
    repo_root: Path, epic_dir: str, epic_slug: str
) -> list[str]:
    res = subprocess.run(
        ["git", "for-each-ref", "--format=%(refname:short)", "refs/heads/"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        return []
    slug_variants = list(
        dict.fromkeys(
            [
                epic_slug,
                epic_dir,
                epic_slug.replace("-", "_"),
                epic_slug.replace("_", "-"),
            ]
        )
    )
    prefixes = tuple(
        prefix
        for s in slug_variants
        if s
        for prefix in (f"epic/{s}-slot-", f"worker/{s}/slot-")
    )
    return sorted(
        line.strip()
        for line in res.stdout.splitlines()
        if line.strip() and line.strip().startswith(prefixes)
    )


def _resolve_integration_target(
    repo_root: Path, epic_slug: str, base_ref: str | None = None
) -> str:
    candidates = [
        c
        for c in (
            base_ref,
            f"epic/{epic_slug}",
            f"epic/{epic_slug.replace('_', '-')}",
            "develop",
            "main",
            "HEAD",
        )
        if c
    ]
    for cand in candidates:
        if _ref_exists(repo_root, cand):
            return cand
    return "HEAD"


@contextlib.contextmanager
def _slot_guard(slot_path: Path, slot: int, real_home: Path | None) -> Iterator[None]:
    """Hold the write lock of a slot checkout and end its orphan workers; a slot in use is `SLOT_BUSY`."""
    try:
        with _wr.checkout_guard(slot_path, real_home=real_home):
            yield
    except _wr.CheckoutBusy as exc:
        raise PoolError(f"SLOT_BUSY: slot {slot}: {exc}", code="SLOT_BUSY") from exc


def sweep_slot_orphans(
    repo_root: Path,
    epic_dir: str,
    pool_size: int,
    *,
    real_home: Path | None = None,
) -> None:
    """End the orphan workers of every existing slot folder, or raise `SLOT_BUSY` for a slot in use."""
    for slot in range(1, pool_size + 1):
        slot_path = get_slot_path(repo_root, epic_dir, slot)
        if slot_path.is_dir():
            with _slot_guard(slot_path, slot, real_home):
                pass


def init_slots(
    root: Path,
    epic_dir: str,
    epic_slug: str,
    pool_size: int = 2,
    base_ref: str | None = None,
    epic_worktree_root: Path | None = None,
    *,
    active_wave: int | None = None,
    real_home: Path | None = None,
) -> list[Path]:
    """Create isolated worktrees for worker pool slots, link caches, and seed heartbeat.

    The write lock of every slot, also of one that does not exist yet, is held from the block check
    to the last heartbeat; a slot in use is `SLOT_BUSY`, and no slot is changed then.
    """
    repo_root, default_wt = resolve_pool_roots(root, epic_dir)
    main_wt = epic_worktree_root if epic_worktree_root is not None else default_wt

    budget = _ws.check_disk_budget(repo_root)
    if budget.status == "BLOCK":
        raise _ws.DiskBudgetError(budget)
    if budget.status == "WARN":
        print(budget.message, file=sys.stderr)

    _ws.ensure_worktrees_spotlight_noindex(repo_root / ".worktrees")
    _ws.ensure_worktree_hub_bridges(repo_root)

    with contextlib.ExitStack() as slot_locks:
        for slot in range(1, pool_size + 1):
            slot_path = get_slot_path(repo_root, epic_dir, slot)
            slot_locks.enter_context(_slot_guard(slot_path, slot, real_home))
        return _init_locked_slots(
            root,
            repo_root,
            main_wt,
            epic_dir,
            epic_slug,
            pool_size,
            base_ref,
            active_wave,
        )


def _init_locked_slots(
    root: Path,
    repo_root: Path,
    main_wt: Path,
    epic_dir: str,
    epic_slug: str,
    pool_size: int,
    base_ref: str | None,
    active_wave: int | None,
) -> list[Path]:
    """The steps of `init_slots` that run while the caller holds the write lock of every slot."""
    target_base = base_ref or f"epic/{epic_slug}"
    created_paths: list[Path] = []
    init_slot_updates: dict[str, dict[str, Any]] = {}
    for slot in range(1, pool_size + 1):
        slot_path = get_slot_path(repo_root, epic_dir, slot)
        slot_branch = get_slot_branch(epic_slug, slot)
        init_slot_updates[f"slot-{slot}"] = {
            "status": "initializing",
            "branch": slot_branch,
            "path": str(slot_path),
            "task_id": None,
            **_default_slot_counters(),
        }

    with _pool_state_lock(repo_root):
        existing_slots = _active_tasks_from_heartbeat(repo_root, epic_slug)
        for slot in range(1, pool_size + 1):
            slot_path = get_slot_path(repo_root, epic_dir, slot)
            block = _preserved_slot_block_reason(
                existing_slots.get(f"slot-{slot}") or existing_slots.get(str(slot)),
                slot_path,
                target_base,
                main_wt=main_wt,
            )
            if block is not None:
                raise PoolError(
                    f"SLOT_PRESERVED_FAILED: slot {slot} at {slot_path} {block}; inspect it, "
                    f"then run `sync --slot {slot} --status idle --force-reset`, which saves the "
                    "work first under refs/d3nexus/saved/, before init",
                    code="SLOT_PRESERVED_FAILED",
                )
        _ws.sweep_ghost_worktrees(
            repo_root,
            reclaimable_paths=[Path(u["path"]) for u in init_slot_updates.values()],
            keep=_wu.in_use,
        )
        _emit_pool_heartbeat(
            root,
            repo_root,
            epic_slug,
            active_wave=active_wave,
            slot_updates=init_slot_updates,
            last_event=f"Initializing {pool_size} worker slots",
        )

    slot_updates: dict[str, dict[str, Any]] = {}

    for slot in range(1, pool_size + 1):
        slot_path = get_slot_path(repo_root, epic_dir, slot)
        slot_branch = get_slot_branch(epic_slug, slot)

        if not slot_path.is_dir():
            slot_path.parent.mkdir(parents=True, exist_ok=True)
            res_branch = subprocess.run(
                ["git", "rev-parse", "--verify", "--quiet", slot_branch],
                cwd=repo_root,
                capture_output=True,
                check=False,
            )
            if res_branch.returncode == 0:
                cmd = ["git", "worktree", "add", str(slot_path), slot_branch]
            else:
                cmd = [
                    "git",
                    "worktree",
                    "add",
                    str(slot_path),
                    "-b",
                    slot_branch,
                    target_base,
                ]

            subprocess.run(cmd, cwd=repo_root, check=True, capture_output=True)

        cache_source = main_wt if main_wt.is_dir() else repo_root
        if cache_source.is_dir():
            link_shared_caches(cache_source, slot_path)

        slot_updates[f"slot-{slot}"] = {
            "status": "idle",
            "branch": slot_branch,
            "path": str(slot_path),
            "task_id": None,
            **_default_slot_counters(),
        }
        created_paths.append(slot_path)

    with _pool_state_lock(repo_root):
        _emit_pool_heartbeat(
            root,
            repo_root,
            epic_slug,
            active_wave=active_wave,
            slot_updates=slot_updates,
            last_event=f"Initialized {pool_size} worker slots",
            clear_pending=True,
        )
    return created_paths


def _observation_text(item: Any) -> str:
    if isinstance(item, Mapping):
        for key in ("text", "summary", "message", "description", "detail"):
            val = item.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        return json.dumps(dict(item), sort_keys=True, ensure_ascii=False)
    return str(item).strip()


def _observation_dedup_key(item: Any) -> tuple[str, str]:
    text = re.sub(r"\s+", " ", _observation_text(item).strip().lower())
    file_ref = ""
    if isinstance(item, Mapping):
        file_ref = str(item.get("file") or item.get("path") or "").strip().lower()
    return (file_ref, text)


def _normalize_observation_item(
    item: Any,
    *,
    task_id: str,
    origin_pass: int,
    index: int,
) -> dict[str, Any]:
    out: dict[str, Any] = (
        dict(item) if isinstance(item, Mapping) else {"text": str(item).strip()}
    )
    text = _observation_text(out)
    out["text"] = text
    out.setdefault("summary", text)
    effective_pass = int(out.get("origin_pass") or origin_pass)
    out["origin_pass"] = effective_pass
    out["note_id"] = str(out.get("note_id") or f"{task_id}:p{effective_pass}:{index}")
    return out


def _combine_dedup_observations(
    task_id: str,
    pass1_observations: Sequence[Any],
    pass2_observations: Sequence[Any],
    *,
    mode: str,
) -> list[dict[str, Any]]:
    combined: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    seen_ids: set[str] = set()

    p1_idx = 0
    for raw in pass1_observations:
        key = _observation_dedup_key(raw)
        if not key[1] or key in seen_keys:
            continue
        norm = _normalize_observation_item(
            raw, task_id=task_id, origin_pass=1, index=p1_idx
        )
        if norm["note_id"] in seen_ids:
            continue
        seen_keys.add(key)
        seen_ids.add(norm["note_id"])
        combined.append(norm)
        p1_idx += 1

    second_pass = 2 if mode == "pass2-complete" else 1
    p2_idx = 0 if second_pass == 2 else p1_idx
    for raw in pass2_observations:
        key = _observation_dedup_key(raw)
        if not key[1] or key in seen_keys:
            continue
        norm = _normalize_observation_item(
            raw, task_id=task_id, origin_pass=second_pass, index=p2_idx
        )
        if norm["note_id"] in seen_ids:
            continue
        seen_keys.add(key)
        seen_ids.add(norm["note_id"])
        combined.append(norm)
        p2_idx += 1

    return combined


def _is_own_worktree(slot_path: Path) -> bool:
    """True when git resolves `slot_path` to its own checkout, not to an enclosing repository."""
    top = _ws._git_stdout(slot_path, "rev-parse", "--show-toplevel")
    if not top:
        return False
    try:
        return os.path.samefile(top, slot_path)
    except OSError:
        return False


def _require_own_worktree(slot_path: Path) -> None:
    """Raise before git writes from `slot_path` when git would act on the enclosing checkout."""
    if not _is_own_worktree(slot_path):
        raise PoolError(
            f"SLOT_NOT_A_WORKTREE: {slot_path} is not a git worktree of its own, so git "
            "there would act on the enclosing checkout; move any files you need out of it, "
            "delete the directory, run `git worktree prune`, then run `init` to recreate "
            "the slot",
            code="SLOT_NOT_A_WORKTREE",
        )


def _slot_has_dirty_or_unmerged_work(
    slot_path: Path, target_ref: str, *, main_wt: Path | None = None
) -> bool:
    """True unless `slot_path` is its own clean worktree with no commits outside `target_ref`.

    Materialized cache mounts are not work. A directory git does not resolve as its own
    worktree holds work unless it is a metadata-only ghost, because git would answer for
    the enclosing checkout.
    """
    if not _is_own_worktree(slot_path):
        return _ws.ghost_reason(slot_path) is None
    if not _slot_tree_is_clean(
        main_wt if main_wt is not None else slot_path, slot_path
    ):
        return True
    if _ref_exists(slot_path, target_ref) and _ref_exists(slot_path, "HEAD"):
        if not _is_ancestor(slot_path, "HEAD", target_ref):
            return True
    return False


def _preserved_slot_block_reason(
    entry: Any, slot_path: Path, target_ref: str, *, main_wt: Path | None = None
) -> str | None:
    """Return why resetting `slot_path` would destroy work, or None when the reset is safe.

    A resettable status without `preserved_failed` is trusted, except a `working` or `review`
    status stamped with `runner_pid`: that runner may have died mid-task, so the slot is then
    judged by its real git state, like a failed slot or one whose entry is missing, unreadable
    or invalid. A metadata-only ghost directory holds no work.
    """
    if not slot_path.is_dir():
        return None
    status = ""
    preserved = False
    runner_pid: Any = None
    if isinstance(entry, Mapping):
        status = str(entry.get("status") or "").strip().lower()
        preserved = bool(entry.get("preserved_failed", False))
        if status in ACTIVE_SLOT_STATUSES:
            runner_pid = entry.get("runner_pid")
        if status in RESETTABLE_SLOT_STATUSES and not preserved and runner_pid is None:
            return None
    if status == "failed" or preserved:
        reason = "holds preserved failed work"
    elif runner_pid is not None:
        reason = (
            f"was left {status!r} by lifecycle runner pid {runner_pid} and holds "
            "uncommitted or unmerged work"
        )
    elif _ws.ghost_reason(slot_path) is not None:
        return None
    else:
        reason = "has no readable heartbeat state and holds work"
    if not _slot_has_dirty_or_unmerged_work(slot_path, target_ref, main_wt=main_wt):
        return None
    return reason


def _save_work_before_reset(
    repo_root: Path,
    epic_dir: str,
    epic_slug: str,
    slot: int,
    slot_path: Path,
    target_ref: str,
    *,
    main_wt: Path,
) -> None:
    """Store the work a reset of `slot_path` would drop under a saved ref, or raise before the reset.

    The caller has checked that `slot_path` is its own worktree. The window title that the IDE writes
    into `.vscode/settings.json` is not work. The work is filed under the task of the slot's heartbeat
    entry, else under no task (`unknown`): never under the task that is about to start.
    """
    _ws.restore_ide_title_noise(slot_path)
    if not _slot_has_dirty_or_unmerged_work(slot_path, target_ref, main_wt=main_wt):
        return
    with _pool_state_lock(repo_root):
        slots = _active_tasks_from_heartbeat(repo_root, epic_slug)
    entry = slots.get(f"slot-{slot}") or slots.get(str(slot))
    held_task = entry.get("task_id") if isinstance(entry, Mapping) else None
    try:
        ref = _ss.save_work(
            slot_path,
            epic=epic_dir,
            task=str(held_task or ""),
            exclude=_get_excluded_mounts(main_wt, slot_path),
        )
    except (RuntimeError, OSError) as exc:
        raise PoolError(
            f"SLOT_SAVE_FAILED: slot {slot}: {exc}; nothing was reset",
            code="SLOT_SAVE_FAILED",
        ) from exc
    print(f"saved: {ref}", file=sys.stderr)
    print(
        f"bring it back with: git merge --squash {ref} (drop it with: git update-ref -d {ref})",
        file=sys.stderr,
    )
    print("files that git ignores were not saved", file=sys.stderr)


def sync_slot(
    root: Path,
    epic_dir: str,
    epic_slug: str,
    slot: int,
    base_ref: str | None = None,
    *,
    task_id: str | None = None,
    active_wave: int | None = None,
    status: str = "working",
    reset_worktree: bool = True,
    review_payload: Mapping[str, Any] | None = None,
    force_rebaseline: bool = False,
    force_reset: bool = False,
    runner_pid: int | None = None,
    real_home: Path | None = None,
) -> bool:
    """Sync slot state, enforce review/fix hard caps, and capture Pass 1 tree snapshot."""
    normalized_status = status.strip().lower()
    if normalized_status not in SLOT_SYNC_STATUSES:
        raise ValueError(
            f"Unsupported slot sync status {status!r}; expected one of {SLOT_SYNC_STATUSES}"
        )

    repo_root, default_wt = resolve_pool_roots(root, epic_dir)
    main_wt = default_wt if default_wt.is_dir() else repo_root
    slot_path = get_slot_path(repo_root, epic_dir, slot)
    if not slot_path.is_dir():
        return False

    normalized_review: dict[str, Any] | None = None
    if (
        normalized_status == "working"
        and not reset_worktree
        and review_payload is not None
    ):
        normalized_review = normalize_task_review_payload(review_payload)
        if (
            normalized_review.get("verdict") != "CHANGES_REQUESTED"
            or len(normalized_review.get("blockers") or []) == 0
        ):
            raise HardCapExceededError(
                "NO_BLOCKER_FOR_FIX_PASS: fix pass requires verdict CHANGES_REQUESTED with at least one blocker",
                code="NO_BLOCKER_FOR_FIX_PASS",
            )

    slot_key = f"slot-{slot}"
    resets = normalized_status in ("working", "idle") and reset_worktree
    with (
        _slot_guard(slot_path, slot, real_home) if resets else contextlib.nullcontext()
    ):
        if resets and not force_reset:
            with _pool_state_lock(repo_root):
                pre_slots = _active_tasks_from_heartbeat(repo_root, epic_slug)
            block = _preserved_slot_block_reason(
                pre_slots.get(slot_key) or pre_slots.get(str(slot)),
                slot_path,
                base_ref or f"epic/{epic_slug}",
                main_wt=main_wt,
            )
            if block is not None:
                raise PoolError(
                    f"SLOT_PRESERVED_FAILED: slot {block}; inspect it or pass --force-reset, "
                    "which saves the work first under refs/d3nexus/saved/",
                    code="SLOT_PRESERVED_FAILED",
                )

        if resets:
            _require_own_worktree(slot_path)
            target_ref = base_ref or f"epic/{epic_slug}"
            _save_work_before_reset(
                repo_root,
                epic_dir,
                epic_slug,
                slot,
                slot_path,
                target_ref,
                main_wt=main_wt,
            )
            subprocess.run(
                ["git", "fetch", ".", f"{target_ref}:{target_ref}"],
                cwd=slot_path,
                capture_output=True,
                check=False,
            )
            res = subprocess.run(
                ["git", "reset", "--hard", target_ref],
                cwd=slot_path,
                capture_output=True,
                check=False,
            )
            if res.returncode != 0:
                return False

            excluded_mounts = _get_excluded_mounts(main_wt, slot_path)
            clean_cmd = ["git", "clean", "-fd"]
            for rel in excluded_mounts:
                clean_cmd.extend(["-e", f"/{rel}"])
            subprocess.run(clean_cmd, cwd=slot_path, capture_output=True, check=False)
            if main_wt.is_dir():
                link_shared_caches(main_wt, slot_path)

    with _pool_state_lock(repo_root):
        existing_slots = _active_tasks_from_heartbeat(repo_root, epic_slug)
        raw_prev = existing_slots.get(slot_key) or existing_slots.get(str(slot))
        prev_entry: Mapping[str, Any] = (
            raw_prev if isinstance(raw_prev, Mapping) else {}
        )
        prev_status = str(prev_entry.get("status") or "").strip().lower()
        prev_task_id = prev_entry.get("task_id")
        prev_preserved_failed = prev_status == "failed" or bool(
            prev_entry.get("preserved_failed", False)
        )

        if normalized_status == "idle":
            effective_task_id: str | None = None
        else:
            preserve_existing_task = (
                normalized_status in ("review", "failed") or not reset_worktree
            )
            effective_task_id = task_id or (
                str(prev_task_id) if prev_task_id and preserve_existing_task else None
            )
            if (
                not effective_task_id
                and normalized_review is not None
                and normalized_review.get("task_id")
            ):
                effective_task_id = str(normalized_review["task_id"])

        counters = _carry_forward_slot_counters(prev_entry)
        durable_state = (
            _read_durable_task_review_state(
                slot_path, main_wt, repo_root, epic_dir, slot, effective_task_id
            )
            if not reset_worktree or normalized_status in ("review", "failed")
            else {}
        )
        if (
            not effective_task_id
            and durable_state.get("task_id")
            and normalized_status != "idle"
        ):
            effective_task_id = str(durable_state["task_id"])

        prev_review = int(counters["review_passes_used"])
        prev_fix = int(counters["fix_passes_used"])
        same_task = (effective_task_id or None) == (
            str(prev_task_id) if prev_task_id else None
        )

        if normalized_status == "idle" or (
            normalized_status == "working" and reset_worktree
        ):
            counters = _default_slot_counters()
            if normalized_status == "working" and effective_task_id:
                _unlink_pool_review_state_journal(
                    repo_root, epic_slug, [effective_task_id]
                )
            if (
                normalized_status == "idle"
                and not reset_worktree
                and not force_reset
                and prev_preserved_failed
            ):
                counters["preserved_failed"] = True
        elif normalized_status == "failed":
            counters["preserved_failed"] = True
        elif normalized_status == "review":
            curr_tree = capture_slot_tree_sha(slot_path, epic_dir, main_wt=main_wt)
            existing_tree = counters.get("pass1_tree_sha") or (
                str(durable_state["pass1_tree_sha"])
                if durable_state.get("pass1_tree_sha")
                else None
            )
            if force_rebaseline:
                counters["pass1_tree_sha"] = curr_tree
                counters["pass1_head_sha"] = _git_head_sha(slot_path)
                counters["last_triage"] = None
                if prev_review == 0:
                    counters["review_passes_used"] = 1
            elif prev_status == "review" and same_task:
                if (
                    existing_tree
                    and prev_review == 1
                    and prev_fix == 0
                    and curr_tree != existing_tree
                ):
                    raise HardCapExceededError(
                        f"PASS1_BASELINE_ALREADY_CAPTURED: slot {slot} ({effective_task_id or 'unknown'}) "
                        f"already captured pass1_tree_sha {existing_tree[:12]} on an earlier tree; "
                        f"refusing to overwrite baseline on modified tree {curr_tree[:12]} without --force-rebaseline",
                        code="PASS1_BASELINE_ALREADY_CAPTURED",
                    )
            else:
                if prev_review == 0 and durable_state:
                    dur_tree = durable_state.get("pass1_tree_sha")
                    if isinstance(dur_tree, str) and dur_tree and curr_tree != dur_tree:
                        rel_state = _review_state_relpath(
                            epic_dir, effective_task_id or f"slot-{slot}"
                        ).as_posix()
                        raise HardCapExceededError(
                            f"PASS1_BASELINE_ALREADY_CAPTURED: {effective_task_id or f'slot-{slot}'} "
                            f"already recorded pass1_tree_sha {dur_tree[:12]} in {rel_state}; "
                            f"refusing post-fix re-baseline on {curr_tree[:12]} without --force-rebaseline",
                            code="PASS1_BASELINE_ALREADY_CAPTURED",
                        )
                    _restore_counters_from_durable(counters, durable_state)
                    prev_review = int(counters["review_passes_used"])
                    prev_fix = int(counters["fix_passes_used"])
                    if prev_review == 1 and prev_fix == 0 and curr_tree == dur_tree:
                        pass
                    else:
                        max_review_passes, _ = _resolve_task_review_limits(repo_root)
                        if prev_review >= max_review_passes:
                            raise HardCapExceededError(
                                f"HARD_REVIEW_CAP_EXCEEDED: slot {slot} already used {prev_review}/{max_review_passes} review passes",
                                code="HARD_REVIEW_CAP_EXCEEDED",
                            )
                        if prev_review == 1 and prev_fix == 0:
                            raise HardCapExceededError(
                                f"NO_FIX_PASS_BEFORE_REVIEW_PASS_2: slot {slot} cannot enter Review Pass 2 with fix_passes_used == 0",
                                code="NO_FIX_PASS_BEFORE_REVIEW_PASS_2",
                            )
                        counters["review_passes_used"] = prev_review + 1
                else:
                    max_review_passes, _ = _resolve_task_review_limits(repo_root)
                    if prev_review >= max_review_passes:
                        raise HardCapExceededError(
                            f"HARD_REVIEW_CAP_EXCEEDED: slot {slot} already used {prev_review}/{max_review_passes} review passes",
                            code="HARD_REVIEW_CAP_EXCEEDED",
                        )
                    if prev_review == 1 and prev_fix == 0:
                        raise HardCapExceededError(
                            f"NO_FIX_PASS_BEFORE_REVIEW_PASS_2: slot {slot} cannot enter Review Pass 2 with fix_passes_used == 0",
                            code="NO_FIX_PASS_BEFORE_REVIEW_PASS_2",
                        )
                    new_review = prev_review + 1
                    counters["review_passes_used"] = new_review
                    if prev_review == 0:
                        counters["pass1_tree_sha"] = curr_tree
                        counters["pass1_head_sha"] = _git_head_sha(slot_path)
                    elif not counters.get("pass1_tree_sha") and existing_tree:
                        counters["pass1_tree_sha"] = existing_tree
        elif normalized_status == "working" and not reset_worktree:
            if prev_review == 0 and durable_state.get("pass1_tree_sha"):
                _restore_counters_from_durable(counters, durable_state)
                prev_review = int(counters["review_passes_used"])
                prev_fix = int(counters["fix_passes_used"])
                if not prev_status:
                    prev_status = "review"
            max_review_passes, max_fix_passes = _resolve_task_review_limits(repo_root)
            if prev_review >= 1 and prev_status == "review":
                if prev_fix >= max_fix_passes:
                    raise HardCapExceededError(
                        f"HARD_FIX_CAP_EXCEEDED: slot {slot} already used {prev_fix}/{max_fix_passes} fix passes",
                        code="HARD_FIX_CAP_EXCEEDED",
                    )
                counters["fix_passes_used"] = prev_fix + 1
            elif prev_review == 0 or (prev_status == "working" and same_task):
                if prev_fix >= max_fix_passes and prev_review >= max_review_passes:
                    raise HardCapExceededError(
                        f"HARD_FIX_CAP_EXCEEDED: slot {slot} already used {prev_fix}/{max_fix_passes} fix passes",
                        code="HARD_FIX_CAP_EXCEEDED",
                    )
            else:
                if prev_fix >= max_fix_passes:
                    raise HardCapExceededError(
                        f"HARD_FIX_CAP_EXCEEDED: slot {slot} already used {prev_fix}/{max_fix_passes} fix passes",
                        code="HARD_FIX_CAP_EXCEEDED",
                    )
                counters["fix_passes_used"] = prev_fix + 1

            if normalized_review is not None:
                counters["pass1_blockers"] = list(normalized_review["blockers"])
                p1_obs = list(normalized_review.get("observations") or [])
                counters["pass1_observations"] = p1_obs
                if effective_task_id and p1_obs:
                    _write_pool_review_state_journal(
                        repo_root,
                        epic_slug,
                        effective_task_id,
                        p1_obs,
                        slot=slot,
                    )

        if effective_task_id and (
            normalized_status == "review"
            or (
                normalized_status == "working"
                and not reset_worktree
                and (
                    int(counters.get("review_passes_used") or 0) >= 1
                    or int(counters.get("fix_passes_used") or 0) >= 1
                    or bool(counters.get("pass1_blockers"))
                    or bool(counters.get("pass1_observations"))
                )
            )
        ):
            _write_durable_task_review_state(
                slot_path, epic_dir, slot, effective_task_id, counters
            )

        working_tasks = _collect_other_active_tasks(existing_slots, slot, slot_key)
        if effective_task_id and normalized_status in ACTIVE_SLOT_STATUSES:
            working_tasks.add(effective_task_id)

        slot_entry: dict[str, Any] = {
            "status": normalized_status,
            "branch": get_slot_branch(epic_slug, slot),
            "path": str(slot_path),
            "task_id": effective_task_id,
            **counters,
        }
        if runner_pid is not None and normalized_status in ACTIVE_SLOT_STATUSES:
            # A runner can die mid-task; later resets must then check the slot's git state.
            slot_entry["runner_pid"] = int(runner_pid)
        if normalized_status == "review":
            last_event = f"Reviewing {slot_key}" + (
                f" ({effective_task_id})" if effective_task_id else ""
            )
        elif normalized_status == "idle":
            last_event = f"Reset {slot_key} to idle"
        elif normalized_status == "failed":
            last_event = f"Preserved failed {slot_key}" + (
                f" ({effective_task_id})" if effective_task_id else ""
            )
        else:
            last_event = f"Synced {slot_key}" + (
                f" for {effective_task_id}" if effective_task_id else ""
            )
        _emit_pool_heartbeat(
            root,
            repo_root,
            epic_slug,
            active_wave=active_wave,
            active_tasks=sorted(working_tasks),
            slot_updates={slot_key: slot_entry},
            last_event=last_event,
            clear_pending=normalized_status in ("working", "review"),
        )
    return True


def _reconcile_main_wt_devtool_mirrors(main_wt: Path, epic_dir: str) -> None:
    """Restore tracked .devtool mirrors and remove untracked .devtool/features mirrors before merge."""
    tracked_scopes = [".devtool/features", f".devtool/epic/{epic_dir}"]
    diff_res = subprocess.run(
        [
            "git",
            "-c",
            "core.quotePath=false",
            "diff",
            "--name-only",
            "-z",
            "--",
            *tracked_scopes,
        ],
        cwd=main_wt,
        capture_output=True,
        check=False,
    )
    if diff_res.returncode == 0 and diff_res.stdout:
        tracked_dirty = [
            p
            for p in diff_res.stdout.decode("utf-8", "surrogateescape").split("\0")
            if p
        ]
        if tracked_dirty:
            subprocess.run(
                ["git", "checkout", "--", *tracked_dirty],
                cwd=main_wt,
                capture_output=True,
                check=False,
            )

    untracked_res = subprocess.run(
        [
            "git",
            "-c",
            "core.quotePath=false",
            "ls-files",
            "--others",
            "--exclude-standard",
            "-z",
            "--",
            ".devtool/features",
            f".devtool/epic/{epic_dir}/evidence/pool",
        ],
        cwd=main_wt,
        capture_output=True,
        check=False,
    )
    if untracked_res.returncode == 0 and untracked_res.stdout:
        for rel in untracked_res.stdout.decode("utf-8", "surrogateescape").split("\0"):
            if not rel:
                continue
            target = main_wt / rel
            if target.is_file() or target.is_symlink():
                with contextlib.suppress(OSError):
                    target.unlink()


def _commit_review_audit_notes(
    main_wt: Path, epic_dir: str, epic_slug: str, task_id: str
) -> None:
    """Commit `review_audit_notes.jsonl` in main_wt when it differs from HEAD; callers hold the memory lock."""
    rel_posix = (
        Path(".devtool") / "epic" / epic_dir / "review_audit_notes.jsonl"
    ).as_posix()
    subprocess.run(
        ["git", "add", "--", rel_posix],
        cwd=main_wt,
        capture_output=True,
        text=True,
        check=True,
    )
    diff_cached = subprocess.run(
        ["git", "diff", "--cached", "--quiet", "--", rel_posix],
        cwd=main_wt,
        capture_output=True,
        check=False,
    )
    if diff_cached.returncode != 0:
        commit_msg = f"[{epic_slug.upper()}] Record review audit note for {task_id}"
        subprocess.run(
            ["git", "commit", "-m", commit_msg, "--", rel_posix],
            cwd=main_wt,
            capture_output=True,
            text=True,
            check=True,
        )


def append_review_audit_note(
    repo_root: Path,
    main_wt: Path,
    epic_dir: str,
    epic_slug: str,
    task_id: str,
    entry: Mapping[str, Any],
    *,
    commit: bool = True,
) -> Path:
    """Append a structured JSONL audit note in main_wt only and optionally commit it."""
    audit_rel = Path(".devtool") / "epic" / epic_dir / "review_audit_notes.jsonl"
    audit_path = main_wt / audit_rel
    record = dict(entry)
    record.setdefault("ts", _utc_now_iso())
    record.setdefault("epic_slug", epic_slug)
    record.setdefault("task_id", task_id)
    line = json.dumps(record, ensure_ascii=False) + "\n"

    with _devtool_memory_lock(repo_root):
        audit_path.parent.mkdir(parents=True, exist_ok=True)
        starts_mid_line = False
        if audit_path.is_file() and audit_path.stat().st_size > 0:
            with audit_path.open("rb") as existing:
                existing.seek(-1, os.SEEK_END)
                starts_mid_line = existing.read(1) != b"\n"
        with audit_path.open("a", encoding="utf-8") as handle:
            # An interrupted write can leave a truncated record; start this one on its own line.
            handle.write(("\n" if starts_mid_line else "") + line)
            handle.flush()
            os.fsync(handle.fileno())

        if commit:
            _commit_review_audit_notes(main_wt, epic_dir, epic_slug, task_id)
    return audit_path


def _is_test_file(rel_path: str) -> bool:
    return TriageSurfaceRegistry.is_test_file(rel_path)


def _extract_diff_header_path(diff_git_line: str) -> str | None:
    """Extract relative path from a `diff --git a/<p> b/<p>` header produced with --no-renames."""
    prefix = "diff --git "
    if not diff_git_line.startswith(prefix):
        return None
    rest = diff_git_line[len(prefix) :]
    mid = len(rest) // 2
    if (
        len(rest) >= 5
        and len(rest) % 2 == 1
        and rest[mid] == " "
        and rest[:mid].startswith("a/")
        and rest[mid + 1 :].startswith("b/")
        and rest[2:mid] == rest[mid + 3 :]
    ):
        return rest[2:mid]
    return None


def _classify_tier1_diff(
    numstat_raw: bytes,
    unified_text: str,
    *,
    registry: TriageSurfaceRegistry | None = None,
) -> tuple[list[str], int, int, list[str], str | None]:
    active_registry = (
        registry if registry is not None else TriageSurfaceRegistry.default()
    )
    non_test_changed_lines = 0
    test_changed_lines = 0
    changed_files: list[str] = []
    test_stats: dict[str, list[Any]] = {}

    tokens = numstat_raw.decode("utf-8", "surrogateescape").split("\0")
    for token in tokens:
        if not token:
            continue
        parts = token.split("\t", 2)
        if len(parts) != 3:
            continue
        ins_raw, del_raw, rel_path = parts
        ins = 0 if ins_raw == "-" else int(ins_raw)
        dels = 0 if del_raw == "-" else int(del_raw)
        changed = ins + dels
        changed_files.append(rel_path)
        if _is_test_file(rel_path):
            test_changed_lines += changed
            test_stats.setdefault(rel_path, [0, 0, False])
        else:
            non_test_changed_lines += changed

    fired: set[str] = set()
    if non_test_changed_lines > NON_TEST_DIFF_LINE_CAP:
        fired.add("NON_TEST_DIFF_OVER_30_LINES")

    non_test_sections: list[str] = []
    section_lines: list[str] = []
    current_file: str | None = None
    in_hunk = False

    def _flush_section() -> None:
        if not section_lines:
            return
        if current_file is None or not _is_test_file(current_file):
            non_test_sections.append("\n".join(section_lines))

    for line in unified_text.splitlines():
        if line.startswith("diff --git "):
            _flush_section()
            section_lines = [line]
            in_hunk = False
            current_file = _extract_diff_header_path(line)
            continue

        section_lines.append(line)
        if not in_hunk:
            if line.startswith("--- "):
                raw_old = line[4:].strip()
                if raw_old != "/dev/null" and raw_old.startswith("a/"):
                    current_file = raw_old[2:]
                continue
            if line.startswith("+++ "):
                raw_new = line[4:].strip()
                if raw_new != "/dev/null" and raw_new.startswith("b/"):
                    current_file = raw_new[2:]
                continue
            if line.startswith("@@ "):
                in_hunk = True
            continue

        if line.startswith("@@ "):
            continue
        if not line.startswith(("+", "-")):
            continue

        sign = line[0]
        stripped = line[1:]
        if current_file is None:
            continue

        if _is_test_file(current_file):
            stats = test_stats.setdefault(current_file, [0, 0, False])
            matched_assertion, matched_skip = active_registry.match_test_line(
                current_file, sign, stripped
            )
            if matched_assertion:
                if sign == "+":
                    stats[0] += 1
                else:
                    stats[1] += 1
            if matched_skip:
                stats[2] = True
            continue

        fired.update(active_registry.match_line(current_file, sign, stripped))

    _flush_section()

    for added_asserts, removed_asserts, skip_added in test_stats.values():
        if (added_asserts - removed_asserts) < 0 or skip_added:
            fired.add("TEST_ASSERTION_WEAKENED")
            break

    triggers = [code for code in TIER1_TRIGGER_ORDER if code in fired]
    bounded_diff: str | None = None
    if not triggers:
        test_summaries = [
            f"# test-summary {tf}: +{stats[0]}/-{stats[1]} assertions, skip_added={stats[2]}"
            for tf, stats in sorted(test_stats.items())
        ]
        bounded_parts = [*non_test_sections, *test_summaries]
        bounded_diff = ("\n".join(bounded_parts) + "\n") if bounded_parts else ""
    return (
        triggers,
        non_test_changed_lines,
        test_changed_lines,
        sorted(set(changed_files)),
        bounded_diff,
    )


def triage_fix_slot(
    root: Path,
    epic_dir: str,
    epic_slug: str,
    slot: int,
    *,
    task_id: str | None = None,
    record_tier2: bool = False,
    risk_level: str | None = None,
    rationale: str | None = None,
    epic_worktree_root: Path | None = None,
) -> dict[str, Any]:
    """Run Tier 1 deterministic risk triage over `<pass1_tree_sha>..<curr_tree_sha>`."""
    repo_root, default_wt = resolve_pool_roots(root, epic_dir)
    main_wt = epic_worktree_root if epic_worktree_root is not None else default_wt
    slot_path = get_slot_path(repo_root, epic_dir, slot)
    if not slot_path.is_dir():
        raise RuntimeError(f"Slot {slot} worktree does not exist at {slot_path}")
    _require_own_worktree(slot_path)

    slot_key = f"slot-{slot}"
    with _pool_state_lock(repo_root):
        existing_slots = _active_tasks_from_heartbeat(repo_root, epic_slug)
        raw_entry = existing_slots.get(slot_key) or existing_slots.get(str(slot))
        entry: Mapping[str, Any] = raw_entry if isinstance(raw_entry, Mapping) else {}
        counters = _carry_forward_slot_counters(entry)
        effective_task_id = task_id or (
            str(entry.get("task_id")) if entry.get("task_id") else None
        )
        if (
            not counters.get("pass1_tree_sha")
            or int(counters.get("fix_passes_used") or 0) == 0
        ):
            durable_triage = _read_durable_task_review_state(
                slot_path, main_wt, repo_root, epic_dir, slot, effective_task_id
            )
            if durable_triage:
                if not effective_task_id and durable_triage.get("task_id"):
                    effective_task_id = str(durable_triage["task_id"])
                _restore_counters_from_durable(counters, durable_triage)
        pass1_tree_sha = counters.get("pass1_tree_sha")
        if not pass1_tree_sha:
            task_label = effective_task_id or f"slot-{slot}"
            durable_rel = _review_state_relpath(epic_dir, task_label).as_posix()
            raise RuntimeError(
                f"Slot {slot} ({task_label}) is missing pass1_tree_sha in both the epic heartbeat "
                f"and {durable_rel}; NEVER run `sync --status review` on a post-fix tree "
                f"(which would re-baseline on the fix and fake a 0-diff short-circuit). "
                f"Restore pass1_tree_sha from Pass 1 evidence or use --force-rebaseline only before fixes."
            )
        fix_passes_used = int(counters.get("fix_passes_used", 0))
        if fix_passes_used != 1:
            raise RuntimeError(
                f"Slot {slot} requires fix_passes_used == 1 before triage-fix (got {counters.get('fix_passes_used', 0)})"
            )
        pass1_blockers = list(counters.get("pass1_blockers") or [])

    registry_root = main_wt if main_wt.is_dir() else repo_root
    curr_tree_sha = capture_slot_tree_sha(slot_path, epic_dir, main_wt=registry_root)
    diff_pathspecs = _review_delta_pathspecs(registry_root, slot_path, epic_dir)
    numstat_res = subprocess.run(
        [
            "git",
            "-c",
            "core.quotePath=false",
            "diff",
            "--no-ext-diff",
            "--no-color",
            "--no-renames",
            "--numstat",
            "-z",
            str(pass1_tree_sha),
            curr_tree_sha,
            "--",
            *diff_pathspecs,
        ],
        cwd=slot_path,
        capture_output=True,
        check=True,
    )
    unified_res = subprocess.run(
        [
            "git",
            "-c",
            "core.quotePath=false",
            "diff",
            "--no-ext-diff",
            "--no-color",
            "--no-renames",
            "--unified=0",
            str(pass1_tree_sha),
            curr_tree_sha,
            "--",
            *diff_pathspecs,
        ],
        cwd=slot_path,
        capture_output=True,
        text=True,
        check=True,
    )
    unified_text = unified_res.stdout
    surface_registry = TriageSurfaceRegistry.from_repo(registry_root)
    triggers, non_test_lines, test_lines, changed_files, bounded_diff = (
        _classify_tier1_diff(
            numstat_res.stdout,
            unified_text,
            registry=surface_registry,
        )
    )

    tier1_status = "HIGH_RISK" if triggers else "ELIGIBLE_FOR_SHORT_CIRCUIT"
    if tier1_status != "ELIGIBLE_FOR_SHORT_CIRCUIT":
        bounded_diff = None

    normalized_risk: str | None = None
    if record_tier2:
        normalized_risk = (risk_level or "").strip().upper()
        if normalized_risk not in ("MEDIUM", "HIGH"):
            raise ValueError(
                f"--record-tier2 requires --risk-level MEDIUM or HIGH, got {risk_level!r}"
            )

    last_triage_summary: dict[str, Any] = {
        "tier1_status": tier1_status,
        "triggers": triggers,
        "non_test_changed_lines": non_test_lines,
        "test_changed_lines": test_lines,
        "changed_files": changed_files,
        "curr_tree_sha": curr_tree_sha,
    }
    if normalized_risk is not None:
        last_triage_summary["tier2_risk_level"] = normalized_risk
        last_triage_summary["tier2_rationale"] = rationale or ""

    with _pool_state_lock(repo_root):
        existing_slots = _active_tasks_from_heartbeat(repo_root, epic_slug)
        raw_entry = existing_slots.get(slot_key) or existing_slots.get(str(slot))
        cur_entry: dict[str, Any] = (
            dict(raw_entry) if isinstance(raw_entry, Mapping) else {}
        )
        cur_entry.setdefault("status", "working")
        cur_entry.setdefault("branch", get_slot_branch(epic_slug, slot))
        cur_entry.setdefault("path", str(slot_path))
        if effective_task_id and not cur_entry.get("task_id"):
            cur_entry["task_id"] = effective_task_id
        for k_cnt, v_cnt in counters.items():
            if k_cnt != "last_triage" and (
                cur_entry.get(k_cnt) in (None, 0, []) and v_cnt not in (None, 0, [])
            ):
                cur_entry[k_cnt] = v_cnt
        cur_entry["last_triage"] = last_triage_summary
        counters["last_triage"] = last_triage_summary
        if effective_task_id:
            _write_durable_task_review_state(
                slot_path, epic_dir, slot, effective_task_id, counters
            )
        _emit_pool_heartbeat(
            root,
            repo_root,
            epic_slug,
            slot_updates={slot_key: cur_entry},
            last_event=f"Triage {slot_key} -> {tier1_status}",
        )

    if record_tier2 and normalized_risk is not None:
        if not main_wt.is_dir():
            raise RuntimeError(f"Main epic worktree does not exist at {main_wt}")
        append_review_audit_note(
            repo_root,
            main_wt,
            epic_dir,
            epic_slug,
            effective_task_id or "unknown",
            {
                "event": "tier2_risk_assessment",
                "task_id": effective_task_id,
                "slot": slot,
                "tier1_status": tier1_status,
                "risk_level": normalized_risk,
                "rationale": rationale or "",
                "pass1_tree_sha": pass1_tree_sha,
                "curr_tree_sha": curr_tree_sha,
            },
            commit=True,
        )

    result: dict[str, Any] = {
        "task_id": effective_task_id,
        "slot": slot,
        "pass1_tree_sha": pass1_tree_sha,
        "curr_tree_sha": curr_tree_sha,
        "tier1_status": tier1_status,
        "triggers": triggers,
        "non_test_changed_lines": non_test_lines,
        "test_changed_lines": test_lines,
        "changed_files": changed_files,
        "pass1_blockers": pass1_blockers,
        "bounded_diff": bounded_diff,
    }
    if normalized_risk is not None:
        result["tier2_recorded"] = True
        result["risk_level"] = normalized_risk
        result["rationale"] = rationale or ""
    return result


def merge_slot(
    root: Path,
    epic_dir: str,
    epic_slug: str,
    slot: int,
    task_id: str | None = None,
    epic_worktree_root: Path | None = None,
    *,
    active_wave: int | None = None,
    raise_on_error: bool = False,
) -> bool:
    """Reconcile main_wt .devtool mirrors, merge slot branch into epic worktree, and reset slot."""
    repo_root, default_wt = resolve_pool_roots(root, epic_dir)
    main_wt = epic_worktree_root if epic_worktree_root is not None else default_wt
    if not main_wt.is_dir():
        if raise_on_error:
            raise PoolError(
                f"MERGE_FAILED: main epic worktree not found at {main_wt}",
                code="MERGE_FAILED",
            )
        return False

    slot_branch = get_slot_branch(epic_slug, slot)
    slot_key = f"slot-{slot}"

    with _devtool_memory_lock(repo_root):
        _reconcile_main_wt_devtool_mirrors(main_wt, epic_dir)
        pre_merge_head = _ws._git_stdout(main_wt, "rev-parse", "HEAD")
        merge_base_sha = _ws._git_stdout(main_wt, "merge-base", "HEAD", slot_branch)

        res = subprocess.run(
            ["git", "merge", "--ff-only", slot_branch],
            cwd=main_wt,
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0:
            epic_scope = (
                re.sub(r"[^A-Z0-9]+", "_", (epic_slug or epic_dir).upper()).strip("_")
                or "EPIC"
            )
            msg = f"[{epic_scope}] Merge slot {slot}" + (
                f" for {task_id}" if task_id else ""
            )
            merge_proc = subprocess.run(
                ["git", "merge", "--no-ff", "-m", msg, slot_branch],
                cwd=main_wt,
                capture_output=True,
                text=True,
                check=False,
            )
            if merge_proc.returncode != 0:
                detail = (
                    (merge_proc.stderr or "") + "\n" + (merge_proc.stdout or "")
                ).strip()
                subprocess.run(
                    ["git", "merge", "--abort"],
                    cwd=main_wt,
                    capture_output=True,
                    check=False,
                )
                err_msg = (
                    f"MERGE_FAILED: failed to merge {slot_branch} into {main_wt}"
                    + (f": {detail}" if detail else "")
                )
                if raise_on_error:
                    raise PoolError(err_msg, code="MERGE_FAILED")
                print(err_msg, file=sys.stderr)
                return False

        codegen_suffix = ""
        post_merge_head = _ws._git_stdout(main_wt, "rev-parse", "HEAD")
        slot_path = get_slot_path(repo_root, epic_dir, slot)
        if pre_merge_head and post_merge_head and slot_path.is_dir():
            sync_res = _ws.sync_merged_slot_codegen(
                slot_path,
                main_wt,
                pre_merge_head=pre_merge_head,
                merge_base_sha=merge_base_sha,
                post_merge_head=post_merge_head,
            )
            if sync_res.codegen_ran and sync_res.codegen_rc != 0:
                print(
                    f"CODEGEN_MERGE_SYNC={sync_res.status}:{sync_res.codegen_rc}",
                    file=sys.stderr,
                )
                codegen_suffix = f" [codegen_rc={sync_res.codegen_rc}]"

        with _pool_state_lock(repo_root):
            existing_slots = _active_tasks_from_heartbeat(repo_root, epic_slug)
            working_tasks = sorted(
                _collect_other_active_tasks(existing_slots, slot, slot_key)
            )
            _emit_pool_heartbeat(
                root,
                repo_root,
                epic_slug,
                active_wave=active_wave,
                active_tasks=working_tasks,
                slot_updates={
                    slot_key: {
                        "status": "idle",
                        "branch": slot_branch,
                        "path": str(slot_path),
                        "task_id": None,
                        **_default_slot_counters(),
                    }
                },
                last_event=(
                    f"Merged {slot_key}"
                    + (f" ({task_id})" if task_id else "")
                    + codegen_suffix
                ),
            )
    return True


def _resolve_dev_script(slot_path: Path, repo_root: Path, script_name: str) -> Path:
    for base in (slot_path, repo_root):
        cand = (
            base
            / "skills"
            / "dev-implementation"
            / "resources"
            / "scripts"
            / script_name
        )
        if cand.is_file():
            return cand
    return Path(__file__).resolve().parent / script_name


def _find_epic_doc(epic_root: Path, stems: list[str]) -> Path | None:
    for stem in stems:
        for suffix in (".md", ".en.md"):
            cand = epic_root / f"{stem}{suffix}"
            if cand.is_file():
                return cand
    return None


def _resolve_slot_task_mirror(
    slot_path: Path,
    epic_dir: str,
    task_id: str,
) -> tuple[Path | None, str]:
    """Resolve a task markdown mirror inside slot_path by exact name or unique prefix."""
    clean_id = task_id.strip()
    if not clean_id or "/" in clean_id or "\\" in clean_id or clean_id in (".", ".."):
        return None, task_id

    slot_epic_dir = slot_path / ".devtool" / "epic" / epic_dir
    if slot_epic_dir.is_dir():
        exact_epic = slot_epic_dir / f"{clean_id}.md"
        if exact_epic.is_file() and not exact_epic.name.endswith(".vi.md"):
            return exact_epic, exact_epic.stem
        epic_matches = [
            cand
            for cand in sorted(slot_epic_dir.glob(f"{clean_id}_*.md"))
            if cand.is_file() and not cand.name.endswith(".vi.md")
        ]
        if len(epic_matches) == 1:
            return epic_matches[0], epic_matches[0].stem
        if len(epic_matches) > 1:
            return None, task_id

    features_dir = slot_path / ".devtool" / "features"
    done_dir = features_dir / "done"
    for directory in (features_dir, done_dir):
        if not directory.is_dir():
            continue
        exact_feat = directory / f"{clean_id}.md"
        if exact_feat.is_file() and not exact_feat.name.endswith(".vi.md"):
            return exact_feat, exact_feat.stem

    prefix_matches: list[Path] = []
    for directory in (features_dir, done_dir):
        if not directory.is_dir():
            continue
        prefix_matches.extend(
            cand
            for cand in sorted(directory.glob(f"{clean_id}_*.md"))
            if cand.is_file() and not cand.name.endswith(".vi.md")
        )
    if len(prefix_matches) == 1:
        return prefix_matches[0], prefix_matches[0].stem
    return None, task_id


def _tier_a_proven_ids(
    slot_epic_dir: Path,
    task_stem: str,
    task_id: str,
    scenario_file: Path,
    covers_ids: Sequence[str],
) -> set[str]:
    """Return `[Tier A - Unit]` scenario IDs already proven passing by TIER-C results in evidence JSON."""
    try:
        from check_bdd_traceability import scenario_tiers
        from result_reports import Case, verdicts
    except ImportError:
        return set()

    try:
        tiers = scenario_tiers(scenario_file)
    except Exception:
        return set()

    tier_a_ids = [
        cid
        for cid in covers_ids
        if re.search(r"\bTier\s*A\b", tiers.get(cid, ""), re.IGNORECASE)
    ]
    if not tier_a_ids:
        return set()

    evidence_file: Path | None = None
    for stem in dict.fromkeys((task_stem, task_id)):
        cand = slot_epic_dir / "evidence" / f"{stem}.json"
        if cand.is_file():
            evidence_file = cand
            break
    if evidence_file is None:
        return set()

    try:
        payload = json.loads(evidence_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    if not isinstance(payload, Mapping):
        return set()
    runs = payload.get("runs")
    if not isinstance(runs, Mapping):
        return set()
    verify = runs.get("verify")
    if not isinstance(verify, Mapping):
        return set()
    rows = verify.get("rows")
    if not isinstance(rows, list):
        return set()

    cases: list[Any] = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        if row.get("phase") != "TIER-C" or row.get("outcome") != "PASS":
            continue
        results = row.get("results")
        if not isinstance(results, Mapping) or results.get("fresh") is False:
            continue
        digest_obj = results.get("digest")
        if not isinstance(digest_obj, Mapping):
            continue
        raw_cases = digest_obj.get("cases")
        if not isinstance(raw_cases, list):
            continue
        for item in raw_cases:
            if isinstance(item, Mapping):
                cases.append(
                    Case(
                        str(item.get("name", "")),
                        str(item.get("classname", "")),
                        str(item.get("status", "")),
                    )
                )
    if not cases:
        return set()

    judged = verdicts(tier_a_ids, cases, scenario_metadata=tiers)
    return {cid for cid, (passed, _) in judged.items() if passed}


def _collect_slot_changed_files(slot_path: Path, repo_root: Path) -> list[str]:
    """Collect existing non-`.devtool/` files changed in the slot working tree or slot branch."""
    changed: set[str] = set()
    for git_args in (
        ["diff", "--name-only", "HEAD"],
        ["diff", "--cached", "--name-only"],
        ["ls-files", "--others", "--exclude-standard"],
    ):
        proc = subprocess.run(
            ["git", "-C", str(slot_path), *git_args],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                rel = line.strip()
                if rel:
                    changed.add(rel)

    if slot_path.resolve() != repo_root.resolve():
        base_proc = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        base_sha = base_proc.stdout.strip() if base_proc.returncode == 0 else ""
        if base_sha:
            mb_proc = subprocess.run(
                ["git", "-C", str(slot_path), "merge-base", "HEAD", base_sha],
                capture_output=True,
                text=True,
                check=False,
            )
            mb_sha = mb_proc.stdout.strip() if mb_proc.returncode == 0 else ""
            if mb_sha:
                branch_diff = subprocess.run(
                    [
                        "git",
                        "-C",
                        str(slot_path),
                        "diff",
                        "--name-only",
                        f"{mb_sha}..HEAD",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if branch_diff.returncode == 0:
                    for line in branch_diff.stdout.splitlines():
                        rel = line.strip()
                        if rel:
                            changed.add(rel)

    return sorted(
        rel
        for rel in changed
        if not rel.startswith(".devtool/") and (slot_path / rel).is_file()
    )


def _stage_files_for_security_scan(
    slot_path: Path, changed_files: Sequence[str], staging_dir: Path
) -> None:
    """Copy slot changed files into an isolated directory for non-history secret scanners."""
    for rel in changed_files:
        src = slot_path / rel
        dst = staging_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def _unwrap_security_command(cmd: Sequence[str]) -> tuple[list[str], list[str]]:
    """Split leading launcher/wrapper tokens from the underlying executable and its args."""
    orig = list(cmd)
    cur = list(cmd)
    while cur:
        candidate = _strip_command_wrappers(cur)
        if candidate and candidate != cur:
            cur = candidate
            continue
        base = Path(cur[0]).name.lower()
        next_cur: list[str] | None = None
        if base == "timeout":
            idx = 1
            while idx < len(cur) and cur[idx].startswith("-"):
                if cur[idx] in ("-k", "--kill-after", "-s", "--signal") and (
                    idx + 1 < len(cur)
                ):
                    idx += 2
                else:
                    idx += 1
            if idx < len(cur):
                idx += 1  # duration
            if idx < len(cur):
                next_cur = cur[idx:]
        elif base == "nice":
            idx = 1
            while idx < len(cur) and cur[idx].startswith("-"):
                if cur[idx] in ("-n", "--adjustment") and idx + 1 < len(cur):
                    idx += 2
                else:
                    idx += 1
            if idx < len(cur):
                next_cur = cur[idx:]
        elif base in ("nohup", "command", "exec"):
            idx = 1
            while idx < len(cur) and cur[idx].startswith("-"):
                tok = cur[idx]
                if tok == "--":
                    idx += 1
                    break
                if base == "exec" and tok == "-a" and idx + 1 < len(cur):
                    idx += 2
                else:
                    idx += 1
            if idx < len(cur):
                next_cur = cur[idx:]
        elif base == "stdbuf":
            idx = 1
            while idx < len(cur) and cur[idx].startswith("-"):
                if cur[idx] in (
                    "-i",
                    "-o",
                    "-e",
                    "--input",
                    "--output",
                    "--error",
                ) and idx + 1 < len(cur):
                    idx += 2
                else:
                    idx += 1
            if idx < len(cur):
                next_cur = cur[idx:]
        elif base == "asdf" and len(cur) >= 3 and cur[1] == "exec":
            next_cur = cur[2:]
        elif base == "direnv" and len(cur) >= 4 and cur[1] == "exec":
            next_cur = cur[3:]
        elif base == "pipx" and len(cur) >= 3 and cur[1] == "run":
            idx = 2
            while idx < len(cur) and cur[idx].startswith("-"):
                if cur[idx] in (
                    "--spec",
                    "--python",
                    "--index-url",
                    "--pip-args",
                ) and idx + 1 < len(cur):
                    idx += 2
                else:
                    idx += 1
            if idx < len(cur):
                next_cur = cur[idx:]
        if next_cur and next_cur != cur:
            cur = next_cur
            continue
        break
    prefix_len = len(orig) - len(cur)
    if prefix_len >= 0 and orig[prefix_len:] == cur:
        return orig[:prefix_len], cur
    return [], orig


def _exec_security_cmd(
    cmd: Sequence[str],
    *,
    cwd: Path,
    env: Mapping[str, str],
    manifest_name: str,
) -> tuple[subprocess.CompletedProcess[str] | None, str | None]:
    """Execute one security capability command, returning MECHANICAL_GATE_FAILED on OSError."""
    try:
        return (
            subprocess.run(
                list(cmd),
                cwd=cwd,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            ),
            None,
        )
    except OSError as exc:
        binary = cmd[0] if cmd else "<empty>"
        return (
            None,
            f"MECHANICAL_GATE_FAILED: security gate ({manifest_name}) could not execute "
            f"{binary!r}: {exc}",
        )


def _run_slot_security_gate(slot_path: Path, repo_root: Path) -> str | None:
    """Run manifest-declared `security` capabilities against slot changed files (non-history scan)."""
    quality_dir = slot_path / ".agents" / "quality"
    if not quality_dir.is_dir():
        quality_dir = repo_root / ".agents" / "quality"
    if not quality_dir.is_dir():
        return None

    security_specs: list[tuple[str, list[str]]] = []
    for manifest_path in sorted(quality_dir.glob("*-quality.json")):
        if not manifest_path.is_file():
            continue
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, Mapping):
            continue
        caps = data.get("capabilities")
        if not isinstance(caps, Mapping) or "security" not in caps:
            continue
        raw_cap = caps.get("security")
        cmd: list[str] = []
        if isinstance(raw_cap, list) and all(isinstance(x, str) for x in raw_cap):
            cmd = list(raw_cap)
        elif isinstance(raw_cap, Mapping):
            raw_cmd = raw_cap.get("command")
            if isinstance(raw_cmd, list) and all(isinstance(x, str) for x in raw_cmd):
                cmd = list(raw_cmd)
            elif isinstance(raw_cmd, str) and raw_cmd.strip():
                cmd = shlex.split(raw_cmd)
        elif isinstance(raw_cap, str) and raw_cap.strip():
            cmd = shlex.split(raw_cap)
        if cmd:
            security_specs.append((manifest_path.name, cmd))

    if not security_specs:
        return None

    changed_files = _collect_slot_changed_files(slot_path, repo_root)
    if not changed_files:
        return None

    env = dict(os.environ)
    env["D3NEXUS_CHANGED_FILES"] = "\n".join(changed_files)
    seen_cmds: set[tuple[str, ...]] = set()

    skills_dir = str(REPO_ROOT / "skills")
    for manifest_name, raw_cmd in security_specs:
        base_cmd = [
            arg.replace("{skills_dir}", skills_dir).replace("{base_ref}", "HEAD")
            for arg in raw_cmd
        ]
        cmd_key = tuple(base_cmd)
        if cmd_key in seen_cmds:
            continue
        seen_cmds.add(cmd_key)

        prefix, unwrapped = _unwrap_security_command(base_cmd)
        prog_name = Path(unwrapped[0]).name.lower().removesuffix(".exe")
        has_files_placeholder = any(
            arg in ("{files}", "{changed_files}") for arg in base_cmd
        )

        if has_files_placeholder:
            expanded: list[str] = []
            for arg in base_cmd:
                if arg in ("{files}", "{changed_files}"):
                    expanded.extend(changed_files)
                else:
                    expanded.append(arg)
            res, exec_err = _exec_security_cmd(
                expanded, cwd=slot_path, env=env, manifest_name=manifest_name
            )
            if exec_err is not None:
                return exec_err
        elif prog_name == "gitleaks":
            with tempfile.TemporaryDirectory(prefix="d3nexus-sec-") as tmp_dir_str:
                tmp_dir = Path(tmp_dir_str)
                _stage_files_for_security_scan(slot_path, changed_files, tmp_dir)
                kept_flags: list[str] = []
                idx = 1
                if idx < len(unwrapped) and unwrapped[idx] in (
                    "detect",
                    "protect",
                    "git",
                    "dir",
                ):
                    idx += 1
                while idx < len(unwrapped):
                    tok = unwrapped[idx]
                    if tok in ("--source", "-s", "--log-opts"):
                        idx += 2
                        continue
                    if tok.startswith(("--source=", "-s=", "--log-opts=")) or tok in (
                        "--no-git",
                        "--staged",
                        "--pre-commit",
                        ".",
                    ):
                        idx += 1
                        continue
                    if tok in ("--config", "-c") and idx + 1 < len(unwrapped):
                        cfg = Path(unwrapped[idx + 1])
                        kept_flags.extend(
                            [tok, str(cfg if cfg.is_absolute() else (slot_path / cfg))]
                        )
                        idx += 2
                        continue
                    if tok.startswith(("--config=", "-c=")):
                        flag_name, raw_cfg = tok.split("=", 1)
                        cfg = Path(raw_cfg)
                        kept_flags.append(
                            f"{flag_name}={cfg if cfg.is_absolute() else (slot_path / cfg)}"
                        )
                        idx += 1
                        continue
                    kept_flags.append(tok)
                    idx += 1
                res, exec_err = _exec_security_cmd(
                    [
                        *prefix,
                        unwrapped[0],
                        "detect",
                        "--no-git",
                        "--source",
                        str(tmp_dir),
                        *kept_flags,
                    ],
                    cwd=slot_path,
                    env=env,
                    manifest_name=manifest_name,
                )
                if exec_err is not None:
                    return exec_err
        elif prog_name == "trufflehog":
            with tempfile.TemporaryDirectory(prefix="d3nexus-sec-") as tmp_dir_str:
                tmp_dir = Path(tmp_dir_str)
                _stage_files_for_security_scan(slot_path, changed_files, tmp_dir)
                extra: list[str] = []
                idx = 1
                if idx < len(unwrapped) and unwrapped[idx] in ("git", "filesystem"):
                    idx += 1
                while idx < len(unwrapped):
                    tok = unwrapped[idx]
                    if tok in ("--since-commit", "--branch", "--max-depth"):
                        idx += 2
                        continue
                    if tok.startswith(
                        (
                            "--since-commit=",
                            "--branch=",
                            "--max-depth=",
                            "file://",
                        )
                    ) or tok in ("--bare", "."):
                        idx += 1
                        continue
                    extra.append(tok)
                    idx += 1
                res, exec_err = _exec_security_cmd(
                    [*prefix, unwrapped[0], "filesystem", str(tmp_dir), *extra],
                    cwd=slot_path,
                    env=env,
                    manifest_name=manifest_name,
                )
                if exec_err is not None:
                    return exec_err
        elif prog_name in ("ripsecrets", "secretlint", "semgrep") or (
            prog_name == "detect-secrets" and "scan" in unwrapped[1:]
        ):
            trimmed = base_cmd[:-1] if base_cmd and base_cmd[-1] == "." else base_cmd
            run_cmd = [*trimmed, *changed_files]
            res, exec_err = _exec_security_cmd(
                run_cmd, cwd=slot_path, env=env, manifest_name=manifest_name
            )
            if exec_err is not None:
                return exec_err
        else:
            res, exec_err = _exec_security_cmd(
                base_cmd, cwd=slot_path, env=env, manifest_name=manifest_name
            )
            if exec_err is not None:
                return exec_err

        assert res is not None
        if res.returncode != 0:
            detail = (
                (res.stdout or "").strip()
                or (res.stderr or "").strip()
                or f"exit {res.returncode}"
            )
            return (
                f"MECHANICAL_GATE_FAILED: security gate ({manifest_name}) failed "
                f"(exit {res.returncode}): {detail}"
            )

    return None


def _run_finalize_mechanical_gates(
    slot_path: Path,
    repo_root: Path,
    epic_dir: str,
    epic_slug: str,
    task_id: str,
) -> str | None:
    """Verify run_task_checks.py status, check_bdd_traceability.py, and slot security gate."""
    slot_epic_dir = slot_path / ".devtool" / "epic" / epic_dir
    task_mirror, resolved_task_id = _resolve_slot_task_mirror(
        slot_path, epic_dir, task_id
    )
    if task_mirror is None or not task_mirror.is_file():
        return f"MECHANICAL_GATE_FAILED: task file not found for {task_id}"

    rtc_script = _resolve_dev_script(slot_path, repo_root, "run_task_checks.py")
    if not rtc_script.is_file():
        return "MECHANICAL_GATE_FAILED: run_task_checks.py not found"
    rtc_res = subprocess.run(
        [sys.executable, "-B", str(rtc_script), "status", str(task_mirror)],
        cwd=slot_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if rtc_res.returncode != 0 or "done gate: PASS" not in (rtc_res.stdout or ""):
        detail = (
            rtc_res.stdout or rtc_res.stderr or f"exit {rtc_res.returncode}"
        ).strip()
        return f"MECHANICAL_GATE_FAILED: run_task_checks.py status failed ({detail})"

    cbt_script = _resolve_dev_script(slot_path, repo_root, "check_bdd_traceability.py")
    if cbt_script.is_file():
        task_text = task_mirror.read_text(encoding="utf-8")
        covers_ids: list[str] = []
        for line in task_text.splitlines():
            m = _COVERS_LINE_RE.match(line)
            if m:
                covers_ids.extend(_ID_TOKEN_RE.findall(m.group(1)))
        covers_ids = list(dict.fromkeys(covers_ids))

        scenario_file = _find_epic_doc(slot_epic_dir, ["bdd_scenarios"])
        if covers_ids and scenario_file is not None:
            proven_tier_a = _tier_a_proven_ids(
                slot_epic_dir,
                task_mirror.stem,
                resolved_task_id,
                scenario_file,
                covers_ids,
            )
            remaining_ids = [cid for cid in covers_ids if cid not in proven_tier_a]
            hld_file = _find_epic_doc(slot_epic_dir, [epic_dir, epic_slug])
            roots: list[str] = []
            if hld_file is not None:
                for line in hld_file.read_text(encoding="utf-8").splitlines():
                    if line.startswith("Integration test roots:"):
                        raw_val = line.split(":", 1)[1]
                        roots = [
                            tok
                            for part in raw_val.split(",")
                            for tok in part.split()
                            if tok.strip()
                        ]
                        break
            if not roots and (slot_path / "tests").is_dir():
                roots = ["tests"]
            existing_roots = [r for r in roots if (slot_path / r).is_dir()]
            if remaining_ids and existing_roots:
                cbt_res = subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        str(cbt_script),
                        "tests",
                        "--scenarios",
                        str(scenario_file),
                        "--roots",
                        *existing_roots,
                        "--ids",
                        *remaining_ids,
                    ],
                    cwd=slot_path,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if cbt_res.returncode != 0:
                    detail = (
                        cbt_res.stdout or cbt_res.stderr or f"exit {cbt_res.returncode}"
                    ).strip()
                    return f"MECHANICAL_GATE_FAILED: check_bdd_traceability.py failed ({detail})"

    sec_error = _run_slot_security_gate(slot_path, repo_root)
    if sec_error is not None:
        return sec_error
    return None


_FRONTMATTER_STATUS_RE = re.compile(
    r"""^status:\s*["'`]?([\w-]+)["'`]?\s*(?:#.*)?$""",
    re.MULTILINE,
)


def _parse_task_frontmatter_status(text: str) -> str | None:
    head = re.match(r"---\n(.*?)\n---", text, re.DOTALL)
    if not head:
        return None
    found = _FRONTMATTER_STATUS_RE.search(head.group(1))
    return found.group(1).strip().lower() if found else None


def _task_status_in_worktree(wt: Path, epic_dir: str, task_id: str) -> str | None:
    mirror, resolved = _resolve_slot_task_mirror(wt, epic_dir, task_id)
    candidates: list[Path] = []
    if mirror is not None and mirror.is_file():
        candidates.append(mirror)
    for stem in dict.fromkeys([task_id, resolved]):
        for rel in (
            Path(".devtool") / "features" / "done" / f"{stem}.md",
            Path(".devtool") / "epic" / epic_dir / f"{stem}.md",
            Path(".devtool") / "features" / f"{stem}.md",
        ):
            cand = wt / rel
            if cand.is_file() and cand not in candidates:
                candidates.append(cand)
    statuses = [
        _parse_task_frontmatter_status(p.read_text(encoding="utf-8", errors="replace"))
        for p in candidates
    ]
    if "done" in statuses:
        return "done"
    for st in statuses:
        if st:
            return st
    return None


def _slot_tree_is_clean(main_wt: Path, slot_path: Path) -> bool:
    st = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=slot_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if st.returncode != 0:
        return False
    excluded = {rel.rstrip("/") for rel in _get_excluded_mounts(main_wt, slot_path)}
    for raw_line in st.stdout.splitlines():
        if not raw_line.strip():
            continue
        code = raw_line[:2]
        rel = raw_line[3:].strip().rstrip("/")
        if code == "??" and (
            rel in excluded or any(rel.startswith(f"{ex}/") for ex in excluded)
        ):
            continue
        return False
    return True


def _audit_note_exists_for_task_mode(
    main_wt: Path,
    epic_dir: str,
    task_ids: Sequence[str],
    mode: str,
) -> bool:
    audit_path = main_wt / ".devtool" / "epic" / epic_dir / "review_audit_notes.jsonl"
    if not audit_path.is_file():
        return False
    id_set = {t.strip() for t in task_ids if t and t.strip()}
    try:
        raw_lines = audit_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    for line in raw_lines:
        stripped = line.strip()
        if not stripped:
            continue
        try:
            row = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if (
            isinstance(row, Mapping)
            and str(row.get("task_id") or "") in id_set
            and str(row.get("mode") or "") == mode
        ):
            return True
    return False


def _reset_slot_heartbeat_idle(
    root: Path,
    repo_root: Path,
    epic_dir: str,
    epic_slug: str,
    slot: int,
    *,
    active_wave: int | None,
    last_event: str,
) -> None:
    slot_key = f"slot-{slot}"
    slot_branch = get_slot_branch(epic_slug, slot)
    slot_path = get_slot_path(repo_root, epic_dir, slot)
    with _pool_state_lock(repo_root):
        existing_slots = _active_tasks_from_heartbeat(repo_root, epic_slug)
        working_tasks = sorted(
            _collect_other_active_tasks(existing_slots, slot, slot_key)
        )
        _emit_pool_heartbeat(
            root,
            repo_root,
            epic_slug,
            active_wave=active_wave,
            active_tasks=working_tasks,
            slot_updates={
                slot_key: {
                    "status": "idle",
                    "branch": slot_branch,
                    "path": str(slot_path),
                    "task_id": None,
                    **_default_slot_counters(),
                }
            },
            last_event=last_event,
        )


def _cleanup_slot_review_state_sidecars(
    slot_path: Path,
    epic_dir: str,
    task_ids: Sequence[str],
) -> None:
    for tid in dict.fromkeys(t.strip() for t in task_ids if t and t.strip()):
        cand = slot_path / _review_state_relpath(epic_dir, tid)
        if cand.exists() or cand.is_symlink():
            with contextlib.suppress(OSError):
                cand.unlink()
    pool_dir = slot_path / ".devtool" / "epic" / epic_dir / "evidence" / "pool"
    if pool_dir.is_dir():
        with contextlib.suppress(OSError):
            if not any(pool_dir.iterdir()):
                pool_dir.rmdir()


def finalize_slot(
    root: Path,
    epic_dir: str,
    epic_slug: str,
    slot: int,
    task_id: str,
    *,
    mode: str = "pass1-approved",
    risk_level: str | None = None,
    rationale: str | None = None,
    review_payload: Mapping[str, Any] | None = None,
    active_wave: int | None = None,
    epic_worktree_root: Path | None = None,
    resume_merge: bool = False,
) -> dict[str, Any]:
    """Verify mechanical gates, mark task done, commit slot, merge to main_wt, and record main_wt audit notes."""
    if mode not in FINALIZE_MODES:
        raise ValueError(
            f"Unsupported finalize mode {mode!r}; expected one of {FINALIZE_MODES}"
        )

    effective_risk: str | None = None
    if mode == "tier2-short-circuit":
        effective_risk = (risk_level or "LOW").strip().upper()
        if effective_risk != "LOW":
            raise ValueError(
                f"tier2-short-circuit requires risk_level LOW, got {risk_level!r}"
            )
    elif risk_level is not None:
        effective_risk = risk_level.strip().upper()

    repo_root, default_wt = resolve_pool_roots(root, epic_dir)
    main_wt = epic_worktree_root if epic_worktree_root is not None else default_wt
    slot_path = get_slot_path(repo_root, epic_dir, slot)

    if not slot_path.is_dir():
        return {"ok": False, "error": f"Slot {slot} worktree not found at {slot_path}"}
    if not main_wt.is_dir():
        return {"ok": False, "error": f"Main epic worktree not found at {main_wt}"}
    _require_own_worktree(slot_path)

    norm_review = (
        normalize_task_review_payload(review_payload)
        if review_payload is not None
        else None
    )

    task_mirror, resolved_task_id = _resolve_slot_task_mirror(
        slot_path, epic_dir, task_id
    )
    if task_mirror is None:
        _, resolved_task_id = _resolve_slot_task_mirror(main_wt, epic_dir, task_id)
    task_candidates = list(dict.fromkeys([task_id, resolved_task_id]))

    # Load Pass 1 observations from crash-safe journal (falling back to pre-merge heartbeat / durable state)
    p1_observations, journal_path = _read_pool_review_state_journal(
        repo_root, epic_slug, task_candidates
    )
    if not p1_observations:
        slot_key = f"slot-{slot}"
        with _pool_state_lock(repo_root):
            existing_slots_pre = _active_tasks_from_heartbeat(repo_root, epic_slug)
        raw_entry_pre = existing_slots_pre.get(slot_key) or existing_slots_pre.get(
            str(slot)
        )
        if isinstance(raw_entry_pre, Mapping):
            hb_obs = raw_entry_pre.get("pass1_observations")
            if isinstance(hb_obs, list) and hb_obs:
                p1_observations = [
                    dict(o) if isinstance(o, Mapping) else o for o in hb_obs
                ]
    if not p1_observations:
        durable_pre = _read_durable_task_review_state(
            slot_path, main_wt, repo_root, epic_dir, slot, task_id
        )
        dur_obs = durable_pre.get("pass1_observations")
        if isinstance(dur_obs, list) and dur_obs:
            p1_observations = [
                dict(o) if isinstance(o, Mapping) else o for o in dur_obs
            ]
    if p1_observations and journal_path is None:
        _write_pool_review_state_journal(
            repo_root, epic_slug, task_id, p1_observations, slot=slot
        )

    already_merged = False
    if resume_merge:
        if not _slot_tree_is_clean(main_wt, slot_path):
            return {
                "ok": False,
                "code": "RESUME_MERGE_DIRTY_SLOT",
                "error": "RESUME_MERGE_FAILED: slot working tree is not clean; commit or resolve changes before --resume-merge",
                "task_id": task_id,
                "slot": slot,
                "mode": mode,
                "merged": False,
            }
        slot_task_status = _task_status_in_worktree(slot_path, epic_dir, task_id)
        main_task_status = _task_status_in_worktree(main_wt, epic_dir, task_id)
        if slot_task_status != "done" and main_task_status != "done":
            return {
                "ok": False,
                "code": "RESUME_MERGE_TASK_NOT_DONE",
                "error": f"RESUME_MERGE_FAILED: task {task_id} status is not 'done' in slot or epic worktree",
                "task_id": task_id,
                "slot": slot,
                "mode": mode,
                "merged": False,
            }
        slot_head = _git_head_sha(slot_path)
        if not slot_head:
            return {
                "ok": False,
                "code": "RESUME_MERGE_NO_HEAD",
                "error": f"RESUME_MERGE_FAILED: unable to resolve HEAD for slot {slot}",
                "task_id": task_id,
                "slot": slot,
                "mode": mode,
                "merged": False,
            }
        already_merged = _is_ancestor(main_wt, slot_head, "HEAD")
        if not already_merged:
            try:
                merge_slot(
                    root,
                    epic_dir,
                    epic_slug,
                    slot,
                    task_id=task_id,
                    epic_worktree_root=main_wt,
                    active_wave=active_wave,
                    raise_on_error=True,
                )
            except PoolError as exc:
                return {
                    "ok": False,
                    "code": exc.code,
                    "error": str(exc),
                    "task_id": task_id,
                    "slot": slot,
                    "mode": mode,
                    "merged": False,
                }
    else:
        gate_error = _run_finalize_mechanical_gates(
            slot_path, repo_root, epic_dir, epic_slug, task_id
        )
        if gate_error is not None:
            return {
                "ok": False,
                "code": "MECHANICAL_GATE_FAILED",
                "error": gate_error,
                "task_id": task_id,
                "slot": slot,
                "mode": mode,
                "merged": False,
            }

        if (
            mode == "pass1-approved"
            and norm_review is not None
            and (
                not norm_review.get("valid")
                or norm_review.get("verdict") != "APPROVED"
                or norm_review.get("blockers")
            )
        ):
            return {
                "ok": False,
                "code": "MECHANICAL_GATE_FAILED",
                "error": "MECHANICAL_GATE_FAILED: pass1-approved requires an APPROVED review payload with zero blockers",
                "task_id": task_id,
                "slot": slot,
                "mode": mode,
                "merged": False,
            }

        if mode == "tier2-short-circuit":
            slot_key = f"slot-{slot}"
            with _pool_state_lock(repo_root):
                existing_slots = _active_tasks_from_heartbeat(repo_root, epic_slug)
                raw_entry = existing_slots.get(slot_key) or existing_slots.get(
                    str(slot)
                )
                entry: Mapping[str, Any] = (
                    raw_entry if isinstance(raw_entry, Mapping) else {}
                )
                counters = _carry_forward_slot_counters(entry)
                if (
                    not counters.get("pass1_tree_sha")
                    or int(counters.get("fix_passes_used") or 0) == 0
                    or counters.get("last_triage") is None
                ):
                    durable_fin = _read_durable_task_review_state(
                        slot_path, main_wt, repo_root, epic_dir, slot, task_id
                    )
                    if _restore_counters_from_durable(counters, durable_fin):
                        restored_entry = dict(entry)
                        restored_entry.setdefault("status", "working")
                        restored_entry.setdefault(
                            "branch", get_slot_branch(epic_slug, slot)
                        )
                        restored_entry.setdefault("path", str(slot_path))
                        restored_entry["task_id"] = task_id
                        restored_entry.update(counters)
                        _emit_pool_heartbeat(
                            root,
                            repo_root,
                            epic_slug,
                            slot_updates={slot_key: restored_entry},
                            last_event=f"Restored {slot_key} review counters from durable evidence",
                        )
            last_triage = counters.get("last_triage")
            triage_ok = (
                int(counters.get("fix_passes_used", 0)) == 1
                and isinstance(last_triage, Mapping)
                and last_triage.get("tier1_status") == "ELIGIBLE_FOR_SHORT_CIRCUIT"
            )
            if triage_ok and isinstance(last_triage, Mapping):
                curr_tree_sha = capture_slot_tree_sha(
                    slot_path, epic_dir, main_wt=main_wt
                )
                triage_ok = bool(curr_tree_sha) and curr_tree_sha == last_triage.get(
                    "curr_tree_sha"
                )
            if not triage_ok:
                return {
                    "ok": False,
                    "code": "TIER1_SHORT_CIRCUIT_NOT_ELIGIBLE",
                    "error": "MECHANICAL_GATE_FAILED: tier2-short-circuit requires prior triage-fix ELIGIBLE_FOR_SHORT_CIRCUIT on current slot tree",
                    "task_id": task_id,
                    "slot": slot,
                    "mode": mode,
                    "merged": False,
                }

        sync_script = _resolve_dev_script(slot_path, repo_root, "sync_task_status.py")
        if sync_script.is_file() and task_mirror is not None and task_mirror.is_file():
            sync_res = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(sync_script),
                    "task",
                    resolved_task_id,
                    "done",
                ],
                cwd=slot_path,
                capture_output=True,
                text=True,
                check=False,
            )
            if sync_res.returncode != 0:
                detail = (
                    sync_res.stderr or sync_res.stdout or f"exit {sync_res.returncode}"
                ).strip()
                return {
                    "ok": False,
                    "code": "MECHANICAL_GATE_FAILED",
                    "error": f"MECHANICAL_GATE_FAILED: sync_task_status failed ({detail})",
                    "task_id": task_id,
                    "slot": slot,
                    "mode": mode,
                    "merged": False,
                }

        # Clean transient .review_state.json sidecars prior to commit (Pass 1 observations
        # remain safely persisted in <repo_root>/.devtool/state/pool_review_state/).
        _cleanup_slot_review_state_sidecars(slot_path, epic_dir, task_candidates)

        excluded_mounts = _get_excluded_mounts(main_wt, slot_path)
        subprocess.run(
            ["git", "add", "-A"],
            cwd=slot_path,
            capture_output=True,
            text=True,
            check=True,
        )
        unstage_paths = [
            f".devtool/epic/{epic_dir}/review_audit_notes*",
            *excluded_mounts,
        ]
        if unstage_paths:
            if _ref_exists(slot_path, "HEAD"):
                subprocess.run(
                    ["git", "reset", "-q", "HEAD", "--", *unstage_paths],
                    cwd=slot_path,
                    capture_output=True,
                    text=True,
                    check=True,
                )
            else:
                subprocess.run(
                    [
                        "git",
                        "rm",
                        "-r",
                        "-q",
                        "--cached",
                        "--ignore-unmatch",
                        "--",
                        *unstage_paths,
                    ],
                    cwd=slot_path,
                    capture_output=True,
                    text=True,
                    check=False,
                )
        cached_check = subprocess.run(
            ["git", "diff", "--cached", "--quiet"],
            cwd=slot_path,
            capture_output=True,
            check=False,
        )
        if cached_check.returncode != 0:
            commit_title = f"[{epic_slug.upper()}] Complete {task_id}"
            subprocess.run(
                ["git", "commit", "-m", commit_title],
                cwd=slot_path,
                capture_output=True,
                text=True,
                check=True,
            )

        try:
            merge_slot(
                root,
                epic_dir,
                epic_slug,
                slot,
                task_id=task_id,
                epic_worktree_root=main_wt,
                active_wave=active_wave,
                raise_on_error=True,
            )
        except PoolError as exc:
            return {
                "ok": False,
                "code": exc.code,
                "error": str(exc),
                "task_id": task_id,
                "slot": slot,
                "mode": mode,
                "merged": False,
            }

    incoming_obs = (
        list(norm_review.get("observations") or []) if norm_review is not None else []
    )
    if mode == "pass1-approved":
        combined_observations = _combine_dedup_observations(
            task_id, incoming_obs, [], mode=mode
        )
    else:
        combined_observations = _combine_dedup_observations(
            task_id, p1_observations, incoming_obs, mode=mode
        )

    audit_entry: dict[str, Any] | None = None
    if mode == "tier2-short-circuit":
        audit_entry = {
            "event": "tier2_short_circuit",
            "mode": mode,
            "task_id": task_id,
            "slot": slot,
            "risk_level": effective_risk or "LOW",
            "rationale": rationale or "",
        }
        if combined_observations:
            audit_entry["observations"] = combined_observations
    elif mode == "pass2-complete":
        if norm_review is not None and (
            norm_review.get("verdict") == "CHANGES_REQUESTED"
            or norm_review.get("blockers")
        ):
            audit_entry = {
                "event": "pass2_residual_logged_on_cap",
                "mode": mode,
                "task_id": task_id,
                "slot": slot,
                "verdict": norm_review.get("verdict"),
                "blockers": norm_review.get("blockers", []),
                "observations": combined_observations,
                "rationale": rationale or "",
            }
        elif combined_observations:
            audit_entry = {
                "event": "pass2_observations",
                "mode": mode,
                "task_id": task_id,
                "slot": slot,
                "observations": combined_observations,
                "rationale": rationale or "",
            }
        elif rationale:
            audit_entry = {
                "event": "pass2_complete",
                "mode": mode,
                "task_id": task_id,
                "slot": slot,
                "rationale": rationale,
            }
    elif mode == "pass1-approved":
        if (
            norm_review is not None and norm_review.get("coerced_from_non_blocking")
        ) or combined_observations:
            audit_entry = {
                "event": (
                    "coerced_non_blocking_approval"
                    if norm_review is not None
                    and norm_review.get("coerced_from_non_blocking")
                    else "pass1_observations"
                ),
                "mode": mode,
                "task_id": task_id,
                "slot": slot,
                "coerced_from_non_blocking": bool(
                    norm_review is not None
                    and norm_review.get("coerced_from_non_blocking")
                ),
                "observations": combined_observations,
                "rationale": rationale or "",
            }
        elif rationale:
            audit_entry = {
                "event": "pass1_approved",
                "mode": mode,
                "task_id": task_id,
                "slot": slot,
                "rationale": rationale,
            }

    audit_path_str: str | None = None
    audit_recorded = False
    with _devtool_memory_lock(repo_root):
        already_recorded = resume_merge and _audit_note_exists_for_task_mode(
            main_wt, epic_dir, task_candidates, mode
        )
        if audit_entry is not None and not already_recorded:
            audit_path = append_review_audit_note(
                repo_root,
                main_wt,
                epic_dir,
                epic_slug,
                task_id,
                audit_entry,
                commit=True,
            )
            audit_path_str = str(audit_path)
            audit_recorded = True
        elif already_recorded:
            # A crash between append and commit leaves the note only in the working tree.
            _commit_review_audit_notes(main_wt, epic_dir, epic_slug, task_id)
            audit_path_str = str(
                main_wt / ".devtool" / "epic" / epic_dir / "review_audit_notes.jsonl"
            )

    # Unlink Pass 1 observation journal strictly AFTER durable audit commit succeeds
    _unlink_pool_review_state_journal(repo_root, epic_slug, task_candidates)

    if resume_merge and already_merged:
        _reset_slot_heartbeat_idle(
            root,
            repo_root,
            epic_dir,
            epic_slug,
            slot,
            active_wave=active_wave,
            last_event=f"Resumed post-merge finalization for slot-{slot} ({task_id})",
        )

    return {
        "ok": True,
        "task_id": task_id,
        "slot": slot,
        "mode": mode,
        "merged": True,
        "already_merged": already_merged,
        "audit_note_recorded": audit_recorded,
        "audit_note_already_present": already_recorded,
        "audit_notes_path": audit_path_str,
        "head_sha": _git_head_sha(main_wt),
    }


def cleanup_slots_report(
    root: Path,
    epic_dir: str,
    epic_slug: str,
    pool_size: int = 2,
    *,
    base_ref: str | None = None,
    discard_unmerged: bool = False,
    stale_only: bool = False,
) -> dict[str, Any]:
    """Safely remove clean/integrated slot worktrees and orphan branches while preserving dirty/unmerged work."""
    repo_root = resolve_repo_root(root)
    integration_ref = _resolve_integration_target(repo_root, epic_slug, base_ref)
    wt_by_branch = _list_worktrees_by_branch(repo_root)

    candidates: dict[str, tuple[str | None, str, Path | None]] = {}
    for slot in range(1, pool_size + 1):
        fixed_slot_key: str = f"slot-{slot}"
        slot_branch = get_slot_branch(epic_slug, slot)
        slot_path = get_slot_path(repo_root, epic_dir, slot)
        candidates[slot_branch] = (fixed_slot_key, slot_branch, slot_path)

    for branch in _discover_epic_slot_branches(repo_root, epic_dir, epic_slug):
        if branch not in candidates:
            slot_m = branch.rsplit("slot-", 1)[-1]
            orphan_slot_key: str | None = f"slot-{slot_m}" if slot_m.isdigit() else None
            candidates[branch] = (orphan_slot_key, branch, wt_by_branch.get(branch))

    removed: list[str] = []
    removed_slots: list[str] = []
    preserved_dirty: list[str] = []
    preserved_unmerged: list[str] = []
    preserved_in_use: list[str] = []

    for branch, (slot_key, _, default_path) in candidates.items():
        wt_path = wt_by_branch.get(branch, default_path)
        with contextlib.ExitStack() as held:
            # The write lock of the slot comes before the state lock of the pool: a dispatch holds the
            # first one while it works and takes the second one at its end. `stale_only` removes no folder.
            guarded = False
            if not stale_only and wt_path is not None and wt_path.is_dir():
                try:
                    held.enter_context(_wr.checkout_guard(wt_path, real_home=None))
                except _wr.CheckoutBusy as exc:
                    preserved_in_use.append(f"{branch}: {exc}")
                    continue
                guarded = True
            held.enter_context(_pool_state_lock(repo_root))
            wt_exists = wt_path is not None and wt_path.is_dir()
            if wt_exists and not stale_only and not guarded:
                preserved_in_use.append(
                    f"{branch}: the folder appeared after the check for its write lock, "
                    "so the lock was not taken; run the cleanup again"
                )
                continue
            branch_exists = _ref_exists(repo_root, branch)

            if not wt_exists and not branch_exists:
                if slot_key:
                    removed_slots.append(slot_key)
                continue

            if stale_only and wt_exists:
                # Stale-only mode leaves live slot worktrees intact.
                continue

            dirty = False
            status_ok = False
            status_lines: list[str] = []
            if wt_exists and wt_path is not None:
                st = subprocess.run(
                    ["git", "status", "--porcelain"],
                    cwd=wt_path,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                status_ok = st.returncode == 0
                status_lines = [line for line in st.stdout.splitlines() if line]
                dirty = (not status_ok) or bool(status_lines)

            unmerged = branch_exists and not _is_ancestor(
                repo_root, branch, integration_ref
            )

            if (
                dirty
                and not unmerged
                and status_ok
                and wt_path is not None
                and all(
                    line == " M .vscode/settings.json" or line.startswith("?? ")
                    for line in status_lines
                )
            ):
                if _ws.restore_ide_title_noise(wt_path):
                    st_after = subprocess.run(
                        ["git", "status", "--porcelain"],
                        cwd=wt_path,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    status_ok = st_after.returncode == 0
                    status_lines = [
                        line for line in st_after.stdout.splitlines() if line
                    ]
                    dirty = (not status_ok) or bool(status_lines)

            if (dirty or unmerged) and not discard_unmerged:
                if dirty:
                    preserved_dirty.append(branch)
                if unmerged:
                    preserved_unmerged.append(branch)
                continue

            if wt_exists and wt_path is not None:
                rm_cmd = ["git", "worktree", "remove"]
                if discard_unmerged:
                    rm_cmd.append("--force")
                rm_cmd.append(str(wt_path))
                # The question about users is the last step before the removal; nothing runs between them.
                answer = _wu.in_use(wt_path)
                if answer is not None:
                    preserved_in_use.append(f"{branch}: {answer}")
                    continue
                rm_res = subprocess.run(
                    rm_cmd,
                    cwd=repo_root,
                    capture_output=True,
                    check=False,
                )
                if rm_res.returncode != 0:
                    preserved_dirty.append(branch)
                    continue

            if branch_exists:
                if not wt_exists:
                    subprocess.run(
                        ["git", "worktree", "prune"],
                        cwd=repo_root,
                        capture_output=True,
                        check=False,
                    )
                # Ancestor check against integration_ref already guarded safety unless discard_unmerged is True.
                br_res = subprocess.run(
                    ["git", "branch", "-D", branch],
                    cwd=repo_root,
                    capture_output=True,
                    check=False,
                )
                if br_res.returncode != 0:
                    preserved_unmerged.append(branch)
                    continue

            removed.append(branch)
            if slot_key:
                removed_slots.append(slot_key)

    with _pool_state_lock(repo_root):
        subprocess.run(
            ["git", "worktree", "prune"],
            cwd=repo_root,
            capture_output=True,
            check=False,
        )
        ghosts_removed = _ws.sweep_ghost_worktrees(repo_root, keep=_wu.in_use)
        try:
            reaped_dd = _ws.reap_orphaned_xcode_derived_data(repo_root, dry_run=False)
        except Exception:
            reaped_dd = []
        derived_data_removed = [entry.name for entry in reaped_dd if entry.removed]

    if removed_slots:
        _emit_pool_heartbeat(
            root,
            repo_root,
            epic_slug,
            remove_slots=removed_slots,
            last_event=(
                f"Cleaned {len(removed)} worker slot(s); preserved "
                f"{len(preserved_dirty) + len(preserved_unmerged) + len(preserved_in_use)}"
            ),
        )

    clean_ok = not preserved_dirty and not preserved_unmerged and not preserved_in_use
    return {
        "ok": clean_ok,
        "removed": removed,
        "preserved_dirty": sorted(set(preserved_dirty)),
        "preserved_unmerged": sorted(set(preserved_unmerged)),
        "preserved_in_use": sorted(set(preserved_in_use)),
        "ghosts_removed": ghosts_removed,
        "derived_data_removed": derived_data_removed,
    }


def cleanup_slots(
    root: Path,
    epic_dir: str,
    epic_slug: str,
    pool_size: int = 2,
    *,
    base_ref: str | None = None,
    discard_unmerged: bool = False,
    stale_only: bool = False,
) -> bool:
    """Prune and safely remove clean/integrated slot worktrees and temporary branches."""
    report = cleanup_slots_report(
        root,
        epic_dir,
        epic_slug,
        pool_size=pool_size,
        base_ref=base_ref,
        discard_unmerged=discard_unmerged,
        stale_only=stale_only,
    )
    return bool(report["ok"])


def get_pool_status(
    root: Path,
    epic_dir: str,
    pool_size: int = 2,
    epic_slug: str | None = None,
) -> dict[int, dict[str, Any]]:
    """Inspect presence, branch, and status of worker pool slots."""
    repo_root = resolve_repo_root(root)
    resolved_slug = epic_slug or epic_dir
    status: dict[int, dict[str, Any]] = {}
    for slot in range(1, pool_size + 1):
        slot_path = get_slot_path(repo_root, epic_dir, slot)
        slot_branch = get_slot_branch(epic_slug=resolved_slug, slot=slot)
        exists = slot_path.is_dir()
        head = None
        dirty = False
        if exists:
            h_res = subprocess.run(
                ["git", "rev-parse", "--short", "HEAD"],
                cwd=slot_path,
                capture_output=True,
                text=True,
                check=False,
            )
            if h_res.returncode == 0:
                head = h_res.stdout.strip()
            s_res = subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=slot_path,
                capture_output=True,
                text=True,
                check=False,
            )
            if s_res.returncode == 0 and s_res.stdout.strip():
                dirty = True

        status[slot] = {
            "path": str(slot_path),
            "branch": slot_branch,
            "exists": exists,
            "head": head,
            "dirty": dirty,
        }
    return status


def _resolve_epic_dir_path(root: Path, epic_dir: str) -> Path:
    """Resolve the active `.devtool/epic/<epic_dir>` directory across worktree and repo root."""
    repo_root = resolve_repo_root(root)
    candidates = [
        repo_root / ".worktrees" / epic_dir / ".devtool" / "epic" / epic_dir,
        root / ".devtool" / "epic" / epic_dir,
        repo_root / ".devtool" / "epic" / epic_dir,
    ]
    for cand in candidates:
        if cand.is_dir():
            return cand
    return root / ".devtool" / "epic" / epic_dir


def extract_review_observations(
    audit_text: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract normalized task review observations and pass2-cap markers from JSONL text."""
    observations: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    cap_records: list[dict[str, Any]] = []

    for raw_line in audit_text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            row = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, Mapping):
            continue

        task_id = str(row.get("task_id") or "unknown")
        event = str(row.get("event") or "")
        mode = str(row.get("mode") or "")
        if event == "pass2_residual_logged_on_cap":
            raw_blockers = row.get("blockers")
            cap_records.append(
                {
                    "task_id": task_id,
                    "blocker_count": len(raw_blockers)
                    if isinstance(raw_blockers, list)
                    else 0,
                }
            )

        raw_obs = row.get("observations")
        if isinstance(raw_obs, list):
            default_pass = (
                2 if mode == "pass2-complete" or "pass2" in event.lower() else 1
            )
            for idx, item in enumerate(raw_obs):
                norm = _normalize_observation_item(
                    item, task_id=task_id, origin_pass=default_pass, index=idx
                )
                note_id = norm["note_id"]
                if note_id in seen_ids:
                    continue
                seen_ids.add(note_id)
                observations.append(
                    {
                        "note_id": note_id,
                        "task_id": task_id,
                        "origin_pass": norm["origin_pass"],
                        "text": norm["text"],
                        "category": str(norm.get("category") or ""),
                    }
                )
        elif isinstance(row.get("note_id"), str) and row["note_id"].strip():
            note_id = row["note_id"].strip()
            if note_id in seen_ids:
                continue
            seen_ids.add(note_id)
            origin_pass = int(row.get("origin_pass") or 1)
            observations.append(
                {
                    "note_id": note_id,
                    "task_id": task_id,
                    "origin_pass": origin_pass,
                    "text": _observation_text(row),
                    "category": str(row.get("category") or ""),
                }
            )
    return observations, cap_records


def load_observation_dispositions(disp_text: str) -> dict[str, dict[str, Any]]:
    """Parse review_observation_dispositions.jsonl into latest record per note_id."""
    dispositions: dict[str, dict[str, Any]] = {}
    for raw_line in disp_text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            row = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, Mapping):
            continue
        note_id = str(row.get("note_id") or "").strip()
        if not note_id:
            continue
        dispositions[note_id] = dict(row)
    return dispositions


def _disposition_is_valid(record: Mapping[str, Any] | None) -> bool:
    if not isinstance(record, Mapping):
        return False
    disp = str(record.get("disposition") or "").strip().upper()
    if disp not in OBSERVATION_DISPOSITIONS:
        return False
    return disp != "FIX_NOW" or bool(str(record.get("ref") or "").strip())


def _write_observation_dispositions_jsonl(
    path: Path, dispositions: Mapping[str, Mapping[str, Any]]
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = "".join(
        json.dumps(dict(rec), ensure_ascii=False) + "\n"
        for rec in dispositions.values()
    )
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            with contextlib.suppress(OSError):
                tmp_path.unlink()


def _module_origin_matches(mod: Any, target: Path) -> bool:
    mod_file = getattr(mod, "__file__", None)
    if not isinstance(mod_file, str) or not mod_file:
        return False
    try:
        return Path(mod_file).resolve() == target.resolve()
    except OSError:
        return False


def _load_module_from_path(
    name: str,
    module_path: Path,
    *,
    search_dirs: Sequence[Path] = (),
) -> Any:
    resolved = module_path.resolve()
    if not resolved.is_file():
        raise ModuleNotFoundError(f"No module named {name!r}", name=name)
    existing = sys.modules.get(name)
    if existing is not None and _module_origin_matches(existing, resolved):
        return existing
    added_dirs: list[str] = []
    for candidate_dir in (resolved.parent, *search_dirs):
        dir_str = str(candidate_dir.resolve())
        if dir_str not in sys.path:
            sys.path.insert(0, dir_str)
            added_dirs.append(dir_str)
    try:
        spec = importlib.util.spec_from_file_location(name, resolved)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load module {name!r} from {resolved}")
        mod = importlib.util.module_from_spec(spec)
        prev = sys.modules.get(name)
        sys.modules[name] = mod
        try:
            spec.loader.exec_module(mod)
        except Exception:
            if prev is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = prev
            raise
        return mod
    finally:
        for dir_str in reversed(added_dirs):
            while dir_str in sys.path:
                sys.path.remove(dir_str)


def _list_commits_outside_tasks(
    checkout_root: Path, epic_dir: str, base_ref: str | None
) -> list[dict[str, str]]:
    audit_mod: Any = _load_module_from_path("audit_epic", SCRIPTS_DIR / "audit_epic.py")
    effective_base = (base_ref or "").strip() or None
    if effective_base is None:
        quality_script = (
            REPO_ROOT
            / "skills"
            / "quality_check"
            / "resources"
            / "scripts"
            / "verify_polyglot_registry.py"
        )
        if quality_script.is_file():
            with contextlib.suppress(Exception):
                gate: Any = _load_module_from_path(
                    "verify_polyglot_registry", quality_script
                )
                registry = None
                reg_path = checkout_root / ".agents" / "quality" / "check_quality.json"
                if reg_path.is_file():
                    with contextlib.suppress(OSError, ValueError):
                        registry = json.loads(reg_path.read_text(encoding="utf-8"))
                resolved_base, _ = gate.resolve_default_base_ref(
                    checkout_root, registry, None
                )
                if isinstance(resolved_base, str) and resolved_base.strip():
                    effective_base = resolved_base.strip()
        if effective_base is None:
            return []
    try:
        items: list[dict[str, str]] = audit_mod.commits_outside_tasks(
            checkout_root, epic_dir, effective_base
        )
        return items
    except audit_mod.ContractError as exc:
        if base_ref is not None:
            raise PoolError(str(exc), code="INVALID_BASE") from exc
        return []


def sweep_observations(
    root: Path,
    epic_dir: str,
    *,
    record_note_id: str | None = None,
    disposition: str | None = None,
    rationale: str | None = None,
    ref: str | None = None,
    base_ref: str | None = None,
) -> dict[str, Any]:
    """List or record dispositions for task review observations in review_audit_notes.jsonl."""
    repo_root = resolve_repo_root(root)
    epic_path = _resolve_epic_dir_path(root, epic_dir)
    audit_path = epic_path / "review_audit_notes.jsonl"
    disp_path = epic_path / "review_observation_dispositions.jsonl"

    with _devtool_memory_lock(repo_root):
        audit_text = (
            audit_path.read_text(encoding="utf-8") if audit_path.is_file() else ""
        )
        disp_text = disp_path.read_text(encoding="utf-8") if disp_path.is_file() else ""
        observations, cap_records = extract_review_observations(audit_text)
        dispositions = load_observation_dispositions(disp_text)
        obs_by_id = {obs["note_id"]: obs for obs in observations}

        recorded_entry: dict[str, Any] | None = None
        if record_note_id is not None:
            note_id = record_note_id.strip()
            if note_id not in obs_by_id:
                raise PoolError(
                    f"OBSERVATION_NOT_FOUND: observation '{note_id}' not found in {audit_path}",
                    code="OBSERVATION_NOT_FOUND",
                )
            norm_disp = (disposition or "").strip().upper()
            if norm_disp not in OBSERVATION_DISPOSITIONS:
                raise PoolError(
                    f"INVALID_DISPOSITION: --disposition must be one of {OBSERVATION_DISPOSITIONS}, got {disposition!r}",
                    code="INVALID_DISPOSITION",
                )
            clean_rationale = (rationale or "").strip()
            if not clean_rationale:
                raise PoolError(
                    "RATIONALE_REQUIRED: --rationale must be non-empty",
                    code="RATIONALE_REQUIRED",
                )
            clean_ref = (ref or "").strip()
            if norm_disp == "FIX_NOW" and not clean_ref:
                raise PoolError(
                    "REF_REQUIRED: --disposition FIX_NOW requires non-empty --ref <commit_sha>",
                    code="REF_REQUIRED",
                )
            obs_item = obs_by_id[note_id]
            if norm_disp == "DEFER" and (
                _FAIL_OPEN_OBS_RE.search(obs_item["text"])
                or _FAIL_OPEN_OBS_RE.search(obs_item["category"])
            ):
                raise PoolError(
                    f"DEFER rejected: observation '{note_id}' mentions a fail-open check pattern. "
                    "Use '--disposition FIX_NOW --ref <commit_sha>' if this is a real defect, "
                    "or '--disposition DISMISS --rationale \"<verified code evidence>\"' "
                    "if the mention is benign/affirmative.",
                    code="DEFER_REJECTED_FAIL_OPEN",
                )
            recorded_entry = {
                "note_id": note_id,
                "disposition": norm_disp,
                "rationale": clean_rationale,
                "ref": clean_ref or None,
                "ts": _utc_now_iso(),
            }
            dispositions[note_id] = recorded_entry
            _write_observation_dispositions_jsonl(disp_path, dispositions)

    counts = {name: 0 for name in OBSERVATION_DISPOSITIONS}
    enriched: list[dict[str, Any]] = []
    unswept = 0
    for obs in observations:
        rec = dispositions.get(obs["note_id"])
        valid = _disposition_is_valid(rec)
        if valid and rec is not None:
            disp_val = str(rec["disposition"]).strip().upper()
            counts[disp_val] += 1
        else:
            unswept += 1
        enriched.append(
            {
                **obs,
                "swept": valid,
                "disposition": str(rec["disposition"]).strip().upper()
                if valid and rec is not None
                else None,
                "rationale": rec.get("rationale")
                if valid and rec is not None
                else None,
                "ref": rec.get("ref") if valid and rec is not None else None,
            }
        )

    checkout_root = epic_path.parents[2]
    if not (checkout_root / ".git").exists():
        checkout_root = repo_root
    outside_commits: list[dict[str, str]] = []
    if record_note_id is None and (checkout_root / ".git").exists():
        outside_commits = _list_commits_outside_tasks(checkout_root, epic_dir, base_ref)

    return {
        "epic_dir": epic_dir,
        "total": len(observations),
        "swept": len(observations) - unswept,
        "unswept": unswept,
        "counts": counts,
        "pass2_cap_reached": cap_records,
        "commits_outside_tasks": outside_commits,
        "observations": enriched,
        "recorded": recorded_entry,
        "dispositions_path": str(disp_path),
    }


def _discover_epic_slug_from_metadata(
    cwd: Path, repo_root: Path, epic_dir: str
) -> str | None:
    """Discover epic slug from task_*.md frontmatter `epic:` or HLD metadata."""
    epic_wt = repo_root / ".worktrees" / epic_dir
    for base in dict.fromkeys([epic_wt, cwd, repo_root]):
        epic_path = base / ".devtool" / "epic" / epic_dir
        if not epic_path.is_dir():
            continue
        task_files = [
            tf
            for tf in sorted(epic_path.glob("task_*.md"))
            if tf.is_file() and not tf.name.endswith((".en.md", ".vi.md"))
        ]
        for tf in task_files:
            head_text = tf.read_text(encoding="utf-8", errors="replace")[:600]
            fm_m = re.search(
                r'^epic\s*:\s*["\']?([A-Za-z0-9._-]+)["\']?\s*$',
                head_text,
                re.MULTILINE,
            )
            if fm_m and fm_m.group(1).strip():
                return fm_m.group(1).strip()
        doc = _find_epic_doc(epic_path, [epic_dir])
        if doc is not None:
            m = re.search(
                r"^-\s*\*\*Epic(?:\s+name)?\*\*:\s*`?([A-Za-z0-9._-]+)`?\s*$",
                doc.read_text(encoding="utf-8", errors="replace"),
                re.MULTILINE | re.IGNORECASE,
            )
            if m and m.group(1).strip():
                return m.group(1).strip()
    return None


def _discover_epic_slug_from_branch(repo_root: Path, epic_dir: str) -> str | None:
    """Discover epic slug from checked-out `epic/<slug>` branch in `.worktrees/<epic_dir>`."""
    epic_wt = repo_root / ".worktrees" / epic_dir
    if not epic_wt.is_dir():
        return None
    res = subprocess.run(
        ["git", "-C", str(epic_wt), "symbolic-ref", "--quiet", "--short", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        return None
    branch = res.stdout.strip()
    m = re.match(r"^epic/(.+)$", branch)
    return m.group(1).strip() if m and m.group(1).strip() else None


def _discover_epic_slug_from_checkout(cwd: Path, epic_dir: str) -> str | None:
    """Discover authoritative epic slug for `epic_dir` from HLD/task metadata or git branch."""
    repo_root = resolve_repo_root(cwd)
    meta_slug = _discover_epic_slug_from_metadata(cwd, repo_root, epic_dir)
    branch_slug = _discover_epic_slug_from_branch(repo_root, epic_dir)
    if meta_slug and branch_slug and meta_slug != branch_slug:
        raise PoolError(
            f"EPIC_SLUG_MISMATCH: checkout metadata slug '{meta_slug}' disagrees with branch 'epic/{branch_slug}'",
            code="EPIC_SLUG_MISMATCH",
        )
    if meta_slug or branch_slug:
        return meta_slug or branch_slug
    hyphen_cand = epic_dir.replace("_", "-")
    if (
        hyphen_cand != epic_dir
        and _ref_exists(repo_root, f"epic/{epic_dir}")
        and not _ref_exists(repo_root, f"epic/{hyphen_cand}")
    ):
        return epic_dir
    return None


def _positional_epic_dir(cwd: Path, repo_root: Path, raw_epic: str) -> str:
    """Return the epic directory a positional `<epic>` names.

    The value is kept as typed when an epic worktree, one of its slots or an epic folder of that
    exact name exists; otherwise it is read as a slug and its hyphens become underscores.
    """
    worktrees = repo_root / ".worktrees"
    candidates = [worktrees / raw_epic, *worktrees.glob(f"{raw_epic}-slot-[0-9]*")]
    candidates += [base / ".devtool" / "epic" / raw_epic for base in (cwd, repo_root)]
    if any(path.is_dir() for path in candidates):
        return raw_epic
    return raw_epic.replace("-", "_")


def _resolve_cli_epic(
    parser: argparse.ArgumentParser, args: argparse.Namespace
) -> tuple[str, str]:
    raw_epic = getattr(args, "epic", None)
    explicit_slug = args.epic_slug
    if not args.epic_dir and not raw_epic:
        parser.error(
            "either --epic-dir (with --epic-slug) or positional <epic> is required"
        )

    cwd = Path.cwd()
    repo_root = resolve_repo_root(cwd)
    epic_dir = args.epic_dir or _positional_epic_dir(cwd, repo_root, raw_epic or "")
    meta_slug = _discover_epic_slug_from_metadata(cwd, repo_root, epic_dir)
    branch_slug = _discover_epic_slug_from_branch(repo_root, epic_dir)

    if meta_slug and branch_slug and meta_slug != branch_slug:
        raise PoolError(
            f"EPIC_SLUG_MISMATCH: checkout metadata slug '{meta_slug}' disagrees with branch 'epic/{branch_slug}'",
            code="EPIC_SLUG_MISMATCH",
        )

    discovered_slug = meta_slug or branch_slug
    if explicit_slug:
        if discovered_slug and explicit_slug != discovered_slug:
            raise PoolError(
                f"EPIC_SLUG_MISMATCH: --epic-slug '{explicit_slug}' does not match checkout authority '{discovered_slug}'",
                code="EPIC_SLUG_MISMATCH",
            )
        epic_slug = explicit_slug
    else:
        if discovered_slug:
            epic_slug = discovered_slug
        else:
            hyphen_cand = epic_dir.replace("_", "-")
            if (
                hyphen_cand != epic_dir
                and _ref_exists(repo_root, f"epic/{epic_dir}")
                and not _ref_exists(repo_root, f"epic/{hyphen_cand}")
            ):
                epic_slug = epic_dir
            else:
                epic_slug = hyphen_cand

    if not epic_slug:
        parser.error(
            "either --epic-dir (with --epic-slug) or positional <epic> is required"
        )
    return epic_dir, epic_slug


def _add_epic_flags(sub: argparse.ArgumentParser) -> None:
    sub.add_argument(
        "epic", nargs="?", default=None, help="Optional epic directory or slug"
    )
    sub.add_argument("--epic-dir", default=None, help="Epic directory name")
    sub.add_argument("--epic-slug", default=None, help="Epic slug")


def _load_sync_review_payload(
    review_file: str | None,
    blockers_file: str | None,
) -> Mapping[str, Any] | None:
    if review_file:
        raw_text = Path(review_file).read_text(encoding="utf-8")
        try:
            parsed = json.loads(raw_text)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, Mapping) else {}
    if blockers_file:
        raw_text = Path(blockers_file).read_text(encoding="utf-8")
        try:
            parsed = json.loads(raw_text)
        except json.JSONDecodeError:
            return {}
        if isinstance(parsed, list):
            return {
                "verdict": "CHANGES_REQUESTED",
                "done_gate": "PASS",
                "blockers": parsed,
            }
        if isinstance(parsed, Mapping):
            if "verdict" in parsed:
                return parsed
            if "blockers" in parsed:
                return {
                    "verdict": "CHANGES_REQUESTED",
                    "done_gate": parsed.get("done_gate", "PASS"),
                    "blockers": parsed["blockers"],
                }
            return parsed
        return {}
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # init
    p_init = subparsers.add_parser("init", help="Initialize worker pool slots")
    _add_epic_flags(p_init)
    p_init.add_argument(
        "--pool-size", type=int, default=2, help="Number of slots (default: 2)"
    )
    p_init.add_argument(
        "--base", default=None, help="Base ref for slots (default: epic/<epic_slug>)"
    )
    p_init.add_argument(
        "--wave", type=int, default=None, help="Active execution wave number"
    )

    # sync
    p_sync = subparsers.add_parser(
        "sync", help="Reset slot or update slot heartbeat status"
    )
    _add_epic_flags(p_sync)
    p_sync.add_argument("--slot", type=int, required=True, help="Slot number (1 or 2)")
    p_sync.add_argument(
        "--base", default=None, help="Base ref to sync to (default: epic/<epic_slug>)"
    )
    p_sync.add_argument("--task", default=None, help="Task ID assigned to this slot")
    p_sync.add_argument(
        "--wave", type=int, default=None, help="Active execution wave number"
    )
    p_sync.add_argument(
        "--status",
        choices=SLOT_SYNC_STATUSES,
        default="working",
        help="Slot heartbeat state ('working'/'idle' reset worktree by default; 'review'/'failed' preserve uncommitted work)",
    )
    p_sync.add_argument(
        "--no-reset",
        action="store_false",
        dest="reset_worktree",
        default=True,
        help="Update heartbeat status/task without resetting the slot git worktree",
    )
    p_sync.add_argument(
        "--review-file", default=None, help="Optional reviewer JSON payload file"
    )
    p_sync.add_argument(
        "--blockers-file", default=None, help="Optional blockers JSON file"
    )
    p_sync.add_argument(
        "--force-rebaseline",
        action="store_true",
        help="Explicitly overwrite an existing pass1_tree_sha baseline on status=review",
    )
    p_sync.add_argument(
        "--force-reset",
        action="store_true",
        default=False,
        help="Allow resetting a preserved failed slot worktree with uncommitted or unmerged work; the work is saved first under refs/d3nexus/saved/",
    )

    # triage-fix
    p_triage = subparsers.add_parser(
        "triage-fix", help="Run Tier 1 heuristic risk triage on Fix Pass 1"
    )
    _add_epic_flags(p_triage)
    p_triage.add_argument(
        "--slot", type=int, required=True, help="Slot number (1 or 2)"
    )
    p_triage.add_argument("--task", default=None, help="Task ID assigned to this slot")
    p_triage.add_argument(
        "--format", choices=("json",), default="json", help="Output format"
    )
    p_triage.add_argument(
        "--record-tier2",
        action="store_true",
        help="Record Tier 2 escalation note to main_wt",
    )
    p_triage.add_argument(
        "--risk-level", default=None, help="Tier 2 risk level (MEDIUM or HIGH)"
    )
    p_triage.add_argument(
        "--rationale", default=None, help="Tier 2 RiskAssessment rationale"
    )

    # finalize-slot
    p_fin = subparsers.add_parser(
        "finalize-slot",
        help="Verify gates, mark task done, commit, merge, and log audit notes",
    )
    _add_epic_flags(p_fin)
    p_fin.add_argument("--slot", type=int, required=True, help="Slot number (1 or 2)")
    p_fin.add_argument("--task", required=True, help="Task ID being finalized")
    p_fin.add_argument(
        "--wave", type=int, default=None, help="Active execution wave number"
    )
    p_fin.add_argument(
        "--mode",
        choices=FINALIZE_MODES,
        default="pass1-approved",
        help="Finalization path",
    )
    p_fin.add_argument(
        "--risk-level",
        default=None,
        help="Tier 2 risk level (LOW for tier2-short-circuit)",
    )
    p_fin.add_argument("--rationale", default=None, help="Tier 2 or review rationale")
    p_fin.add_argument(
        "--review-file", default=None, help="Optional reviewer JSON file"
    )
    p_fin.add_argument(
        "--resume-merge",
        action="store_true",
        default=False,
        help="Recover pre-merge or post-merge finalize crashes idempotently without re-committing",
    )

    # merge
    p_merge = subparsers.add_parser("merge", help="Merge slot back to main worktree")
    _add_epic_flags(p_merge)
    p_merge.add_argument("--slot", type=int, required=True, help="Slot number (1 or 2)")
    p_merge.add_argument("--task", default=None, help="Task ID being merged")
    p_merge.add_argument(
        "--wave", type=int, default=None, help="Active execution wave number"
    )

    # cleanup
    p_clean = subparsers.add_parser(
        "cleanup", help="Safely remove clean/integrated slots and branches"
    )
    _add_epic_flags(p_clean)
    p_clean.add_argument(
        "--pool-size", type=int, default=2, help="Number of slots (default: 2)"
    )
    p_clean.add_argument(
        "--base", default=None, help="Base ref used to verify branch integration"
    )
    p_clean.add_argument(
        "--discard-unmerged",
        "--force",
        action="store_true",
        dest="discard_unmerged",
        help="Force deletion of dirty worktrees or unmerged slot branches",
    )
    p_clean.add_argument(
        "--stale-only",
        action="store_true",
        help="Clean only missing-worktree stale entries and merged orphan branches",
    )

    # status
    p_status = subparsers.add_parser("status", help="Show pool status")
    _add_epic_flags(p_status)
    p_status.add_argument(
        "--pool-size", type=int, default=2, help="Number of slots (default: 2)"
    )

    # sweep-observations
    p_sweep = subparsers.add_parser(
        "sweep-observations",
        help="List or record dispositions for task review observations",
    )
    _add_epic_flags(p_sweep)
    p_sweep.add_argument(
        "--list",
        action="store_true",
        dest="list_only",
        help="List logged task review observations and disposition status",
    )
    p_sweep.add_argument(
        "--record",
        default=None,
        metavar="NOTE_ID",
        help="Record or update disposition for observation NOTE_ID",
    )
    p_sweep.add_argument(
        "--disposition",
        choices=OBSERVATION_DISPOSITIONS,
        default=None,
        help="Disposition to record (FIX_NOW, DEFER, or DISMISS)",
    )
    p_sweep.add_argument(
        "--rationale",
        default=None,
        help="Rationale or verified code evidence for the recorded disposition",
    )
    p_sweep.add_argument(
        "--ref",
        default=None,
        help="Commit SHA or tracking reference (required for FIX_NOW)",
    )
    p_sweep.add_argument(
        "--base",
        default=None,
        help="Base ref used to list commits outside tasks",
    )
    p_sweep.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit machine-readable JSON output",
    )

    args = parser.parse_args(argv)
    try:
        epic_dir, epic_slug = _resolve_cli_epic(parser, args)
    except PoolError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    root = resolve_repo_root(Path.cwd())

    if args.command == "init":
        try:
            paths = init_slots(
                root,
                epic_dir,
                epic_slug,
                pool_size=args.pool_size,
                base_ref=args.base,
                active_wave=args.wave,
            )
        except _ws.DiskBudgetError as exc:
            print(str(exc), file=sys.stderr)
            return 3
        except PoolError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(f"Initialized {len(paths)} worker pool slots:")
        for p in paths:
            print(f"  {p}")
        return 0

    if args.command == "sync":
        try:
            review_payload = _load_sync_review_payload(
                args.review_file, args.blockers_file
            )
            ok = sync_slot(
                root,
                epic_dir,
                epic_slug,
                args.slot,
                base_ref=args.base,
                task_id=args.task,
                active_wave=args.wave,
                status=args.status,
                reset_worktree=args.reset_worktree,
                review_payload=review_payload,
                force_rebaseline=args.force_rebaseline,
                force_reset=args.force_reset,
            )
        except HardCapExceededError as exc:
            detail = str(exc)
            line = (
                detail if detail.startswith(f"{exc.code}:") else f"{exc.code}: {detail}"
            )
            print(line, file=sys.stderr)
            return HARD_CAP_EXIT_CODE
        except PoolError as exc:
            print(str(exc), file=sys.stderr)
            return 1

        if ok:
            if args.status == "review":
                print(f"Slot {args.slot} heartbeat marked as review")
            elif args.status == "failed":
                print(
                    f"Slot {args.slot} heartbeat marked as failed (worktree preserved)"
                )
            elif args.status == "idle" and not args.reset_worktree:
                print(f"Slot {args.slot} heartbeat marked as idle (worktree preserved)")
            elif args.status == "idle":
                print(
                    f"Slot {args.slot} reset to idle at {args.base or f'epic/{epic_slug}'}"
                )
            elif not args.reset_worktree:
                print(
                    f"Slot {args.slot} heartbeat marked as {args.status} (worktree preserved)"
                )
            else:
                print(
                    f"Slot {args.slot} synchronized to latest {args.base or f'epic/{epic_slug}'}"
                )
            return 0
        print(f"Failed to sync slot {args.slot}", file=sys.stderr)
        return 1

    if args.command == "triage-fix":
        try:
            triage_report = triage_fix_slot(
                root,
                epic_dir,
                epic_slug,
                args.slot,
                task_id=args.task,
                record_tier2=args.record_tier2,
                risk_level=args.risk_level,
                rationale=args.rationale,
            )
        except (RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
            print(f"triage-fix failed: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(triage_report, indent=2))
        return 0

    if args.command == "finalize-slot":
        rev_payload: Mapping[str, Any] | None = None
        if args.review_file:
            rev_payload = _load_sync_review_payload(args.review_file, None)
        try:
            fin_report = finalize_slot(
                root,
                epic_dir,
                epic_slug,
                args.slot,
                args.task,
                mode=args.mode,
                risk_level=args.risk_level,
                rationale=args.rationale,
                review_payload=rev_payload,
                active_wave=args.wave,
                resume_merge=args.resume_merge,
            )
        except (RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
            print(f"finalize-slot failed: {exc}", file=sys.stderr)
            return 1
        if fin_report.get("ok"):
            print(json.dumps(fin_report, indent=2))
            return 0
        print(str(fin_report.get("error") or "MECHANICAL_GATE_FAILED"), file=sys.stderr)
        return 1

    if args.command == "merge":
        try:
            ok = merge_slot(
                root,
                epic_dir,
                epic_slug,
                args.slot,
                task_id=args.task,
                active_wave=args.wave,
                raise_on_error=True,
            )
        except PoolError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        if ok:
            print(f"Slot {args.slot} merged successfully into .worktrees/{epic_dir}")
            return 0
        print(f"Failed to merge slot {args.slot}", file=sys.stderr)
        return 1

    if args.command == "sweep-observations":
        try:
            summary = sweep_observations(
                Path.cwd(),
                epic_dir,
                record_note_id=args.record,
                disposition=args.disposition,
                rationale=args.rationale,
                ref=args.ref,
                base_ref=args.base,
            )
        except PoolError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        if args.as_json:
            print(json.dumps(summary, indent=2))
        elif summary.get("recorded"):
            rec = summary["recorded"]
            ref_part = f" ref={rec['ref']}" if rec.get("ref") else ""
            print(
                f"Recorded {rec['disposition']} for {rec['note_id']}{ref_part} "
                f"(swept={summary['swept']}/{summary['total']}, unswept={summary['unswept']})"
            )
        else:
            outside_commits = summary.get("commits_outside_tasks") or []
            print("Commits outside tasks:")
            if outside_commits:
                for commit_item in outside_commits:
                    print(f"  - {commit_item['short']} {commit_item['title']}")
            else:
                print("  None")
            counts = summary["counts"]
            print(
                f"Task review observations for {epic_dir}: total={summary['total']} "
                f"swept={summary['swept']} unswept={summary['unswept']} "
                f"(FIX_NOW={counts['FIX_NOW']}, DEFER={counts['DEFER']}, DISMISS={counts['DISMISS']})"
            )
            for item in summary["observations"]:
                state = (
                    f"{item['disposition']}"
                    + (f" [{item['ref']}]" if item.get("ref") else "")
                    if item["swept"]
                    else "UNSWEPT"
                )
                print(
                    f"  - {item['note_id']} [{state}] ({item['task_id']}, pass {item['origin_pass']}): {item['text']}"
                )
        return 0

    if args.command == "cleanup":
        report = cleanup_slots_report(
            root,
            epic_dir,
            epic_slug,
            pool_size=args.pool_size,
            base_ref=args.base,
            discard_unmerged=args.discard_unmerged,
            stale_only=args.stale_only,
        )
        print(
            f"Cleaned {len(report['removed'])} worker pool entry/entries for {epic_dir}"
        )
        if report["preserved_dirty"]:
            print(
                f"Preserved dirty slot(s): {', '.join(report['preserved_dirty'])}",
                file=sys.stderr,
            )
        if report["preserved_unmerged"]:
            print(
                f"Preserved unmerged slot(s): {', '.join(report['preserved_unmerged'])}",
                file=sys.stderr,
            )
        if report["preserved_in_use"]:
            print(
                f"Preserved slot(s) in use: {', '.join(report['preserved_in_use'])}",
                file=sys.stderr,
            )
        return 0 if report["ok"] else 1

    if args.command == "status":
        status = get_pool_status(
            root, epic_dir, pool_size=args.pool_size, epic_slug=epic_slug
        )
        print(f"Worker Pool Status for {epic_dir}:")
        for slot, info in status.items():
            st = "Active" if info["exists"] else "Not created"
            extra = (
                f" (HEAD: {info['head']}, Dirty: {info['dirty']})"
                if info["exists"]
                else ""
            )
            print(f"  Slot {slot}: {st}{extra} at {info['path']}")
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
