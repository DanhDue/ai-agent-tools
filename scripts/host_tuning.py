#!/usr/bin/env python3
"""Host tuning report and interleaved bench for a new workstation.

`report` reads what the kit already records and says whether the host limits are queueing work:
  - heavy-slot and host-load waits per quality capability (`.devtool/state/quality_active.json`),
  - heavy-slot and test-state waits per task row (`.devtool/epic/*/evidence/*.json`),
  - worker concurrency per epic (`.devtool/logs/dispatch_*.jsonl`),
  - the host's cores, memory and current pressure.

`bench` times one command once per value of a setting (a worker count, a job count), alternating
the values run by run and waiting for an idle host before each run, so drift in host load does
not favour either value:

    host_tuning.py bench --values 4,8,12 --env CARGO_BUILD_JOBS -- cargo test --no-run
    host_tuning.py bench --values 4,8 -- python3 run_tests.py --workers {value}

Both only read; `bench` runs the command it is given and writes nothing.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping, Sequence
import json
import math
import os
from pathlib import Path
import platform
import signal
import statistics
import subprocess
import sys
import time
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import _state_envelope  # noqa: E402

SCHEMA_VERSION = 1
SETTINGS = (
    "D3NEXUS_HEAVY_QUALITY_SLOTS",
    "D3NEXUS_HEAVY_CPU_BUDGET",
    "D3NEXUS_HOST_LOAD_MAX",
    "D3NEXUS_HOST_MEMORY_GATE",
    "D3NEXUS_HOST_LOAD_WAIT",
    "D3NEXUS_TEST_STATE_LOCK",
    "VERIFY_SH_WORKERS",
    "CARGO_BUILD_JOBS",
    "RUST_TEST_THREADS",
)
MINOR_WAIT_SHARE = 0.02
TUNING_WAIT_SHARE = 0.10
SETTLE_POLL_SECONDS = 15.0
DEFAULT_IDLE_LOAD_PER_CORE = 0.4
DEFAULT_SETTLE_SECONDS = 600.0
DEFAULT_RUN_TIMEOUT_SECONDS = 1800.0


# --- host facts -------------------------------------------------------------------------------


def _sysctl_int(name: str) -> int | None:
    try:
        proc = subprocess.run(
            ["sysctl", "-n", name],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        return int(proc.stdout.strip()) if proc.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _physical_memory_bytes() -> int | None:
    if platform.system() == "Darwin":
        return _sysctl_int("hw.memsize")
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (AttributeError, ValueError, OSError):
        return None


def host_facts() -> dict[str, Any]:
    """Cores, memory and current pressure of this machine."""
    facts: dict[str, Any] = {
        "system": platform.system(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count() or 1,
    }
    memory = _physical_memory_bytes()
    facts["ram_gb"] = round(memory / 2**30, 1) if memory else 0.0
    if facts["system"] == "Darwin":
        facts["performance_cores"] = _sysctl_int("hw.perflevel0.physicalcpu")
        facts["efficiency_cores"] = _sysctl_int("hw.perflevel1.physicalcpu")
        facts["memory_pressure_level"] = _sysctl_int(
            "kern.memorystatus_vm_pressure_level"
        )
    try:
        facts["load_1min"] = round(os.getloadavg()[0], 2)
    except (AttributeError, OSError):
        facts["load_1min"] = None
    return facts


# --- report -----------------------------------------------------------------------------------


def _stats(values: Sequence[float]) -> dict[str, float]:
    if not values:
        return {"total": 0.0, "median": 0.0, "p90": 0.0, "max": 0.0}
    ordered = sorted(values)
    p90 = ordered[max(0, math.ceil(0.9 * len(ordered)) - 1)]
    return {
        "total": round(sum(ordered), 3),
        "median": round(statistics.median(ordered), 3),
        "p90": round(p90, 3),
        "max": round(ordered[-1], 3),
    }


def _devtool_dirs(root: Path) -> list[Path]:
    seen: list[Path] = []
    for directory in _state_envelope.resolve_shared_devtool_dirs(root):
        resolved = directory.resolve()
        if resolved.is_dir() and resolved not in seen:
            seen.append(resolved)
    return seen


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _number(value: Any) -> float:
    return (
        float(value)
        if isinstance(value, (int, float)) and not isinstance(value, bool)
        else 0.0
    )


def _quality_waits(devtool_dirs: Sequence[Path]) -> dict[str, Any]:
    slot: dict[str, list[float]] = {}
    load: dict[str, list[float]] = {}
    elapsed: dict[str, float] = {}
    runs = 0
    for directory in devtool_dirs:
        data = _read_json(directory / "state" / "quality_active.json")
        stored = data.get("runs") if isinstance(data, dict) else None
        for run in (stored or {}).values():
            runs += 1
            for step in run.get("steps", []) if isinstance(run, dict) else []:
                if not isinstance(step, dict) or not (
                    "slot_wait_seconds" in step or "host_load_wait_seconds" in step
                ):
                    continue
                cap = str(step.get("capability", "?"))
                slot.setdefault(cap, []).append(_number(step.get("slot_wait_seconds")))
                load.setdefault(cap, []).append(
                    _number(step.get("host_load_wait_seconds"))
                )
                elapsed[cap] = elapsed.get(cap, 0.0) + _number(step.get("elapsed_sec"))
    by_cap: dict[str, Any] = {}
    for cap in sorted(slot):
        waited = sum(slot[cap]) + sum(load[cap])
        by_cap[cap] = {
            "steps": len(slot[cap]),
            "slot_wait": _stats(slot[cap]),
            "host_load_wait": _stats(load[cap]),
            "elapsed_total": round(elapsed[cap], 3),
            "wait_share": round(waited / elapsed[cap], 4) if elapsed[cap] else 0.0,
        }
    return {"runs": runs, "by_capability": by_cap}


def _task_row_waits(devtool_dirs: Sequence[Path]) -> dict[str, Any]:
    slot: list[float] = []
    state: list[float] = []
    for directory in devtool_dirs:
        for path in sorted((directory / "epic").glob("*/evidence/*.json")):
            data = _read_json(path)
            phases = data.get("runs") if isinstance(data, dict) else None
            for phase in (phases or {}).values():
                for row in phase.get("rows", []) if isinstance(phase, dict) else []:
                    if isinstance(row, dict) and (
                        "slot_wait_seconds" in row or "test_state_wait_seconds" in row
                    ):
                        slot.append(_number(row.get("slot_wait_seconds")))
                        state.append(_number(row.get("test_state_wait_seconds")))
    return {
        "rows": len(slot),
        "slot_wait": _stats(slot),
        "test_state_wait": _stats(state),
    }


def _worker_dispatch_data(
    path: Path,
) -> tuple[int, list[tuple[float, float]], list[float]]:
    dispatches = 0
    intervals: list[tuple[float, float]] = []
    queued: list[float] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return dispatches, intervals, queued
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict) or row.get("mode") != "write":
            continue
        if "exec_intervals" in row and isinstance(row["exec_intervals"], list):
            dispatches += 1
            queued.append(max(0.0, _number(row.get("queued_seconds"))))
            for item in row["exec_intervals"]:
                if not isinstance(item, (list, tuple)) or len(item) != 2:
                    continue
                s_dt = _state_envelope._parse_iso_datetime(item[0])
                e_dt = _state_envelope._parse_iso_datetime(item[1])
                if s_dt is not None and e_dt is not None and e_dt >= s_dt:
                    intervals.append((s_dt.timestamp(), e_dt.timestamp()))
            continue
        raw_start = row.get("ts_exec_start") or row.get("ts_start")
        raw_end = row.get("ts_end")
        s_dt = _state_envelope._parse_iso_datetime(raw_start)
        e_dt = _state_envelope._parse_iso_datetime(raw_end)
        if s_dt is None or e_dt is None or e_dt < s_dt:
            continue
        dispatches += 1
        queued.append(max(0.0, _number(row.get("queued_seconds"))))
        intervals.append((s_dt.timestamp(), e_dt.timestamp()))
    return dispatches, intervals, queued


def _worker_intervals(path: Path) -> list[tuple[float, float]]:
    return _worker_dispatch_data(path)[1]


def _concurrency(
    intervals: Sequence[tuple[float, float]],
    *,
    dispatch_count: int | None = None,
    queued: Sequence[float] = (),
) -> dict[str, Any]:
    count = len(intervals) if dispatch_count is None else dispatch_count
    q_total = round(sum(queued), 3)
    q_max = round(max(queued), 3) if queued else 0.0
    if not intervals:
        return {
            "dispatches": count,
            "span_seconds": 0.0,
            "worker_seconds": 0.0,
            "peak_concurrency": 0,
            "time_weighted_concurrency": 0.0,
            "share_with_two_or_more": 0.0,
            "idle_seconds": 0.0,
            "queued_seconds_total": q_total,
            "queued_seconds_max": q_max,
        }
    positive = [(s, e) for s, e in intervals if e > s]
    if not positive:
        return {
            "dispatches": count,
            "span_seconds": 0.0,
            "worker_seconds": 0.0,
            "peak_concurrency": 1,
            "time_weighted_concurrency": 0.0,
            "share_with_two_or_more": 0.0,
            "idle_seconds": 0.0,
            "queued_seconds_total": q_total,
            "queued_seconds_max": q_max,
        }
    events = sorted(
        [(s, 1) for s, _e in positive] + [(e, -1) for _s, e in positive],
        key=lambda ev: (ev[0], ev[1]),
    )
    first, last = events[0][0], events[-1][0]
    span = last - first
    busy = two_or_more = 0.0
    peak = active = 0
    for (when, delta), (next_when, _d) in zip(events, events[1:], strict=False):
        active += delta
        peak = max(peak, active)
        length = next_when - when
        busy += length if active >= 1 else 0.0
        two_or_more += length if active >= 2 else 0.0
    worker_sec = sum(e - s for s, e in positive)
    return {
        "dispatches": count,
        "span_seconds": round(span, 1),
        "worker_seconds": round(worker_sec, 1),
        "peak_concurrency": peak,
        "time_weighted_concurrency": round(worker_sec / span, 4) if span else 0.0,
        "share_with_two_or_more": round(two_or_more / span, 4) if span else 0.0,
        "idle_seconds": round(span - busy, 1),
        "queued_seconds_total": q_total,
        "queued_seconds_max": q_max,
    }


def _dispatch_concurrency(devtool_dirs: Sequence[Path]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for directory in devtool_dirs:
        for path in sorted((directory / "logs").glob("dispatch_*.jsonl")):
            count, intervals, queued = _worker_dispatch_data(path)
            if count > 0:
                out[path.stem.removeprefix("dispatch_")] = _concurrency(
                    intervals, dispatch_count=count, queued=queued
                )
    return out


def _wait_label(share: float) -> str:
    if share < MINOR_WAIT_SHARE:
        return "not a bottleneck"
    return "minor" if share < TUNING_WAIT_SHARE else "candidate for tuning"


def _findings(report: Mapping[str, Any]) -> list[str]:
    lines: list[str] = []
    caps = report["quality_waits"]["by_capability"]
    if not caps:
        lines.append(
            "no data: no quality run has recorded slot or load waits yet; run Gate 4 a few times"
        )
    for cap, item in caps.items():
        share = item["wait_share"]
        lines.append(
            f"{cap}: waited {share:.1%} of its time on host slots and load ({_wait_label(share)})"
        )
    rows = report["task_row_waits"]
    if rows["rows"]:
        lines.append(
            f"task rows: {rows['rows']} rows waited {rows['slot_wait']['total']}s on heavy slots "
            f"and {rows['test_state_wait']['total']}s on the test-state lock"
        )
    else:
        lines.append("no data: no task row has recorded waits yet; run an epic wave")
    for epic, item in report["dispatch"].items():
        note = (
            " (workers never overlapped)"
            if item["peak_concurrency"] == 1 and item["dispatches"] > 1
            else ""
        )
        lines.append(
            f"{epic}: peak {item['peak_concurrency']} workers at once, "
            f"{item['share_with_two_or_more']:.0%} of the wall time with two or more{note}"
        )
    if not report["dispatch"]:
        lines.append("no data: no write dispatch is recorded in .devtool/logs")
    level = report["host"].get("memory_pressure_level")
    if isinstance(level, int) and level >= 2:
        lines.append(
            f"memory pressure level {level} now: the default memory gate will block Gate 4"
        )
    return lines


def collect_report(root: Path, env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Build the tuning report for the repository at `root`."""
    active = os.environ if env is None else env
    dirs = _devtool_dirs(root)
    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "host": host_facts(),
        "settings": {key: active.get(key, "default") for key in SETTINGS},
        "quality_waits": _quality_waits(dirs),
        "task_row_waits": _task_row_waits(dirs),
        "dispatch": _dispatch_concurrency(dirs),
    }
    report["findings"] = _findings(report)
    return report


