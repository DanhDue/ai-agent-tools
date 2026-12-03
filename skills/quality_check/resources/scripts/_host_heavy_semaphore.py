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
import math
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Mapping, MutableMapping
from dataclasses import dataclass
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
DEFAULT_HOST_LOAD_MAX = 1.0
DEFAULT_HOST_MEMORY_LEVEL = 2
DEFAULT_HOST_LOAD_WAIT_SECONDS = 600.0
HOST_LOAD_POLL_SECONDS = 5.0
_HOST_MEMORY_LEVELS: frozenset[int] = frozenset({0, 2, 4})
_ABORT_POLL_SECONDS = 0.25
_WAIT_BUDGET_LOCK = threading.Lock()
_wait_spent_seconds = 0.0
_host_capacity_confirmed = False


class HeavySlotAbortedError(Exception):
    """Raised when waiting for a host heavy capability slot is aborted.

    Inherits directly from Exception (never InterruptedError / OSError) so
    cancellation is never swallowed by filesystem OSError fallback handlers.
    """


class HostBusyError(Exception):
    """Raised when the host stayed overloaded for the whole wait budget.

    Inherits directly from Exception (never OSError) so it is never swallowed by
    the filesystem fallback handlers of the capability loops.
    """

    def __init__(self, reason: str, waited_seconds: float) -> None:
        super().__init__(f"host busy: {reason} (waited {waited_seconds:.0f}s)")
        self.reason = reason
        self.waited_seconds = waited_seconds


@dataclass(frozen=True)
class HostLoadGate:
    """Thresholds of the host load gate; a signal with threshold 0 is disabled."""

    max_load_ratio: float
    memory_level: int
    wait_seconds: float
    poll_seconds: float = HOST_LOAD_POLL_SECONDS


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


