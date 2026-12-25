#!/usr/bin/env python3
"""Host hypervisor, Docker Desktop, and container VM process safety guards (#2267)."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
import math
import os
import re
import signal
import subprocess
import time

PROTECTED_HOST_OR_VM_SUBSTRINGS: tuple[str, ...] = (
    "com.docker.",
    "docker desktop",
    "docker.raw",
    "com.apple.virtualization",
    "virtualization.framework",
    "qemu-system",
    "colima",
    "orbstack",
    "containerd",
    "vpnkit",
)

XCODE_CLI_WORKER_BINS: frozenset[str] = frozenset(
    {"swift-frontend", "swiftc", "clang", "clang++", "xcodebuild", "sourcekit-lsp"}
)

_XCODE_CLI_PATH_MARKERS: tuple[str, ...] = (
    "/contents/developer/toolchains/",
    "/contents/developer/usr/bin/",
)

_LIMA_TOKEN_RE = re.compile(r"(?:^|[/\s_-])lima(?:ctl|agent|d)?(?:\b|$)", re.IGNORECASE)


def is_xcode_cli_toolchain_worker(comm: str, args: str = "") -> bool:
    """Return True when a process under `/Applications/Xcode*.app/` is a CLI compiler/LSP worker.

    Carves out ephemeral CLI toolchain binaries (`swift-frontend`, `swiftc`, `clang`,
    `clang++`, `xcodebuild`, `sourcekit-lsp`) under `Contents/Developer/{Toolchains,usr/bin}/`
    while keeping `Xcode.app` GUI (`Contents/MacOS/Xcode`) and `Simulator.app`
    (`Contents/Developer/Applications/Simulator.app`) 100% Protected.
    """
    comm_stripped = comm.strip()
    args_first = args.strip().split(None, 1)[0] if args.strip() else ""
    base = comm_stripped.rsplit("/", 1)[-1].lower()
    if base not in XCODE_CLI_WORKER_BINS:
        alt_base = args_first.rsplit("/", 1)[-1].lower()
        if alt_base not in XCODE_CLI_WORKER_BINS:
            return False
    combined_lower = f"{comm_stripped} {args_first}".lower()
    if "/contents/developer/applications/" in combined_lower:
        return False
    if "/applications/xcode" not in combined_lower:
        return False
    return any(marker in combined_lower for marker in _XCODE_CLI_PATH_MARKERS)


def is_protected_host_or_vm_process(command_line: str) -> bool:
    """Return True when `command_line` belongs to a host hypervisor, VM, or Docker daemon."""
    if not command_line:
        return False
    lowered = command_line.lower()
    if any(marker in lowered for marker in PROTECTED_HOST_OR_VM_SUBSTRINGS):
        return True
    return bool(_LIMA_TOKEN_RE.search(command_line))


def read_pid_command(pid: int) -> str:
    """Best-effort lookup of the full command line for `pid` via `ps`."""
    if pid <= 0:
        return ""
    try:
        proc = subprocess.run(
            ["ps", "-p", str(pid), "-o", "command="],
            capture_output=True,
            text=True,
            check=False,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        return ""
    return proc.stdout.strip() if proc.returncode == 0 else ""


def is_protected_pid(
    pid: int, *, ps_lookup: Callable[[int], str] | None = None
) -> bool:
    """Return True when `pid` is PID <= 1 or a protected host/VM/Docker process."""
    if pid <= 1:
        return True
    lookup = ps_lookup if ps_lookup is not None else read_pid_command
    return is_protected_host_or_vm_process(lookup(pid))


@dataclass(frozen=True)
class ProcessTreeSnapshot:
    """Single-fork POSIX process-tree snapshot excluding zombies and protected PIDs."""

    live_pids: frozenset[int]
    live_pgids: frozenset[int]
    total_cpu_seconds: float
    discovery_ok: bool = True
    cpu_by_pid: Mapping[int, float] = field(default_factory=dict, compare=False)


@dataclass(frozen=True)
class TreeTerminationResult:
    """Outcome summary of `terminate_process_tree`."""

    discovery_ok: bool
    used_pgid_fallback: bool
    surviving_pids: frozenset[int]


def _parse_ps_cpu_seconds(raw: str) -> float:
    """Parse macOS BSD (`MM:SS.xx`, `H:MM:SS.xx`) and Linux procps (`[DD-]HH:MM:SS`, `MM:SS`) CPU strings."""
    token = (raw or "").strip()
    if not token:
        return 0.0
    days = 0
    hms = token
    if "-" in token:
        day_str, hms = token.split("-", 1)
        try:
            days = int(day_str)
        except ValueError:
            return 0.0
        if days < 0:
            return 0.0
    parts = hms.split(":")
    try:
        if len(parts) == 2:
            hours = 0
            mins = int(parts[0])
            secs = float(parts[1])
        elif len(parts) == 3:
            hours = int(parts[0])
            mins = int(parts[1])
            secs = float(parts[2])
        else:
            return 0.0
    except ValueError:
        return 0.0
    if hours < 0 or mins < 0 or secs < 0.0 or not math.isfinite(secs):
        return 0.0
    return days * 86400.0 + hours * 3600.0 + mins * 60.0 + secs


def _is_pid_alive(pid: int) -> bool:
    if pid <= 1:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _safe_signal_pgid(pgid: int, sig: int) -> None:
    if pgid <= 1 or pgid == os.getpgrp():
        return
    try:
        os.killpg(pgid, sig)
    except (ProcessLookupError, PermissionError, OSError):
        pass


def _safe_signal_pid(pid: int, sig: int) -> None:
    if pid <= 1 or pid == os.getpid():
        return
    try:
        os.kill(pid, sig)
    except (ProcessLookupError, PermissionError, OSError):
        pass


def collect_descendant_tree_snapshot(
    root_pid: int,
    *,
    seed_pids: Collection[int] = (),
    seed_pgids: Collection[int] = (),
    timeout_seconds: float = 0.5,
    ps_runner: Callable[[], str] | None = None,
    ps_lookup: Callable[[int], str] | None = None,
) -> ProcessTreeSnapshot:
    """Capture descendant PIDs, PGIDs, and total CPU seconds in one `ps` fork (`0` per-PID forks)."""
    valid_seed_pids = {p for p in seed_pids if isinstance(p, int) and p > 1}
    valid_seed_pgids = {g for g in seed_pgids if isinstance(g, int) and g > 1}
    if root_pid <= 1 and not valid_seed_pids and not valid_seed_pgids:
        return ProcessTreeSnapshot(frozenset(), frozenset(), 0.0, discovery_ok=True)

    if ps_runner is not None:
        try:
            raw_table = ps_runner()
        except (OSError, subprocess.SubprocessError):
            return ProcessTreeSnapshot(
                frozenset(), frozenset(), 0.0, discovery_ok=False
            )
    else:
        bounded_timeout = min(0.5, max(0.05, float(timeout_seconds)))
        try:
            proc = subprocess.run(
                ["ps", "-axo", "pid=,ppid=,pgid=,stat=,time=,command="],
                capture_output=True,
                text=True,
                check=False,
                timeout=bounded_timeout,
            )
        except (OSError, subprocess.SubprocessError):
            return ProcessTreeSnapshot(
                frozenset(), frozenset(), 0.0, discovery_ok=False
            )
        if proc.returncode != 0:
            return ProcessTreeSnapshot(
                frozenset(), frozenset(), 0.0, discovery_ok=False
            )
        raw_table = proc.stdout

    children_by_ppid: dict[int, list[int]] = {}
    pgid_of: dict[int, int] = {}
    pids_by_pgid: dict[int, list[int]] = {}
    stat_of: dict[int, str] = {}
    cpu_of: dict[int, float] = {}
    cmd_by_pid: dict[int, str] = {}

    for raw_line in raw_table.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        parts = stripped.split(None, 5)
        if len(parts) < 5:
            continue
        try:
            pid = int(parts[0])
            ppid = int(parts[1])
            pgid = int(parts[2])
        except ValueError:
            continue
        if pid <= 0:
            continue
        stat_tok = parts[3]
        time_tok = parts[4]
        cmd_tok = parts[5] if len(parts) > 5 else ""
        children_by_ppid.setdefault(ppid, []).append(pid)
        pgid_of[pid] = pgid
        pids_by_pgid.setdefault(pgid, []).append(pid)
        stat_of[pid] = stat_tok
        cpu_of[pid] = _parse_ps_cpu_seconds(time_tok)
        cmd_by_pid[pid] = cmd_tok

    eff_lookup: Callable[[int], str] = (
        ps_lookup if ps_lookup is not None else (lambda p: cmd_by_pid.get(p, ""))
    )
    self_pid = os.getpid()
    self_pgid = os.getpgrp()
    protected_cache: dict[int, bool] = {}

    def _is_prot(target_pid: int) -> bool:
        cached = protected_cache.get(target_pid)
        if cached is not None:
            return cached
        val = is_protected_pid(target_pid, ps_lookup=eff_lookup)
        protected_cache[target_pid] = val
        return val

    start_pids = {p for p in ({root_pid} | valid_seed_pids) if p > 1}
    queue: deque[int] = deque()
    visited: set[int] = set()
    for seed in start_pids:
        if seed not in visited:
            visited.add(seed)
            queue.append(seed)
    for seed_pgid in valid_seed_pgids:
        for member_pid in pids_by_pgid.get(seed_pgid, ()):
            if member_pid > 1 and member_pid not in visited:
                visited.add(member_pid)
                queue.append(member_pid)

    discovered: set[int] = set()
    while queue:
        cur = queue.popleft()
        if cur == self_pid:
            continue
        if cur in stat_of:
            if _is_prot(cur):
                continue
            discovered.add(cur)
        for child_pid in children_by_ppid.get(cur, ()):
            if child_pid > 1 and child_pid not in visited:
                visited.add(child_pid)
                queue.append(child_pid)

    total_cpu = sum(cpu_of[p] for p in discovered)
    live_pids_set = {p for p in discovered if not stat_of[p].upper().startswith("Z")}
    live_pgids_set: set[int] = set()
    for p in live_pids_set:
        pg = pgid_of.get(p, 0)
        if pg <= 1 or pg == self_pgid:
            continue
        members = pids_by_pgid.get(pg, ())
        if any(m == self_pid or _is_prot(m) for m in members):
            continue
        live_pgids_set.add(pg)

    return ProcessTreeSnapshot(
        live_pids=frozenset(live_pids_set),
        live_pgids=frozenset(live_pgids_set),
        total_cpu_seconds=total_cpu,
        discovery_ok=True,
        cpu_by_pid={p: cpu_of[p] for p in discovered},
    )


def collect_descendant_pids_and_pgids(root_pid: int) -> tuple[set[int], set[int]]:
    """Return `(live_pids, live_pgids)` for `root_pid` and its live descendants."""
    snap = collect_descendant_tree_snapshot(root_pid)
    return set(snap.live_pids), set(snap.live_pgids)


def _without_unreaped_dead(
    pids: frozenset[int],
    root_pid: int,
    *,
    deadline: float,
    ps_runner: Callable[[], str] | None,
) -> frozenset[int]:
    """Drop PIDs that are dead but not yet reaped: `os.kill(pid, 0)` succeeds on them, `ps` shows `Z`.

    One `ps` call bounded by `deadline`; when it fails or no budget is left, `pids` stays as is.
    """
    remaining = max(0.0, deadline - time.monotonic())
    if remaining < 0.05:
        return pids
    snap = collect_descendant_tree_snapshot(
        root_pid, seed_pids=pids, timeout_seconds=remaining, ps_runner=ps_runner
    )
    return pids & snap.live_pids if snap.discovery_ok else pids


def terminate_process_tree(
    root_pid: int,
    *,
    grace_seconds: float = 1.0,
    root_command: str = "",
    ps_runner: Callable[[], str] | None = None,
) -> TreeTerminationResult:
    """Reap `root_pid` and its descendant tree across session boundaries within `grace_seconds + 0.5s`."""
    if root_pid <= 1 or root_pid == os.getpid():
        return TreeTerminationResult(
            discovery_ok=True, used_pgid_fallback=False, surviving_pids=frozenset()
        )

    grace = max(0.0, float(grace_seconds))
    start = time.monotonic()
    deadline = start + grace + 0.5
    root_protected = is_protected_host_or_vm_process(root_command)

    # Step 1: Pre-SIGTERM unified snapshot.
    snap = collect_descendant_tree_snapshot(
        root_pid,
        timeout_seconds=min(0.5, max(0.05, deadline - time.monotonic())),
        ps_runner=ps_runner,
    )
    if not snap.discovery_ok:
        if root_protected:
            surviving = (
                frozenset({root_pid}) if _is_pid_alive(root_pid) else frozenset()
            )
            return TreeTerminationResult(
                discovery_ok=False,
                used_pgid_fallback=False,
                surviving_pids=surviving,
            )
        _safe_signal_pgid(root_pid, signal.SIGTERM)
        _safe_signal_pid(root_pid, signal.SIGTERM)
        fb_end = min(deadline, time.monotonic() + grace)
        while _is_pid_alive(root_pid):
            rem = fb_end - time.monotonic()
            if rem <= 0.0:
                break
            time.sleep(min(0.05, rem))
        _safe_signal_pgid(root_pid, signal.SIGKILL)
        _safe_signal_pid(root_pid, signal.SIGKILL)
        reap_end = min(deadline, time.monotonic() + 0.05)
        while _is_pid_alive(root_pid) and time.monotonic() < reap_end:
            time.sleep(0.01)
        surviving = frozenset({root_pid}) if _is_pid_alive(root_pid) else frozenset()
        return TreeTerminationResult(
            discovery_ok=False,
            used_pgid_fallback=True,
            surviving_pids=surviving,
        )

    if not snap.live_pids:
        return TreeTerminationResult(
            discovery_ok=True, used_pgid_fallback=False, surviving_pids=frozenset()
        )

    # Step 2: Broadcast SIGTERM to captured live PGIDs and PIDs, maintaining cumulative frontier.
    frontier_pids: set[int] = {root_pid} | set(snap.live_pids)
    frontier_pgids: set[int] = set(snap.live_pgids)
    last_good_pids: set[int] = set(snap.live_pids)
    last_good_pgids: set[int] = set(snap.live_pgids)
    any_discovery_failed = False

    for pgid in sorted(snap.live_pgids):
        _safe_signal_pgid(pgid, signal.SIGTERM)
    for pid in sorted(snap.live_pids):
        _safe_signal_pid(pid, signal.SIGTERM)

    # Step 3: Multi-root frontier re-snapshot during bounded grace window.
    grace_end = (
        min(deadline - 0.25, time.monotonic() + grace)
        if grace > 0.0
        else time.monotonic()
    )
    while last_good_pids:
        now = time.monotonic()
        rem_grace = grace_end - now
        if rem_grace <= 0.0:
            break
        time.sleep(min(0.05, rem_grace))
        now = time.monotonic()
        rem_budget = (deadline - 0.20) - now
        if rem_budget < 0.05:
            break
        if any_discovery_failed:
            last_good_pids = {p for p in last_good_pids if _is_pid_alive(p)}
            continue
        cur = collect_descendant_tree_snapshot(
            root_pid,
            seed_pids=frontier_pids,
            seed_pgids=frontier_pgids,
            timeout_seconds=rem_budget,
            ps_runner=ps_runner,
        )
        if cur.discovery_ok:
            new_pids = set(cur.live_pids) - frontier_pids
            new_pgids = set(cur.live_pgids) - frontier_pgids
            for pgid in sorted(new_pgids):
                _safe_signal_pgid(pgid, signal.SIGTERM)
            for pid in sorted(new_pids):
                _safe_signal_pid(pid, signal.SIGTERM)
            frontier_pids |= set(cur.live_pids)
            frontier_pgids |= set(cur.live_pgids)
            last_good_pids = set(cur.live_pids)
            last_good_pgids = set(cur.live_pgids)
            if not last_good_pids:
                break
        else:
            any_discovery_failed = True
            last_good_pids = {p for p in last_good_pids if _is_pid_alive(p)}

    # Step 4: Escalate SIGKILL strictly to surviving non-zombie targets (+ protected pgid fallback if ps failed).
    if last_good_pids or last_good_pgids:
        for pgid in sorted(last_good_pgids):
            _safe_signal_pgid(pgid, signal.SIGKILL)
        for pid in sorted(last_good_pids):
            _safe_signal_pid(pid, signal.SIGKILL)

    used_pgid_fallback = False
    if any_discovery_failed and not root_protected:
        used_pgid_fallback = True
        _safe_signal_pgid(root_pid, signal.SIGKILL)
        _safe_signal_pid(root_pid, signal.SIGKILL)

    if last_good_pids:
        reap_end = min(deadline - 0.20, time.monotonic() + 0.1)
        while time.monotonic() < reap_end:
            if not any(_is_pid_alive(p) for p in last_good_pids):
                break
            time.sleep(0.01)

    surviving_pids = frozenset(p for p in last_good_pids if _is_pid_alive(p))
    if surviving_pids and not any_discovery_failed:
        surviving_pids = _without_unreaped_dead(
            surviving_pids, root_pid, deadline=deadline, ps_runner=ps_runner
        )
    return TreeTerminationResult(
        discovery_ok=not any_discovery_failed,
        used_pgid_fallback=used_pgid_fallback,
        surviving_pids=surviving_pids,
    )
