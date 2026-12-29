"""Host-wide stdlib fcntl.flock semaphore for heavy quality capabilities.

Bounds concurrent heavy quality runs (test, coverage, acceptance, wasm, ffi, or
manifest-configured heavy_capabilities) to K slots (default 4) per workstation
under $REAL_HOME/.d3nexus/locks/ while letting static checks execute with zero
lock wait. A slot also records the cores its step uses, and a step starts beside
others only when it fits in the host's cores and memory and disk are not short.
Uses 100% Python 3 stdlib and has zero upward lifecycle imports.
"""

from __future__ import annotations

import contextlib
import datetime
import errno
import fcntl
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import (
    Callable,
    Collection,
    Iterator,
    Mapping,
    MutableMapping,
    Sequence,
)
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

DEFAULT_HEAVY_SLOT_COUNT = 4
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
# Cores charged for a step that was never measured. The kit caps Cargo at 6 jobs and test
# runners at 4 workers; the other names are close to single-threaded.
DEFAULT_STEP_CORES = 6
_KNOWN_STEP_CORES: Mapping[str, float] = {
    "pytest": 4.0,
    "mypy": 2.0,
    "type_check": 2.0,
    "diff_coverage": 1.0,
}
# After this wait a free slot is enough: small steps must not overtake a large one for ever.
BUDGET_WAIT_SECONDS = 600.0
# Below either value only one heavy step runs at a time.
SHARED_MIN_FREE_MEMORY_GB = 8.0
SHARED_MIN_FREE_DISK_GB = 8.0
_STEP_COSTS_FILE = "heavy_step_costs.json"
_MEMORY_READ_SECONDS = 5.0
_free_memory_read: tuple[float, float | None] = (-math.inf, None)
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
# Rule B limits of scripts/macos_oom_guard.py. Low disk counts only under current memory
# pressure: macOS keeps swap allocated long after pressure ends.
DEFAULT_LOW_SWAP_DISK_GB = 8.0
DEFAULT_LOW_SWAP_DISK_CRITICAL_GB = 5.0
DEFAULT_GATE_MIN_FREE_DISK_GB = 10.0
DEFAULT_GATE_MIN_FREE_DISK_CONCURRENT_GB = 20.0
DEFAULT_GATE_WARN_FREE_DISK_GB = 8.0
DEFAULT_GATE_TURN_WAIT_SECONDS = 7200.0
HEAVY_GATE_TURN_LOCK_FILE = "heavy_gate_turn.lock"
HEAVY_GATE_HOLDER_FILE = "heavy_gate_holder.json"
_HEAVY_GATE_PROFILES: frozenset[str] = frozenset({"epic", "release"})
_PS_TIMEOUT_SECONDS = 5
_ANTIGRAVITY_HOME_MARKER = "/antigravity_homes/"
_ANTIGRAVITY_HOME_RE = re.compile(r"(/antigravity_homes/)[^/\s]+")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PRESSURE_MEM_LEVEL = 25
PRESSURE_RECLAIMABLE_PCT = 15.0
_OOM_GUARD_TAIL_BYTES = 65536
_OOM_GUARD_WINDOW_SLACK_SECONDS = 5.0
_STRICT_SIGKILL_LINE_RE = re.compile(
    r'^(?!\s*(?:E\s+|>\s+|assert\b|AssertionError\b|File\s+"))'
    r"(?:error:\s+could not compile\b.*\(signal:\s*9,\s*SIGKILL:\s*kill\)"
    r"|(?:Caused by:\s*)?process didn't exit successfully:.*\(signal:\s*9,\s*SIGKILL:\s*kill\)"
    r"|Killed:\s*9\b"
    r"|(?:clang|swift|swiftc|rustc|ld|cc|c\+\+|xcodebuild)[^:\n]*:\s*(?:error:\s*)?.*\b(?:crashed|terminated) (?:with|by) signal 9\b"
    r"|Compile terminated by signal 9\b)$"
)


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

    def __init__(
        self,
        reason: str,
        waited_seconds: float,
        *,
        kind: str = "load_ratio",
        top_rss: Sequence[str] = (),
    ) -> None:
        super().__init__(f"host busy: {reason} (waited {waited_seconds:.0f}s)")
        self.reason = reason
        self.waited_seconds = waited_seconds
        self.kind = kind
        self.top_rss = tuple(top_rss)


@dataclass(frozen=True)
class HostLoadGate:
    """Thresholds of the host load gate; a signal with threshold 0 is disabled."""

    max_load_ratio: float
    memory_level: int
    wait_seconds: float
    poll_seconds: float = HOST_LOAD_POLL_SECONDS


def _strip_antigravity_home(path_str: str) -> Path:
    if _ANTIGRAVITY_HOME_MARKER in path_str:
        return Path(path_str.split(_ANTIGRAVITY_HOME_MARKER, 1)[0] or "/")
    suffix = _ANTIGRAVITY_HOME_MARKER.rstrip("/")
    if path_str.endswith(suffix):
        return Path(path_str[: -len(suffix)] or "/")
    return Path(path_str)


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
    raw_home = home_env if home_env else os.path.expanduser("~")
    return _strip_antigravity_home(raw_home) / ".d3nexus" / "locks"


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


def _is_hermetic(env: Mapping[str, str]) -> bool:
    """Under the kit's own tests the state of the real host must not decide anything."""
    return env.get("VERIFY_SH_ACTIVE") == "1" or bool(env.get("PYTEST_CURRENT_TEST"))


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
    hermetic = _is_hermetic(active_env)

    default_load_max = 0.0 if hermetic else DEFAULT_HOST_LOAD_MAX
    max_ratio = _env_non_negative_float(
        active_env, "D3NEXUS_HOST_LOAD_MAX", default_load_max
    )
    memory_level = 0 if hermetic else DEFAULT_HOST_MEMORY_LEVEL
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


