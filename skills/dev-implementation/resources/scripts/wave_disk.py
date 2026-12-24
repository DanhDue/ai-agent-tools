#!/usr/bin/env python3
"""Disk need of a wave: what its slots will build, against the free space of the volume (dispatch_truthfulness Unit 5).

The need of a slot is the size of the caches that the pool copies into it (`cow_copy` mounts), measured
in the epic worktree, times 1.25, minus what the slot has already built. A file counts as built when its
copy in the slot is missing from the epic worktree or differs in length or modification time. Links are
never followed. `D3NEXUS_DISK_SLOT_GB` replaces the estimate (`0` turns it off).

`dispatch-wave` and the lifecycle runner both decide with `check_wave_disk`.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
import math
import os
from pathlib import Path
import re
import shutil
import stat
import sys
from typing import Any, Literal

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import _stack_lifecycle_registry as _reg  # noqa: E402

SLOT_GB_ENV = "D3NEXUS_DISK_SLOT_GB"
_GIB = 1024**3
_GROWTH = 1.25
_SLOT_NAME = re.compile(r"(?P<epic>.+)-slot-\d+")
_FREE_ADVICE = (
    "Free space with `d3nexus worktree-gc --all-repos --apply --prune-caches`, "
    f"or set {SLOT_GB_ENV} (GiB) to replace the estimate; 0 turns it off."
)


@dataclass(frozen=True)
class WaveDisk:
    """The verdict on a wave: its status, the one message that says why (empty for `OK`) and the free bytes."""

    status: Literal["OK", "WARN", "BLOCK"]
    message: str
    free_bytes: int


def _warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def _slot_override(env: Mapping[str, str]) -> int | None:
    """The need that `D3NEXUS_DISK_SLOT_GB` names, in bytes; `None` when unset or, with one warning, not a number of at least 0."""
    raw = env.get(SLOT_GB_ENV, "").strip()
    if not raw:
        return None
    try:
        gib = float(raw)
    except ValueError:
        gib = math.nan
    if not math.isfinite(gib) or gib < 0:
        _warn(f"{SLOT_GB_ENV}={raw!r} is not a number of at least 0; it is ignored")
        return None
    return int(gib * _GIB)


def _ignore_vanished(exc: OSError) -> None:
    if not isinstance(exc, FileNotFoundError):
        raise exc


def _regular_files(root: Path) -> Iterator[tuple[str, os.stat_result]]:
    """Each regular file under `root`, or `root` itself when it is one, as `(relative name, lstat)`.

    Links are not followed. A file or folder that vanishes during the walk is skipped; a folder that
    cannot be read raises `OSError`.
    """
    try:
        info = root.lstat()
    except FileNotFoundError:
        return
    if stat.S_ISREG(info.st_mode):
        yield ".", info
        return
    if not stat.S_ISDIR(info.st_mode):
        return
    for directory, _folders, names in os.walk(root, onerror=_ignore_vanished):
        for name in names:
            path = os.path.join(directory, name)
            try:
                info = os.lstat(path)
            except FileNotFoundError:
                continue
            if stat.S_ISREG(info.st_mode):
                yield os.path.relpath(path, root), info


def _tree_bytes(folder: Path) -> int:
    return sum(info.st_size for _name, info in _regular_files(folder))


def _built_bytes(slot_folder: Path, epic_folder: Path) -> int:
    """Bytes of the files in the slot's copy that the epic worktree does not hold as they are."""
    built = 0
    for name, info in _regular_files(slot_folder):
        try:
            original = (epic_folder / name).lstat()
        except FileNotFoundError:
            built += info.st_size
            continue
        if (
            not stat.S_ISREG(original.st_mode)
            or original.st_size != info.st_size
            or original.st_mtime_ns != info.st_mtime_ns
        ):
            built += info.st_size
    return built


def _cache_folders(epic_worktree: Path) -> Iterator[str]:
    """The ignored, untracked cache folders (and files) of the epic worktree that the pool copies into a slot."""
    for rule in _reg.PoolWorkspaceStrategy.resolve_mounts(epic_worktree):
        if rule.mode == "symlink":
            continue
        for found in _reg._expand_rule_paths(epic_worktree, rule.path):
            rel = found.relative_to(epic_worktree).as_posix()
            if _reg._is_untracked_and_gitignored(epic_worktree, rel):
                yield rel


def _epic_worktree(slot: Path) -> Path | None:
    """The epic worktree of a pool slot (`<epic>-slot-<n>` with `<epic>` beside it), else `None`."""
    named = _SLOT_NAME.fullmatch(slot.name)
    if named is None:
        return None
    epic_worktree = slot.parent / named.group("epic")
    return epic_worktree if epic_worktree.is_dir() else None


