"""Host-wide stdlib fcntl.flock semaphore for heavy quality capabilities.

Bounds concurrent heavy quality runs (test, coverage, acceptance, wasm, ffi, or
manifest-configured heavy_capabilities) to K slots (default 2) per workstation
under $REAL_HOME/.d3nexus/locks/ while letting static checks execute with zero
lock wait. Uses 100% Python 3 stdlib and has zero upward lifecycle imports.
"""

from __future__ import annotations

import contextlib
import errno
import fcntl
import json
import os
import sys
import time
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any

DEFAULT_HEAVY_SLOT_COUNT = 2
DEFAULT_HEAVY_CAPABILITIES: frozenset[str] = frozenset(
    {
        "coverage",
        "diff_coverage",
        "test",
        "test_unit",
        "test_e2e",
        "acceptance",
        "wasm",
        "ffi",
    }
)
_CONTENTION_ERRNOS: frozenset[int] = frozenset(
    {errno.EAGAIN, errno.EWOULDBLOCK, errno.EACCES}
)
_UNSUPPORTED_FLOCK_ERRNOS: frozenset[int] = frozenset({errno.ENOSYS, errno.ENOLCK})


class HeavySlotAbortedError(Exception):
    """Raised when waiting for a host heavy capability slot is aborted.

    Inherits directly from Exception (never InterruptedError / OSError) so
    cancellation is never swallowed by filesystem OSError fallback handlers.
    """


def resolve_lock_dir(env: Mapping[str, str] | None = None) -> Path:
    """Resolve the host heavy-capability lock directory from environment."""
    active_env = os.environ if env is None else env
    explicit_dir = (active_env.get("D3NEXUS_LOCK_DIR") or "").strip()
    if explicit_dir:
        return Path(explicit_dir)

    real_home = (active_env.get("REAL_HOME") or "").strip()
    if real_home:
        return Path(real_home) / ".d3nexus" / "locks"

    home_env = (active_env.get("HOME") or "").strip()
    base_home = Path(home_env) if home_env else Path.home()
    return base_home / ".d3nexus" / "locks"


def is_lock_dir_already_held(
    lock_dir: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> bool:
    """Return True when D3NEXUS_HEAVY_SLOT_HELD_DIR matches lock_dir."""
    active_env = os.environ if env is None else env
    held_dir = (active_env.get("D3NEXUS_HEAVY_SLOT_HELD_DIR") or "").strip()
    if not held_dir:
        return False
    target_dir = lock_dir if lock_dir is not None else resolve_lock_dir(active_env)
    effective_lock_dir = str(target_dir.resolve())
    if held_dir == effective_lock_dir:
        return True
    try:
        return str(Path(held_dir).resolve()) == effective_lock_dir
    except OSError:
        return False


def resolve_heavy_slot_count(
    registry_data: Mapping[str, Any] | None = None,
    env: Mapping[str, str] | None = None,
    lock_dir: Path | None = None,
) -> int:
    """Resolve effective heavy-capability concurrency slots (0 disables locking)."""
    active_env = os.environ if env is None else env
    effective_dir = lock_dir if lock_dir is not None else resolve_lock_dir(active_env)

    # 1. Lock-directory-scoped re-entrancy guard: nested child inherits parent's slot.
    if is_lock_dir_already_held(effective_dir, env=active_env):
        return 0

    # 2. Hermetic test-runner isolation when no explicit lock config is provided.
    has_explicit_lock_dir = bool((active_env.get("D3NEXUS_LOCK_DIR") or "").strip())
    has_explicit_env_slots = bool(
        (active_env.get("D3NEXUS_HEAVY_QUALITY_SLOTS") or "").strip()
    )
    has_registry_slots = (
        isinstance(registry_data, Mapping) and "host_heavy_concurrency" in registry_data
    )
    if (
        (
            active_env.get("VERIFY_SH_ACTIVE") == "1"
            or bool(active_env.get("PYTEST_CURRENT_TEST"))
        )
        and not has_explicit_lock_dir
        and not has_explicit_env_slots
        and not has_registry_slots
    ):
        return 0

    # 3. Environment override (<= 0 disables locking).
    raw_slots = (active_env.get("D3NEXUS_HEAVY_QUALITY_SLOTS") or "").strip()
    if raw_slots:
        try:
            return max(0, int(raw_slots))
        except ValueError:
            pass

    # 4. Project registry setting (int >= 0, rejecting bool).
    if isinstance(registry_data, Mapping) and "host_heavy_concurrency" in registry_data:
        reg_val = registry_data["host_heavy_concurrency"]
        if isinstance(reg_val, int) and not isinstance(reg_val, bool):
            return max(0, reg_val)

    return DEFAULT_HEAVY_SLOT_COUNT


def is_heavy_capability(
    cap_name: str,
    manifest_data: Mapping[str, Any] | None = None,
) -> bool:
    """Return True when cap_name requires acquiring a host heavy-capability slot."""
    if isinstance(manifest_data, Mapping) and "heavy_capabilities" in manifest_data:
        configured = manifest_data["heavy_capabilities"]
        if isinstance(configured, list) and all(
            isinstance(item, str) for item in configured
        ):
            return cap_name in configured
    return cap_name in DEFAULT_HEAVY_CAPABILITIES


def _warn_unlocked(err: OSError) -> None:
    sys.stderr.write(
        f"[quality_check] warning: host heavy semaphore unavailable ({err}); proceeding unlocked\n"
    )
    sys.stderr.flush()


def _write_lock_metadata(
    fd: int,
    *,
    slot: int,
    provider_id: str,
    capability: str,
    repo_root: Path | None,
) -> None:
    try:
        meta = {
            "pid": os.getpid(),
            "slot": slot,
            "provider_id": provider_id,
            "capability": capability,
            "repo_root": str(repo_root) if repo_root is not None else "",
            "acquired_at": time.time(),
        }
        payload = (json.dumps(meta, sort_keys=True) + "\n").encode("utf-8")
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, payload)
    except OSError:
        pass