def sample_top_rss_processes(limit: int = 5) -> list[str]:
    """Return up to `limit` top-RSS processes formatted as `name(pid=PID, NMB)`."""
    if limit <= 0:
        return []
    try:
        proc = subprocess.run(
            ["ps", "-axo", "pid=,rss=,comm="],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if proc.returncode != 0:
        return []
    entries: list[tuple[int, int, str]] = []
    for raw_line in proc.stdout.splitlines():
        parts = raw_line.strip().split(None, 2)
        if len(parts) < 3:
            continue
        try:
            pid = int(parts[0])
            rss_kib = int(parts[1])
        except ValueError:
            continue
        entries.append((rss_kib, pid, Path(parts[2]).name))
    entries.sort(key=lambda item: (-item[0], item[1]))
    return [
        f"{name}(pid={pid}, {rss_kib // 1024}MB)"
        for rss_kib, pid, name in entries[:limit]
    ]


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
                if reason.startswith("memory pressure "):
                    top_rss = sample_top_rss_processes(limit=5)
                    detail = (
                        f"{reason} [top RSS: {', '.join(top_rss)}]"
                        if top_rss
                        else reason
                    )
                    raise HostBusyError(
                        detail,
                        now - start,
                        kind="memory_pressure",
                        top_rss=top_rss,
                    )
                raise HostBusyError(reason, now - start, kind="load_ratio")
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


def _write_lock_metadata(fd: int, fields: Mapping[str, Any]) -> None:
    try:
        meta = {"pid": os.getpid(), "acquired_at": time.time(), **fields}
        payload = (json.dumps(meta, sort_keys=True) + "\n").encode("utf-8")
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, payload)
    except OSError:
        pass


def resolve_cpu_budget(env: Mapping[str, str] | None = None) -> float:
    """Cores that heavy steps may use together; 0 turns the budget off."""
    active_env = os.environ if env is None else env
    return _env_non_negative_float(
        active_env, "D3NEXUS_HEAVY_CPU_BUDGET", float(os.cpu_count() or 1)
    )


def _project_name(repo_root: Path | None) -> str:
    """The folder name of the main checkout, the same for all worktrees of a project."""
    if repo_root is None:
        return ""
    return Path(str(repo_root.resolve()).split("/.worktrees/", 1)[0]).name


def _step_key(repo_root: Path | None, provider_id: str, capability: str) -> str:
    return f"{_project_name(repo_root)}/{provider_id}/{capability}"


