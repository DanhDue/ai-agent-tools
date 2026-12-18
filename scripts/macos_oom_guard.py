#!/usr/bin/env python3
# Copyright (c) 2026, one of DanhDue ExOICTIF projects. All rights reserved.

"""Centralized userland macOS memory-pressure and active-swap circuit breaker (Layer 4).

Single Source of Truth protecting 64 GB Apple Silicon development hosts across
Web/Node/Playwright, Rust, Python/ML, Flutter/Dart, Android/Gradle, and iOS/Xcode
from XNU compressor/swap livelock and 90-second hardware watchdog kernel panics
while strictly exempting Protected desktop apps, IDEs, Simulators, Emulators,
agent hubs, MCP servers, Docker/Virtualization VMs, browsers, and databases.

Subcommands:
  - check-once [--json]
  - daemon [--interval-secs 2.0] [--max-ticks N] [--audit-log PATH] [--dry-run]
  - install [--home-dir DIR] [--skip-launchctl]
  - uninstall [--home-dir DIR] [--skip-launchctl]
  - status [--home-dir DIR] [--json]
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
import contextlib
from dataclasses import dataclass, field
import datetime as dt
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import pwd
import re
import shutil
import signal
import subprocess
import sys
import time
from typing import Any

LAUNCH_AGENT_LABEL = "com.d3nexus.oom-guard"
AUDIT_SCHEMA_VERSION = 1
AUDIT_ROTATE_BYTES = 5 * 1024 * 1024
WARNING_COOLDOWN_SECS = 1800.0

RULE_A_VEL_RSS_MB = 8192.0
RULE_A_VEL_MB_PER_SEC = 1024.0
RULE_A_PGID_VEL_RSS_MB = 10240.0
RULE_A_PGID_VEL_MB_PER_SEC = 2048.0
RULE_A_SUSTAINED_RSS_MB = 12288.0
RULE_A_IMMEDIATE_RSS_MB = 16384.0
RULE_A_PGID_SUSTAINED_RSS_MB = 14336.0
RULE_A_PGID_IMMEDIATE_RSS_MB = 18432.0

RULE_B_CRIT_MEM_LEVEL = 6
RULE_B_WARN_MEM_LEVEL = 10
RULE_B_WARN_RECLAIMABLE_PCT = 10.0
RULE_B_PRESSURE_MEM_LEVEL = 25
RULE_B_PRESSURE_RECLAIMABLE_PCT = 15.0
RULE_B_CRIT_DISK_FREE_GB = 5.0
RULE_B_WARN_DISK_FREE_GB = 8.0
LOW_DISK_NOTICE_FREE_GB = 15.0

MID_ALERT_PID_RSS_MB = 4096.0
MID_ALERT_PGID_RSS_MB = 6144.0
HIGH_ALERT_VEL_MB_PER_SEC = 512.0
MICRO_PROBE_DT_SECS = 0.25
CALM_TICKS_TO_IDLE = 5

NON_EPHEMERAL_BUDGET_MB = 45056.0  # 44.0 GB (reserves >= 20 GB headroom on 64 GB host)
PROTECTED_PINCH_WARN_MB = 49152.0  # 48.0 GB
TIER1_MIN_RSS_MB = 512.0
TIER2_MIN_RSS_MB = 1536.0
TIER3_NORMAL_MIN_RSS_MB = 3072.0
TIER3_STEPDOWN_MIN_RSS_MB = 1024.0

PYTHON_BASENAME_RE = re.compile(r"^python(?:\d+(?:\.\d+)?)?$", re.IGNORECASE)
PROTECTED_EXACT_BINS: frozenset[str] = frozenset(
    {
        "agy",
        "emulator",
        "openclaw-gateway",
        "postgres",
        "postmaster",
        "redis-server",
        "windowserver",
        "terminal",
        "iterm2",
        "tmux",
        "zsh",
        "bash",
        "fish",
        "ssh",
        "sshd",
        "launchd",
        "vpnkit",
    }
)
PROTECTED_SCRIPT_MARKERS: tuple[str, ...] = (
    "run_mcp.py",
    "agy_quota.py",
    "tasks_server.py",
    "lifecycle_runner.py",
    "/bin/d3nexus",
    "dev_config.py",
    "resume_context.py",
    "macos_oom_guard.py",
    "safe_command_runner.py",
    "run_safe_node_test.py",
    "/python-env-tools/bin/pet",
    "pet server",
    "/.gemini/bin/agy",
)
TIER3A_LSP_BINS: frozenset[str] = frozenset(
    {"pyrefly", "rust-analyzer", "rust-analyzer-proc-macro-srv", "sourcekit-lsp"}
)
DART_LSP_ARG_MARKERS: tuple[str, ...] = (
    "language-server",
    "tooling-daemon",
    "devtools --machine",
    "flutter_tools.snapshot daemon",
)
TIER3B_SERVER_MARKERS: tuple[str, ...] = (
    "uvicorn",
    "gunicorn",
    "hypercorn",
    "fastapi dev",
    "celery",
    "lyrics_sync.cli worker run",
    "preview.mjs",
    "astro dev",
)
TIER3B_JAVA_DAEMON_MARKERS: tuple[str, ...] = (
    "gradledaemon",
    "kotlincompiledaemon",
)
JS_WORKER_BINS: frozenset[str] = frozenset(
    {"node", "esbuild", "workerd", "bun", "deno"}
)
RUST_WORKER_BINS: frozenset[str] = frozenset(
    {
        "rustc",
        "cargo",
        "cargo-nextest",
        "clippy-driver",
        "llvm-cov",
        "cargo-llvm-cov",
        "rustdoc",
    }
)
DART_FLUTTER_WORKER_BINS: frozenset[str] = frozenset(
    {"flutter_tester", "dart", "dartvm", "dartaotruntime"}
)
XCODE_BUILD_WORKER_BINS: frozenset[str] = frozenset(
    {"swift-frontend", "swiftc", "clang", "clang++", "xcodebuild"}
)
PYTHON_TOOL_BINS: frozenset[str] = frozenset({"ruff", "mypy", "pytest", "uv"})


def _load_process_safety_helpers() -> tuple[
    Callable[[str], bool], Callable[[str, str], bool]
]:
    ps_file = Path(__file__).resolve().parent / "_process_safety.py"
    if ps_file.is_file():
        spec = importlib.util.spec_from_file_location("_process_safety", str(ps_file))
        if spec is not None and spec.loader is not None:
            existing = sys.modules.get("_process_safety")
            if existing is not None and hasattr(
                existing, "is_xcode_cli_toolchain_worker"
            ):
                return (
                    existing.is_protected_host_or_vm_process,
                    existing.is_xcode_cli_toolchain_worker,
                )
            mod = importlib.util.module_from_spec(spec)
            sys.modules["_process_safety"] = mod
            spec.loader.exec_module(mod)
            return (
                mod.is_protected_host_or_vm_process,
                mod.is_xcode_cli_toolchain_worker,
            )

    def _fallback_vm(cmd: str) -> bool:
        low = cmd.lower()
        return any(
            m in low
            for m in (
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
        )

    def _fallback_xcode(comm: str, args: str = "") -> bool:
        base = Path(comm.strip()).name.lower()
        if base not in (*XCODE_BUILD_WORKER_BINS, "sourcekit-lsp"):
            return False
        combined = f"{comm} {args}".lower()
        return (
            "/applications/xcode" in combined
            and "/contents/developer/applications/" not in combined
            and (
                "/contents/developer/toolchains/" in combined
                or "/contents/developer/usr/bin/" in combined
            )
        )

    return (_fallback_vm, _fallback_xcode)


_IS_PROTECTED_VM_PROC, _IS_XCODE_CLI_WORKER = _load_process_safety_helpers()


@dataclass(frozen=True)
class HostTelemetry:
    memorystatus_level: int
    reclaimable_ram_pct: float
    reclaimable_ram_gb: float
    compressor_gb: float
    swap_used_gb: float
    swap_free_gb: float


@dataclass(frozen=True)
class ProcSample:
    pid: int
    ppid: int
    pgid: int
    uid: int
    rss_mb: float
    elapsed_secs: float
    comm: str
    args: str


@dataclass(frozen=True)
class ClassifiedProc:
    sample: ProcSample
    tier: str  # "protected" | "1" | "2" | "3a" | "3b" | "unclassified"
    velocity_mb_per_sec: float = 0.0

    @property
    def pid(self) -> int:
        return self.sample.pid

    @property
    def ppid(self) -> int:
        return self.sample.ppid

    @property
    def pgid(self) -> int:
        return self.sample.pgid

    @property
    def rss_mb(self) -> float:
        return self.sample.rss_mb


@dataclass
class GuardState:
    audit_log_path: str | Path | None = None
    base_interval_secs: float = 2.0
    current_interval_secs: float = 2.0
    calm_streak: int = 0
    prev_poll_ts: float | None = None
    prev_pid_rss: dict[int, float] = field(default_factory=dict)
    prev_pgid_rss: dict[int, float] = field(default_factory=dict)
    pid_rule_a_ticks: dict[int, int] = field(default_factory=dict)
    pgid_rule_a_ticks: dict[int, int] = field(default_factory=dict)
    rule_b_ticks: int = 0
    last_low_disk_warn_ts: float = -1e9
    last_pinch_warn_ts: float = -1e9
    enable_notifications: bool = True


@dataclass(frozen=True)
class TickResult:
    event_kind: str | None
    rule: str | None
    victim_tier: str | None
    killed_pids: list[int]
    next_poll_interval_secs: float
    protected_rss_mb: float
    tier3_rss_mb: float


KillFn = Callable[[int, int, bool], list[int]]
MicroProbeFn = Callable[[Sequence[int]], Sequence[ProcSample]]


def parse_etime_seconds(etime_raw: str) -> float:
    """Parse macOS `ps` elapsed time (`[[dd-]hh:]mm:ss`) into seconds."""
    text = etime_raw.strip()
    if not text:
        return 0.0
    days = 0
    if "-" in text:
        day_part, text = text.split("-", 1)
        if day_part.isdigit():
            days = int(day_part)
    parts = text.split(":")
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return 0.0
    if len(nums) == 2:
        hours, mins, secs = 0, nums[0], nums[1]
    elif len(nums) == 3:
        hours, mins, secs = nums[0], nums[1], nums[2]
    else:
        return 0.0
    return float(days * 86400 + hours * 3600 + mins * 60 + secs)


def compute_birth_velocity_mb_per_sec(
    curr_rss_mb: float,
    dt_poll: float,
    proc_elapsed_secs: float,
) -> float:
    """Compute lower-bound birth velocity clamped by `max(0.25, ...)` to prevent zero division."""
    denom = max(0.25, min(max(0.25, dt_poll), max(0.0, proc_elapsed_secs)))
    if proc_elapsed_secs < 0.25:
        denom = 0.25
    return max(0.0, curr_rss_mb) / denom


def _sysctl_str(oid: str) -> str | None:
    proc = subprocess.run(
        ["sysctl", "-n", oid], capture_output=True, text=True, check=False
    )
    return proc.stdout.strip() if proc.returncode == 0 else None


def _statvfs_free_gb(paths: Sequence[str]) -> float:
    for p in paths:
        with contextlib.suppress(OSError):
            st = os.statvfs(p)
            return (st.f_bavail * st.f_frsize) / float(1024**3)
    return 100.0


def collect_host_telemetry() -> HostTelemetry:
    """Read XNU memorystatus_level, non-swap reclaimable RAM, compressor, and swap disk."""
    sim_raw = os.environ.get("D3N_OOM_SIMULATE_SNAPSHOT", "").strip()
    if sim_raw:
        d = json.loads(sim_raw)
        return HostTelemetry(
            memorystatus_level=int(d.get("memorystatus_level", 75)),
            reclaimable_ram_pct=float(d.get("reclaimable_ram_pct", 60.0)),
            reclaimable_ram_gb=float(d.get("reclaimable_ram_gb", 38.4)),
            compressor_gb=float(d.get("compressor_gb", 0.5)),
            swap_used_gb=float(d.get("swap_used_gb", 0.0)),
            swap_free_gb=float(d.get("swap_free_gb", 40.0)),
        )
    if sys.platform != "darwin":
        return HostTelemetry(80, 80.0, 51.2, 0.0, 0.0, _statvfs_free_gb(("/tmp", "/")))

    mem_raw = _sysctl_str("hw.memsize")
    mem_bytes = int(mem_raw) if mem_raw and mem_raw.isdigit() else 64 * (1024**3)
    vm_proc = subprocess.run(["vm_stat"], capture_output=True, text=True, check=False)
    out = vm_proc.stdout if vm_proc.returncode == 0 else ""
    ps_m = re.search(r"page size of (\d+) bytes", out)
    page_size = int(ps_m.group(1)) if ps_m else 16384

    def _pages(label: str) -> int:
        m = re.search(rf"^{re.escape(label)}:\s+(\d+)", out, re.MULTILINE)
        return int(m.group(1)) if m else 0

    reclaim_bytes = (
        _pages("Pages free") + _pages("Pages speculative") + _pages("File-backed pages")
    ) * page_size
    comp_bytes = _pages("Pages occupied by compressor") * page_size
    reclaim_pct = min(100.0, (reclaim_bytes / float(mem_bytes)) * 100.0)
    reclaim_gb = reclaim_bytes / float(1024**3)
    comp_gb = comp_bytes / float(1024**3)

    lvl_raw = _sysctl_str("kern.memorystatus_level")
    lvl = (
        int(lvl_raw)
        if lvl_raw and lvl_raw.lstrip("-").isdigit()
        else round(reclaim_pct)
    )

    swap_raw = _sysctl_str("vm.swapusage") or ""
    sm = re.search(r"used\s*=\s*([0-9.]+)\s*([KMGTP]?)", swap_raw, re.IGNORECASE)
    swap_used_gb = 0.0
    if sm:
        scale = {"K": 1 / (1024**2), "M": 1 / 1024.0, "G": 1.0, "T": 1024.0}.get(
            sm.group(2).upper(), 1 / 1024.0
        )
        swap_used_gb = float(sm.group(1)) * scale

    swap_free_gb = _statvfs_free_gb(("/System/Volumes/VM", "/"))
    return HostTelemetry(
        memorystatus_level=max(0, min(100, lvl)),
        reclaimable_ram_pct=round(reclaim_pct, 2),
        reclaimable_ram_gb=round(reclaim_gb, 2),
        compressor_gb=round(comp_gb, 2),
        swap_used_gb=round(swap_used_gb, 2),
        swap_free_gb=round(swap_free_gb, 2),
    )


def collect_process_samples() -> list[ProcSample]:
    """Snapshot active userland processes cleanly preserving spaces and full width (`-ww`)."""
    meta_proc = subprocess.run(
        ["ps", "-axww", "-o", "pid=,ppid=,pgid=,uid=,rss=,etime=,comm="],
        capture_output=True,
        text=True,
        check=False,
    )
    args_proc = subprocess.run(
        ["ps", "-axww", "-o", "pid=,args="],
        capture_output=True,
        text=True,
        check=False,
    )
    if meta_proc.returncode != 0:
        return []

    args_by_pid: dict[int, str] = {}
    if args_proc.returncode == 0:
        for line in args_proc.stdout.splitlines():
            parts = line.strip().split(None, 1)
            if parts and parts[0].isdigit():
                args_by_pid[int(parts[0])] = parts[1] if len(parts) > 1 else ""

    samples: list[ProcSample] = []
    for line in meta_proc.stdout.splitlines():
        parts = line.strip().split(None, 6)
        if len(parts) < 7:
            continue
        pid_s, ppid_s, pgid_s, uid_s, rss_s, etime_s, comm = parts
        if not (
            pid_s.isdigit()
            and ppid_s.isdigit()
            and pgid_s.isdigit()
            and uid_s.isdigit()
        ):
            continue
        with contextlib.suppress(ValueError):
            rss_kb = int(rss_s)
            pid = int(pid_s)
            samples.append(
                ProcSample(
                    pid=pid,
                    ppid=int(ppid_s),
                    pgid=int(pgid_s),
                    uid=int(uid_s),
                    rss_mb=rss_kb / 1024.0,
                    elapsed_secs=parse_etime_seconds(etime_s),
                    comm=comm,
                    args=args_by_pid.get(pid, comm),
                )
            )
    return samples


def _probe_pids_rss(pids: Sequence[int]) -> list[ProcSample]:
    if not pids:
        return []
    pid_csv = ",".join(str(p) for p in pids)
    proc = subprocess.run(
        ["ps", "-ww", "-p", pid_csv, "-o", "pid=,ppid=,pgid=,uid=,rss=,etime=,comm="],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return []
    out: list[ProcSample] = []
    for line in proc.stdout.splitlines():
        parts = line.strip().split(None, 6)
        if len(parts) < 7 or not parts[0].isdigit():
            continue
        with contextlib.suppress(ValueError):
            out.append(
                ProcSample(
                    pid=int(parts[0]),
                    ppid=int(parts[1]),
                    pgid=int(parts[2]),
                    uid=int(parts[3]),
                    rss_mb=int(parts[4]) / 1024.0,
                    elapsed_secs=parse_etime_seconds(parts[5]),
                    comm=parts[6],
                    args=parts[6],
                )
            )
    return out


def _exe_basename(comm: str) -> str:
    return Path(comm.strip()).name


def _is_directly_protected(p: ProcSample, self_pid: int) -> bool:
    if p.pid == self_pid or p.pid < 100:
        return True
    comm = p.comm.strip()
    args = p.args.strip()
    comm_lower = comm.lower()
    args_lower = args.lower()
    base_lower = _exe_basename(comm).lower()

    if comm.startswith("/System/") or args.startswith("/System/"):
        return True
    is_app_bundle = (comm.startswith("/Applications/") and ".app/" in comm) or (
        args.startswith("/Applications/") and ".app/" in args
    )
    if is_app_bundle and not _IS_XCODE_CLI_WORKER(comm, args):
        return True
    if _IS_PROTECTED_VM_PROC(f"{comm} {args}"):
        return True
    if base_lower in PROTECTED_EXACT_BINS or base_lower.startswith("postgres"):
        return True
    if any(
        marker in comm_lower or marker in args_lower
        for marker in PROTECTED_SCRIPT_MARKERS
    ):
        return True
    return bool(
        ("mcp" in comm_lower or "mcp" in args_lower)
        and "--test" not in args_lower
        and "pytest" not in args_lower
    )


def _is_direct_tier3a(p: ProcSample) -> bool:
    base = _exe_basename(p.comm).lower()
    args_lower = p.args.lower()
    combined_lower = f"{p.comm} {p.args}".lower()
    if base in TIER3A_LSP_BINS:
        return True
    if any(f"/{lsp}" in args_lower for lsp in TIER3A_LSP_BINS):
        return True
    if "analysis_server.dart.snapshot" in combined_lower:
        return True
    return bool(
        base in DART_FLUTTER_WORKER_BINS
        and any(marker in args_lower for marker in DART_LSP_ARG_MARKERS)
    )


def _is_direct_tier3b(p: ProcSample) -> bool:
    base = _exe_basename(p.comm).lower()
    args_lower = p.args.lower()
    combined = f"{p.comm} {p.args}".lower()
    if base in {"uvicorn", "gunicorn", "hypercorn", "celery"}:
        return True
    if base == "java" and any(
        marker in args_lower for marker in TIER3B_JAVA_DAEMON_MARKERS
    ):
        return True
    return any(marker in combined for marker in TIER3B_SERVER_MARKERS)


def _is_ephemeral_worker(p: ProcSample) -> bool:
    base = _exe_basename(p.comm)
    base_lower = base.lower()
    args_lower = p.args.lower()
    comm_lower = p.comm.lower()

    if (
        base_lower in JS_WORKER_BINS
        or base_lower in RUST_WORKER_BINS
        or base_lower in DART_FLUTTER_WORKER_BINS
        or base_lower in XCODE_BUILD_WORKER_BINS
    ):
        return True
    if (
        base_lower == "java"
        and "org.gradle.process.internal.worker.gradleworkermain" in args_lower
    ):
        return True
    if (
        "ms-playwright" in comm_lower
        or "ms-playwright" in args_lower
        or "--headless" in args_lower
    ):
        return True
    if PYTHON_BASENAME_RE.match(base) is not None:
        return True
    return base_lower in PYTHON_TOOL_BINS


def classify_processes(
    raw_procs: Sequence[ProcSample],
    *,
    current_uid: int | None = None,
    self_pid: int | None = None,
) -> list[ClassifiedProc]:
    """Classify processes with strict Protected Deny-Kill precedence and Tier 3b lineage."""
    uid = os.getuid() if current_uid is None else current_uid
    own_pid = os.getpid() if self_pid is None else self_pid
    user_procs = [p for p in raw_procs if p.uid == uid and p.pid >= 100]

    tier_by_pid: dict[int, str] = {}
    protected_pids: set[int] = set()
    tier3b_pids: set[int] = set()
    tier3b_pgids: set[int] = set()

    for p in user_procs:
        if _is_directly_protected(p, own_pid):
            tier_by_pid[p.pid] = "protected"
            protected_pids.add(p.pid)

    for p in user_procs:
        if p.pid in tier_by_pid:
            continue
        if p.ppid in protected_pids and "mcp" in p.args.lower():
            tier_by_pid[p.pid] = "protected"
            protected_pids.add(p.pid)
        elif _is_direct_tier3a(p):
            tier_by_pid[p.pid] = "3a"
        elif _is_direct_tier3b(p):
            tier_by_pid[p.pid] = "3b"
            tier3b_pids.add(p.pid)
            if p.pgid > 1:
                tier3b_pgids.add(p.pgid)

    # Propagate Tier 3b lineage to uv wrapper parents and multiprocessing child pools
    for p in user_procs:
        if p.pid in tier_by_pid:
            continue
        is_mp_child = "multiprocessing." in p.args
        is_uv_wrapper = _exe_basename(p.comm).lower() == "uv"
        if (p.ppid in tier3b_pids and is_mp_child) or (
            p.pgid in tier3b_pgids and (is_mp_child or is_uv_wrapper)
        ):
            tier_by_pid[p.pid] = "3b"
            tier3b_pids.add(p.pid)
        elif p.ppid in protected_pids and is_mp_child:
            tier_by_pid[p.pid] = "protected"
            protected_pids.add(p.pid)

    result: list[ClassifiedProc] = []
    for p in user_procs:
        existing = tier_by_pid.get(p.pid)
        if existing is not None:
            result.append(ClassifiedProc(sample=p, tier=existing))
            continue
        if _is_ephemeral_worker(p):
            tier = "1" if p.ppid == 1 else "2"
            result.append(ClassifiedProc(sample=p, tier=tier))
        else:
            result.append(ClassifiedProc(sample=p, tier="unclassified"))
    return result


def _default_kill(pid: int, pgid: int, kill_pgid: bool) -> list[int]:
    if kill_pgid and pgid > 1:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(pgid, signal.SIGKILL)
        return [pid]
    if pid > 100:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.kill(pid, signal.SIGKILL)
        return [pid]
    return []


def _append_audit_record(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        if path.is_file() and path.stat().st_size >= AUDIT_ROTATE_BYTES:
            rotated = path.with_suffix(path.suffix + ".1")
            path.replace(rotated)
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line)


def _notify_macos(title: str, message: str) -> None:
    if sys.platform != "darwin":
        return
    safe_title = title.replace("\\", "\\\\").replace('"', '\\"')
    safe_msg = message.replace("\\", "\\\\").replace('"', '\\"')
    script = f'display notification "{safe_msg}" with title "{safe_title}"'
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )


def _compute_velocities(
    classified: Sequence[ClassifiedProc],
    state: GuardState,
    dt_poll: float,
) -> tuple[list[ClassifiedProc], dict[int, float], dict[int, float], set[int]]:
    pure_pgids: set[int] = set()
    by_pgid: dict[int, list[ClassifiedProc]] = {}
    for cp in classified:
        if cp.pgid > 1:
            by_pgid.setdefault(cp.pgid, []).append(cp)
    for pgid, members in by_pgid.items():
        if all(m.tier in {"1", "2"} for m in members):
            pure_pgids.add(pgid)

    enriched: list[ClassifiedProc] = []
    for cp in classified:
        if cp.tier not in {"1", "2", "3a", "3b"}:
            enriched.append(cp)
            continue
        if cp.pid in state.prev_pid_rss:
            vel = max(
                0.0, (cp.rss_mb - state.prev_pid_rss[cp.pid]) / max(0.05, dt_poll)
            )
        elif state.prev_poll_ts is not None or cp.sample.elapsed_secs <= 5.0:
            vel = compute_birth_velocity_mb_per_sec(
                cp.rss_mb, dt_poll, cp.sample.elapsed_secs
            )
        else:
            vel = 0.0
        enriched.append(
            ClassifiedProc(sample=cp.sample, tier=cp.tier, velocity_mb_per_sec=vel)
        )

    pgid_rss: dict[int, float] = {}
    pgid_vel: dict[int, float] = {}
    for pgid in pure_pgids:
        members = [c for c in enriched if c.pgid == pgid]
        total_rss = sum(m.rss_mb for m in members)
        pgid_rss[pgid] = total_rss
        if pgid in state.prev_pgid_rss:
            pgid_vel[pgid] = max(
                0.0, (total_rss - state.prev_pgid_rss[pgid]) / max(0.05, dt_poll)
            )
        elif (
            state.prev_poll_ts is not None
            or max(m.sample.elapsed_secs for m in members) <= 5.0
        ):
            max_elapsed = max(m.sample.elapsed_secs for m in members)
            pgid_vel[pgid] = compute_birth_velocity_mb_per_sec(
                total_rss, dt_poll, max_elapsed
            )
        else:
            pgid_vel[pgid] = 0.0

    return (enriched, pgid_rss, pgid_vel, pure_pgids)


def _select_rule_a_victim(
    procs: Sequence[ClassifiedProc],
    pgid_rss: dict[int, float],
    pgid_vel: dict[int, float],
    pure_pgids: set[int],
    state: GuardState,
    update_hysteresis: bool,
) -> tuple[ClassifiedProc, bool, str, int] | None:
    targetable = sorted(
        [p for p in procs if p.tier in {"1", "2", "3a", "3b"}],
        key=lambda x: x.rss_mb,
        reverse=True,
    )
    next_pid_ticks: dict[int, int] = {}
    next_pgid_ticks: dict[int, int] = {}

    # 1. Single-tick velocity early cut (Tier 1-2 per-PID or pure-worker PGID)
    for cp in targetable:
        if (
            cp.tier in {"1", "2"}
            and cp.rss_mb >= RULE_A_VEL_RSS_MB
            and cp.velocity_mb_per_sec >= RULE_A_VEL_MB_PER_SEC
        ):
            kill_group = cp.pgid in pure_pgids
            return (cp, kill_group, "rule_a_velocity_pid", 1)

    for pgid in sorted(pure_pgids, key=lambda g: pgid_rss.get(g, 0.0), reverse=True):
        if (
            pgid_rss.get(pgid, 0.0) >= RULE_A_PGID_VEL_RSS_MB
            and pgid_vel.get(pgid, 0.0) >= RULE_A_PGID_VEL_MB_PER_SEC
        ):
            lead = max(
                (p for p in targetable if p.pgid == pgid), key=lambda x: x.rss_mb
            )
            return (lead, True, "rule_a_velocity_pgid", 1)

    # 2. Absolute ceiling (1-tick >= 16 GB / 18 GB PGID; 2-tick > 12 GB / 14 GB PGID)
    # Tier 3a/3b processes are never in pure_pgids, so kill_group is strictly False.
    chosen: tuple[ClassifiedProc, bool, str, int] | None = None
    for cp in targetable:
        can_group = cp.pgid in pure_pgids and cp.tier in {"1", "2"}
        if cp.rss_mb >= RULE_A_IMMEDIATE_RSS_MB and chosen is None:
            chosen = (cp, can_group, "rule_a_immediate_pid", 1)
        elif cp.rss_mb > RULE_A_SUSTAINED_RSS_MB:
            ticks = state.pid_rule_a_ticks.get(cp.pid, 0) + (
                1 if update_hysteresis else 0
            )
            next_pid_ticks[cp.pid] = ticks
            if ticks >= 2 and chosen is None:
                chosen = (cp, can_group, "rule_a_sustained_pid", ticks)

    for pgid in sorted(pure_pgids, key=lambda g: pgid_rss.get(g, 0.0), reverse=True):
        g_rss = pgid_rss.get(pgid, 0.0)
        if g_rss >= RULE_A_PGID_IMMEDIATE_RSS_MB and chosen is None:
            lead = max(
                (p for p in targetable if p.pgid == pgid), key=lambda x: x.rss_mb
            )
            chosen = (lead, True, "rule_a_immediate_pgid", 1)
        elif g_rss > RULE_A_PGID_SUSTAINED_RSS_MB:
            ticks = state.pgid_rule_a_ticks.get(pgid, 0) + (
                1 if update_hysteresis else 0
            )
            next_pgid_ticks[pgid] = ticks
            if ticks >= 2 and chosen is None:
                lead = max(
                    (p for p in targetable if p.pgid == pgid), key=lambda x: x.rss_mb
                )
                chosen = (lead, True, "rule_a_sustained_pgid", ticks)

    if update_hysteresis:
        state.pid_rule_a_ticks = next_pid_ticks
        state.pgid_rule_a_ticks = next_pgid_ticks
    return chosen


def _select_rule_b_victim(
    procs: Sequence[ClassifiedProc],
    pure_pgids: set[int],
    tier3_floor_mb: float,
) -> tuple[ClassifiedProc, bool] | None:
    tier_thresholds: tuple[tuple[str, float], ...] = (
        ("1", TIER1_MIN_RSS_MB),
        ("2", TIER2_MIN_RSS_MB),
        ("3a", tier3_floor_mb),
        ("3b", tier3_floor_mb),
    )
    for tier_key, floor_mb in tier_thresholds:
        candidates = sorted(
            [p for p in procs if p.tier == tier_key and p.rss_mb >= floor_mb],
            key=lambda x: x.rss_mb,
            reverse=True,
        )
        if candidates:
            victim = candidates[0]
            return (victim, victim.pgid in pure_pgids and tier_key in {"1", "2"})
    return None


def _build_audit_record(
    *,
    event_kind: str,
    rule: str,
    victim: ClassifiedProc | None,
    killed_pids: list[int],
    pgid_rss_mb: float,
    sustained_ticks: int,
    poll_interval_secs: float,
    host: HostTelemetry,
    protected_rss_mb: float,
    tier3_rss_mb: float,
    all_procs: Sequence[ClassifiedProc],
    note: str = "",
) -> dict[str, Any]:
    top_candidates = [
        {
            "pid": p.pid,
            "comm": _exe_basename(p.sample.comm),
            "tier": p.tier,
            "rss_mb": round(p.rss_mb, 1),
            "rss_velocity_mb_per_sec": round(p.velocity_mb_per_sec, 1),
        }
        for p in sorted(
            [c for c in all_procs if c.tier in {"1", "2", "3a", "3b"}],
            key=lambda x: x.rss_mb,
            reverse=True,
        )[:5]
    ]
    return {
        "schema_version": AUDIT_SCHEMA_VERSION,
        "timestamp": dt.datetime.now(dt.UTC).astimezone().isoformat(),
        "event_kind": event_kind,
        "rule": rule,
        "victim_tier": victim.tier if victim else None,
        "poll_interval_secs": poll_interval_secs,
        "sustained_ticks": sustained_ticks,
        "rss_velocity_mb_per_sec": round(victim.velocity_mb_per_sec, 1)
        if victim
        else 0.0,
        "pgid_rss_mb": round(pgid_rss_mb, 1),
        "pid": victim.pid if victim else None,
        "ppid": victim.ppid if victim else None,
        "pgid": victim.pgid if victim else None,
        "killed_pids": killed_pids,
        "rss_mb": round(victim.rss_mb, 1) if victim else 0.0,
        "executable": victim.sample.comm if victim else None,
        "command": (victim.sample.args[:512] if victim else note[:512]),
        "host_snapshot": {
            "memorystatus_level": host.memorystatus_level,
            "reclaimable_ram_pct": host.reclaimable_ram_pct,
            "reclaimable_ram_gb": host.reclaimable_ram_gb,
            "protected_rss_gb": round(protected_rss_mb / 1024.0, 2),
            "tier3_rss_gb": round(tier3_rss_mb / 1024.0, 2),
            "compressor_gb": host.compressor_gb,
            "swap_used_gb": host.swap_used_gb,
            "swap_free_gb": host.swap_free_gb,
        },
        "top_candidates": top_candidates,
    }


def _emit_event(
    state: GuardState, record: dict[str, Any], title: str, msg: str
) -> None:
    if state.audit_log_path is not None:
        _append_audit_record(Path(state.audit_log_path), record)
    if state.enable_notifications:
        _notify_macos(title, msg)


def evaluate_tick(
    *,
    state: GuardState,
    now_ts: float,
    host: HostTelemetry,
    raw_procs: Sequence[ProcSample],
    current_uid: int | None = None,
    kill_fn: KillFn = _default_kill,
    micro_probe_fn: MicroProbeFn | None = _probe_pids_rss,
) -> TickResult:
    """Run one deterministic circuit-breaker tick across Rule A, micro-probe, and Rule B."""
    dt_poll = (
        max(0.05, now_ts - state.prev_poll_ts)
        if state.prev_poll_ts is not None
        else state.current_interval_secs
    )
    base_classified = classify_processes(raw_procs, current_uid=current_uid)
    procs, pgid_rss, pgid_vel, pure_pgids = _compute_velocities(
        base_classified, state, dt_poll
    )

    protected_rss_mb = sum(p.rss_mb for p in procs if p.tier == "protected")
    tier3_rss_mb = sum(p.rss_mb for p in procs if p.tier in {"3a", "3b"})

    rule_a_hit = _select_rule_a_victim(
        procs, pgid_rss, pgid_vel, pure_pgids, state, update_hysteresis=True
    )

    # In-tick 0.25s micro-probe when an idle (>=1.0s) poll wakes into the mid-alert surge band
    if (
        rule_a_hit is None
        and state.current_interval_secs >= 1.0
        and micro_probe_fn is not None
    ):
        mid_pids = [
            p.pid
            for p in procs
            if p.tier in {"1", "2"}
            and (
                MID_ALERT_PID_RSS_MB <= p.rss_mb < RULE_A_VEL_RSS_MB
                or (
                    p.pgid in pure_pgids
                    and MID_ALERT_PGID_RSS_MB
                    <= pgid_rss.get(p.pgid, 0.0)
                    < RULE_A_PGID_VEL_RSS_MB
                )
            )
        ]
        if mid_pids:
            if micro_probe_fn is _probe_pids_rss:
                time.sleep(MICRO_PROBE_DT_SECS)
            probed_samples = list(micro_probe_fn(mid_pids))
            if probed_samples:
                probe_by_pid = {s.pid: s for s in probed_samples}
                prev_mid_rss = {p.pid: p.rss_mb for p in procs}
                merged_procs: list[ClassifiedProc] = []
                for cp in procs:
                    ps = probe_by_pid.get(cp.pid)
                    if ps is not None:
                        inst_vel = max(
                            0.0,
                            (ps.rss_mb - prev_mid_rss[cp.pid]) / MICRO_PROBE_DT_SECS,
                        )
                        merged_procs.append(
                            ClassifiedProc(
                                sample=ProcSample(
                                    pid=ps.pid,
                                    ppid=cp.ppid,
                                    pgid=ps.pgid,
                                    uid=cp.sample.uid,
                                    rss_mb=ps.rss_mb,
                                    elapsed_secs=ps.elapsed_secs,
                                    comm=cp.sample.comm,
                                    args=cp.sample.args,
                                ),
                                tier=cp.tier,
                                velocity_mb_per_sec=inst_vel,
                            )
                        )
                    else:
                        merged_procs.append(cp)
                procs = merged_procs
                for pgid in pure_pgids:
                    old_g = pgid_rss.get(pgid, 0.0)
                    new_g = sum(m.rss_mb for m in procs if m.pgid == pgid)
                    pgid_rss[pgid] = new_g
                    pgid_vel[pgid] = max(0.0, (new_g - old_g) / MICRO_PROBE_DT_SECS)
                rule_a_hit = _select_rule_a_victim(
                    procs,
                    pgid_rss,
                    pgid_vel,
                    pure_pgids,
                    state,
                    update_hysteresis=False,
                )

    high_alert = (
        host.memorystatus_level <= 25
        or any(
            p.tier in {"1", "2", "3a", "3b"}
            and (
                p.rss_mb >= MID_ALERT_PID_RSS_MB
                or p.velocity_mb_per_sec >= HIGH_ALERT_VEL_MB_PER_SEC
            )
            for p in procs
        )
        or any(r >= MID_ALERT_PGID_RSS_MB for r in pgid_rss.values())
    )
    if high_alert or rule_a_hit is not None:
        state.current_interval_secs = 0.5
        state.calm_streak = 0
    else:
        state.calm_streak += 1
        if state.calm_streak >= CALM_TICKS_TO_IDLE:
            state.current_interval_secs = state.base_interval_secs

    state.prev_poll_ts = now_ts
    state.prev_pid_rss = {
        p.pid: p.rss_mb for p in procs if p.tier in {"1", "2", "3a", "3b"}
    }
    state.prev_pgid_rss = dict(pgid_rss)

    if rule_a_hit is not None:
        victim, kill_group, rule_tag, ticks = rule_a_hit
        killed = kill_fn(victim.pid, victim.pgid, kill_group)
        state.prev_pid_rss.pop(victim.pid, None)
        rec = _build_audit_record(
            event_kind="kill_rule_a",
            rule=rule_tag,
            victim=victim,
            killed_pids=killed,
            pgid_rss_mb=pgid_rss.get(victim.pgid, victim.rss_mb),
            sustained_ticks=ticks,
            poll_interval_secs=state.current_interval_secs,
            host=host,
            protected_rss_mb=protected_rss_mb,
            tier3_rss_mb=tier3_rss_mb,
            all_procs=procs,
        )
        _emit_event(
            state,
            rec,
            "D3Nexus OOM Guard (Rule A)",
            f"Stopped {_exe_basename(victim.sample.comm)} (PID {victim.pid}, {victim.rss_mb / 1024:.1f} GB, {victim.velocity_mb_per_sec:.0f} MB/s)",
        )
        return TickResult(
            event_kind="kill_rule_a",
            rule=rule_tag,
            victim_tier=victim.tier,
            killed_pids=killed,
            next_poll_interval_secs=state.current_interval_secs,
            protected_rss_mb=protected_rss_mb,
            tier3_rss_mb=tier3_rss_mb,
        )

    # Rule B evaluation. Low disk kills only under current memory pressure: macOS keeps
    # swap allocated long after pressure ends, so swap_used_gb is never a kill condition.
    mem_pressure = (
        host.memorystatus_level <= RULE_B_PRESSURE_MEM_LEVEL
        or host.reclaimable_ram_pct < RULE_B_PRESSURE_RECLAIMABLE_PCT
    )
    crit_rule_b = host.memorystatus_level <= RULE_B_CRIT_MEM_LEVEL or (
        host.swap_free_gb < RULE_B_CRIT_DISK_FREE_GB and mem_pressure
    )
    warn_rule_b = (
        host.memorystatus_level <= RULE_B_WARN_MEM_LEVEL
        or host.reclaimable_ram_pct < RULE_B_WARN_RECLAIMABLE_PCT
        or (host.swap_free_gb < RULE_B_WARN_DISK_FREE_GB and mem_pressure)
    )

    if host.swap_free_gb < LOW_DISK_NOTICE_FREE_GB and not (crit_rule_b or warn_rule_b):
        state.rule_b_ticks = 0
        if now_ts - state.last_low_disk_warn_ts >= WARNING_COOLDOWN_SECS:
            state.last_low_disk_warn_ts = now_ts
            rec = _build_audit_record(
                event_kind="low_disk_warning",
                rule="static_low_disk_no_swap",
                victim=None,
                killed_pids=[],
                pgid_rss_mb=0.0,
                sustained_ticks=1,
                poll_interval_secs=state.current_interval_secs,
                host=host,
                protected_rss_mb=protected_rss_mb,
                tier3_rss_mb=tier3_rss_mb,
                all_procs=procs,
                note=f"Low free disk ({host.swap_free_gb:.1f} GB) with {host.swap_used_gb:.1f} GB swap in use; no processes killed.",
            )
            _emit_event(
                state,
                rec,
                "D3Nexus Disk Headroom Notice",
                f"VM volume free space is {host.swap_free_gb:.1f} GB ({host.swap_used_gb:.1f} GB swap in use; 0 kills).",
            )
            return TickResult(
                event_kind="low_disk_warning",
                rule="static_low_disk_no_swap",
                victim_tier=None,
                killed_pids=[],
                next_poll_interval_secs=state.current_interval_secs,
                protected_rss_mb=protected_rss_mb,
                tier3_rss_mb=tier3_rss_mb,
            )
        return TickResult(
            None,
            None,
            None,
            [],
            state.current_interval_secs,
            protected_rss_mb,
            tier3_rss_mb,
        )

    if not (crit_rule_b or warn_rule_b):
        state.rule_b_ticks = 0
        return TickResult(
            None,
            None,
            None,
            [],
            state.current_interval_secs,
            protected_rss_mb,
            tier3_rss_mb,
        )

    state.rule_b_ticks += 1
    state.current_interval_secs = 0.5
    if not crit_rule_b and state.rule_b_ticks < 2:
        return TickResult(
            None,
            None,
            None,
            [],
            state.current_interval_secs,
            protected_rss_mb,
            tier3_rss_mb,
        )

    budget_exceeded = (protected_rss_mb + tier3_rss_mb) > NON_EPHEMERAL_BUDGET_MB
    tier3_floor = (
        TIER3_STEPDOWN_MIN_RSS_MB
        if (budget_exceeded or host.memorystatus_level <= 6)
        else TIER3_NORMAL_MIN_RSS_MB
    )
    rb_choice = _select_rule_b_victim(procs, pure_pgids, tier3_floor)
    if rb_choice is not None:
        victim, kill_group = rb_choice
        rule_name = "rule_b_critical" if crit_rule_b else "rule_b_sustained"
        killed = kill_fn(victim.pid, victim.pgid, kill_group)
        state.prev_pid_rss.pop(victim.pid, None)
        rec = _build_audit_record(
            event_kind="kill_rule_b",
            rule=rule_name,
            victim=victim,
            killed_pids=killed,
            pgid_rss_mb=pgid_rss.get(victim.pgid, victim.rss_mb),
            sustained_ticks=state.rule_b_ticks,
            poll_interval_secs=state.current_interval_secs,
            host=host,
            protected_rss_mb=protected_rss_mb,
            tier3_rss_mb=tier3_rss_mb,
            all_procs=procs,
        )
        _emit_event(
            state,
            rec,
            "D3Nexus OOM Guard (Rule B Emergency)",
            f"Shed Tier {victim.tier} {_exe_basename(victim.sample.comm)} (PID {victim.pid}, {victim.rss_mb / 1024:.1f} GB); mem level {host.memorystatus_level}%",
        )
        return TickResult(
            event_kind="kill_rule_b",
            rule=rule_name,
            victim_tier=victim.tier,
            killed_pids=killed,
            next_poll_interval_secs=state.current_interval_secs,
            protected_rss_mb=protected_rss_mb,
            tier3_rss_mb=tier3_rss_mb,
        )

    if protected_rss_mb > PROTECTED_PINCH_WARN_MB and (
        now_ts - state.last_pinch_warn_ts >= WARNING_COOLDOWN_SECS
    ):
        state.last_pinch_warn_ts = now_ts
        top_prot = sorted(
            [p for p in procs if p.tier == "protected"],
            key=lambda x: x.rss_mb,
            reverse=True,
        )[:3]
        summary = ", ".join(
            f"{_exe_basename(p.sample.comm)}({p.rss_mb / 1024:.1f}GB)" for p in top_prot
        )
        rec = _build_audit_record(
            event_kind="protected_footprint_pinch",
            rule="protected_deny_kill_preserved",
            victim=None,
            killed_pids=[],
            pgid_rss_mb=0.0,
            sustained_ticks=state.rule_b_ticks,
            poll_interval_secs=state.current_interval_secs,
            host=host,
            protected_rss_mb=protected_rss_mb,
            tier3_rss_mb=tier3_rss_mb,
            all_procs=procs,
            note=f"Protected footprint {protected_rss_mb / 1024:.1f} GB > 48 GB; top consumers: {summary}",
        )
        _emit_event(
            state,
            rec,
            "D3Nexus Protected Memory Pinch",
            f"Protected apps hold {protected_rss_mb / 1024:.1f} GB ({summary}); 0 killed.",
        )
        return TickResult(
            event_kind="protected_footprint_pinch",
            rule="protected_deny_kill_preserved",
            victim_tier=None,
            killed_pids=[],
            next_poll_interval_secs=state.current_interval_secs,
            protected_rss_mb=protected_rss_mb,
            tier3_rss_mb=tier3_rss_mb,
        )

    return TickResult(
        None,
        None,
        None,
        [],
        state.current_interval_secs,
        protected_rss_mb,
        tier3_rss_mb,
    )


def _default_audit_log(home_dir: Path) -> Path:
    return home_dir / "Library/Logs/d3nexus-oom-guard.jsonl"


def _cmd_check_once(as_json: bool) -> int:
    host = collect_host_telemetry()
    samples = collect_process_samples()
    classified = classify_processes(samples)
    state = GuardState(audit_log_path=None, enable_notifications=False)
    dry_res = evaluate_tick(
        state=state,
        now_ts=time.monotonic(),
        host=host,
        raw_procs=samples,
        kill_fn=lambda _pid, _pgid, _grp: [],
        micro_probe_fn=None,
    )
    counts: dict[str, int] = {}
    rss_by_tier_mb: dict[str, float] = {}
    for cp in classified:
        counts[cp.tier] = counts.get(cp.tier, 0) + 1
        rss_by_tier_mb[cp.tier] = round(rss_by_tier_mb.get(cp.tier, 0.0) + cp.rss_mb, 1)

    top_targetable = [
        {
            "pid": p.pid,
            "ppid": p.ppid,
            "pgid": p.pgid,
            "tier": p.tier,
            "rss_mb": round(p.rss_mb, 1),
            "comm": _exe_basename(p.sample.comm),
        }
        for p in sorted(
            [c for c in classified if c.tier in {"1", "2", "3a", "3b"}],
            key=lambda x: x.rss_mb,
            reverse=True,
        )[:8]
    ]
    payload = {
        "status": "OK",
        "platform": sys.platform,
        "host_snapshot": {
            "memorystatus_level": host.memorystatus_level,
            "reclaimable_ram_pct": host.reclaimable_ram_pct,
            "reclaimable_ram_gb": host.reclaimable_ram_gb,
            "compressor_gb": host.compressor_gb,
            "swap_used_gb": host.swap_used_gb,
            "swap_free_gb": host.swap_free_gb,
            "protected_rss_gb": round(dry_res.protected_rss_mb / 1024.0, 2),
            "tier3_rss_gb": round(dry_res.tier3_rss_mb / 1024.0, 2),
        },
        "counts": counts,
        "rss_by_tier_mb": rss_by_tier_mb,
        "dry_run_event": dry_res.event_kind,
        "top_targetable": top_targetable,
    }
    if as_json:
        sys.stdout.write(json.dumps(payload, indent=2) + "\n")
    else:
        hs = payload["host_snapshot"]
        assert isinstance(hs, dict)
        sys.stdout.write(
            f"D3Nexus OOM Guard check-once: memorystatus={hs['memorystatus_level']}%, "
            f"reclaimable={hs['reclaimable_ram_pct']}% ({hs['reclaimable_ram_gb']} GB), "
            f"swap_used={hs['swap_used_gb']} GB, swap_free={hs['swap_free_gb']} GB, "
            f"protected={hs['protected_rss_gb']} GB, tier3={hs['tier3_rss_gb']} GB, "
            f"dry_run_event={dry_res.event_kind}\n"
        )
    return 0


def _cmd_daemon(
    interval_secs: float,
    max_ticks: int | None,
    audit_log: Path,
    dry_run: bool,
) -> int:
    if sys.platform != "darwin" and max_ticks is None:
        sys.stderr.write(
            "macos_oom_guard daemon is supported only on macOS (darwin).\n"
        )
        return 0
    state = GuardState(
        audit_log_path=audit_log,
        base_interval_secs=max(0.5, interval_secs),
        current_interval_secs=max(0.5, interval_secs),
        enable_notifications=not dry_run,
    )
    host0 = collect_host_telemetry()
    _append_audit_record(
        audit_log,
        _build_audit_record(
            event_kind="daemon_start",
            rule="startup",
            victim=None,
            killed_pids=[],
            pgid_rss_mb=0.0,
            sustained_ticks=0,
            poll_interval_secs=state.current_interval_secs,
            host=host0,
            protected_rss_mb=0.0,
            tier3_rss_mb=0.0,
            all_procs=[],
            note=f"macos_oom_guard daemon started (dry_run={dry_run})",
        ),
    )
    kill_cb: KillFn = (lambda _pid, _pgid, _grp: []) if dry_run else _default_kill
    ticks = 0
    while True:
        res = evaluate_tick(
            state=state,
            now_ts=time.monotonic(),
            host=collect_host_telemetry(),
            raw_procs=collect_process_samples(),
            kill_fn=kill_cb,
        )
        ticks += 1
        if max_ticks is not None and ticks >= max_ticks:
            return 0
        time.sleep(res.next_poll_interval_secs)


def _paths_for_home(home_dir: Path) -> tuple[Path, Path, Path, Path, Path]:
    share_dir = home_dir / ".local/share/d3nexus"
    staged_py = share_dir / "macos_oom_guard.py"
    staged_ps = share_dir / "_process_safety.py"
    staged_sha = share_dir / "macos_oom_guard.sha256"
    plist_path = home_dir / "Library/LaunchAgents" / f"{LAUNCH_AGENT_LABEL}.plist"
    log_path = _default_audit_log(home_dir)
    return (staged_py, staged_ps, staged_sha, plist_path, log_path)


_EPHEMERAL_PYTHON_DIR_PARTS: frozenset[str] = frozenset(
    {".worktrees", "worktrees", ".venv", "venv"}
)
_HOST_PYTHON3_FALLBACKS: tuple[str, ...] = (
    "/opt/homebrew/bin/python3",
    "/usr/local/bin/python3",
    "/usr/bin/python3",
)


def _is_ephemeral_python_path(candidate: Path) -> bool:
    if any(part in _EPHEMERAL_PYTHON_DIR_PARTS for part in candidate.parts):
        return True
    with contextlib.suppress(OSError):
        return any(
            part in _EPHEMERAL_PYTHON_DIR_PARTS for part in candidate.resolve().parts
        )
    return False


def _resolve_launch_agent_python(path_env: str | None = None) -> str:
    raw_path = os.environ.get("PATH", "") if path_env is None else path_env
    path_candidates = [
        os.path.join(entry, "python3") for entry in raw_path.split(os.pathsep) if entry
    ]
    base_exec = str(getattr(sys, "_base_executable", "") or "")
    resolved_exec = str(Path(sys.executable).resolve())
    for raw in (*path_candidates, *_HOST_PYTHON3_FALLBACKS, base_exec, resolved_exec):
        if not raw:
            continue
        cand = Path(os.path.abspath(raw))
        if (
            not _is_ephemeral_python_path(cand)
            and cand.is_file()
            and os.access(cand, os.X_OK)
        ):
            return str(cand)
    return "/usr/bin/python3"


def _cmd_install(home_dir: Path, skip_launchctl: bool) -> int:
    if sys.platform != "darwin" and not skip_launchctl:
        sys.stderr.write("LaunchAgent installation requires macOS (darwin).\n")
        return 1
    src = Path(__file__).resolve()
    ps_src = src.parent / "_process_safety.py"
    staged_py, staged_ps, staged_sha, plist_path, log_path = _paths_for_home(home_dir)
    staged_py.parent.mkdir(parents=True, exist_ok=True)
    plist_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    shutil.copyfile(src, staged_py)
    staged_py.chmod(0o755)
    if ps_src.is_file():
        shutil.copyfile(ps_src, staged_ps)
        staged_ps.chmod(0o644)
    digest = hashlib.sha256(staged_py.read_bytes()).hexdigest()
    staged_sha.write_text(f"{digest}  {staged_py.name}\n", encoding="utf-8")

    python_bin = _resolve_launch_agent_python()
    plist_obj: dict[str, Any] = {
        "Label": LAUNCH_AGENT_LABEL,
        "ProgramArguments": [
            python_bin,
            str(staged_py),
            "daemon",
            "--interval-secs",
            "2.0",
            "--audit-log",
            str(log_path),
        ],
        "RunAtLoad": True,
        "KeepAlive": True,
        "ProcessType": "Background",
        "Nice": -5,
        "StandardErrorPath": str(home_dir / "Library/Logs/d3nexus-oom-guard.err.log"),
        "StandardOutPath": str(home_dir / "Library/Logs/d3nexus-oom-guard.out.log"),
    }
    plist_path.write_bytes(plistlib.dumps(plist_obj))

    if not skip_launchctl:
        domain = f"gui/{os.getuid()}"
        subprocess.run(
            ["launchctl", "bootout", f"{domain}/{LAUNCH_AGENT_LABEL}"],
            capture_output=True,
            check=False,
        )
        boot = subprocess.run(
            ["launchctl", "bootstrap", domain, str(plist_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if boot.returncode != 0:
            sys.stderr.write(f"launchctl bootstrap failed: {boot.stderr.strip()}\n")
            return 1
    sys.stdout.write(f"Installed {LAUNCH_AGENT_LABEL} -> {plist_path}\n")
    return 0


def _cmd_uninstall(home_dir: Path, skip_launchctl: bool) -> int:
    _staged_py, _staged_ps, _staged_sha, plist_path, _log_path = _paths_for_home(
        home_dir
    )
    if not skip_launchctl and sys.platform == "darwin":
        domain = f"gui/{os.getuid()}"
        subprocess.run(
            ["launchctl", "bootout", f"{domain}/{LAUNCH_AGENT_LABEL}"],
            capture_output=True,
            check=False,
        )
    with contextlib.suppress(OSError):
        plist_path.unlink()
    sys.stdout.write(f"Uninstalled {LAUNCH_AGENT_LABEL}\n")
    return 0


def _cmd_status(home_dir: Path, as_json: bool) -> int:
    staged_py, staged_ps, staged_sha, plist_path, log_path = _paths_for_home(home_dir)
    recent_events: list[dict[str, Any]] = []
    if log_path.is_file():
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-5:]
        for ln in lines:
            with contextlib.suppress(ValueError):
                recent_events.append(json.loads(ln))
    loaded = False
    if sys.platform == "darwin":
        chk = subprocess.run(
            ["launchctl", "print", f"gui/{os.getuid()}/{LAUNCH_AGENT_LABEL}"],
            capture_output=True,
            check=False,
        )
        loaded = chk.returncode == 0
    payload = {
        "label": LAUNCH_AGENT_LABEL,
        "plist_installed": plist_path.is_file(),
        "staged_binary_exists": staged_py.is_file(),
        "staged_process_safety_exists": staged_ps.is_file(),
        "sha256_file_exists": staged_sha.is_file(),
        "launchctl_loaded": loaded,
        "audit_log_path": str(log_path),
        "recent_events": recent_events,
    }
    if as_json:
        sys.stdout.write(json.dumps(payload, indent=2) + "\n")
    else:
        sys.stdout.write(
            f"{LAUNCH_AGENT_LABEL}: plist_installed={payload['plist_installed']}, "
            f"launchctl_loaded={loaded}, recent_events={len(recent_events)}\n"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="macos_oom_guard.py")
    sub = parser.add_subparsers(dest="subcmd", required=True)

    p_chk = sub.add_parser("check-once")
    p_chk.add_argument("--json", dest="as_json", action="store_true")

    p_dmn = sub.add_parser("daemon")
    p_dmn.add_argument("--interval-secs", type=float, default=2.0)
    p_dmn.add_argument("--max-ticks", type=int, default=None)
    p_dmn.add_argument("--audit-log", default=None)
    p_dmn.add_argument("--dry-run", action="store_true")

    p_ins = sub.add_parser("install")
    p_ins.add_argument("--home-dir", default=None)
    p_ins.add_argument("--skip-launchctl", action="store_true")

    p_uni = sub.add_parser("uninstall")
    p_uni.add_argument("--home-dir", default=None)
    p_uni.add_argument("--skip-launchctl", action="store_true")

    p_sts = sub.add_parser("status")
    p_sts.add_argument("--home-dir", default=None)
    p_sts.add_argument("--json", dest="as_json", action="store_true")
    return parser


def _default_home_dir() -> Path:
    with contextlib.suppress(KeyError, OSError):
        return Path(pwd.getpwuid(os.getuid()).pw_dir).resolve()
    return Path.home().resolve()


def main(argv: Sequence[str] | None = None) -> int:
    ns = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    if ns.subcmd == "check-once":
        return _cmd_check_once(bool(ns.as_json))
    home = (
        Path(ns.home_dir).resolve()
        if getattr(ns, "home_dir", None)
        else _default_home_dir()
    )
    if ns.subcmd == "daemon":
        log_p = (
            Path(ns.audit_log).resolve() if ns.audit_log else _default_audit_log(home)
        )
        return _cmd_daemon(
            float(ns.interval_secs),
            int(ns.max_ticks) if ns.max_ticks is not None else None,
            log_p,
            bool(ns.dry_run),
        )
    if ns.subcmd == "install":
        return _cmd_install(home, bool(ns.skip_launchctl))
    if ns.subcmd == "uninstall":
        return _cmd_uninstall(home, bool(ns.skip_launchctl))
    if ns.subcmd == "status":
        return _cmd_status(home, bool(ns.as_json))
    return 1


if __name__ == "__main__":
    sys.exit(main())
