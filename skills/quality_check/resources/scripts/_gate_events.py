"""Live events of a quality-gate run: step results, stall reports and the watcher that reads them.

The runner writes one line per event to stderr and to `build/quality/gate_events.log`. A headless
worker CLI returns only its last message, so the file is what an orchestrator can follow.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
import contextlib
import json
import math
import os
from pathlib import Path
import re
import sys
import threading
import time
from typing import NamedTuple

EVENTS_REL = Path("build") / "quality" / "gate_events.log"
DEFAULT_STALL_SECONDS = 300.0
DEFAULT_WATCH_START_SECONDS = 3600.0
# A step counts as working while its processes use at least this share of one CPU core.
STALL_CPU_SHARE = 0.05
# Fewer CPU samples than this say little about what a step needs.
MIN_CORE_SAMPLES = 3
SKIPPED_REASON = "skipped_after_failure"
_WATCH_POLL_SECONDS = 1.0
_LAST_LINE_BYTES = 4096
_LAST_LINE_CHARS = 160
_FIELD_RE = re.compile(r'(\w+)=("(?:[^"\\]|\\.)*"|\S+)')


class GateEvents:
    """Writes the event lines of one run; without a repository they go to stderr only."""

    def __init__(self, repo_root: Path | None, run_id: str) -> None:
        self.path = repo_root / EVENTS_REL if repo_root is not None else None
        self.run_id = run_id
        self._started = time.monotonic()

    def _write(self, kind: str, fields: Mapping[str, str]) -> None:
        body = " ".join(f"{key}={value}" for key, value in fields.items() if value)
        line = f"{kind}: {body}\n"
        sys.stderr.write(line)
        sys.stderr.flush()
        if self.path is None:
            return
        with contextlib.suppress(OSError):
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line)

    def run_started(self, *, profile: str, sha: str, steps: int) -> None:
        self._write(
            "GATE_RUN",
            {
                "status": "STARTED",
                "run": self.run_id,
                "pid": str(os.getpid()),
                "profile": profile,
                "sha": sha,
                "steps": str(steps),
            },
        )

    def run_ended(self, status: str) -> None:
        self._write(
            "GATE_RUN",
            {
                "status": status,
                "run": self.run_id,
                "run_elapsed": self._run_elapsed(),
            },
        )

    def step(
        self,
        provider: str,
        capability: str,
        status: str,
        *,
        elapsed: float,
        log: str = "",
        reason: str = "",
        note: Mapping[str, str] | None = None,
    ) -> None:
        self._write(
            "GATE_STEP",
            {
                "status": status,
                "step": f"{provider}:{capability}",
                "elapsed": f"{elapsed:.1f}s",
                "run_elapsed": self._run_elapsed(),
                "log": log,
                "run": self.run_id,
                "reason": reason,
                **(note or {}),
            },
        )

    def warn(self, short: str) -> None:
        self._write("GATE_WARN", {"short": json.dumps(short), "run": self.run_id})

    def stall(
        self, step: str, status: str, *, idle: float, log: str, last: str
    ) -> None:
        self._write(
            "GATE_STALL",
            {
                "status": status,
                "step": step,
                "idle": f"{idle:.0f}s",
                "run_elapsed": self._run_elapsed(),
                "log": log,
                "run": self.run_id,
                "last": json.dumps(last, ensure_ascii=False),
            },
        )

    def alive(self) -> None:
        """Touch the event file: a sign of life for the watcher while no step ends."""
        if self.path is not None:
            with contextlib.suppress(OSError):
                os.utime(self.path)

    def _run_elapsed(self) -> str:
        return f"{time.monotonic() - self._started:.1f}s"


class StallTracker:
    """Decides from log growth and CPU use whether one step still makes progress."""

    def __init__(self, log: Path, *, stall_after: float, now: float) -> None:
        self.quiet_since = now
        self._log = log
        self._stall_after = stall_after
        self._size = self._log_size()
        self._cpu: Mapping[int, float] | None = None
        self._cpu_at = now
        self._stalled = False
        self.core_samples: list[float] = []

    def _log_size(self) -> int:
        try:
            return self._log.stat().st_size
        except OSError:
            return -1

    def observe(
        self, *, now: float, cpu_by_pid: Mapping[int, float] | None
    ) -> str | None:
        """Return STALLED or RESUMED when the state changes; `None` CPU means it is unknown."""
        size, before = self._log_size(), self._cpu
        window, self._cpu, self._cpu_at = now - self._cpu_at, cpu_by_pid, now
        progress = size != self._size
        self._size = size
        if cpu_by_pid is not None and before is not None:
            # Counted per process, so a child that replaced another one is not a loss.
            used = sum(
                max(0.0, seconds - before.get(pid, 0.0))
                for pid, seconds in cpu_by_pid.items()
            )
            progress = progress or used >= STALL_CPU_SHARE * window
            if window > 0:
                self.core_samples.append(used / window)
        if progress:
            self.quiet_since = now
            resumed, self._stalled = self._stalled, False
            return "RESUMED" if resumed else None
        if self._stalled:
            return None
        if cpu_by_pid is None:
            self.quiet_since = now
        elif now - self.quiet_since >= self._stall_after:
            self._stalled = True
            return "STALLED"
        return None


class _WatchedStep(NamedTuple):
    step: str
    log: Path
    log_label: str
    tracker: StallTracker
    beside: set[str]


class StepUsage(NamedTuple):
    """What a finished step used and which heavy steps of other runs ran beside it."""

    cores: float | None
    beside: frozenset[str]


class StallMonitor:
    """Reports running steps that stopped making progress; it never ends one.

    Only started processes are watched, so a step that waits for a host slot is not.
    """

    def __init__(
        self,
        events: GateEvents,
        *,
        stall_after: float,
        read_cpu: Callable[[int], Mapping[int, float] | None],
        read_beside: Callable[[], Iterable[str]],
    ) -> None:
        self._events = events
        self._stall_after = stall_after
        self._interval = min(15.0, max(0.2, stall_after / 20))
        self._read_cpu = read_cpu
        self._read_beside = read_beside
        self._lock = threading.Lock()
        self._steps: dict[int, _WatchedStep] = {}
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def start(self) -> None:
        if self._stall_after > 0:
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def watch(self, pid: int, step: str, log: Path, log_label: str) -> None:
        tracker = StallTracker(log, stall_after=self._stall_after, now=time.monotonic())
        with self._lock:
            self._steps[pid] = _WatchedStep(
                step, log, log_label, tracker, set(self._read_beside())
            )

    def unwatch(self, pid: int) -> StepUsage | None:
        """Stop watching; the cores are the 90th percentile of the samples, not the average."""
        with self._lock:
            watched = self._steps.pop(pid, None)
        if watched is None:
            return None
        samples = sorted(watched.tracker.core_samples)
        cores = (
            samples[math.ceil(0.9 * len(samples)) - 1]
            if len(samples) >= MIN_CORE_SAMPLES
            else None
        )
        return StepUsage(cores, frozenset(watched.beside.union(self._read_beside())))

    def _loop(self) -> None:
        while not self._stop.wait(timeout=self._interval):
            with self._lock:
                steps = list(self._steps.items())
            beside = set(self._read_beside()) if steps else set()
            for pid, watched in steps:
                with self._lock:
                    watched.beside.update(beside)
                cpu, now = self._read_cpu(pid), time.monotonic()
                quiet_since = watched.tracker.quiet_since
                status = watched.tracker.observe(now=now, cpu_by_pid=cpu)
                with self._lock:
                    # The step may have ended while the process table was read.
                    if status is None or self._steps.get(pid) is not watched:
                        continue
                    self._events.stall(
                        watched.step,
                        status,
                        idle=now - quiet_since,
                        log=watched.log_label,
                        last=_last_line(watched.log),
                    )


def _last_line(log: Path) -> str:
    try:
        with log.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - _LAST_LINE_BYTES))
            text = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return ""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1][:_LAST_LINE_CHARS] if lines else ""


class _Event(NamedTuple):
    start: int
    end: int
    kind: str
    fields: dict[str, str]
    line: str


def _read_events(path: Path) -> list[_Event]:
    try:
        data = path.read_bytes()
    except OSError:
        return []
    events: list[_Event] = []
    pos = 0
    for raw in data.splitlines(keepends=True):
        start, pos = pos, pos + len(raw)
        if raw.endswith(b"\n"):
            line = raw.decode("utf-8", errors="replace").rstrip("\n")
            kind, _, body = line.partition(": ")
            events.append(_Event(start, pos, kind, dict(_FIELD_RE.findall(body)), line))
    return events


def _is_start(event: _Event) -> bool:
    return event.kind == "GATE_RUN" and event.fields.get("status") == "STARTED"


def _open_run(events: list[_Event], offset: int) -> _Event | None:
    """The start event of the newest run that was still open at `offset`."""
    open_runs: dict[str, _Event] = {}
    for event in events:
        if event.end > offset:
            break
        if _is_start(event):
            open_runs[event.fields.get("run", "")] = event
        elif event.kind == "GATE_RUN":
            open_runs.pop(event.fields.get("run", ""), None)
    return list(open_runs.values())[-1] if open_runs else None


def _pid_alive(start: _Event) -> bool:
    try:
        os.kill(int(start.fields.get("pid", "0")), 0)
    except PermissionError:
        return True
    except (OSError, ValueError):
        return False
    return True


def _died(path: Path, start: _Event) -> bool:
    """Whether the runner is gone without having written its last line."""
    return not _pid_alive(start) and not any(
        e.kind == "GATE_RUN"
        and not _is_start(e)
        and e.fields.get("run") == start.fields.get("run")
        for e in _read_events(path)
    )


def _needs_attention(event: _Event) -> bool:
    status = event.fields.get("status")
    if event.kind == "GATE_STEP":
        return (
            status in ("FAIL", "BLOCKED")
            and event.fields.get("reason") != SKIPPED_REASON
        )
    return event.kind == "GATE_STALL" and status == "STALLED"


def watch(
    path: Path,
    *,
    stall_after: float,
    start_timeout: float,
    offset: int | None = None,
    emit: Callable[[str], None] = lambda line: print(line, flush=True),
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> int:
    """Follow one run until something needs attention or it ends, then say what and return.

    Without `offset` the run in progress is followed from its start, or else the next one.
    Returns 0 for a run that passed, 2 when no run started in time, 1 for everything else.
    """
    events = _read_events(path)
    next_run_only = False
    if offset is None:
        end = events[-1].end if events else 0
        active = _open_run(events, end)
        next_run_only = active is None or not _pid_alive(active)
        offset = active.start if active is not None and not next_run_only else end
    began = signed = clock()
    mtime = 0.0
    while True:
        newer = next((e for e in events if e.start >= offset and _is_start(e)), None)
        first = None if next_run_only else _open_run(events, offset)
        if first is not None and newer is not None and _died(path, first):
            first = None
        start = first or newer
        # Read after the check, so the last line of a run that just ended is not missed.
        alive = start is None or _pid_alive(start)
        events = _read_events(path)
        if start is None:
            status = "NOT_STARTED" if clock() - began >= start_timeout else ""
            mine: list[_Event] = []
        else:
            run = start.fields.get("run")
            mine = [e for e in events if e.fields.get("run") == run]
            news = [e for e in mine if e.start >= offset]
            ended = next(
                (e for e in news if e.kind == "GATE_RUN" and not _is_start(e)), None
            )
            urgent = [e for e in news if _needs_attention(e)]
            with contextlib.suppress(OSError):
                touched = path.stat().st_mtime
                if touched != mtime:
                    mtime, signed = touched, clock()
            if ended is not None:
                status = f"RUN_{ended.fields.get('status')}"
            elif urgent:
                failed = any(e.kind == "GATE_STEP" for e in urgent)
                status = "STEP_FAILED" if failed else "STEP_STALLED"
            elif not alive:
                status = "RUN_DEAD"
            elif stall_after > 0 and clock() - signed >= stall_after:
                status = "RUN_SILENT"
            else:
                status = ""
            if status:
                for event in news:
                    if _needs_attention(event) or event.kind == "GATE_STALL":
                        emit(event.line)
        if status:
            steps = [e for e in mine if e.kind == "GATE_STEP"]
            total = start.fields.get("steps", "?") if start is not None else "?"
            bad = sum(1 for e in steps if _needs_attention(e))
            emit(
                f"GATE_WATCH: status={status} "
                f"run={start.fields.get('run') if start is not None else '-'} "
                f"done={len(steps)}/{total} failed={bad} "
                f"next={events[-1].end if events else 0}"
            )
            return {"RUN_PASS": 0, "NOT_STARTED": 2}.get(status, 1)
        sleep(_WATCH_POLL_SECONDS)
