#!/usr/bin/env python3
"""Cross-stack process-group (PGID) sandbox and host-wide flock concurrency governor.

Enforces three workstation safety invariants across `raw`, `node`, `playwright`,
`pytest`, `flutter`, `xcodebuild`, and `gradle` profiles:
  1. Pre-flight macOS XNU `kern.memorystatus_level` + non-swap reclaimable RAM
     (`Pages free + Pages speculative + File-backed pages`, never counting dirty
     `Pages inactive`) and low-disk `/System/Volumes/VM` gate under current memory
     pressure (Exit 75).
  2. Host-wide 8-slot `fcntl.flock` pool (`/tmp/d3nexus-test-slots-<uid>/`) with
     `D3N_SAFE_RUNNER_HELD_DIR` re-entrancy protection and non-destructive symlink
     bridging for `/tmp/d3nexus-node-test-slots-<uid>`.
  3. Isolated POSIX session (`start_new_session=True`), adaptive `0.5s -> 0.2s`
     `PGID` RSS polling, `SIGINT`/`SIGTERM`/`SIGHUP` forwarding, byte-clean `stdout`
     (all diagnostics on `stderr`), and unconditional `finally: os.killpg(SIGKILL)`.

Note on `--profile gradle`: `./gradlew` connects to or spawns a detached
`GradleDaemon` / `KotlinCompileDaemon` outside the client's `PGID`. This runner
governs the `./gradlew` client CLI, `--max-workers`, and cross-worktree `flock`
slots, while detached daemon JVM heap and idle lifetime are governed by
`gradle.properties` (`-Xmx4g`, `org.gradle.workers.max=4`, `idletimeout`) and
centralized Layer 4 `scripts/macos_oom_guard.py` (Tier 3b).
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

EX_TEMPFAIL = 75
EX_BLOCKED = 2
TOTAL_GLOBAL_SLOTS = 8
HARD_MAX_CONCURRENCY = 6
# Rule B memory-pressure limits of scripts/macos_oom_guard.py.
PRESSURE_MEM_LEVEL = 25
PRESSURE_RECLAIMABLE_PCT = 15.0
VALID_PROFILES: tuple[str, ...] = (
    "raw",
    "node",
    "playwright",
    "pytest",
    "flutter",
    "xcodebuild",
    "gradle",
)
PURE_JS_EXTS: frozenset[str] = frozenset({".js", ".mjs", ".cjs"})
NODE_FLAGS_WITH_ARG: frozenset[str] = frozenset(
    {
        "--test-concurrency",
        "--test-timeout",
        "--test-reporter",
        "--test-reporter-destination",
        "--test-name-pattern",
        "--test-skip-pattern",
        "--test-coverage-include",
        "--test-coverage-exclude",
        "--import",
        "-r",
        "-C",
        "--conditions",
    }
)


@dataclass(frozen=True)
class HostMetrics:
    memorystatus_level: int
    reclaimable_ram_pct: float
    swap_used_gb: float
    swap_free_gb: float


@dataclass(frozen=True)
class RunnerConfig:
    profile: str
    cwd: Path
    node_bin: str
    no_strip_types: bool
    max_concurrency: int
    explicit_slots: int | None
    test_timeout_ms: int
    wall_timeout_secs: float
    max_pgid_rss_mb: int
    remainder: tuple[str, ...]


def _eprint(msg: str) -> None:
    sys.stderr.write(f"[safe_command_runner] {msg}\n")
    sys.stderr.flush()


def _trace(msg: str) -> None:
    if os.environ.get("D3N_TRACE_SAFE_RUNNER", "").strip() == "1":
        _eprint(msg)


def _sysctl_str(oid: str) -> str | None:
    proc = subprocess.run(
        ["sysctl", "-n", oid], capture_output=True, text=True, check=False
    )
    return proc.stdout.strip() if proc.returncode == 0 else None


def _parse_darwin_reclaimable_pct(memsize_bytes: int) -> float:
    if memsize_bytes <= 0:
        return 100.0
    proc = subprocess.run(["vm_stat"], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return 100.0
    out = proc.stdout
    ps_match = re.search(r"page size of (\d+) bytes", out)
    page_size = int(ps_match.group(1)) if ps_match else 16384
    counts: dict[str, int] = {}
    for key in ("Pages free", "Pages speculative", "File-backed pages"):
        m = re.search(rf"^{re.escape(key)}:\s+(\d+)", out, re.MULTILINE)
        counts[key] = int(m.group(1)) if m else 0
    reclaimable_bytes = sum(counts.values()) * page_size
    return min(100.0, (reclaimable_bytes / float(memsize_bytes)) * 100.0)


def _parse_darwin_swap_used_gb() -> float:
    raw = _sysctl_str("vm.swapusage") or ""
    m = re.search(r"used\s*=\s*([0-9.]+)\s*([KMGTP]?)", raw, re.IGNORECASE)
    if not m:
        return 0.0
    val = float(m.group(1))
    unit = m.group(2).upper()
    scale = {
        "K": 1 / (1024**2),
        "M": 1 / 1024.0,
        "G": 1.0,
        "T": 1024.0,
    }.get(unit, 1 / 1024.0)
    return val * scale


def _statvfs_free_gb(candidates: Sequence[str]) -> float:
    for path in candidates:
        with contextlib.suppress(OSError):
            st = os.statvfs(path)
            return (st.f_bavail * st.f_frsize) / float(1024**3)
    return 100.0


def _collect_darwin_metrics() -> HostMetrics:
    lvl_raw = _sysctl_str("kern.memorystatus_level")
    memsize_raw = _sysctl_str("hw.memsize")
    memsize = int(memsize_raw) if memsize_raw and memsize_raw.isdigit() else 0
    reclaim_pct = _parse_darwin_reclaimable_pct(memsize)
    level = (
        int(lvl_raw)
        if lvl_raw and lvl_raw.lstrip("-").isdigit()
        else round(reclaim_pct)
    )
    swap_used = _parse_darwin_swap_used_gb()
    swap_free = _statvfs_free_gb(("/System/Volumes/VM", "/"))
    return HostMetrics(
        memorystatus_level=max(0, min(100, level)),
        reclaimable_ram_pct=reclaim_pct,
        swap_used_gb=swap_used,
        swap_free_gb=swap_free,
    )


def _collect_linux_metrics() -> HostMetrics:
    mem_total = 0
    mem_avail = 0
    swap_total = 0
    swap_free = 0
    with contextlib.suppress(OSError):
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) < 2 or not parts[1].isdigit():
                continue
            key, val = parts[0].rstrip(":"), int(parts[1])
            if key == "MemTotal":
                mem_total = val
            elif key == "MemAvailable":
                mem_avail = val
            elif key == "SwapTotal":
                swap_total = val
            elif key == "SwapFree":
                swap_free = val
    pct = (mem_avail / float(mem_total) * 100.0) if mem_total > 0 else 100.0
    swap_used_gb = max(0, swap_total - swap_free) / float(1024**2)
    disk_free_gb = _statvfs_free_gb(("/tmp", "/"))
    return HostMetrics(
        memorystatus_level=round(pct),
        reclaimable_ram_pct=pct,
        swap_used_gb=swap_used_gb,
        swap_free_gb=disk_free_gb,
    )


def read_host_metrics() -> HostMetrics:
    sim_raw = os.environ.get("D3N_SIMULATE_HOST_METRICS", "").strip()
    if sim_raw:
        data = json.loads(sim_raw)
        return HostMetrics(
            memorystatus_level=int(data.get("memorystatus_level", 80)),
            reclaimable_ram_pct=float(data.get("reclaimable_ram_pct", 80.0)),
            swap_used_gb=float(data.get("swap_used_gb", 0.0)),
            swap_free_gb=float(data.get("swap_free_gb", 50.0)),
        )
    if sys.platform == "darwin":
        return _collect_darwin_metrics()
    if sys.platform.startswith("linux"):
        return _collect_linux_metrics()
    return HostMetrics(80, 80.0, 0.0, 50.0)


def check_preflight_gate(metrics: HostMetrics) -> str | None:
    min_mem_pct = float(os.environ.get("D3N_MIN_FREE_MEM_PCT", "10.0"))
    min_swap_gb = float(os.environ.get("D3N_MIN_SWAP_FREE_GB", "10.0"))
    if (
        metrics.memorystatus_level < min_mem_pct
        or metrics.reclaimable_ram_pct < min_mem_pct
    ):
        return (
            f"Pre-flight memory gate tripped: memorystatus_level={metrics.memorystatus_level}%, "
            f"reclaimable_ram={metrics.reclaimable_ram_pct:.1f}% (< {min_mem_pct:.1f}%)."
        )
    # Swap in use is reported but never blocks: macOS keeps it long after pressure ends.
    mem_pressure = (
        metrics.memorystatus_level <= PRESSURE_MEM_LEVEL
        or metrics.reclaimable_ram_pct < PRESSURE_RECLAIMABLE_PCT
    )
    if metrics.swap_free_gb < min_swap_gb and mem_pressure:
        return (
            f"Pre-flight low-disk gate tripped: swap_free={metrics.swap_free_gb:.1f} GB "
            f"(< {min_swap_gb:.1f} GB) under memory pressure "
            f"(memorystatus_level={metrics.memorystatus_level}%, "
            f"reclaimable_ram={metrics.reclaimable_ram_pct:.1f}%, "
            f"swap_used={metrics.swap_used_gb:.1f} GB)."
        )
    return None


def ensure_legacy_slot_symlink(canonical_dir: Path, legacy_path: Path) -> None:
    """Create legacy node slot symlink ONLY if absent; never delete an existing dir."""
    canonical_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.path.lexists(legacy_path):
        return
    with contextlib.suppress(OSError):
        os.symlink(canonical_dir, legacy_path)


def _resolve_slot_dir() -> Path:
    override = os.environ.get("D3N_TEST_SLOT_DIR", "").strip()
    if override:
        slot_dir = Path(override)
        slot_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        return slot_dir
    uid = os.getuid()
    canonical = Path(f"/tmp/d3nexus-test-slots-{uid}")
    legacy = Path(f"/tmp/d3nexus-node-test-slots-{uid}")
    ensure_legacy_slot_symlink(canonical, legacy)
    return canonical


def _is_reentrant_slot_dir(slot_dir: Path) -> bool:
    held = os.environ.get("D3N_SAFE_RUNNER_HELD_DIR", "").strip()
    if not held:
        return False
    with contextlib.suppress(OSError):
        return Path(held).resolve() == slot_dir.resolve()
    return False


def _try_acquire_slots(slot_dir: Path, desired: int) -> list[TextIO | None]:
    leased: list[TextIO | None] = []
    for idx in range(TOTAL_GLOBAL_SLOTS):
        if len(leased) >= desired:
            break
        lock_path = slot_dir / f"slot_{idx}.lock"
        fh = lock_path.open("a+", encoding="utf-8")
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            leased.append(fh)
        except OSError:
            fh.close()
    return leased


def acquire_slot_leases(desired: int) -> tuple[Path, list[TextIO | None]]:
    slot_dir = _resolve_slot_dir()
    if _is_reentrant_slot_dir(slot_dir):
        return (slot_dir, [None])
    leased = _try_acquire_slots(slot_dir, desired)
    if leased:
        return (slot_dir, leased)
    wait_secs = float(os.environ.get("D3N_SLOT_WAIT_TIMEOUT_SECS", "60.0"))
    deadline = time.monotonic() + wait_secs
    while time.monotonic() < deadline:
        time.sleep(0.2)
        leased = _try_acquire_slots(slot_dir, 1)
        if leased:
            return (slot_dir, leased)
    return (slot_dir, [])


def release_slot_leases(leased: Sequence[TextIO | None]) -> None:
    for fh in leased:
        if fh is None:
            continue
        with contextlib.suppress(OSError):
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        with contextlib.suppress(OSError):
            fh.close()


def _extract_node_test_targets(tokens: Sequence[str], cwd: Path) -> list[str]:
    targets: list[str] = []
    skip_next = False
    start_idx = 1 if (tokens and Path(tokens[0]).name == "node") else 0
    for tok in tokens[start_idx:]:
        if skip_next:
            skip_next = False
            continue
        if tok in NODE_FLAGS_WITH_ARG:
            skip_next = True
            continue
        if tok.startswith("-"):
            continue
        if any(ch in tok for ch in "*?["):
            matched = [str(p) for p in cwd.glob(tok) if p.is_file()]
            targets.extend(matched if matched else [tok])
        else:
            targets.append(tok)
    return targets


def _all_targets_pure_js(targets: Sequence[str]) -> bool:
    if not targets:
        return False
    return all(Path(t).suffix.lower() in PURE_JS_EXTS for t in targets)


def _extract_pytest_requested_workers(tokens: Sequence[str]) -> str | None:
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if tok == "-n" and idx + 1 < len(tokens):
            return tokens[idx + 1]
        if (
            tok.startswith("-n")
            and len(tok) > 2
            and (tok[2:].isdigit() or tok[2:] in {"auto", "logical"})
        ):
            return tok[2:]
        if tok.startswith("--numprocesses="):
            return tok.split("=", 1)[1]
        if tok == "--numprocesses" and idx + 1 < len(tokens):
            return tokens[idx + 1]
        idx += 1
    return None


def compute_desired_slots(cfg: RunnerConfig, metrics: HostMetrics) -> int:
    eff_level = min(float(metrics.memorystatus_level), metrics.reclaimable_ram_pct)
    if eff_level >= 25.0:
        pressure_cap = HARD_MAX_CONCURRENCY if cfg.explicit_slots else 4
    elif eff_level >= 15.0:
        pressure_cap = 2
    else:
        pressure_cap = 1

    if cfg.explicit_slots is not None:
        return max(1, min(cfg.explicit_slots, pressure_cap))

    if cfg.profile == "raw":
        return 1
    if cfg.profile == "node":
        target_count = len(_extract_node_test_targets(cfg.remainder, cfg.cwd))
        if target_count <= 1:
            return 1
        return max(1, min(cfg.max_concurrency, pressure_cap, target_count))
    if cfg.profile == "playwright":
        return max(1, min(cfg.max_concurrency, pressure_cap, 2))
    if cfg.profile == "pytest":
        req = _extract_pytest_requested_workers(cfg.remainder)
        if req is None or req == "0":
            return 1
        req_num = int(req) if req.isdigit() else 4
        return max(1, min(cfg.max_concurrency, pressure_cap, req_num, 4))
    if cfg.profile == "xcodebuild":
        return max(1, min(cfg.max_concurrency, pressure_cap, 2))
    return max(1, min(cfg.max_concurrency, pressure_cap, 4))


def _build_node_command(cfg: RunnerConfig, leased_slots: int) -> list[str]:
    tokens = list(cfg.remainder)
    eff_node_bin = cfg.node_bin
    if tokens and Path(tokens[0]).name == "node":
        if eff_node_bin == "node":
            eff_node_bin = tokens[0]
        tokens = tokens[1:]

    filtered: list[str] = []
    explicit_timeout: int | None = None
    explicit_concurrency: int | None = None
    has_strip = False
    has_test_flag = False
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if tok == "--experimental-strip-types":
            has_strip = True
        elif tok == "--test":
            has_test_flag = True
        elif tok.startswith("--test-concurrency="):
            val = tok.split("=", 1)[1]
            if val.isdigit() and int(val) > 0:
                explicit_concurrency = int(val)
            idx += 1
            continue
        elif tok == "--test-concurrency" and idx + 1 < len(tokens):
            val = tokens[idx + 1]
            if val.isdigit() and int(val) > 0:
                explicit_concurrency = int(val)
            idx += 2
            continue
        elif tok.startswith("--test-timeout="):
            val = tok.split("=", 1)[1]
            if val.isdigit() and int(val) > 0:
                explicit_timeout = int(val)
            idx += 1
            continue
        elif tok == "--test-timeout" and idx + 1 < len(tokens):
            val = tokens[idx + 1]
            if val.isdigit() and int(val) > 0:
                explicit_timeout = int(val)
            idx += 2
            continue
        filtered.append(tok)
        idx += 1

    eff_conc = (
        min(explicit_concurrency, leased_slots)
        if explicit_concurrency is not None
        else leased_slots
    )
    eff_timeout = (
        explicit_timeout if explicit_timeout is not None else cfg.test_timeout_ms
    )
    targets = _extract_node_test_targets(filtered, cfg.cwd)
    pure_js = _all_targets_pure_js(targets)

    cmd = [eff_node_bin]
    if not has_strip and not cfg.no_strip_types and not pure_js:
        cmd.append("--experimental-strip-types")
    cmd.append(f"--test-timeout={eff_timeout}")
    cmd.append(f"--test-concurrency={max(1, eff_conc)}")
    if not has_test_flag:
        cmd.append("--test")
    cmd.extend(filtered)
    return cmd


def _build_playwright_command(cfg: RunnerConfig, leased_slots: int) -> list[str]:
    tokens = list(cfg.remainder)
    if not tokens or Path(tokens[0]).name not in {"npx", "playwright", "pnpm", "yarn"}:
        tokens = ["npx", "--no-install", "playwright", "test", *tokens]

    out: list[str] = []
    found_workers = False
    cap = max(1, min(leased_slots, 4))
    default_w = max(1, min(2, cap))
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if tok.startswith("--workers="):
            found_workers = True
            raw_w = tok.split("=", 1)[1]
            num = int(raw_w) if raw_w.isdigit() and int(raw_w) > 0 else default_w
            out.append(f"--workers={max(1, min(num, cap))}")
            idx += 1
            continue
        if tok in {"--workers", "-j"} and idx + 1 < len(tokens):
            found_workers = True
            raw_w = tokens[idx + 1]
            num = int(raw_w) if raw_w.isdigit() and int(raw_w) > 0 else default_w
            out.append(f"--workers={max(1, min(num, cap))}")
            idx += 2
            continue
        out.append(tok)
        idx += 1
    if not found_workers:
        out.append(f"--workers={default_w}")
    return out


def _build_pytest_command(cfg: RunnerConfig, leased_slots: int) -> list[str]:
    tokens = list(cfg.remainder)
    if not any(Path(t).name == "pytest" for t in tokens):
        tokens = [sys.executable, "-m", "pytest", *tokens]

    # Never inject per-test --timeout; only clamp xdist -n / --numprocesses (preserving -n 0)
    cap = max(1, min(leased_slots, 4))
    out: list[str] = []
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if tok == "-n" and idx + 1 < len(tokens):
            raw = tokens[idx + 1]
            if raw == "0":
                out.extend(["-n", "0"])
            else:
                num = int(raw) if raw.isdigit() and int(raw) > 0 else cap
                out.extend(["-n", str(max(1, min(num, cap)))])
            idx += 2
            continue
        if (
            tok.startswith("-n")
            and len(tok) > 2
            and (tok[2:].isdigit() or tok[2:] in {"auto", "logical"})
        ):
            raw = tok[2:]
            if raw == "0":
                out.append("-n0")
            else:
                num = int(raw) if raw.isdigit() and int(raw) > 0 else cap
                out.append(f"-n{max(1, min(num, cap))}")
            idx += 1
            continue
        if tok.startswith("--numprocesses="):
            raw = tok.split("=", 1)[1]
            if raw == "0":
                out.append("--numprocesses=0")
            else:
                num = int(raw) if raw.isdigit() and int(raw) > 0 else cap
                out.append(f"--numprocesses={max(1, min(num, cap))}")
            idx += 1
            continue
        if tok == "--numprocesses" and idx + 1 < len(tokens):
            raw = tokens[idx + 1]
            if raw == "0":
                out.extend(["--numprocesses", "0"])
            else:
                num = int(raw) if raw.isdigit() and int(raw) > 0 else cap
                out.extend(["--numprocesses", str(max(1, min(num, cap)))])
            idx += 2
            continue
        out.append(tok)
        idx += 1
    return out


def _build_flutter_command(cfg: RunnerConfig, leased_slots: int) -> list[str]:
    tokens = list(cfg.remainder)
    if not tokens or Path(tokens[0]).name not in {"fvm", "flutter", "dart"}:
        tokens = ["flutter", "test", *tokens]

    cap = max(1, min(leased_slots, 4))
    out: list[str] = []
    found_conc = False
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if tok.startswith("--concurrency="):
            found_conc = True
            raw = tok.split("=", 1)[1]
            num = int(raw) if raw.isdigit() and int(raw) > 0 else cap
            out.append(f"--concurrency={max(1, min(num, cap))}")
            idx += 1
            continue
        if tok in {"--concurrency", "-j"} and idx + 1 < len(tokens):
            found_conc = True
            raw = tokens[idx + 1]
            num = int(raw) if raw.isdigit() and int(raw) > 0 else cap
            out.append(f"--concurrency={max(1, min(num, cap))}")
            idx += 2
            continue
        out.append(tok)
        idx += 1

    if not found_conc:
        if "test" in out:
            t_idx = out.index("test")
            out.insert(t_idx + 1, f"--concurrency={cap}")
        else:
            out.append(f"--concurrency={cap}")
    return out


def _build_xcodebuild_command(cfg: RunnerConfig, leased_slots: int) -> list[str]:
    tokens = list(cfg.remainder)
    if not tokens or Path(tokens[0]).name != "xcodebuild":
        tokens = ["xcodebuild", "test", *tokens]

    worker_cap = max(1, min(leased_slots, 2))
    out: list[str] = []
    found_workers = False
    found_dest = False
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if tok == "-parallel-testing-worker-count" and idx + 1 < len(tokens):
            found_workers = True
            raw = tokens[idx + 1]
            num = int(raw) if raw.isdigit() and int(raw) > 0 else worker_cap
            out.extend(
                ["-parallel-testing-worker-count", str(max(1, min(num, 2, worker_cap)))]
            )
            idx += 2
            continue
        if tok == "-maximum-concurrent-test-simulator-destinations" and idx + 1 < len(
            tokens
        ):
            found_dest = True
            raw = tokens[idx + 1]
            num = int(raw) if raw.isdigit() and int(raw) > 0 else 2
            out.extend(
                [
                    "-maximum-concurrent-test-simulator-destinations",
                    str(max(1, min(num, 2))),
                ]
            )
            idx += 2
            continue
        out.append(tok)
        idx += 1

    if not found_workers:
        out.extend(["-parallel-testing-worker-count", str(worker_cap)])
    if not found_dest:
        out.extend(["-maximum-concurrent-test-simulator-destinations", "2"])
    return out


def _build_gradle_command(cfg: RunnerConfig, leased_slots: int) -> list[str]:
    tokens = list(cfg.remainder)
    if not tokens or Path(tokens[0]).name not in {"gradlew", "gradle"}:
        tokens = ["./gradlew", *tokens]

    cap = max(1, min(leased_slots, 4))
    out: list[str] = []
    found_workers = False
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if tok.startswith("--max-workers="):
            found_workers = True
            raw = tok.split("=", 1)[1]
            num = int(raw) if raw.isdigit() and int(raw) > 0 else cap
            out.append(f"--max-workers={max(1, min(num, cap))}")
            idx += 1
            continue
        if tok == "--max-workers" and idx + 1 < len(tokens):
            found_workers = True
            raw = tokens[idx + 1]
            num = int(raw) if raw.isdigit() and int(raw) > 0 else cap
            out.append(f"--max-workers={max(1, min(num, cap))}")
            idx += 2
            continue
        out.append(tok)
        idx += 1
    if not found_workers:
        out.append(f"--max-workers={cap}")
    return out


def build_child_command(cfg: RunnerConfig, leased_slots: int) -> list[str]:
    if cfg.profile == "raw":
        return list(cfg.remainder)
    if cfg.profile == "node":
        return _build_node_command(cfg, leased_slots)
    if cfg.profile == "playwright":
        return _build_playwright_command(cfg, leased_slots)
    if cfg.profile == "pytest":
        return _build_pytest_command(cfg, leased_slots)
    if cfg.profile == "flutter":
        return _build_flutter_command(cfg, leased_slots)
    if cfg.profile == "xcodebuild":
        return _build_xcodebuild_command(cfg, leased_slots)
    if cfg.profile == "gradle":
        return _build_gradle_command(cfg, leased_slots)
    return list(cfg.remainder)


def _verify_executable(binary: str, cwd: Path) -> str | None:
    cand = Path(binary)
    if cand.is_absolute() or "/" in binary:
        resolved = cand if cand.is_absolute() else (cwd / cand)
        if resolved.is_file() and os.access(resolved, os.X_OK):
            return str(resolved)
        return None
    return shutil.which(binary)


def _measure_pgid_rss_mb(pgid: int) -> float:
    proc = subprocess.run(
        ["ps", "-axo", "pgid=,rss="], capture_output=True, text=True, check=False
    )
    if proc.returncode != 0:
        return 0.0
    total_kb = 0
    for line in proc.stdout.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0].isdigit() and int(parts[0]) == pgid:
            with contextlib.suppress(ValueError):
                total_kb += int(parts[1])
    return total_kb / 1024.0


def _kill_pgid(pgid: int, graceful_first: bool = False) -> None:
    if pgid <= 1:
        return
    if graceful_first:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(pgid, signal.SIGTERM)
        time.sleep(0.1)
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pgid, signal.SIGKILL)


def _default_wall_timeout(profile: str, tokens: Sequence[str]) -> float:
    if profile == "node":
        return 360.0 if "--experimental-test-coverage" in tokens else 180.0
    if profile == "playwright":
        return 300.0
    if profile == "pytest":
        return 600.0 if any(t.startswith("--cov") for t in tokens) else 300.0
    if profile == "flutter":
        return 600.0 if "--coverage" in tokens else 300.0
    if profile == "xcodebuild":
        return 900.0
    if profile == "gradle":
        return 600.0
    return 180.0


def _default_rss_cap_mb(profile: str, tokens: Sequence[str], cwd: Path) -> int:
    env_override = os.environ.get("D3N_MAX_PGID_RSS_MB", "").strip()
    if env_override.isdigit() and int(env_override) > 0:
        return int(env_override)
    if profile == "node":
        if "--experimental-test-coverage" in tokens:
            return 6144
        return 2048 if len(_extract_node_test_targets(tokens, cwd)) <= 8 else 4096
    if profile == "playwright":
        return 4096
    if profile == "pytest":
        return 6144 if any(t.startswith("--cov") for t in tokens) else 3072
    if profile == "flutter":
        return 6144 if "--coverage" in tokens else 4096
    if profile == "xcodebuild":
        return 8192
    if profile == "gradle":
        return 6144
    return 2048


def _default_max_concurrency(profile: str) -> int:
    if profile == "raw":
        return 1
    if profile in {"playwright", "xcodebuild"}:
        return 2
    return 4


def parse_runner_args(argv: Sequence[str]) -> RunnerConfig:
    raw = list(argv)
    if "--" in raw:
        sep = raw.index("--")
        head, tail = raw[:sep], raw[sep + 1 :]
    else:
        head, tail = [], raw

    if len(tail) >= 2 and tail[0] == "--cwd":
        head = [*head, "--cwd", tail[1]]
        tail = tail[2:]

    parser = argparse.ArgumentParser(prog="safe_command_runner.py")
    parser.add_argument("--profile", choices=VALID_PROFILES, default=None)
    parser.add_argument("--raw-cmd", action="store_true")
    parser.add_argument("--cwd", default=".")
    parser.add_argument("--node-bin", default="node")
    parser.add_argument("--no-strip-types", action="store_true")
    parser.add_argument("--max-concurrency", type=int, default=None)
    parser.add_argument("--slots", type=int, default=None)
    parser.add_argument("--test-timeout-ms", type=int, default=None)
    parser.add_argument("--wall-timeout-secs", type=float, default=None)
    parser.add_argument("--max-pgid-rss-mb", type=int, default=None)
    ns = parser.parse_args(head)

    if not tail:
        _eprint("BLOCKED: missing target command or test files after '--'.")
        sys.exit(EX_BLOCKED)

    profile = "raw" if ns.raw_cmd else (ns.profile or "raw")
    resolved_cwd = Path(ns.cwd).resolve()
    is_node_cov = "--experimental-test-coverage" in tail
    timeout_ms = (
        ns.test_timeout_ms
        if ns.test_timeout_ms is not None
        else (60000 if is_node_cov else 20000)
    )
    wall_secs = (
        ns.wall_timeout_secs
        if ns.wall_timeout_secs is not None
        else _default_wall_timeout(profile, tail)
    )
    rss_cap = (
        ns.max_pgid_rss_mb
        if ns.max_pgid_rss_mb is not None
        else _default_rss_cap_mb(profile, tail, resolved_cwd)
    )
    raw_conc = (
        ns.max_concurrency
        if ns.max_concurrency is not None
        else _default_max_concurrency(profile)
    )
    clamped_conc = max(1, min(HARD_MAX_CONCURRENCY, int(raw_conc)))
    explicit_slots = (
        max(1, min(HARD_MAX_CONCURRENCY, int(ns.slots)))
        if ns.slots is not None
        else None
    )
    return RunnerConfig(
        profile=profile,
        cwd=resolved_cwd,
        node_bin=str(ns.node_bin),
        no_strip_types=bool(ns.no_strip_types),
        max_concurrency=clamped_conc,
        explicit_slots=explicit_slots,
        test_timeout_ms=max(1000, int(timeout_ms)),
        wall_timeout_secs=max(1.0, float(wall_secs)),
        max_pgid_rss_mb=max(16, int(rss_cap)),
        remainder=tuple(tail),
    )


def _limit_hint(cfg: RunnerConfig, peak_rss_mb: float, option: str) -> str:
    """The text that follows the first sentence of a KILLED line."""
    runner = shlex.quote(str(Path(__file__).resolve()))
    return (
        ". This is a limit of the runner, not a test failure."
        f" Highest memory seen: {peak_rss_mb:.0f} MB of {cfg.max_pgid_rss_mb} MB."
        f" To raise the limit: python3 {runner} --profile {cfg.profile}"
        f" {option} -- <command>"
    )


def execute_supervised(cfg: RunnerConfig) -> int:
    if not cfg.cwd.is_dir():
        _eprint(f"BLOCKED: working directory does not exist: {cfg.cwd}")
        return EX_BLOCKED

    probe_cmd = build_child_command(cfg, 1)
    if not probe_cmd or _verify_executable(probe_cmd[0], cfg.cwd) is None:
        exe = probe_cmd[0] if probe_cmd else "<empty>"
        _eprint(f"BLOCKED: unable to execute binary {exe!r}")
        return EX_BLOCKED

    metrics = read_host_metrics()
    preflight_err = check_preflight_gate(metrics)
    if preflight_err is not None:
        _eprint(preflight_err)
        return EX_TEMPFAIL

    desired = compute_desired_slots(cfg, metrics)
    slot_dir, leased = acquire_slot_leases(desired)
    if not leased:
        _eprint(
            f"Pre-flight slot gate tripped: all {TOTAL_GLOBAL_SLOTS} global test slots busy after timeout."
        )
        return EX_TEMPFAIL

    pgid = -1
    received_sig: list[int] = []
    prev_handlers: dict[signal.Signals, Any] = {}

    def _on_signal(signum: int, _frame: object) -> None:
        received_sig.append(signum)
        if pgid > 1:
            _kill_pgid(pgid, graceful_first=True)

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        prev_handlers[sig] = signal.getsignal(sig)
        signal.signal(sig, _on_signal)

    try:
        cmd = build_child_command(cfg, len(leased))
        _trace(
            f"profile={cfg.profile} leased_slots={len(leased)} desired={desired} "
            f"max_pgid_rss_mb={cfg.max_pgid_rss_mb} wall_timeout={cfg.wall_timeout_secs}"
        )
        child_env = dict(os.environ)
        resolved_slot_str = str(slot_dir.resolve())
        child_env["D3N_SAFE_RUNNER_HELD_DIR"] = resolved_slot_str
        child_env["D3N_TEST_SLOT_DIR"] = resolved_slot_str

        try:
            proc = subprocess.Popen(
                cmd, cwd=cfg.cwd, env=child_env, start_new_session=True
            )
        except (FileNotFoundError, PermissionError) as exc:
            _eprint(f"BLOCKED: failed to spawn {cmd[0]!r}: {exc}")
            return EX_BLOCKED

        pgid = proc.pid
        start_ts = time.monotonic()
        prev_rss = 0.0
        peak_rss_mb = 0.0
        prev_poll_ts = start_ts
        poll_interval = 0.5

        while proc.poll() is None:
            if received_sig:
                _kill_pgid(pgid, graceful_first=False)
                proc.wait()
                return 128 + received_sig[0]

            time.sleep(
                min(
                    poll_interval,
                    0.2 if cfg.max_pgid_rss_mb <= 256 else poll_interval,
                )
            )
            if proc.poll() is not None:
                break

            now_ts = time.monotonic()
            elapsed = now_ts - start_ts
            if elapsed > cfg.wall_timeout_secs:
                _kill_pgid(pgid, graceful_first=False)
                proc.wait()
                hint = _limit_hint(cfg, peak_rss_mb, "--wall-timeout-secs <seconds>")
                _eprint(
                    f"KILLED: PGID {pgid} exceeded {cfg.wall_timeout_secs:.1f}s wall timeout"
                    f"{hint}"
                )
                return 124

            rss_mb = _measure_pgid_rss_mb(pgid)
            peak_rss_mb = max(peak_rss_mb, rss_mb)
            dt = max(0.05, now_ts - prev_poll_ts)
            velocity = (rss_mb - prev_rss) / dt
            prev_rss = rss_mb
            prev_poll_ts = now_ts

            if rss_mb > float(cfg.max_pgid_rss_mb):
                _kill_pgid(pgid, graceful_first=False)
                proc.wait()
                hint = _limit_hint(cfg, peak_rss_mb, "--max-pgid-rss-mb <megabytes>")
                _eprint(
                    f"KILLED: PGID {pgid} ({rss_mb:.1f} MB) exceeded "
                    f"{cfg.max_pgid_rss_mb} MB RSS ceiling{hint}"
                )
                return 137

            poll_interval = (
                0.2
                if (rss_mb >= 0.5 * cfg.max_pgid_rss_mb or velocity >= 512.0)
                else 0.5
            )

        if received_sig:
            return 128 + received_sig[0]
        return int(proc.returncode or 0)
    finally:
        if pgid > 1:
            _kill_pgid(pgid, graceful_first=False)
        for sig, old in prev_handlers.items():
            with contextlib.suppress(ValueError, OSError):
                signal.signal(sig, old)
        release_slot_leases(leased)


def main(argv: Sequence[str] | None = None) -> int:
    cfg = parse_runner_args(sys.argv[1:] if argv is None else argv)
    return execute_supervised(cfg)


if __name__ == "__main__":
    sys.exit(main())