def _read_step_costs(lock_dir: Path) -> dict[str, float]:
    try:
        data = json.loads((lock_dir / _STEP_COSTS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        key: float(cores)
        for key, cores in data.items()
        if isinstance(cores, (int, float)) and math.isfinite(cores) and cores > 0
    }


def record_step_cores(
    lock_dir: Path,
    *,
    repo_root: Path | None,
    provider_id: str,
    capability: str,
    cores: float,
) -> None:
    """Remember what a finished step used; each run moves the stored value half way."""
    key = _step_key(repo_root, provider_id, capability)
    with contextlib.suppress(OSError):
        lock_dir.mkdir(parents=True, exist_ok=True)
        with (lock_dir / "heavy_budget.lock").open("a") as guard:
            fcntl.flock(guard, fcntl.LOCK_EX)
            costs = _read_step_costs(lock_dir)
            costs[key] = round((costs.get(key, cores) + cores) / 2, 2)
            target = lock_dir / _STEP_COSTS_FILE
            fresh = target.with_suffix(".tmp")
            fresh.write_text(
                json.dumps(costs, indent=1, sort_keys=True) + "\n", encoding="utf-8"
            )
            fresh.replace(target)


def _step_cores(
    lock_dir: Path,
    budget: float,
    *,
    repo_root: Path | None,
    provider_id: str,
    capability: str,
) -> float:
    """Cores to charge: a default two of which always fit, or the measured value when higher.

    A measurement misses processes that ended between two samples, as the many short ones of a
    compiler do, so a low value proves nothing.
    """
    default = min(_KNOWN_STEP_CORES.get(capability, DEFAULT_STEP_CORES), budget / 2)
    measured = _read_step_costs(lock_dir).get(
        _step_key(repo_root, provider_id, capability), 0.0
    )
    return max(default, measured)


def _read_free_memory_gb() -> float | None:
    """Memory macOS could still give out, read at most every few seconds; None when unknown."""
    global _free_memory_read
    read_at, value = _free_memory_read
    now = time.monotonic()
    if sys.platform == "darwin" and now - read_at >= _MEMORY_READ_SECONDS:
        level = _command_stdout(["sysctl", "-n", "kern.memorystatus_level"]).strip()
        total = _command_stdout(["sysctl", "-n", "hw.memsize"]).strip()
        value = (
            int(level) / 100 * int(total) / 1024**3
            if level.isdigit() and total.isdigit()
            else None
        )
        _free_memory_read = (now, value)
    return value


def shared_run_blocker(repo_root: Path | None) -> str | None:
    """Why heavy steps should not run side by side now: too little free memory or disk."""
    env = os.environ
    memory = _parse_optional_non_negative_float(
        env.get("D3NEXUS_SIMULATE_FREE_MEMORY_GB")
    )
    disk = _parse_optional_non_negative_float(env.get("D3NEXUS_SIMULATE_FREE_DISK_GB"))
    if not _is_hermetic(env):
        memory = _read_free_memory_gb() if memory is None else memory
        disk = _read_free_disk_gib(repo_root or Path.cwd(), env)
    if disk is not None and disk < SHARED_MIN_FREE_DISK_GB:
        return f"free disk {disk:.1f} GiB"
    if memory is not None and memory < SHARED_MIN_FREE_MEMORY_GB:
        return f"free memory {memory:.1f} GB"
    return None


def contention_note(beside: Collection[str], repo_root: Path | None) -> dict[str, str]:
    """What competed with a failed step for the host, as event fields; empty when nothing did."""
    ratio = None if _is_hermetic(os.environ) else _read_load_ratio()
    short = shared_run_blocker(repo_root)
    return {
        "beside": ",".join(sorted(beside)),
        "load": f"{ratio:.2f}" if ratio and ratio > DEFAULT_HOST_LOAD_MAX else "",
        "short": json.dumps(short) if short else "",
    }


def _try_flock(fd: int, operation: int = fcntl.LOCK_EX) -> bool:
    """Lock without waiting; False when somebody else holds it, OSError for anything else."""
    try:
        fcntl.flock(fd, operation | fcntl.LOCK_NB)
    except OSError as exc:
        if isinstance(exc, BlockingIOError) or exc.errno in _CONTENTION_ERRNOS:
            return False
        raise
    return True


def _read_holder(fd: int) -> dict[str, Any]:
    """What the holder of a slot wrote into it; an older kit writes no `cores`."""
    try:
        data = json.loads(os.pread(fd, 4096, 0).decode("utf-8", errors="replace"))
    except (OSError, ValueError):
        data = None
    holder: dict[str, Any] = data if isinstance(data, dict) else {}
    cores = holder.get("cores")
    if not isinstance(cores, (int, float)) or not math.isfinite(cores):
        budget = resolve_cpu_budget()
        holder["cores"] = float(min(DEFAULT_STEP_CORES, budget / 2))
    return holder


def _slot_number(path: Path) -> int:
    digits = path.stem.rpartition("_")[2]
    return int(digits) if digits.isdigit() else 0


def other_heavy_steps(
    lock_dir: Path, *, own_slot: int | None = None
) -> list[dict[str, Any]]:
    """The heavy steps running on this host now, without the one in `own_slot`.

    Each entry has the metadata of its slot and `step`, the project and the capability.
    """
    steps: list[dict[str, Any]] = []
    for path in sorted(lock_dir.glob("heavy_quality_slot_*.lock")):
        if _slot_number(path) == own_slot:
            continue
        with contextlib.suppress(OSError), path.open("rb") as handle:
            if not _try_flock(handle.fileno(), fcntl.LOCK_SH):
                holder = _read_holder(handle.fileno())
                project = _project_name(Path(str(holder.get("repo_root") or "unknown")))
                holder["step"] = f"{project}:{holder.get('capability') or 'unknown'}"
                steps.append(holder)
    return steps


def cargo_jobs(lock_dir: Path, slot: int | None) -> int:
    """Cargo jobs for the step in `slot`: more than the usual limit while it runs alone.

    The step is still charged `DEFAULT_STEP_CORES`, so another one may join it; the host is
    then over-committed by the difference for as long as the first step compiles.
    """
    cpus = os.cpu_count() or 1
    alone = slot is not None and not other_heavy_steps(lock_dir, own_slot=slot)
    lone_jobs = max(DEFAULT_STEP_CORES, int(resolve_cpu_budget()) - 2)
    return min(cpus, lone_jobs if alone else DEFAULT_STEP_CORES)


def _take_slot(
    lock_dir: Path,
    *,
    slot_count: int,
    cores: float,
    budget: float,
    blocker: str | None,
    metadata: Mapping[str, Any],
) -> tuple[int, int, float] | None:
    """Lock a free slot when the step fits beside the running ones, else None.

    Returns the descriptor, the slot number and the cores of the other steps. One lock covers
    the look at all slots and the claim of one, so two waiters cannot both take the last cores.
    """
    guard = os.open(lock_dir / "heavy_budget.lock", os.O_CREAT | os.O_RDWR, 0o644)
    taken: tuple[int, int] | None = None
    used = 0.0
    others = 0
    try:
        if not _try_flock(guard):
            return None
        known = {_slot_number(p) for p in lock_dir.glob("heavy_quality_slot_*.lock")}
        # High slots first: a project or an older kit limited to two slots knows only 1 and 2.
        for index in sorted(known | set(range(1, slot_count + 1)), reverse=True):
            fd = os.open(
                lock_dir / f"heavy_quality_slot_{index}.lock",
                os.O_CREAT | os.O_RDWR,
                0o644,
            )
            keep = False
            try:
                if not _try_flock(fd):
                    used += float(_read_holder(fd)["cores"])
                    others += 1
                elif taken is None and 1 <= index <= slot_count:
                    taken, keep = (fd, index), True
            finally:
                if not keep:
                    os.close(fd)
        fits = (
            others == 0 or budget <= 0 or (blocker is None and used + cores <= budget)
        )
        if taken is None or not fits:
            return None
        _write_lock_metadata(
            taken[0], {**metadata, "slot": taken[1], "cores": round(float(cores), 2)}
        )
        claimed, taken = taken, None
        return (*claimed, used)
    finally:
        if taken is not None:
            os.close(taken[0])
        os.close(guard)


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
    cores: float | None = None,
) -> Iterator[int | None]:
    """Acquire an exclusive fcntl.flock host heavy slot (1..slot_count) or degrade safely.

    A step starts at once when no other heavy step runs. Beside others it also needs room for
    its cores (`cores`, else the measured or default value) in `resolve_cpu_budget`, which is
    no longer asked after `BUDGET_WAIT_SECONDS`, and enough free memory and disk on the host.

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

    budget = resolve_cpu_budget()
    if cores is None:
        cores = _step_cores(
            target_dir,
            budget,
            repo_root=repo_root,
            provider_id=provider_id,
            capability=capability,
        )
    metadata = {
        "provider_id": provider_id,
        "capability": capability,
        "repo_root": str(repo_root) if repo_root is not None else "",
    }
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

        overdue = budget > 0 and time.monotonic() - wait_start >= BUDGET_WAIT_SECONDS
        try:
            taken = _take_slot(
                target_dir,
                slot_count=slot_count,
                cores=cores,
                budget=math.inf if overdue else budget,
                blocker=shared_run_blocker(repo_root) if budget > 0 else None,
                metadata=metadata,
            )
        except OSError as exc:
            # An error of `flock` names no file; only a missing lock support is tolerated there.
            if exc.filename is None and exc.errno not in _UNSUPPORTED_FLOCK_ERRNOS:
                raise
            infra_err = exc
        if infra_err is not None:
            _warn_unlocked(infra_err)
            yield None
            return
        if taken is not None:
            acquired_fd, acquired_slot, cores_beside = taken
            break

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
    if load_gate is not None and load_gate.max_load_ratio > 0:
        # The budget let the other steps in; only load it does not know may hold this one back.
        known_load = cores_beside / float(os.cpu_count() or 1)
        load_gate = replace(
            load_gate, max_load_ratio=load_gate.max_load_ratio + known_load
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


def _has_strict_sigkill_crash_line(log_text: str) -> bool:
    """Return True when any line matches a genuine OS/compiler signal-9 crash."""
    return any(
        _STRICT_SIGKILL_LINE_RE.match(ln.strip()) for ln in log_text.splitlines()
    )


def _parse_optional_non_negative_float(raw: str | None) -> float | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    if not math.isfinite(value) or value < 0.0:
        return None
    return value


def _read_free_disk_gib(repo_root: Path, env: Mapping[str, str]) -> float | None:
    sim = _parse_optional_non_negative_float(env.get("D3NEXUS_SIMULATE_FREE_DISK_GB"))
    if sim is not None:
        return sim
    for candidate in (repo_root, Path("/")):
        try:
            st = os.statvfs(candidate)
            return (st.f_bavail * st.f_frsize) / float(1024**3)
        except (AttributeError, OSError):
            continue
    return None


def _read_swap_used_gb(env: Mapping[str, str]) -> float:
    sim = _parse_optional_non_negative_float(env.get("D3NEXUS_SIMULATE_SWAP_USED_GB"))
    if sim is not None:
        return sim
    if sys.platform != "darwin":
        return 0.0
    try:
        proc = subprocess.run(
            ["sysctl", "-n", "vm.swapusage"],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return 0.0
    if proc.returncode != 0:
        return 0.0
    match = re.search(r"used\s*=\s*([0-9.]+)\s*([KMGTP]?)", proc.stdout, re.IGNORECASE)
    if not match:
        return 0.0
    scale = {
        "K": 1.0 / (1024.0**2),
        "M": 1.0 / 1024.0,
        "G": 1.0,
        "T": 1024.0,
        "P": 1024.0**2,
    }.get(match.group(2).upper(), 1.0 / 1024.0)
    return float(match.group(1)) * scale


def _command_stdout(argv: Sequence[str]) -> str:
    """Return the stdout of argv, or an empty string when it cannot answer."""
    try:
        proc = subprocess.run(
            list(argv), capture_output=True, text=True, timeout=2.0, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return proc.stdout if proc.returncode == 0 else ""


def _under_memory_pressure() -> bool:
    """Whether macOS is short of memory now, by the Rule B test of the OOM guard."""
    if sys.platform != "darwin":
        return False
    level = _command_stdout(["sysctl", "-n", "kern.memorystatus_level"]).strip()
    if level.isdigit() and int(level) <= PRESSURE_MEM_LEVEL:
        return True
    memsize = _command_stdout(["sysctl", "-n", "hw.memsize"]).strip()
    stats = _command_stdout(["vm_stat"])
    page_size = re.search(r"page size of (\d+) bytes", stats)
    pages = re.findall(
        r"^(?:Pages free|Pages speculative|File-backed pages):\s+(\d+)",
        stats,
        re.MULTILINE,
    )
    if not memsize.isdigit() or int(memsize) == 0 or page_size is None or not pages:
        return False
    reclaimable = sum(map(int, pages)) * int(page_size.group(1))
    return reclaimable / int(memsize) * 100.0 < PRESSURE_RECLAIMABLE_PCT


def _resolve_oom_guard_log_path(env: Mapping[str, str]) -> Path:
    explicit = (env.get("D3NEXUS_OOM_GUARD_LOG") or "").strip()
    if explicit:
        return Path(explicit)
    real_home = (env.get("REAL_HOME") or "").strip()
    if real_home:
        return Path(real_home) / "Library" / "Logs" / "d3nexus-oom-guard.jsonl"
    home_env = (env.get("HOME") or "").strip()
    base_home = Path(home_env) if home_env else Path.home()
    return base_home / "Library" / "Logs" / "d3nexus-oom-guard.jsonl"


def _tail_oom_guard_records(log_path: Path) -> list[dict[str, Any]]:
    if not log_path.is_file():
        return []
    try:
        with log_path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            offset = max(0, size - _OOM_GUARD_TAIL_BYTES)
            fh.seek(offset)
            raw = fh.read(_OOM_GUARD_TAIL_BYTES)
    except OSError:
        return []
    text = raw.decode("utf-8", errors="replace")
    if offset > 0:
        text = text.split("\n", 1)[1] if "\n" in text else ""
    records: list[dict[str, Any]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        try:
            parsed = json.loads(stripped)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            records.append(parsed)
    return records


def _parse_iso_epoch(raw: Any) -> float | None:
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.datetime.fromisoformat(text).timestamp()
    except ValueError:
        return None


def _contains_path_boundary(command_text: str, candidate: str) -> bool:
    needle = candidate.rstrip("/")
    if not needle:
        return False
    pattern = re.compile(
        r"(?:^|[\s=\"':,(])" + re.escape(needle) + r"(?=$|[/\s\"':,)])"
    )
    return bool(pattern.search(command_text))


def _record_matches_identity(
    rec: Mapping[str, Any],
    target_pids: set[int],
    repo_candidates: tuple[str, ...],
) -> bool:
    if target_pids:
        rec_pids: set[int] = set()
        for key in ("pid", "ppid", "pgid"):
            val = rec.get(key)
            if isinstance(val, int) and not isinstance(val, bool):
                rec_pids.add(val)
        killed = rec.get("killed_pids")
        if isinstance(killed, list):
            for item in killed:
                if isinstance(item, int) and not isinstance(item, bool):
                    rec_pids.add(item)
        if target_pids & rec_pids:
            return True
    command_text = str(rec.get("command") or "")
    return bool(
        command_text
        and any(_contains_path_boundary(command_text, cand) for cand in repo_candidates)
    )


def _find_correlated_oom_kill(
    records: Sequence[Mapping[str, Any]],
    *,
    started_epoch: float,
    finished_epoch: float,
    child_pid: int | None,
    child_pgid: int | None,
    repo_root: Path,
) -> Mapping[str, Any] | None:
    target_pids = {
        p
        for p in (child_pid, child_pgid)
        if isinstance(p, int) and not isinstance(p, bool)
    }
    raw_root = str(repo_root)
    try:
        resolved_root = str(repo_root.resolve())
    except OSError:
        resolved_root = raw_root
    repo_candidates = (
        (raw_root,) if resolved_root == raw_root else (raw_root, resolved_root)
    )
    win_start = started_epoch - _OOM_GUARD_WINDOW_SLACK_SECONDS
    win_end = finished_epoch + _OOM_GUARD_WINDOW_SLACK_SECONDS
    for rec in reversed(records):
        event_kind = rec.get("event_kind")
        if not isinstance(event_kind, str) or not event_kind.startswith("kill_"):
            continue
        rec_epoch = _parse_iso_epoch(rec.get("timestamp"))
        if rec_epoch is None or not (win_start <= rec_epoch <= win_end):
            continue
        if _record_matches_identity(rec, target_pids, repo_candidates):
            return rec
    return None


def _record_swap_free_gb(rec: Mapping[str, Any]) -> float | None:
    host_snap = rec.get("host_snapshot")
    snap_val = host_snap.get("swap_free_gb") if isinstance(host_snap, Mapping) else None
    for candidate in (snap_val, rec.get("swap_free_gb")):
        if isinstance(candidate, (int, float)) and not isinstance(candidate, bool):
            val = float(candidate)
            if math.isfinite(val):
                return val
    return None


def _classify_matched_oom_record(
    matched: Mapping[str, Any],
    *,
    free_gib: float | None,
    swap_used_gb: float,
    low_disk_floor: float,
) -> dict[str, Any]:
    event_kind = str(matched.get("event_kind") or "")
    rule = str(matched.get("rule") or event_kind or "oom_guard")
    rec_swap_free = _record_swap_free_gb(matched)
    disk_gib = rec_swap_free if rec_swap_free is not None else free_gib
    reported_gib = round(disk_gib, 2) if disk_gib is not None else None
    disk_label = f"{reported_gib:.2f} GiB" if reported_gib is not None else "unknown"
    if rule.startswith("rule_b") and disk_gib is not None and disk_gib < low_disk_floor:
        return {
            "code": "host_low_swap_disk",
            "free_disk_gib": reported_gib,
            "oom_rule": rule,
            "swap_used_gib": round(swap_used_gb, 2),
            "message": (
                "host_low_swap_disk: process terminated by SIGKILL via "
                f"com.d3nexus.oom-guard (rule={rule}, free disk {disk_label}, "
                f"swap used {swap_used_gb:.2f} GiB); free disk space before retrying — "
                "run `d3nexus worktree-gc` or prune `target/debug/incremental`"
            ),
        }
    rss_raw = matched.get("rss_mb")
    rss_note = (
        f", rss={float(rss_raw):.0f}MB"
        if isinstance(rss_raw, (int, float))
        and not isinstance(rss_raw, bool)
        and math.isfinite(float(rss_raw))
        else ""
    )
    return {
        "code": "host_oom_guard_kill",
        "free_disk_gib": reported_gib,
        "oom_rule": rule,
        "message": (
            "host_oom_guard_kill: process terminated by SIGKILL via "
            f"com.d3nexus.oom-guard (rule={rule}{rss_note}, free disk {disk_label}); "
            "reduce host memory pressure before retrying"
        ),
    }


def classify_host_pressure_sigkill(
    *,
    returncode: int,
    log_text: str,
    repo_root: Path,
    started_epoch: float,
    finished_epoch: float,
    child_pid: int | None = None,
    child_pgid: int | None = None,
    command: Sequence[str] = (),
    env: Mapping[str, str] | None = None,
) -> dict[str, Any] | None:
    """Classify genuine SIGKILL terminations caused by low swap disk or OOM-guard."""
    _ = command
    if returncode not in (-9, 137) and not _has_strict_sigkill_crash_line(log_text):
        return None

    eff_env = os.environ if env is None else env
    low_disk_floor = _env_non_negative_float(
        eff_env, "D3NEXUS_LOW_SWAP_DISK_GB", DEFAULT_LOW_SWAP_DISK_GB
    )
    critical_disk_floor = _env_non_negative_float(
        eff_env,
        "D3NEXUS_LOW_SWAP_DISK_CRITICAL_GB",
        DEFAULT_LOW_SWAP_DISK_CRITICAL_GB,
    )
    free_gib = _read_free_disk_gib(repo_root, eff_env)
    swap_used_gb = _read_swap_used_gb(eff_env)

    log_path = _resolve_oom_guard_log_path(eff_env)
    matched = _find_correlated_oom_kill(
        _tail_oom_guard_records(log_path),
        started_epoch=started_epoch,
        finished_epoch=finished_epoch,
        child_pid=child_pid,
        child_pgid=child_pgid,
        repo_root=repo_root,
    )
    if matched is not None:
        return _classify_matched_oom_record(
            matched,
            free_gib=free_gib,
            swap_used_gb=swap_used_gb,
            low_disk_floor=low_disk_floor,
        )

    if (
        free_gib is not None
        and free_gib < critical_disk_floor
        and _under_memory_pressure()
    ):
        return {
            "code": "host_low_swap_disk",
            "free_disk_gib": round(free_gib, 2),
            "oom_rule": "auditless_low_swap_disk",
            "swap_used_gib": round(swap_used_gb, 2),
            "message": (
                "host_low_swap_disk: process terminated by SIGKILL under low free disk "
                f"({free_gib:.2f} GiB < {critical_disk_floor:.1f} GiB) and memory pressure "
                f"(swap used {swap_used_gb:.2f} GiB); free disk space before retrying — "
                "run `d3nexus worktree-gc` or prune `target/debug/incremental`"
            ),
        }
    return None


def process_start_time(pid: int) -> str:
    """Return the start time of `pid` from `/bin/ps` under C/UTC0 locale, or `""`."""
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return ""
    try:
        proc = subprocess.run(
            ["/bin/ps", "-o", "lstart=", "-p", str(pid)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
            timeout=_PS_TIMEOUT_SECONDS,
            env={**os.environ, "LC_ALL": "C", "TZ": "UTC0"},
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        return ""
    if proc.returncode != 0:
        return ""
    return " ".join(proc.stdout.split())


def _utc_now_iso() -> str:
    return (
        datetime.datetime.now(datetime.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _sanitize_holder_text(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    text = _ANTIGRAVITY_HOME_RE.sub(r"\1<redacted>", text)
    text = _EMAIL_RE.sub("<redacted>", text)
    return text


def _write_atomic_json(path: Path, payload: Mapping[str, Any]) -> None:
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    raw = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    try:
        fd = os.open(tmp_path, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
        try:
            os.write(fd, raw)
        finally:
            os.close(fd)
        os.replace(tmp_path, path)
    except OSError:
        with contextlib.suppress(OSError):
            tmp_path.unlink()


def read_heavy_gate_holder(
    lock_dir: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Read heavy gate turn status, trusting flock(LOCK_SH|LOCK_NB) over metadata."""
    target_dir = lock_dir if lock_dir is not None else resolve_lock_dir(env)
    lock_path = target_dir / HEAVY_GATE_TURN_LOCK_FILE
    holder_path = target_dir / HEAVY_GATE_HOLDER_FILE
    idle = {"held": False, "holder": None, "lock_dir": str(target_dir)}
    if not lock_path.exists():
        return idle
    try:
        fd = os.open(lock_path, os.O_RDONLY)
    except OSError:
        return idle
    try:
        if _try_flock(fd, fcntl.LOCK_SH):
            with contextlib.suppress(OSError):
                fcntl.flock(fd, fcntl.LOCK_UN)
            return idle
    except OSError:
        return idle
    finally:
        with contextlib.suppress(OSError):
            os.close(fd)
    holder: dict[str, Any] | None = None
    with contextlib.suppress(OSError, ValueError):
        parsed = json.loads(holder_path.read_text(encoding="utf-8"))
        if isinstance(parsed, dict):
            holder = parsed
    return {"held": True, "holder": holder, "lock_dir": str(target_dir)}