def render_report(report: Mapping[str, Any]) -> str:
    host = report["host"]
    lines = [
        f"Host: {host['system']} {host['machine']}, {host['cpu_count']} cores, {host['ram_gb']} GB, "
        f"load {host['load_1min']}, memory pressure {host.get('memory_pressure_level', 'n/a')}",
        "Settings: " + ", ".join(f"{k}={v}" for k, v in report["settings"].items()),
        "",
        "Findings:",
        *[f"  - {line}" for line in report["findings"]],
    ]
    caps = report["quality_waits"]["by_capability"]
    if caps:
        lines += [
            "",
            "Quality capabilities (seconds):",
            "  capability  steps  slot p90  load p90  wait share",
        ]
        lines += [
            f"  {cap:<10}  {item['steps']:>5}  {item['slot_wait']['p90']:>8}  "
            f"{item['host_load_wait']['p90']:>8}  {item['wait_share']:>9.1%}"
            for cap, item in caps.items()
        ]
    return "\n".join(lines)


# --- bench ------------------------------------------------------------------------------------


def _run_command(
    argv: list[str], env: Mapping[str, str], cwd: Path | None, timeout: float
) -> tuple[int | None, str]:
    """Run one command in its own process group; (None, "timeout") when it had to be killed."""
    try:
        proc = subprocess.Popen(
            argv,
            env=dict(env),
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
    except OSError as exc:
        return 127, str(exc)
    try:
        _out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.communicate()
        return None, "timeout"
    return proc.returncode, "\n".join(err.splitlines()[-3:])


def _settle(
    max_load: float,
    settle_seconds: float,
    load_reader: Callable[[], float],
    sleep: Callable[[float], None],
    clock: Callable[[], float],
) -> tuple[float, bool]:
    """Wait until the 1-minute load is at most `max_load`; (load, False) if the wait ran out."""
    deadline = clock() + settle_seconds
    load = load_reader()
    while load > max_load:
        if clock() >= deadline:
            return load, False
        sleep(SETTLE_POLL_SECONDS)
        load = load_reader()
    return load, True


def _arm(value: str, runs: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    walls = [float(r["wall"]) for r in runs]
    codes = [r["exit_code"] for r in runs]
    return {
        "value": value,
        "median": round(statistics.median(walls), 3),
        "min": round(min(walls), 3),
        "max": round(max(walls), 3),
        "passed": sum(1 for code in codes if code == 0),
        "exit_codes": codes,
        "noisy_runs": sum(1 for r in runs if r["noisy"]),
        "walls": [round(w, 3) for w in walls],
    }


def run_bench(
    command: Sequence[str],
    values: Sequence[str],
    *,
    runs: int,
    env_var: str | None,
    cwd: Path | None,
    max_load: float,
    settle_seconds: float,
    timeout: float,
    load_reader: Callable[[], float] = lambda: os.getloadavg()[0],
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    runner: Callable[..., tuple[int | None, str]] = _run_command,
) -> dict[str, Any]:
    """Time `command` once per value per round, alternating the values within each round."""
    import contextlib
    import importlib

    qc_scripts = (
        _SCRIPTS_DIR.parent / "skills" / "quality_check" / "resources" / "scripts"
    )
    sem_mod: Any = None
    if (qc_scripts / "_host_heavy_semaphore.py").is_file():
        if str(qc_scripts) not in sys.path:
            sys.path.insert(0, str(qc_scripts))
        sem_mod = importlib.import_module("_host_heavy_semaphore")

    lock_dir: Path | None = None
    slot_cm: Any = contextlib.nullcontext(None)
    if sem_mod is not None:
        lock_dir = sem_mod.resolve_lock_dir()
        slot_count = sem_mod.resolve_heavy_slot_count(lock_dir=lock_dir)
        slot_cm = sem_mod.acquire_heavy_capability_slot(
            slot_count=slot_count,
            lock_dir=lock_dir,
            provider_id="host_tuning",
            capability="bench",
            repo_root=cwd,
        )

    records: dict[str, list[dict[str, Any]]] = {value: [] for value in values}
    with slot_cm as slot_idx:
        held_dir = (
            str(lock_dir.resolve())
            if slot_idx is not None and lock_dir is not None
            else None
        )
        for _round in range(runs):
            for value in values:
                load, settled = _settle(
                    max_load, settle_seconds, load_reader, sleep, clock
                )
                argv = [part.replace("{value}", value) for part in command]
                env = dict(os.environ)
                if held_dir is not None:
                    env["D3NEXUS_HEAVY_SLOT_HELD_DIR"] = held_dir
                if env_var:
                    env[env_var] = value
                started = clock()
                code, tail = runner(argv, env, cwd, timeout)
                records[value].append(
                    {
                        "wall": clock() - started,
                        "exit_code": code,
                        "load_before": round(load, 2),
                        "noisy": not settled,
                        "tail": tail,
                    }
                )
    arms = [_arm(value, records[value]) for value in values]
    relative = None
    if len(arms) == 2 and arms[0]["median"]:
        relative = (arms[1]["median"] - arms[0]["median"]) / arms[0]["median"]
    return {
        "command": list(command),
        "env_var": env_var,
        "cpu_count": os.cpu_count() or 1,
        "max_load": max_load,
        "arms": arms,
        "relative_difference": relative,
        "runs": records,
    }


def render_bench(result: Mapping[str, Any]) -> str:
    lines = [
        f"Bench: {' '.join(result['command'])}"
        + (f"  [{result['env_var']}=<value>]" if result["env_var"] else ""),
        f"Host: {result['cpu_count']} cores; each run starts at load <= {result['max_load']:.1f}",
        "  value     median       min       max  passed  noisy",
    ]
    for arm in result["arms"]:
        total = len(arm["exit_codes"])
        lines.append(
            f"  {arm['value']:<6} {arm['median']:>8.1f}s {arm['min']:>8.1f}s {arm['max']:>8.1f}s"
            f"  {arm['passed']}/{total}   {arm['noisy_runs']}"
        )
    if result["relative_difference"] is not None:
        second, first = result["arms"][1]["value"], result["arms"][0]["value"]
        lines.append(
            f"Median of {second} vs {first}: {result['relative_difference']:+.1%}"
        )
    if len({arm["passed"] for arm in result["arms"]}) > 1:
        lines.append(
            "Warning: the values differ in how many runs passed; compare times with care."
        )
    return "\n".join(lines)


# --- command line -----------------------------------------------------------------------------


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    report = sub.add_parser(
        "report", help="Summarise recorded waits and concurrency for this host."
    )
    report.add_argument("--root", type=Path, default=Path.cwd())
    report.add_argument("--json", action="store_true")
    bench = sub.add_parser(
        "bench", help="Time a command per value (command follows `--`)."
    )
    bench.add_argument(
        "--values", required=True, help="Comma-separated values, e.g. 4,8,12"
    )
    bench.add_argument(
        "--env",
        dest="env_var",
        default=None,
        help="Environment variable set to each value",
    )
    bench.add_argument("--runs", type=int, default=3, help="Runs per value (default 3)")
    bench.add_argument(
        "--max-load",
        type=float,
        default=None,
        help="Start a run only when the 1-minute load is at most this (default 0.4 x cores)",
    )
    bench.add_argument("--settle-seconds", type=float, default=DEFAULT_SETTLE_SECONDS)
    bench.add_argument("--timeout", type=float, default=DEFAULT_RUN_TIMEOUT_SECONDS)
    bench.add_argument("--cwd", type=Path, default=None)
    bench.add_argument("--json", action="store_true")
    return parser


def _bench_command(args: argparse.Namespace, command: list[str]) -> int:
    values = [v.strip() for v in args.values.split(",") if v.strip()]
    if not command:
        print("host_tuning: a command is required after `--`", file=sys.stderr)
        return 2
    if not values or args.runs < 1:
        print(
            "host_tuning: --values needs at least one value and --runs at least 1",
            file=sys.stderr,
        )
        return 2
    if not args.env_var and not any("{value}" in part for part in command):
        print(
            "host_tuning: pass --env VAR or put {value} in the command, or the value is never applied",
            file=sys.stderr,
        )
        return 2
    max_load = (
        args.max_load
        if args.max_load is not None
        else DEFAULT_IDLE_LOAD_PER_CORE * (os.cpu_count() or 1)
    )
    result = run_bench(
        command,
        values,
        runs=args.runs,
        env_var=args.env_var,
        cwd=args.cwd,
        max_load=max_load,
        settle_seconds=args.settle_seconds,
        timeout=args.timeout,
    )
    print(json.dumps(result, indent=2) if args.json else render_bench(result))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    tokens = list(sys.argv[1:] if argv is None else argv)
    command: list[str] = []
    if "--" in tokens:
        split = tokens.index("--")
        tokens, command = tokens[:split], tokens[split + 1 :]
    args = _build_parser().parse_args(tokens)
    if args.command == "bench":
        return _bench_command(args, command)
    report = collect_report(args.root.resolve())
    print(json.dumps(report, indent=2) if args.json else render_report(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