def _cache_sizes(epic_worktree: Path) -> dict[str, int]:
    """The bytes of each cache folder of `epic_worktree` that the pool copies into a slot."""
    return {
        rel: _tree_bytes(epic_worktree / rel) for rel in _cache_folders(epic_worktree)
    }


def _need_bytes(slot: Path, epic_worktree: Path, sizes: Mapping[str, int]) -> int:
    built = sum(_built_bytes(slot / rel, epic_worktree / rel) for rel in sizes)
    return max(0, int(sum(sizes.values()) * _GROWTH) - built)


def _slot_needs(slots: Sequence[Path], env: Mapping[str, str] | None) -> list[int]:
    """The need of each slot; one call measures each epic worktree once and reads the override once."""
    source = os.environ if env is None else env
    sizes: dict[Path, dict[str, int]] = {}
    override_read = False
    override: int | None = None
    needs: list[int] = []
    for slot in slots:
        epic_worktree = _epic_worktree(slot)
        if epic_worktree is None:
            needs.append(0)
            continue
        if not override_read:
            override, override_read = _slot_override(source), True
        if override is not None:
            needs.append(override)
            continue
        if epic_worktree not in sizes:
            sizes[epic_worktree] = _cache_sizes(epic_worktree)
        needs.append(_need_bytes(slot, epic_worktree, sizes[epic_worktree]))
    return needs


def slot_need_bytes(slot: Path, *, env: Mapping[str, str] | None = None) -> int:
    """The bytes that `slot` still needs to build its caches; `0` for a folder that is not a pool slot.

    A pool slot is named `<epic>-slot-<n>` and has the epic worktree `<epic>` beside it. A folder that
    cannot be read raises `OSError`.
    """
    return _slot_needs([slot], env)[0]


def _gib(size: float) -> str:
    return f"{size / _GIB:.1f} GiB"


def _estimate_verdict(
    free: int, floor: int, needs: Sequence[int]
) -> tuple[Literal["WARN", "BLOCK"], str] | None:
    """`BLOCK` when one slot does not fit above the floor, `WARN` when not all do, else `None`."""
    largest, total = max(needs), sum(needs)
    sizes = f"{_gib(free)} free, floor {_gib(floor)}"
    if free < floor + largest:
        return (
            "BLOCK",
            f"BLOCK: one slot needs {_gib(largest)} ({sizes}). {_FREE_ADVICE}",
        )
    if free < floor + total:
        return (
            "WARN",
            f"WARN: not all slots fit: {len(needs)} slots need {_gib(total)}, "
            f"one needs {_gib(largest)} ({sizes}). {_FREE_ADVICE}",
        )
    return None


def check_wave_disk(
    slots: Sequence[Path],
    *,
    env: Mapping[str, str] | None = None,
    disk_usage: Callable[[Path], Any] | None = None,
) -> WaveDisk:
    """Decide whether a wave in `slots` may start, with exactly one message.

    In this order: the floor of `check_disk_budget(slots[0])` when it blocks, before anything is
    measured; the estimate of the slots, which replaces a warning of the floor; the warning of the
    floor; else `OK`. A size that cannot be measured, for any ordinary error, warns and leaves the
    floor to decide. One call measures each epic worktree once and warns once about a wrong override.
    """
    storage = _reg._load_worktree_storage()
    if storage is None:
        raise RuntimeError("_worktree_storage.py is unavailable")
    budget = storage.check_disk_budget(
        slots[0],
        env=env,
        disk_usage=disk_usage if disk_usage is not None else shutil.disk_usage,
    )
    if budget.status == "BLOCK":
        return WaveDisk("BLOCK", budget.message, budget.free_bytes)
    floor_note = budget.message if budget.status == "WARN" else ""
    try:
        needs = _slot_needs(slots, env)
    except Exception as exc:
        message = " ".join(
            part
            for part in (
                f"WARN: the disk need of the slots could not be measured ({exc}); "
                f"only the floor is checked. Set {SLOT_GB_ENV} (GiB) to replace the estimate.",
                floor_note,
            )
            if part
        )
        return WaveDisk("WARN", message, budget.free_bytes)
    verdict = _estimate_verdict(budget.free_bytes, int(budget.min_gb * _GIB), needs)
    if verdict is not None:
        return WaveDisk(verdict[0], verdict[1], budget.free_bytes)
    if floor_note:
        return WaveDisk("WARN", floor_note, budget.free_bytes)
    return WaveDisk("OK", "", budget.free_bytes)