def _resolve_gate_wait_seconds(
    active_env: Mapping[str, str],
    wait_seconds: float | None,
    no_wait: bool,
) -> float:
    if no_wait:
        return 0.0
    if wait_seconds is not None:
        parsed = float(wait_seconds)
        if math.isfinite(parsed) and parsed >= 0.0:
            return parsed
    return _env_non_negative_float(
        active_env, "D3NEXUS_GATE_TURN_WAIT", DEFAULT_GATE_TURN_WAIT_SECONDS
    )


def _build_gate_holder(
    *,
    repo_name: str,
    repo_common_dir: str | Path,
    epic_slug: str,
    profile: str,
    phase: str,
) -> dict[str, Any]:
    now_iso = _utc_now_iso()
    pid = os.getpid()
    raw_common = str(repo_common_dir) if repo_common_dir else ""
    derived_repo = repo_name
    if not derived_repo and raw_common:
        common_path = Path(raw_common)
        derived_repo = (
            common_path.parent.name if common_path.name == ".git" else common_path.name
        )
    return {
        "pid": pid,
        "started": process_start_time(pid),
        "repo_name": _sanitize_holder_text(derived_repo),
        "repo_common_dir": _sanitize_holder_text(raw_common),
        "epic_slug": _sanitize_holder_text(epic_slug),
        "profile": _sanitize_holder_text(profile),
        "phase": _sanitize_holder_text(phase),
        "started_at": now_iso,
        "heartbeat_at": now_iso,
    }