def _env_non_negative_float(env: Mapping[str, str], key: str, default: float) -> float:
    raw = (env.get(key) or "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    if not math.isfinite(value) or value < 0:
        return default
    return value


def resolve_host_load_gate(env: Mapping[str, str] | None = None) -> HostLoadGate | None:
    """Resolve the host load gate from the environment; None means no gate."""
    active_env = os.environ if env is None else env
    # A process started under a held heavy slot belongs to a run that already passed
    # the gate; its own nested runs must never wait on that run's load.
    if (active_env.get("D3NEXUS_HEAVY_SLOT_HELD_DIR") or "").strip():
        return None
    explicit = any(
        (active_env.get(key) or "").strip()
        for key in ("D3NEXUS_HOST_LOAD_MAX", "D3NEXUS_HOST_MEMORY_GATE")
    )
    hermetic = active_env.get("VERIFY_SH_ACTIVE") == "1" or bool(
        active_env.get("PYTEST_CURRENT_TEST")
    )
    if hermetic and not explicit:
        return None

    max_ratio = _env_non_negative_float(
        active_env, "D3NEXUS_HOST_LOAD_MAX", DEFAULT_HOST_LOAD_MAX
    )
    memory_level = DEFAULT_HOST_MEMORY_LEVEL
    raw_level = (active_env.get("D3NEXUS_HOST_MEMORY_GATE") or "").strip()
    if raw_level:
        try:
            parsed_level = int(raw_level)
        except ValueError:
            parsed_level = -1
        if parsed_level in _HOST_MEMORY_LEVELS:
            memory_level = parsed_level
    wait_seconds = _env_non_negative_float(
        active_env, "D3NEXUS_HOST_LOAD_WAIT", DEFAULT_HOST_LOAD_WAIT_SECONDS
    )
    if max_ratio <= 0 and memory_level <= 0:
        return None
    return HostLoadGate(
        max_load_ratio=max_ratio, memory_level=memory_level, wait_seconds=wait_seconds
    )


def _read_load_ratio() -> float | None:
    """Return the 1-minute load average divided by the CPU count, or None."""
    try:
        load1 = os.getloadavg()[0]
    except (AttributeError, OSError):
        return None
    return load1 / float(os.cpu_count() or 1)


def _read_memory_pressure_level() -> int | None:
    """Return the macOS memory pressure level (1 normal, 2 warning, 4 critical), or None."""
    if sys.platform != "darwin":
        return None
    try:
        proc = subprocess.run(
            ["sysctl", "-n", "kern.memorystatus_vm_pressure_level"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    try:
        return int(proc.stdout.strip())
    except ValueError:
        return None


def host_busy_reason(gate: HostLoadGate) -> str | None:
    """Return why the host is too busy to start a heavy capability, or None."""
    if gate.max_load_ratio > 0:
        ratio = _read_load_ratio()
        if ratio is not None and ratio > gate.max_load_ratio:
            return f"load ratio {ratio:.2f} above {gate.max_load_ratio:.2f}"
    if gate.memory_level > 0:
        level = _read_memory_pressure_level()
        if level is not None and level >= gate.memory_level:
            return f"memory pressure level {level} at or above {gate.memory_level}"
    return None


def reset_host_wait_budget() -> None:
    """Forget this process's spent wait time and its idle-host confirmation (tests only)."""
    global _wait_spent_seconds, _host_capacity_confirmed
    with _WAIT_BUDGET_LOCK:
        _wait_spent_seconds = 0.0
        _host_capacity_confirmed = False


def wait_for_host_capacity(
    gate: HostLoadGate,
    *,
    heartbeat_interval: float = 15.0,
    is_aborted: Callable[[], bool] | None = None,
    on_wait_tick: Callable[[], None] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> float:
    """Block until the host is below the gate's thresholds; return the seconds waited.

    The host is checked once per process: after it has been found idle, later calls
    return at once, because from then on the load on the host is this run's own. The
    wait budget is shared by every call in this process and charged as a wait
    progresses, so overlapping waits share it. Raises HostBusyError when it runs out
    and HeavySlotAbortedError when the run is aborted.
    """
    global _wait_spent_seconds, _host_capacity_confirmed
    start = clock()
    last_charge = start
    last_tick = start
    next_sample = start
    while True:
        now = clock()
        with _WAIT_BUDGET_LOCK:
            if _host_capacity_confirmed:
                return now - start
            _wait_spent_seconds += max(0.0, now - last_charge)
            spent = _wait_spent_seconds
        last_charge = now
        if now >= next_sample:
            reason = host_busy_reason(gate)
            if reason is None:
                with _WAIT_BUDGET_LOCK:
                    _host_capacity_confirmed = True
                return now - start
            if spent >= gate.wait_seconds:
                raise HostBusyError(reason, now - start)
            next_sample = now + gate.poll_seconds
        if is_aborted is not None and is_aborted():
            raise HeavySlotAbortedError("aborted while waiting for host load")
        if on_wait_tick is not None and (now - last_tick) >= heartbeat_interval:
            on_wait_tick()
            last_tick = now
        sleep(max(0.01, min(_ABORT_POLL_SECONDS, next_sample - now)))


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


def _record_wait(
    wait_stats: MutableMapping[str, float] | None, **seconds: float
) -> None:
    """Store wait durations, rounded to 3 decimals, in the caller's out-parameter."""
    if wait_stats is not None:
        for key, value in seconds.items():
            wait_stats[key] = round(value, 3)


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
    load_gate: HostLoadGate | None = None,
    on_load_wait_tick: Callable[[], None] | None = None,
    wait_stats: MutableMapping[str, float] | None = None,
) -> Iterator[int | None]:
    """Acquire an exclusive fcntl.flock host heavy slot (1..slot_count) or degrade safely.

    With `load_gate`, the host load gate runs after the slot is held and before the
    body: it may raise HostBusyError (wait budget exhausted) or HeavySlotAbortedError;
    the slot is released in both cases.

    `wait_stats` receives `slot_wait_seconds` (until a slot is held; 0.0 when one was
    free) and `host_load_wait_seconds` (inside the load gate; 0.0 without a gate or on
    an idle host) once a wait took place, also when HostBusyError or
    HeavySlotAbortedError is raised. It stays untouched when no slot was needed or the
    semaphore degraded to unlocked.
    """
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
    waited = False
    last_heartbeat = wait_start = time.monotonic()

    while True:
        if is_aborted is not None and is_aborted():
            _record_wait(
                wait_stats,
                slot_wait_seconds=time.monotonic() - wait_start,
                host_load_wait_seconds=0.0,
            )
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
            _record_wait(
                wait_stats,
                slot_wait_seconds=time.monotonic() - wait_start,
                host_load_wait_seconds=0.0,
            )
            raise HeavySlotAbortedError("aborted while waiting for host heavy slot")

        waited = True
        now = time.monotonic()
        if on_wait_tick is not None and (now - last_heartbeat) >= hb_interval:
            on_wait_tick()
            last_heartbeat = now

        sleep_for = poll_slice
        if on_wait_tick is not None:
            until_hb = hb_interval - (time.monotonic() - last_heartbeat)
            sleep_for = max(0.005, min(sleep_for, until_hb))
        time.sleep(sleep_for)

    _record_wait(
        wait_stats,
        slot_wait_seconds=(time.monotonic() - wait_start) if waited else 0.0,
        host_load_wait_seconds=0.0,
    )
    _write_lock_metadata(
        acquired_fd,
        slot=acquired_slot,
        provider_id=provider_id,
        capability=capability,
        repo_root=repo_root,
    )
    try:
        if load_gate is not None:
            load_wait_start = time.monotonic()
            load_wait = 0.0
            try:
                load_wait = wait_for_host_capacity(
                    load_gate,
                    heartbeat_interval=hb_interval,
                    is_aborted=is_aborted,
                    on_wait_tick=on_load_wait_tick,
                )
            except HostBusyError as busy:
                load_wait = busy.waited_seconds
                raise
            except HeavySlotAbortedError:
                load_wait = time.monotonic() - load_wait_start
                raise
            finally:
                _record_wait(wait_stats, host_load_wait_seconds=load_wait)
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