@contextlib.contextmanager
def acquire_heavy_capability_slot(
    *,
    slot_count: int,
    lock_dir: Path | None = None,
    provider_id: str = "",
    capability: str = "",
    repo_root: Path | None = None,
    poll_interval: float = 0.25,
    heartbeat_interval: float = 15.0,
    is_aborted: Callable[[], bool] | None = None,
    on_wait_tick: Callable[[], None] | None = None,
) -> Iterator[int | None]:
    """Acquire an exclusive fcntl.flock host heavy slot (1..slot_count) or degrade safely."""
    if slot_count <= 0:
        yield None
        return

    target_dir = lock_dir if lock_dir is not None else resolve_lock_dir()
    poll_slice = max(0.01, float(poll_interval))
    hb_interval = max(0.01, float(heartbeat_interval))

    infra_err: OSError | None = None
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        infra_err = exc

    if infra_err is not None:
        _warn_unlocked(infra_err)
        yield None
        return

    acquired_fd: int | None = None
    acquired_slot: int | None = None
    last_heartbeat = time.monotonic()

    while True:
        if is_aborted is not None and is_aborted():
            raise HeavySlotAbortedError("aborted while waiting for host heavy slot")

        for slot_idx in range(1, slot_count + 1):
            slot_path = target_dir / f"heavy_quality_slot_{slot_idx}.lock"
            try:
                fd = os.open(slot_path, os.O_CREAT | os.O_RDWR, 0o644)
            except OSError as exc:
                infra_err = exc
                break

            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as lock_err:
                try:
                    os.close(fd)
                except OSError:
                    pass
                if (
                    isinstance(lock_err, BlockingIOError)
                    or lock_err.errno in _CONTENTION_ERRNOS
                ):
                    continue
                if lock_err.errno in _UNSUPPORTED_FLOCK_ERRNOS:
                    infra_err = lock_err
                    break
                raise

            acquired_fd = fd
            acquired_slot = slot_idx
            break

        if infra_err is not None:
            _warn_unlocked(infra_err)
            yield None
            return

        if acquired_fd is not None and acquired_slot is not None:
            break

        if is_aborted is not None and is_aborted():
            raise HeavySlotAbortedError("aborted while waiting for host heavy slot")

        now = time.monotonic()
        if on_wait_tick is not None and (now - last_heartbeat) >= hb_interval:
            on_wait_tick()
            last_heartbeat = now

        sleep_for = poll_slice
        if on_wait_tick is not None:
            until_hb = hb_interval - (time.monotonic() - last_heartbeat)
            sleep_for = max(0.005, min(sleep_for, until_hb))
        time.sleep(sleep_for)

    _write_lock_metadata(
        acquired_fd,
        slot=acquired_slot,
        provider_id=provider_id,
        capability=capability,
        repo_root=repo_root,
    )
    try:
        yield acquired_slot
    finally:
        try:
            fcntl.flock(acquired_fd, fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            os.close(acquired_fd)
        except OSError:
            pass