@contextlib.contextmanager
def acquire_heavy_gate_turn(
    *,
    lock_dir: Path | None = None,
    env: Mapping[str, str] | None = None,
    repo_name: str = "",
    repo_common_dir: str | Path = "",
    epic_slug: str = "",
    profile: str = "",
    phase: str = "VERIFYING",
    wait_seconds: float | None = None,
    poll_interval: float = 0.25,
    heartbeat_interval: float = 15.0,
    no_wait: bool = False,
    is_aborted: Callable[[], bool] | None = None,
    on_wait_tick: Callable[[], None] | None = None,
    wait_stats: MutableMapping[str, float] | None = None,
) -> Iterator[dict[str, Any]]:
    """Serialize heavy epic/release gates machine-wide via kernel flock."""
    active_env = os.environ if env is None else env
    target_dir = lock_dir if lock_dir is not None else resolve_lock_dir(active_env)
    max_wait = _resolve_gate_wait_seconds(active_env, wait_seconds, no_wait)
    poll_slice = max(0.01, float(poll_interval))
    hb_interval = max(0.01, float(heartbeat_interval))
    lock_path = target_dir / HEAVY_GATE_TURN_LOCK_FILE
    holder_path = target_dir / HEAVY_GATE_HOLDER_FILE

    fd: int | None = None
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)
    except OSError as exc:
        if fd is not None:
            with contextlib.suppress(OSError):
                os.close(fd)
        _warn_unlocked(exc)
        yield {}
        return

    waited = False
    last_hb = wait_start = time.monotonic()
    try:
        while True:
            if is_aborted is not None and is_aborted():
                _record_wait(
                    wait_stats, gate_turn_wait_seconds=time.monotonic() - wait_start
                )
                raise HeavySlotAbortedError("aborted while waiting for heavy gate turn")
            try:
                acquired = _try_flock(fd, fcntl.LOCK_EX)
            except OSError as exc:
                if exc.errno not in _UNSUPPORTED_FLOCK_ERRNOS:
                    raise
                _warn_unlocked(exc)
                yield {}
                return
            if acquired:
                break
            elapsed = time.monotonic() - wait_start
            if no_wait or max_wait <= 0.0 or elapsed >= max_wait:
                _record_wait(wait_stats, gate_turn_wait_seconds=elapsed)
                raise HostBusyError(
                    "heavy gate turn is held by another process",
                    elapsed,
                    kind="heavy_gate_turn",
                )
            waited = True
            now = time.monotonic()
            if on_wait_tick is not None and (now - last_hb) >= hb_interval:
                on_wait_tick()
                last_hb = now
            sleep_for = min(poll_slice, max(0.005, max_wait - elapsed))
            if on_wait_tick is not None:
                until_hb = hb_interval - (time.monotonic() - last_hb)
                sleep_for = max(0.005, min(sleep_for, until_hb))
            time.sleep(sleep_for)
    except BaseException:
        with contextlib.suppress(OSError):
            os.close(fd)
        raise

    _record_wait(
        wait_stats,
        gate_turn_wait_seconds=(time.monotonic() - wait_start) if waited else 0.0,
    )
    try:
        holder = _build_gate_holder(
            repo_name=repo_name,
            repo_common_dir=repo_common_dir,
            epic_slug=epic_slug,
            profile=profile,
            phase=phase,
        )
        _write_atomic_json(holder_path, holder)
        yield holder
    finally:
        with contextlib.suppress(OSError):
            holder_path.unlink()
        with contextlib.suppress(OSError):
            fcntl.flock(fd, fcntl.LOCK_UN)
        with contextlib.suppress(OSError):
            os.close(fd)


def resolve_gate_warn_free_disk_gib(env: Mapping[str, str] | None = None) -> float:
    """Resolve the heavy-gate free-disk warning threshold in GiB."""
    active_env = os.environ if env is None else env
    return _env_non_negative_float(
        active_env, "D3NEXUS_GATE_WARN_FREE_DISK_GB", DEFAULT_GATE_WARN_FREE_DISK_GB
    )


def _registry_non_negative_float(
    registry_data: Mapping[str, Any] | None, key: str
) -> float | None:
    if not isinstance(registry_data, Mapping) or key not in registry_data:
        return None
    raw = registry_data[key]
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    try:
        val = float(raw)
    except OverflowError:
        return None
    if not math.isfinite(val) or val < 0.0:
        return None
    return val


def _resolve_measured_peak_disk_gib(
    measured_peak_gib: float | None,
    lock_dir: Path | None,
    env: Mapping[str, str],
    hermetic: bool,
) -> float | None:
    if (
        measured_peak_gib is not None
        and not isinstance(measured_peak_gib, bool)
        and math.isfinite(measured_peak_gib)
        and measured_peak_gib > 0.0
    ):
        return float(measured_peak_gib)
    target_dir: Path | None = lock_dir
    if target_dir is None and (
        (env.get("D3NEXUS_LOCK_DIR") or "").strip() or not hermetic
    ):
        target_dir = resolve_lock_dir(env)
    if target_dir is None:
        return None
    with contextlib.suppress(OSError, ValueError):
        data = json.loads((target_dir / _STEP_COSTS_FILE).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            peak = data.get("peak_disk_gib")
            if (
                not isinstance(peak, bool)
                and isinstance(peak, (int, float))
                and math.isfinite(float(peak))
                and float(peak) > 0.0
            ):
                return float(peak)
    return None


def _check_gate_resource_floors(
    repo_root: Path,
    eff_env: Mapping[str, str],
    *,
    gate_profile: str | None,
    registry_data: Mapping[str, Any] | None,
    measured_peak_gib: float | None,
    lock_dir: Path | None,
    hermetic: bool,
) -> dict[str, Any] | None:
    is_heavy_gate = (gate_profile or "").strip().lower() in _HEAVY_GATE_PROFILES
    raw_gate_disk = (eff_env.get("D3NEXUS_GATE_MIN_FREE_DISK_GB") or "").strip()
    env_gate_disk = (
        _parse_optional_non_negative_float(raw_gate_disk) if raw_gate_disk else None
    )
    reg_gate_disk = _registry_non_negative_float(registry_data, "gate_min_free_disk_gb")
    concurrent_steps: list[dict[str, Any]] = []
    if raw_gate_disk and env_gate_disk is not None:
        disk_floor = env_gate_disk
    elif is_heavy_gate and not hermetic:
        if reg_gate_disk is not None:
            disk_floor = reg_gate_disk
        else:
            target_dir = lock_dir if lock_dir is not None else resolve_lock_dir(eff_env)
            concurrent_steps = (
                other_heavy_steps(target_dir) if target_dir is not None else []
            )
            disk_floor = (
                DEFAULT_GATE_MIN_FREE_DISK_CONCURRENT_GB
                if concurrent_steps
                else DEFAULT_GATE_MIN_FREE_DISK_GB
            )
    else:
        disk_floor = 0.0

    if disk_floor > 0.0:
        peak_gib = _resolve_measured_peak_disk_gib(
            measured_peak_gib, lock_dir, eff_env, hermetic
        )
        required_disk = (
            max(disk_floor, 1.25 * peak_gib) if peak_gib is not None else disk_floor
        )
        free_gib = _read_free_disk_gib(repo_root, eff_env)
        if free_gib is not None and free_gib < required_disk:
            mode_note = ""
            if (
                not (raw_gate_disk and env_gate_disk is not None)
                and reg_gate_disk is None
            ):
                if concurrent_steps:
                    beside = ", ".join(
                        str(item.get("step") or "unknown") for item in concurrent_steps
                    )
                    mode_note = f" [concurrent beside: {beside}]"
                else:
                    mode_note = " [single]"
            return {
                "code": "host_low_swap_disk",
                "free_disk_gib": round(free_gib, 2),
                "threshold_gib": round(required_disk, 2),
                "oom_rule": "preflight_gate_min_disk",
                "message": (
                    f"host_low_swap_disk: free disk ({free_gib:.2f} GiB) is below "
                    f"heavy gate floor ({required_disk:.1f} GiB){mode_note}; run "
                    "`d3nexus worktree-gc` or prune `target/debug/incremental` "
                    "before running heavy gates"
                ),
            }

    raw_gate_mem = (eff_env.get("D3NEXUS_GATE_MIN_FREE_MEMORY_GB") or "").strip()
    env_gate_mem = (
        _parse_optional_non_negative_float(raw_gate_mem) if raw_gate_mem else None
    )
    reg_gate_mem = _registry_non_negative_float(
        registry_data, "gate_min_free_memory_gb"
    )
    if raw_gate_mem and env_gate_mem is not None:
        mem_floor = env_gate_mem
    elif is_heavy_gate and not hermetic:
        mem_floor = reg_gate_mem if reg_gate_mem is not None else 0.0
    else:
        mem_floor = 0.0

    if mem_floor > 0.0:
        free_mem = _parse_optional_non_negative_float(
            eff_env.get("D3NEXUS_SIMULATE_FREE_MEMORY_GB")
        )
        if free_mem is None and not hermetic:
            free_mem = _read_free_memory_gb()
        if free_mem is not None and free_mem < mem_floor:
            top_rss = sample_top_rss_processes(limit=5)
            detail = (
                f"free memory ({free_mem:.2f} GiB) is below "
                f"heavy gate floor ({mem_floor:.1f} GiB)"
            )
            if top_rss:
                detail = f"{detail} [top RSS: {', '.join(top_rss)}]"
            return {
                "code": "host_busy",
                "kind": "memory_pressure",
                "free_memory_gib": round(free_mem, 2),
                "threshold_gib": round(mem_floor, 2),
                "top_rss": top_rss,
                "message": f"host_busy: {detail}",
            }
    return None


def preflight_low_swap_disk(
    repo_root: Path,
    env: Mapping[str, str] | None = None,
    *,
    gate_profile: str | None = None,
    registry_data: Mapping[str, Any] | None = None,
    measured_peak_gib: float | None = None,
    lock_dir: Path | None = None,
) -> dict[str, Any] | None:
    """Fast-block heavy capabilities when free swap disk falls below threshold."""
    eff_env = os.environ if env is None else env
    raw_preflight = (eff_env.get("D3NEXUS_LOW_SWAP_DISK_PREFLIGHT_GB") or "").strip()
    if raw_preflight:
        threshold = _parse_optional_non_negative_float(raw_preflight)
        if threshold is None or threshold <= 0.0:
            return None
        free_gib = _read_free_disk_gib(repo_root, eff_env)
        if free_gib is not None and free_gib < threshold:
            return {
                "code": "host_low_swap_disk",
                "free_disk_gib": round(free_gib, 2),
                "threshold_gib": round(threshold, 2),
                "oom_rule": "preflight_low_swap_disk",
                "message": (
                    f"host_low_swap_disk: free disk ({free_gib:.2f} GiB) is below "
                    f"preflight threshold ({threshold:.1f} GiB); run "
                    "`d3nexus worktree-gc` or prune `target/debug/incremental` "
                    "before running heavy capabilities"
                ),
            }
        return None

    hermetic = eff_env.get("VERIFY_SH_ACTIVE") == "1" or bool(
        eff_env.get("PYTEST_CURRENT_TEST")
    )
    gate_block = _check_gate_resource_floors(
        repo_root,
        eff_env,
        gate_profile=gate_profile,
        registry_data=registry_data,
        measured_peak_gib=measured_peak_gib,
        lock_dir=lock_dir,
        hermetic=hermetic,
    )
    if gate_block is not None:
        return gate_block

    if hermetic or (eff_env.get("D3NEXUS_HEAVY_SLOT_HELD_DIR") or "").strip():
        return None
    if sys.platform != "darwin":
        return None
    critical_floor = _env_non_negative_float(
        eff_env,
        "D3NEXUS_LOW_SWAP_DISK_CRITICAL_GB",
        DEFAULT_LOW_SWAP_DISK_CRITICAL_GB,
    )
    if critical_floor <= 0.0:
        return None
    free_gib = _read_free_disk_gib(repo_root, eff_env)
    swap_used_gb = _read_swap_used_gb(eff_env)
    if free_gib is not None and free_gib < critical_floor and _under_memory_pressure():
        return {
            "code": "host_low_swap_disk",
            "free_disk_gib": round(free_gib, 2),
            "threshold_gib": round(critical_floor, 2),
            "swap_used_gib": round(swap_used_gb, 2),
            "oom_rule": "preflight_low_swap_disk",
            "message": (
                f"host_low_swap_disk: free disk ({free_gib:.2f} GiB < "
                f"{critical_floor:.1f} GiB) and memory pressure (swap used {swap_used_gb:.2f} GiB); "
                "run `d3nexus worktree-gc` or prune `target/debug/incremental` "
                "before running heavy capabilities"
            ),
        }
    return None
