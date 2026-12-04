# Gate 4 Host Contention Hardening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use d3nexus:subagent-driven-development (recommended) or d3nexus:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stop heavy quality capabilities from starting on an overloaded host, give every kit child
process a worktree-unique token, and stop workers from waiting on log text.

**Architecture:** A host load gate is added to the existing host heavy-slot semaphore module and
runs after a slot is acquired, so both capability loops (generic and web) get it through the one
function they already call. An exhausted wait raises `HostBusyError`, which each loop maps to
`BLOCKED` with blocker code `host_busy`. Worktree tokens are computed by one function in
`scripts/_worktree_storage.py` and applied where the kit builds a child environment.

**Tech Stack:** Python 3 standard library only, `pytest`, `bash` (`scripts/verify.sh`).

**Spec:** [2026-12-02-gate4-host-contention-design.md](../specs/2026-12-02-gate4-host-contention-design.md)

## Table of Contents

- [Global Constraints](#global-constraints)
- [Decisions Taken After Gate 1](#decisions-taken-after-gate-1)
- [File Structure](#file-structure)
- [Task 1: Host Load Gate Core](#task-1-host-load-gate-core)
- [Task 2: Map a Busy Host to BLOCKED in Both Capability Loops](#task-2-map-a-busy-host-to-blocked-in-both-capability-loops)
- [Task 3: Worktree Isolation Tokens](#task-3-worktree-isolation-tokens)
- [Task 4: Suite Workers, Wait Rule and Documentation](#task-4-suite-workers-wait-rule-and-documentation)
- [Task 5: Measurement and Final Gate](#task-5-measurement-and-final-gate)
- [Measured Results](#measured-results)

## Global Constraints

- Standard library only. `tests/test_gfhs_semaphore_and_estimator.py` (`GFHS-AR-01`) fails on any
  non-stdlib import in `_host_heavy_semaphore.py` and on imports of `verify_polyglot_registry`,
  `validate_web_quality`, `check_task_contract` or `lifecycle_runner` from it.
- No supervising process or thread is added.
- Do not edit any `SKILL.md`, anything under `rules/`, or
  `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`.
- Do not raise or relax any existing size-cap or governance test.
- Do not open, list or search `*.vi.md` files.
- Commit format: `[GATE4_HOST_CONTENTION] <imperative title>` plus bullet lines. No trailer lines.
  No `git push`.
- Work in a worktree created with `d3nexus:using-git-worktrees`, branched from `main`.
- All commands run from the repository root.

## Decisions Taken After Gate 1

These refine the spec and are written back into it in Task 4.

| Topic | Decision | Reason |
|---|---|---|
| `D3NEXUS_HOST_MEMORY_GATE` | A level, not a boolean: `0` off, `2` block at warning or above, `4` block at critical only. Default `2`. Any other value falls back to the default | Requested at Gate 1. On 2026-12-02 the reference host read level `1` (normal, 68% memory free) with Docker and the IDE open, so `2` is not that host's resting state |
| Poll interval | Host signals are sampled every 5 s (`HOST_LOAD_POLL_SECONDS`); the abort flag is checked every 0.25 s | Requested at Gate 1; a 5 s abort delay would make Ctrl+C sluggish |
| Wait budget scope | `D3NEXUS_HOST_LOAD_WAIT` (default 600 s) is one budget per runner process, shared by all its capabilities | Bounds the added delay of a whole Gate 4 run. The outer limit is the dispatch timeout of 1800 s (`agy_dispatch.py`, `lifecycle_runner.py`); the slowest recorded run is 736 s (D3Nexus `rust-core` p90), and 736 + 600 = 1336 s stays under it |
| Test environments | Under `VERIFY_SH_ACTIVE=1` or pytest the gate is off unless `D3NEXUS_HOST_LOAD_MAX` or `D3NEXUS_HOST_MEMORY_GATE` is set explicitly | The kit suite runs one worker per core, so the load is always high there; existing tests that set `D3NEXUS_LOCK_DIR` would otherwise wait and report `BLOCKED` |
| Check frequency (decided in Task 5, after measurement) | The host is checked once per runner process. After it has been found idle, later heavy capabilities of the same run skip the check, and a capability still waiting is released | Checking before every heavy capability made the kit's Gate 4 76% slower: the run waited 30 to 60 s on the load its own `test` capability had caused (ratio 1.6 to 2.3). No threshold separates that from foreign load, which turns runs red from a ratio of about 1.2. This replaces the fallback in Task 5 Step 3 (raise the default to 1.25) |
| Wait budget charging (decided after the Task 1 review) | The shared budget is charged while a wait is in progress, not when it ends | Two providers that wait in parallel threads would otherwise each get the full budget |
| Token precedence | `D3NEXUS_WORKTREE_ID` and `D3NEXUS_SLOT` are always recomputed from the working tree; an inherited value is replaced | A session dispatched into one worktree may run a check in another; an inherited token would then be wrong |

## File Structure

| File | Responsibility | Change |
|---|---|---|
| `skills/quality_check/resources/scripts/_host_heavy_semaphore.py` | Host slot and host load gate | Modify |
| `skills/quality_check/resources/scripts/verify_polyglot_registry.py` | Generic capability loop, heartbeat, runner entry | Modify |
| `skills/web-quality-check/resources/scripts/validate_web_quality.py` | Web capability loop | Modify |
| `scripts/_worktree_storage.py` | `worktree_tokens` | Modify |
| `scripts/agy_dispatch.py` | Apply tokens to the launch environment | Modify |
| `skills/dev-implementation/resources/scripts/run_task_checks.py` | Apply tokens to the check environment | Modify |
| `scripts/verify.sh` | `VERIFY_SH_WORKERS`; register the new suites | Modify |
| `skills/dev-implementation/references/worker-execution-rules.md` | Wait rule | Modify |
| `skills/quality_check/references/gate4-speed-guide.md` | Settings and tokens reference | Modify |
| `docs/tmp/*-gate4-speed-plan-prompt.md` (5 files) | Adoption step per repository | Modify |
| `tests/test_ghc_load_gate.py` | Unit tests of the gate | Create |
| `tests/test_ghc_runner_integration.py` | Runner-level tests, generic and web | Create |
| `tests/test_ghc_worktree_tokens.py` | Token tests | Create |
| `tests/test_ghc_docs_and_rules.py` | Contract tests for rule, guide and `verify.sh` | Create |

---

### Task 1: Host Load Gate Core

**Files:**

- Modify: `skills/quality_check/resources/scripts/_host_heavy_semaphore.py`
- Modify: `scripts/verify.sh` (suite registry, after the section 35 rows)
- Test: `tests/test_ghc_load_gate.py`

**Interfaces:**

- Consumes: nothing from other tasks.
- Produces, all in `_host_heavy_semaphore`:
  - `class HostBusyError(Exception)` with attributes `reason: str`, `waited_seconds: float`
  - `@dataclass(frozen=True) class HostLoadGate(max_load_ratio: float, memory_level: int, wait_seconds: float, poll_seconds: float = 5.0)`
  - `resolve_host_load_gate(env: Mapping[str, str] | None = None) -> HostLoadGate | None`
  - `host_busy_reason(gate: HostLoadGate) -> str | None`
  - `wait_for_host_capacity(gate, *, heartbeat_interval=15.0, is_aborted=None, on_wait_tick=None, sleep=time.sleep, clock=time.monotonic) -> float`
  - `reset_host_wait_budget() -> None`
  - `acquire_heavy_capability_slot(..., load_gate: HostLoadGate | None = None, on_load_wait_tick: Callable[[], None] | None = None)`

- [x] **Step 1: Write the failing tests**

Create `tests/test_ghc_load_gate.py`:

```python
"""Unit tests for the host load gate in _host_heavy_semaphore.

Covers:
- GHC-HP-01: below the thresholds the gate returns at once
- GHC-HP-02: busy then idle waits, ticks, then returns
- GHC-EC-01: busy for the whole budget raises HostBusyError and never yields the slot
- GHC-EC-02: settings parsing, defaults and disabled signals
- GHC-EC-03: the wait budget is shared across calls in one process
- GHC-FR-01: unreadable host signals never block
- GHC-FR-02: an abort during the wait raises HeavySlotAbortedError
- GHC-AR-01: the gate is off in test environments unless set explicitly
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"


def _sem() -> Any:
    if str(QC_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(QC_SCRIPTS))
    return importlib.import_module("_host_heavy_semaphore")


class FakeClock:
    """A clock whose sleep advances time, so waits run instantly."""

    def __init__(self) -> None:
        self.now = 0.0

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture(autouse=True)
def _fresh_budget() -> None:
    _sem().reset_host_wait_budget()


def _gate(sem: Any, **overrides: Any) -> Any:
    values = {"max_load_ratio": 1.0, "memory_level": 2, "wait_seconds": 600.0}
    values.update(overrides)
    return sem.HostLoadGate(**values)


def test_ghc_hp_01_idle_host_returns_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    sem = _sem()
    monkeypatch.setattr(sem, "_read_load_ratio", lambda: 0.5)
    monkeypatch.setattr(sem, "_read_memory_pressure_level", lambda: 1)
    fake = FakeClock()
    ticks: list[int] = []

    waited = sem.wait_for_host_capacity(
        _gate(sem),
        on_wait_tick=lambda: ticks.append(1),
        sleep=fake.sleep,
        clock=fake.clock,
    )

    assert waited == 0.0
    assert ticks == []


def test_ghc_hp_02_busy_then_idle_waits_and_ticks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sem = _sem()
    fake = FakeClock()
    monkeypatch.setattr(
        sem, "_read_load_ratio", lambda: 2.0 if fake.now < 40.0 else 0.4
    )
    monkeypatch.setattr(sem, "_read_memory_pressure_level", lambda: 1)
    ticks: list[float] = []

    waited = sem.wait_for_host_capacity(
        _gate(sem),
        heartbeat_interval=15.0,
        on_wait_tick=lambda: ticks.append(fake.now),
        sleep=fake.sleep,
        clock=fake.clock,
    )

    assert 40.0 <= waited <= 45.0
    assert len(ticks) >= 2


@pytest.mark.parametrize(
    ("load", "memory", "expected"),
    [
        (2.0, 1, "load ratio 2.00 above 1.00"),
        (0.2, 2, "memory pressure level 2 at or above 2"),
        (0.2, 4, "memory pressure level 4 at or above 2"),
    ],
)
def test_ghc_ec_01_busy_for_whole_budget_raises(
    monkeypatch: pytest.MonkeyPatch, load: float, memory: int, expected: str
) -> None:
    sem = _sem()
    monkeypatch.setattr(sem, "_read_load_ratio", lambda: load)
    monkeypatch.setattr(sem, "_read_memory_pressure_level", lambda: memory)
    fake = FakeClock()

    with pytest.raises(sem.HostBusyError) as caught:
        sem.wait_for_host_capacity(
            _gate(sem, wait_seconds=30.0), sleep=fake.sleep, clock=fake.clock
        )

    assert caught.value.reason == expected
    assert 30.0 <= caught.value.waited_seconds <= 35.0


def test_ghc_ec_01_slot_is_released_and_body_never_runs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    sem = _sem()
    monkeypatch.setattr(sem, "_read_load_ratio", lambda: 9.0)
    monkeypatch.setattr(sem, "_read_memory_pressure_level", lambda: 1)
    entered: list[int] = []

    with pytest.raises(sem.HostBusyError):
        with sem.acquire_heavy_capability_slot(
            slot_count=1,
            lock_dir=tmp_path,
            load_gate=_gate(sem, wait_seconds=0.0),
        ):
            entered.append(1)

    assert entered == []
    monkeypatch.setattr(sem, "_read_load_ratio", lambda: 0.1)
    with sem.acquire_heavy_capability_slot(
        slot_count=1, lock_dir=tmp_path, load_gate=_gate(sem)
    ) as slot:
        assert slot == 1


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({}, (1.0, 2, 600.0)),
        ({"D3NEXUS_HOST_LOAD_MAX": "1.5"}, (1.5, 2, 600.0)),
        ({"D3NEXUS_HOST_LOAD_MAX": "-3"}, (1.0, 2, 600.0)),
        ({"D3NEXUS_HOST_LOAD_MAX": "nan"}, (1.0, 2, 600.0)),
        ({"D3NEXUS_HOST_LOAD_MAX": "abc"}, (1.0, 2, 600.0)),
        ({"D3NEXUS_HOST_MEMORY_GATE": "4"}, (1.0, 4, 600.0)),
        ({"D3NEXUS_HOST_MEMORY_GATE": "0"}, (1.0, 0, 600.0)),
        ({"D3NEXUS_HOST_MEMORY_GATE": "1"}, (1.0, 2, 600.0)),
        ({"D3NEXUS_HOST_MEMORY_GATE": "3"}, (1.0, 2, 600.0)),
        ({"D3NEXUS_HOST_MEMORY_GATE": "high"}, (1.0, 2, 600.0)),
        ({"D3NEXUS_HOST_LOAD_WAIT": "90"}, (1.0, 2, 90.0)),
        ({"D3NEXUS_HOST_LOAD_WAIT": "0"}, (1.0, 2, 0.0)),
        ({"D3NEXUS_HOST_LOAD_WAIT": "-1"}, (1.0, 2, 600.0)),
        ({"D3NEXUS_HOST_LOAD_MAX": "0"}, (0.0, 2, 600.0)),
    ],
)
def test_ghc_ec_02_settings_are_parsed_with_safe_defaults(
    env: dict[str, str], expected: tuple[float, int, float]
) -> None:
    sem = _sem()

    gate = sem.resolve_host_load_gate(env)

    assert gate is not None
    assert (gate.max_load_ratio, gate.memory_level, gate.wait_seconds) == expected
    assert gate.poll_seconds == 5.0


def test_ghc_ec_02_both_signals_off_means_no_gate() -> None:
    sem = _sem()

    gate = sem.resolve_host_load_gate(
        {"D3NEXUS_HOST_LOAD_MAX": "0", "D3NEXUS_HOST_MEMORY_GATE": "0"}
    )

    assert gate is None


def test_ghc_ec_02_disabled_load_signal_is_never_sampled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sem = _sem()

    def _must_not_run() -> float:
        raise AssertionError("load sampled while disabled")

    monkeypatch.setattr(sem, "_read_load_ratio", _must_not_run)
    monkeypatch.setattr(sem, "_read_memory_pressure_level", lambda: 1)

    assert sem.host_busy_reason(_gate(sem, max_load_ratio=0.0)) is None


def test_ghc_ec_03_wait_budget_is_shared_within_one_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sem = _sem()
    fake = FakeClock()
    monkeypatch.setattr(sem, "_read_memory_pressure_level", lambda: 1)
    monkeypatch.setattr(
        sem, "_read_load_ratio", lambda: 2.0 if fake.now < 20.0 else 0.4
    )
    first = sem.wait_for_host_capacity(
        _gate(sem, wait_seconds=30.0), sleep=fake.sleep, clock=fake.clock
    )
    monkeypatch.setattr(sem, "_read_load_ratio", lambda: 2.0)
    start = fake.now

    with pytest.raises(sem.HostBusyError):
        sem.wait_for_host_capacity(
            _gate(sem, wait_seconds=30.0), sleep=fake.sleep, clock=fake.clock
        )

    assert first >= 20.0
    assert fake.now - start <= 30.0 - first + 5.0


def test_ghc_fr_01_unreadable_signals_never_block(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sem = _sem()
    monkeypatch.setattr(sem, "_read_load_ratio", lambda: None)
    monkeypatch.setattr(sem, "_read_memory_pressure_level", lambda: None)

    assert sem.host_busy_reason(_gate(sem)) is None


def test_ghc_fr_01_readers_swallow_platform_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sem = _sem()

    def _raise() -> tuple[float, float, float]:
        raise OSError("no load average")

    monkeypatch.setattr(sem.os, "getloadavg", _raise, raising=False)
    monkeypatch.setattr(sem.sys, "platform", "linux")

    assert sem._read_load_ratio() is None
    assert sem._read_memory_pressure_level() is None


def test_ghc_fr_02_abort_during_wait_raises_abort_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sem = _sem()
    monkeypatch.setattr(sem, "_read_load_ratio", lambda: 2.0)
    monkeypatch.setattr(sem, "_read_memory_pressure_level", lambda: 1)
    fake = FakeClock()

    with pytest.raises(sem.HeavySlotAbortedError):
        sem.wait_for_host_capacity(
            _gate(sem),
            is_aborted=lambda: fake.now >= 1.0,
            sleep=fake.sleep,
            clock=fake.clock,
        )

    assert fake.now <= 1.5


@pytest.mark.parametrize(
    "marker", [{"VERIFY_SH_ACTIVE": "1"}, {"PYTEST_CURRENT_TEST": "x::y (call)"}]
)
def test_ghc_ar_01_gate_is_off_in_test_environments_unless_explicit(
    marker: dict[str, str],
) -> None:
    sem = _sem()

    assert sem.resolve_host_load_gate(dict(marker)) is None
    assert (
        sem.resolve_host_load_gate({**marker, "D3NEXUS_HOST_LOAD_MAX": "1.0"})
        is not None
    )
    assert (
        sem.resolve_host_load_gate({**marker, "D3NEXUS_HOST_MEMORY_GATE": "4"})
        is not None
    )
```

- [x] **Step 2: Run the tests and confirm they fail**

Run: `python3 -m pytest tests/test_ghc_load_gate.py -q`
Expected: every test fails with `AttributeError: module '_host_heavy_semaphore' has no attribute 'reset_host_wait_budget'`.

- [x] **Step 3: Implement the gate**

In `skills/quality_check/resources/scripts/_host_heavy_semaphore.py`, extend the imports:

```python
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
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
```

Add after `_UNSUPPORTED_FLOCK_ERRNOS`:

```python
DEFAULT_HOST_LOAD_MAX = 1.0
DEFAULT_HOST_MEMORY_LEVEL = 2
DEFAULT_HOST_LOAD_WAIT_SECONDS = 600.0
HOST_LOAD_POLL_SECONDS = 5.0
_HOST_MEMORY_LEVELS: frozenset[int] = frozenset({0, 2, 4})
_ABORT_POLL_SECONDS = 0.25
_WAIT_BUDGET_LOCK = threading.Lock()
_wait_spent_seconds = 0.0
```

Add after `class HeavySlotAbortedError`:

```python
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
```

Add after `is_heavy_capability`:

```python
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
    """Forget the wait time already spent by this process (tests only)."""
    global _wait_spent_seconds
    with _WAIT_BUDGET_LOCK:
        _wait_spent_seconds = 0.0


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

    The wait budget is shared by every call in this process. Raises HostBusyError
    when it runs out and HeavySlotAbortedError when the run is aborted.
    """
    global _wait_spent_seconds
    with _WAIT_BUDGET_LOCK:
        budget = max(0.0, gate.wait_seconds - _wait_spent_seconds)
    start = clock()
    last_tick = start
    next_sample = start
    try:
        while True:
            now = clock()
            if now >= next_sample:
                reason = host_busy_reason(gate)
                if reason is None:
                    return now - start
                if now - start >= budget:
                    raise HostBusyError(reason, now - start)
                next_sample = now + gate.poll_seconds
            if is_aborted is not None and is_aborted():
                raise HeavySlotAbortedError("aborted while waiting for host load")
            if on_wait_tick is not None and (now - last_tick) >= heartbeat_interval:
                on_wait_tick()
                last_tick = now
            sleep(max(0.01, min(_ABORT_POLL_SECONDS, next_sample - now)))
    finally:
        with _WAIT_BUDGET_LOCK:
            _wait_spent_seconds += max(0.0, clock() - start)
```

Change the signature of `acquire_heavy_capability_slot` by adding two keyword parameters after
`on_wait_tick`:

```python
    on_wait_tick: Callable[[], None] | None = None,
    load_gate: HostLoadGate | None = None,
    on_load_wait_tick: Callable[[], None] | None = None,
) -> Iterator[int | None]:
```

Replace the final `try:` / `yield acquired_slot` of that function with:

```python
    try:
        if load_gate is not None:
            wait_for_host_capacity(
                load_gate,
                heartbeat_interval=hb_interval,
                is_aborted=is_aborted,
                on_wait_tick=on_load_wait_tick,
            )
        yield acquired_slot
    finally:
```

The existing `finally` body (unlock and close) stays as it is. The early `yield None` paths
(slot count 0, lock infrastructure unavailable) are not touched, so the gate runs only when a
slot is really held.

- [x] **Step 4: Run the tests and confirm they pass**

Run: `python3 -m pytest tests/test_ghc_load_gate.py tests/test_gfhs_semaphore_and_estimator.py -q`
Expected: all pass, including `GFHS-AR-01` (stdlib purity).

- [x] **Step 5: Register the suite and run static checks**

In `scripts/verify.sh`, after the line
`("35", "pytest", "tests/test_lte_docs_and_rules.py", 15, False),` add:

```python

    # 36. Gate 4 Host Contention suites
    ("36", "pytest", "tests/test_ghc_load_gate.py", 15, False),
```

Run:

```bash
ruff check skills/quality_check/resources/scripts/_host_heavy_semaphore.py tests/test_ghc_load_gate.py
ruff format --check skills/quality_check/resources/scripts/_host_heavy_semaphore.py tests/test_ghc_load_gate.py
ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py
mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py
mypy skills/quality_check/resources/scripts/_host_heavy_semaphore.py
```

Expected: no new findings compared with the same commands on `main`. The two long commands
are the registered `lint` and `type_check` capabilities of the kit. If `ruff format --check`
reports a file, run `ruff format` on it and re-run.

- [x] **Step 6: Commit**

```bash
git add skills/quality_check/resources/scripts/_host_heavy_semaphore.py tests/test_ghc_load_gate.py scripts/verify.sh
git commit -m "[GATE4_HOST_CONTENTION] Add host load gate to the heavy-slot semaphore" -m "- Sample load ratio and macOS memory pressure after a slot is held
- Raise HostBusyError when the shared wait budget runs out
- Keep the gate off in test environments unless set explicitly"
```

---

### Task 2: Map a Busy Host to BLOCKED in Both Capability Loops

**Files:**

- Modify: `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
  (`_QualityRunCoordinator.emit_heartbeat`, `_write_run_state`, `_run_capability_subprocess`,
  the `capability_blocked` branch of the capability loop, the `proc_hooks` map of
  `_execute_web_provider`)
- Modify: `skills/web-quality-check/resources/scripts/validate_web_quality.py`
  (imports, slot acquisition in `run_capabilities`, a new `except HostBusyError`)
- Modify: `scripts/verify.sh` (suite registry)
- Test: `tests/test_ghc_runner_integration.py`

**Interfaces:**

- Consumes from Task 1: `HostBusyError`, `resolve_host_load_gate`,
  `acquire_heavy_capability_slot(..., load_gate=, on_load_wait_tick=)`.
- Produces:
  - Check summary format: `host_busy: <capability> not evaluated; <reason> after waiting <n>s; retry when the host is idle`
  - Blocker entry `{"code": "host_busy", "capability": <name>, "message": <summary>}`
  - `emit_heartbeat(..., waiting_for_host_load: bool = False)` with stderr suffix
    ` [waiting for host load]` and run-state field `waiting_for_host_load`
  - `proc_hooks["on_load_wait_tick"]` for the web provider

- [x] **Step 1: Write the failing tests**

Create `tests/test_ghc_runner_integration.py`:

```python
"""Runner-level tests: a busy host yields BLOCKED / host_busy in both capability loops.

Covers:
- GHC-HP-03: an idle host runs heavy capabilities normally (generic and web loops)
- GHC-EC-04: a busy host blocks the first heavy capability with code host_busy and
  never starts it (generic and web loops)
- GHC-EC-05: later heavy capabilities are skipped after the host_busy capability
- GHC-HP-04: the heartbeat line carries the host-load marker
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
WEB_SCRIPTS = REPO_ROOT / "skills" / "web-quality-check" / "resources" / "scripts"
VERIFY_SCRIPT = QC_SCRIPTS / "verify_polyglot_registry.py"

PYTHON_SKILL = "d3nexus:python-quality-check"
WEB_SKILL = "d3nexus:web-quality-check"
ALL_PROFILES = ["pr", "epic", "scheduled", "release"]
BUSY = {
    "D3NEXUS_HOST_LOAD_MAX": "0.000000001",
    "D3NEXUS_HOST_MEMORY_GATE": "0",
    "D3NEXUS_HOST_LOAD_WAIT": "0",
}
IDLE = {
    "D3NEXUS_HOST_LOAD_MAX": "1000000",
    "D3NEXUS_HOST_MEMORY_GATE": "0",
    "D3NEXUS_HOST_LOAD_WAIT": "0",
}


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test Engineer",
            "-c",
            "user.email=test@example.com",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )


def _command(name: str) -> list[str]:
    """Return a capability command that writes build/markers/<name> and exits 0."""
    script = (
        "import pathlib\n"
        "marks = pathlib.Path('build/markers')\n"
        "marks.mkdir(parents=True, exist_ok=True)\n"
        f"(marks / '{name}').write_text('ran')\n"
    )
    return [sys.executable, "-c", script]


def _make_repo(
    root: Path,
    *,
    provider_id: str,
    skill: str,
    manifest_name: str,
    manifest: Mapping[str, Any],
) -> Path:
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    quality = root / ".agents" / "quality"
    quality.mkdir(parents=True)
    registry = {
        "schema_version": 1,
        "providers": [
            {
                "id": provider_id,
                "skill": skill,
                "required": True,
                "profiles": ALL_PROFILES,
            }
        ],
    }
    (quality / "check_quality.json").write_text(json.dumps(registry), encoding="utf-8")
    (quality / manifest_name).write_text(
        json.dumps({"schema_version": 1, **manifest}), encoding="utf-8"
    )
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "Initial fixture")
    return root


def _python_repo(root: Path) -> Path:
    names = ["format", "lint", "test", "coverage", "contracts"]
    caps: dict[str, Any] = {name: _command(name) for name in names}
    caps["coverage"] = {"command": _command("coverage"), "threshold": 0.0}
    return _make_repo(
        root,
        provider_id="python-core",
        skill=PYTHON_SKILL,
        manifest_name="python-quality.json",
        manifest={
            "heavy_capabilities": ["test", "coverage"],
            "capabilities": caps,
            "profiles": {profile: names for profile in ALL_PROFILES},
        },
    )


def _web_repo(root: Path) -> Path:
    names = ["type_check", "lint", "test_unit", "test_e2e"]
    return _make_repo(
        root,
        provider_id="web-quality",
        skill=WEB_SKILL,
        manifest_name="web-quality.json",
        manifest={
            "capabilities": {name: _command(name) for name in names},
            "profiles": {"epic": names},
        },
    )


def _run(
    repo: Path, profile: str, extra_env: Mapping[str, str]
) -> tuple[subprocess.CompletedProcess[str], dict[str, Any]]:
    env = {
        **os.environ,
        "D3NEXUS_LOCK_DIR": str(repo.parent / "locks"),
        **extra_env,
    }
    proc = subprocess.run(
        [
            sys.executable,
            str(VERIFY_SCRIPT),
            str(repo / ".agents" / "quality" / "check_quality.json"),
            "--profile",
            profile,
            "--execute",
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.stdout.strip(), proc.stderr
    return proc, json.loads(proc.stdout)


def _provider(result: Mapping[str, Any], provider_id: str) -> dict[str, Any]:
    providers: list[dict[str, Any]] = result["aggregated"]["providers"]
    return next(p for p in providers if p["provider_id"] == provider_id)


def _checks(provider: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    return {c["id"]: c for c in provider["checks"]}


def _codes(provider: Mapping[str, Any], capability: str) -> list[str]:
    return [
        str(b.get("code"))
        for b in provider["blockers"]
        if isinstance(b, dict) and b.get("capability") == capability
    ]


def _markers(repo: Path) -> set[str]:
    return {p.name for p in (repo / "build" / "markers").glob("*")}


def _require_positive_load() -> None:
    if not hasattr(os, "getloadavg") or os.getloadavg()[0] <= 0.0:
        pytest.skip("host reports no positive load average")


def test_ghc_hp_03_idle_host_runs_generic_loop(tmp_path: Path) -> None:
    repo = _python_repo(tmp_path / "repo")

    proc, result = _run(repo, "epic", IDLE)

    provider = _provider(result, "python-core")
    assert proc.returncode == 0, proc.stderr
    assert provider["status"] == "PASS"
    assert _markers(repo) == {"format", "lint", "test", "coverage", "contracts"}


def test_ghc_hp_03_idle_host_runs_web_loop(tmp_path: Path) -> None:
    repo = _web_repo(tmp_path / "repo")

    _, result = _run(repo, "epic", IDLE)

    assert {"test_unit", "test_e2e"} <= _markers(repo)
    checks = _checks(_provider(result, "web-quality"))
    assert checks["test_unit"]["status"] == "PASS"


def test_ghc_ec_04_busy_host_blocks_generic_loop(tmp_path: Path) -> None:
    _require_positive_load()
    repo = _python_repo(tmp_path / "repo")

    proc, result = _run(repo, "epic", BUSY)

    provider = _provider(result, "python-core")
    checks = _checks(provider)
    assert proc.returncode != 0
    assert provider["status"] == "BLOCKED"
    assert checks["test"]["status"] == "BLOCKED"
    assert checks["test"]["summary"].startswith("host_busy: test not evaluated; ")
    assert checks["test"]["summary"].endswith("retry when the host is idle")
    assert _codes(provider, "test") == ["host_busy"]
    assert _markers(repo) == {"format", "lint"}


def test_ghc_ec_05_later_heavy_capability_is_skipped(tmp_path: Path) -> None:
    _require_positive_load()
    repo = _python_repo(tmp_path / "repo")

    _, result = _run(repo, "epic", BUSY)

    provider = _provider(result, "python-core")
    assert _checks(provider)["coverage"]["status"] == "BLOCKED"
    assert _codes(provider, "coverage") == ["skipped_after_failure"]


def test_ghc_ec_04_busy_host_blocks_web_loop(tmp_path: Path) -> None:
    _require_positive_load()
    repo = _web_repo(tmp_path / "repo")

    _, result = _run(repo, "epic", BUSY)

    provider = _provider(result, "web-quality")
    checks = _checks(provider)
    assert checks["test_unit"]["status"] == "BLOCKED"
    assert checks["test_unit"]["summary"].startswith(
        "host_busy: test_unit not evaluated; "
    )
    assert "host_busy" in _codes(provider, "test_unit")
    assert _markers(repo) == {"type_check", "lint"}


def test_ghc_hp_04_heartbeat_line_carries_the_host_load_marker(
    capsys: pytest.CaptureFixture[str],
) -> None:
    for directory in (QC_SCRIPTS, WEB_SCRIPTS):
        if str(directory) not in sys.path:
            sys.path.insert(0, str(directory))
    spec = importlib.util.spec_from_file_location("_ghc_vpr", VERIFY_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    coordinator = object.__new__(module._QualityRunCoordinator)
    coordinator.start_monotonic = 0.0
    coordinator.heartbeat_interval = 15.0
    coordinator.step_total = 3
    coordinator.repo_root = None

    coordinator.emit_heartbeat("python-core", "test", 2, waiting_for_host_load=True)
    coordinator.emit_heartbeat("python-core", "test", 2)

    lines = capsys.readouterr().err.strip().splitlines()
    assert lines[0].endswith(" [waiting for host load]")
    assert "waiting for host" not in lines[1]
```

- [x] **Step 2: Run the tests and confirm they fail**

Run: `python3 -m pytest tests/test_ghc_runner_integration.py -q`
Expected: the two `hp_03` tests pass (nothing changed for an idle host); the three busy-host
tests fail because the heavy capability ran (`test` is in the markers, status `PASS`);
`hp_04` fails with `TypeError: ... unexpected keyword argument 'waiting_for_host_load'`.

- [x] **Step 3: Extend the heartbeat**

In `verify_polyglot_registry.py`, change `emit_heartbeat`:

```python
    def emit_heartbeat(
        self,
        provider: str,
        capability: str,
        step_index: int,
        *,
        waiting_for_host_slot: bool = False,
        waiting_for_host_load: bool = False,
    ) -> None:
        elapsed = max(0.0, time.monotonic() - self.start_monotonic)
        elapsed_str = (
            f"{round(elapsed)}" if self.heartbeat_interval >= 1.0 else f"{elapsed:.1f}"
        )
        if waiting_for_host_load:
            wait_suffix = " [waiting for host load]"
        elif waiting_for_host_slot:
            wait_suffix = " [waiting for host slot]"
        else:
            wait_suffix = ""
        sys.stderr.write(
            f"[quality_check] {step_index}/{self.step_total} "
            f"{provider}:{capability} ({elapsed_str}s elapsed){wait_suffix}\n"
        )
        sys.stderr.flush()
        self._write_run_state(
            status="running",
            provider=provider,
            capability=capability,
            step_index=step_index,
            finished_at=None,
            waiting_for_host_slot=waiting_for_host_slot,
            waiting_for_host_load=waiting_for_host_load,
        )
```

In `_write_run_state`, add the keyword parameter `waiting_for_host_load: bool = False` after
`waiting_for_host_slot: bool = False`, and add this entry to the `entry` dictionary directly
after the `"waiting_for_host_slot"` line:

```python
            "waiting_for_host_load": bool(waiting_for_host_load),
```

- [x] **Step 4: Map the busy host in the generic loop**

In `verify_polyglot_registry.py`, extend the import from `_host_heavy_semaphore`:

```python
from _host_heavy_semaphore import (  # type: ignore[import-not-found]  # noqa: E402
    HeavySlotAbortedError,
    HostBusyError,
    acquire_heavy_capability_slot,
    is_heavy_capability,
    is_lock_dir_already_held,
    resolve_heavy_slot_count,
    resolve_host_load_gate,
    resolve_lock_dir,
)
```

In `_run_capability_subprocess`, add after the `_on_wait_tick` function:

```python
    def _on_load_wait_tick() -> None:
        nonlocal waited_for_slot
        waited_for_slot = True
        coordinator.emit_heartbeat(
            provider=provider_id,
            capability=cap_name,
            step_index=step_idx,
            waiting_for_host_load=True,
        )
```

In the `acquire_heavy_capability_slot(...)` call of that function, add two arguments after
`on_wait_tick=_on_wait_tick,`:

```python
            load_gate=resolve_host_load_gate(),
            on_load_wait_tick=_on_load_wait_tick,
```

Add this handler directly after the `except HeavySlotAbortedError:` block and before
`except OSError as exc:`:

```python
    except HostBusyError as busy:
        cap_duration = round(time.time() - cap_start, 3)
        summary = (
            f"host_busy: {cap_name} not evaluated; {busy.reason} after waiting "
            f"{round(busy.waited_seconds)}s; retry when the host is idle"
        )
        run_log_file.write_text(
            f"$ {' '.join(substituted_cmd)}\n\n--- HOST BUSY ---\n{summary}\n",
            encoding="utf-8",
        )
        _copy_file_atomic(run_log_file, compat_log_file)
        return "BLOCKED", summary, cap_duration
```

In the capability loop, replace the blocker of the `elif c_status == "BLOCKED" and
overall_status != "FAIL":` branch:

```python
            elif c_status == "BLOCKED" and overall_status != "FAIL":
                overall_status = "BLOCKED"
                blockers.append(
                    {
                        "code": (
                            "host_busy"
                            if summary.startswith("host_busy: ")
                            else "capability_blocked"
                        ),
                        "capability": cap_name,
                        "message": summary,
                    }
                )
```

- [x] **Step 5: Map the busy host in the web loop**

In `verify_polyglot_registry.py`, inside `_execute_web_provider`, add after
`_on_web_slot_acquired`:

```python
    def _on_web_load_wait_tick() -> None:
        step = running
        if step is not None:
            coordinator.emit_heartbeat(
                provider=p_id,
                capability=step[0],
                step_index=step[1],
                waiting_for_host_load=True,
            )
```

and add this entry to the `proc_hooks` dictionary after `"on_slot_acquired"`:

```python
                "on_load_wait_tick": _on_web_load_wait_tick,
```

In `validate_web_quality.py`, extend the import from `_host_heavy_semaphore` with
`HostBusyError` and `resolve_host_load_gate` (alphabetical order, same style as the existing
list). In `run_capabilities`, add after the `on_slot_acquired_hook` assignment:

```python
            on_load_wait_tick_hook = (
                proc_hooks.get("on_load_wait_tick") if proc_hooks is not None else None
            )
```

Add two arguments to the `acquire_heavy_capability_slot(...)` call after
`on_wait_tick=on_wait_tick_hook,`:

```python
                    load_gate=resolve_host_load_gate(),
                    on_load_wait_tick=on_load_wait_tick_hook,
```

Add this handler directly after the `except HeavySlotAbortedError:` block:

```python
            except HostBusyError as busy:
                check_duration = round(time.time() - check_start, 3)
                check_status = "BLOCKED"
                summary = (
                    f"host_busy: {cap_name} not evaluated; {busy.reason} after waiting "
                    f"{round(busy.waited_seconds)}s; retry when the host is idle"
                )
                log_file.write_text(
                    f"$ {' '.join(substituted_cmd)}\nHOST BUSY: {summary}\n",
                    encoding="utf-8",
                )
                blockers.append(_finding("host_busy", summary, capability=cap_name))
```

- [x] **Step 6: Run the tests and confirm they pass**

Run:

```bash
python3 -m pytest tests/test_ghc_runner_integration.py tests/test_ghc_load_gate.py -q
python3 -m pytest tests/test_g4t_fail_fast_and_web_steps.py tests/test_gfhs_semaphore_and_estimator.py tests/test_g4t_verify_flags.py -q
```

Expected: all pass. The second command proves the existing fail-fast, semaphore and flag
suites are unaffected.

- [x] **Step 7: Register the suite and run static checks**

In `scripts/verify.sh`, add under the section 36 row from Task 1:

```python
    ("36", "pytest", "tests/test_ghc_runner_integration.py", 15, False),
```

Run:

```bash
ruff check skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/validate_web_quality.py tests/test_ghc_runner_integration.py
ruff format --check skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/validate_web_quality.py tests/test_ghc_runner_integration.py
ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py
mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py
```

Expected: no new findings compared with the same commands on `main`.

- [x] **Step 8: Commit**

```bash
git add skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/validate_web_quality.py tests/test_ghc_runner_integration.py scripts/verify.sh
git commit -m "[GATE4_HOST_CONTENTION] Report a busy host as BLOCKED host_busy" -m "- Pass the host load gate to slot acquisition in both capability loops
- Map HostBusyError to BLOCKED with blocker code host_busy
- Mark heartbeat lines and run state while waiting for host load"
```

---

### Task 3: Worktree Isolation Tokens

**Files:**

- Modify: `scripts/_worktree_storage.py` (new function next to `build_toolchain_env`)
- Modify: `scripts/agy_dispatch.py` (`_isolate_launch_env`)
- Modify: `skills/dev-implementation/resources/scripts/run_task_checks.py` (`kit_env`)
- Modify: `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (`main`)
- Modify: `scripts/verify.sh` (suite registry)
- Test: `tests/test_ghc_worktree_tokens.py`

**Interfaces:**

- Consumes: nothing from other tasks.
- Produces: `_worktree_storage.worktree_tokens(path: Path) -> dict[str, str]` returning
  `D3NEXUS_WORKTREE_ID` (8 hex characters) always and `D3NEXUS_SLOT` (digits) only when the
  working tree directory is named `<anything>-slot-<n>`; `{}` when the path cannot be resolved.

- [x] **Step 1: Write the failing tests**

Create `tests/test_ghc_worktree_tokens.py`:

```python
"""Tests for the worktree isolation tokens.

Covers:
- GHC-HP-05: a slot worktree yields its slot number and a worktree id
- GHC-HP-06: a primary checkout yields a worktree id and no slot
- GHC-EC-06: different worktrees yield different ids; a subdirectory yields its tree's id
- GHC-EC-07: kit environments replace inherited tokens
- GHC-FR-03: an unresolvable path yields no tokens
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
RUN_TASK_CHECKS = (
    REPO_ROOT
    / "skills"
    / "dev-implementation"
    / "resources"
    / "scripts"
    / "run_task_checks.py"
)


def _load(name: str, path: Path) -> ModuleType:
    if str(path.parent) not in sys.path:
        sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _ws() -> ModuleType:
    return _load("_ghc_worktree_storage", SCRIPTS_DIR / "_worktree_storage.py")


def _tree(root: Path) -> Path:
    root.mkdir(parents=True)
    (root / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
    return root


def test_ghc_hp_05_slot_worktree_yields_slot_and_id(tmp_path: Path) -> None:
    tree = _tree(tmp_path / ".worktrees" / "demo_epic-slot-3")

    tokens = _ws().worktree_tokens(tree)

    assert tokens["D3NEXUS_SLOT"] == "3"
    assert re.fullmatch(r"[0-9a-f]{8}", tokens["D3NEXUS_WORKTREE_ID"])


def test_ghc_hp_06_primary_checkout_yields_id_only(tmp_path: Path) -> None:
    tree = _tree(tmp_path / "project")

    tokens = _ws().worktree_tokens(tree)

    assert set(tokens) == {"D3NEXUS_WORKTREE_ID"}


def test_ghc_ec_06_ids_differ_per_tree_and_follow_the_tree_root(tmp_path: Path) -> None:
    ws = _ws()
    one = _tree(tmp_path / ".worktrees" / "demo_epic-slot-1")
    two = _tree(tmp_path / ".worktrees" / "demo_epic-slot-2")
    nested = one / "src" / "pkg"
    nested.mkdir(parents=True)

    assert (
        ws.worktree_tokens(one)["D3NEXUS_WORKTREE_ID"]
        != ws.worktree_tokens(two)["D3NEXUS_WORKTREE_ID"]
    )
    assert ws.worktree_tokens(nested) == ws.worktree_tokens(one)


def test_ghc_ec_07_task_check_env_replaces_inherited_tokens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tree = _tree(tmp_path / ".worktrees" / "demo_epic-slot-2")
    monkeypatch.setenv("D3NEXUS_SLOT", "9")
    monkeypatch.setenv("D3NEXUS_WORKTREE_ID", "stale000")
    checks = _load("_ghc_run_task_checks", RUN_TASK_CHECKS)

    env = checks.kit_env(tree)

    assert env["D3NEXUS_SLOT"] == "2"
    assert env["D3NEXUS_WORKTREE_ID"] != "stale000"


def test_ghc_ec_07_dispatch_env_replaces_inherited_tokens(tmp_path: Path) -> None:
    tree = _tree(tmp_path / "project")
    dispatch = _load("_ghc_agy_dispatch", SCRIPTS_DIR / "agy_dispatch.py")

    env = dispatch._isolate_launch_env(
        tree,
        {
            "D3NEXUS_SLOT": "9",
            "D3NEXUS_WORKTREE_ID": "stale000",
            "PATH": "/usr/bin:/bin",
            "HOME": str(tmp_path),
        },
    )

    assert "D3NEXUS_SLOT" not in env
    assert re.fullmatch(r"[0-9a-f]{8}", env["D3NEXUS_WORKTREE_ID"])
    assert env["D3NEXUS_WORKTREE_ID"] != "stale000"


def test_ghc_fr_03_unresolvable_path_yields_no_tokens(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ws = _ws()

    def _raise(_path: object) -> str:
        raise OSError("cannot resolve")

    with monkeypatch.context() as scoped:
        scoped.setattr(ws.os.path, "realpath", _raise)
        tokens = ws.worktree_tokens(tmp_path)

    assert tokens == {}
```

- [x] **Step 2: Run the tests and confirm they fail**

Run: `python3 -m pytest tests/test_ghc_worktree_tokens.py -q`
Expected: all fail with `AttributeError: module '_ghc_worktree_storage' has no attribute 'worktree_tokens'`,
except the two `ec_07` tests, which fail on the token assertions.

- [x] **Step 3: Implement `worktree_tokens`**

In `scripts/_worktree_storage.py`, add directly before `def build_toolchain_env`. Add
`import hashlib` and `import re` to the module imports if either is missing; `os`, `Mapping`
and `Path` are already imported.

```python
WORKTREE_TOKEN_KEYS: tuple[str, ...] = ("D3NEXUS_WORKTREE_ID", "D3NEXUS_SLOT")
_SLOT_DIR_RE = re.compile(r"-slot-(\d+)$")


def worktree_tokens(path: Path) -> dict[str, str]:
    """Return the isolation tokens of the working tree that contains `path`.

    `D3NEXUS_WORKTREE_ID` is unique per working tree on the host. `D3NEXUS_SLOT` is
    present only inside a pool slot worktree (`<epic_dir>-slot-<n>`). Test fixtures key
    shared run-time state (schemas, ports, temp paths) on these values.
    """
    try:
        current = Path(os.path.realpath(path))
    except (OSError, ValueError):
        return {}
    top = current
    for candidate in (current, *current.parents):
        if (candidate / ".git").exists():
            top = candidate
            break
    tokens = {
        "D3NEXUS_WORKTREE_ID": hashlib.sha256(str(top).encode("utf-8")).hexdigest()[:8]
    }
    match = _SLOT_DIR_RE.search(top.name)
    if match is not None:
        tokens["D3NEXUS_SLOT"] = match.group(1)
    return tokens


def apply_worktree_tokens(env: Mapping[str, str], path: Path) -> dict[str, str]:
    """Return `env` with the tokens of `path`'s working tree; inherited tokens are dropped."""
    out = {key: value for key, value in env.items() if key not in WORKTREE_TOKEN_KEYS}
    out.update(worktree_tokens(path))
    return out
```

- [x] **Step 4: Apply the tokens at the three kit entry points**

In `scripts/agy_dispatch.py`, change `_isolate_launch_env`:

```python
def _isolate_launch_env(cwd_path: Path, env: dict[str, str]) -> dict[str, str]:
    ws = _load_worktree_storage()
    if ws is None:
        return env
    isolated: dict[str, str] = ws.build_command_python_env(cwd_path, env)[0]
    limited: dict[str, str] = ws.build_toolchain_env(isolated)
    tokened: dict[str, str] = ws.apply_worktree_tokens(limited, cwd_path)
    return tokened
```

In `skills/dev-implementation/resources/scripts/run_task_checks.py`, inside `kit_env`, change
the block that applies the toolchain environment:

```python
    if ws is not None:
        env = ws.apply_python_quality_limits(ws.build_toolchain_env(env))
        if root is not None:
            env = ws.apply_worktree_tokens(env, root)
```

In `verify_polyglot_registry.py`, inside `main`, directly after
`repo_root = _resolve_repo_root(reg_path)` (the assignment that follows
`reg_path = Path(args.registry_file).resolve()`), add:

```python
    token_ws = _load_worktree_storage()
    if token_ws is not None:
        for token_key in token_ws.WORKTREE_TOKEN_KEYS:
            os.environ.pop(token_key, None)
        os.environ.update(token_ws.worktree_tokens(repo_root))
```

Every capability child of the runner, in both loops, starts from `os.environ`, so this one
assignment reaches all of them.

- [x] **Step 5: Run the tests and confirm they pass**

Run:

```bash
python3 -m pytest tests/test_ghc_worktree_tokens.py -q
python3 -m pytest tests/test_rwc_flutter_cache_env.py tests/test_rwc_python_cache_env.py tests/test_ghc_runner_integration.py -q
```

Expected: all pass.

- [x] **Step 6: Check the token reaches a real capability**

Run:

```bash
python3 -m pytest tests/test_ghc_runner_integration.py -q -k hp_03
D3NEXUS_SLOT=9 python3 skills/quality_check/resources/scripts/verify_polyglot_registry.py .agents/quality/check_quality.json --profile pr --execute --compact >/dev/null; echo "exit $?"
```

Expected: tests pass; the second command exits 0 or 1 without a traceback (it proves `main`
still starts with an inherited token present).

- [x] **Step 7: Register the suite and run static checks**

In `scripts/verify.sh`, add under the section 36 rows:

```python
    ("36", "pytest", "tests/test_ghc_worktree_tokens.py", 15, False),
```

Run:

```bash
ruff check scripts/_worktree_storage.py scripts/agy_dispatch.py skills/dev-implementation/resources/scripts/run_task_checks.py tests/test_ghc_worktree_tokens.py
ruff format --check scripts/_worktree_storage.py scripts/agy_dispatch.py skills/dev-implementation/resources/scripts/run_task_checks.py tests/test_ghc_worktree_tokens.py
ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py
mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py
mypy scripts/_worktree_storage.py scripts/agy_dispatch.py
```

Expected: no new findings compared with the same commands on `main`.

- [x] **Step 8: Commit**

```bash
git add scripts/_worktree_storage.py scripts/agy_dispatch.py skills/dev-implementation/resources/scripts/run_task_checks.py skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_ghc_worktree_tokens.py scripts/verify.sh
git commit -m "[GATE4_HOST_CONTENTION] Add worktree isolation tokens to kit environments" -m "- Derive D3NEXUS_WORKTREE_ID and D3NEXUS_SLOT from the working tree
- Apply them to dispatch, task-check and quality-runner children
- Replace inherited token values"
```

---

### Task 4: Suite Workers, Wait Rule and Documentation

**Files:**

- Modify: `scripts/verify.sh` (worker count; suite registry)
- Modify: `skills/dev-implementation/references/worker-execution-rules.md`
- Modify: `skills/quality_check/references/gate4-speed-guide.md`
- Modify: `docs/superpowers/specs/2026-12-02-gate4-host-contention-design.md`
- Modify: `docs/tmp/android-native-gate4-speed-plan-prompt.md`,
  `docs/tmp/d3nexus-gate4-speed-plan-prompt.md`, `docs/tmp/ios-native-gate4-speed-plan-prompt.md`,
  `docs/tmp/lyrics-sync-gate4-speed-plan-prompt.md`, `docs/tmp/nexus-gate4-speed-plan-prompt.md`
- Test: `tests/test_ghc_docs_and_rules.py`

**Interfaces:**

- Consumes: the setting names and defaults of Tasks 1 and 3.
- Produces: `VERIFY_SH_WORKERS` (integer of at least 1) honoured by `scripts/verify.sh`.

- [x] **Step 1: Write the failing tests**

Create `tests/test_ghc_docs_and_rules.py`:

```python
"""Contract tests for the wait rule, the settings reference and the suite worker override.

Covers:
- GHC-HP-07: worker-execution-rules.md tells workers to wait on the process
- GHC-HP-08: gate4-speed-guide.md documents every setting and both tokens
- GHC-HP-09: verify.sh reads VERIFY_SH_WORKERS and falls back on invalid values
- GHC-HP-10: every per-repository prompt carries the token adoption step
"""

from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
RULES = (
    REPO_ROOT / "skills" / "dev-implementation" / "references" / "worker-execution-rules.md"
)
GUIDE = REPO_ROOT / "skills" / "quality_check" / "references" / "gate4-speed-guide.md"
VERIFY_SH = REPO_ROOT / "scripts" / "verify.sh"
PROMPTS = sorted((REPO_ROOT / "docs" / "tmp").glob("*-gate4-speed-plan-prompt.md"))


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_ghc_hp_07_rules_tell_workers_to_wait_on_the_process() -> None:
    text = _read(RULES)

    assert "## Waiting on Background Commands" in text
    assert "wait for the process to exit" in text
    assert "never wait on a pattern over the log text alone" in text
    assert "liveness check" in text and "deadline" in text


@pytest.mark.parametrize(
    "name",
    [
        "D3NEXUS_HOST_LOAD_MAX",
        "D3NEXUS_HOST_MEMORY_GATE",
        "D3NEXUS_HOST_LOAD_WAIT",
        "D3NEXUS_WORKTREE_ID",
        "D3NEXUS_SLOT",
        "VERIFY_SH_WORKERS",
        "host_busy",
    ],
)
def test_ghc_hp_08_guide_documents_settings_and_tokens(name: str) -> None:
    assert name in _read(GUIDE)


def test_ghc_hp_08_guide_table_of_contents_links_the_new_section() -> None:
    text = _read(GUIDE)

    assert "## Host load gate and worktree tokens" in text
    assert "(#host-load-gate-and-worktree-tokens)" in text


def test_ghc_hp_09_verify_sh_reads_the_worker_override() -> None:
    text = _read(VERIFY_SH)

    assert 'os.environ.get("VERIFY_SH_WORKERS"' in text
    assert "suite_worker_cap" in text
    assert "min(len(scheduled_suites), suite_worker_cap)" in text


def test_ghc_hp_10_every_prompt_carries_the_adoption_step() -> None:
    assert len(PROMPTS) == 5
    for prompt in PROMPTS:
        assert "D3NEXUS_WORKTREE_ID" in _read(prompt), prompt.name
```

- [x] **Step 2: Run the tests and confirm they fail**

Run: `python3 -m pytest tests/test_ghc_docs_and_rules.py -q`
Expected: every test fails on its first assertion.

- [x] **Step 3: Add the worker override to `verify.sh`**

In `scripts/verify.sh`, replace the line
`max_workers = max(1, min(len(scheduled_suites), (os.cpu_count() or 4)))` with:

```python
try:
    requested_workers = int(os.environ.get("VERIFY_SH_WORKERS", "").strip() or "0")
except ValueError:
    requested_workers = 0
suite_worker_cap = requested_workers if requested_workers >= 1 else (os.cpu_count() or 4)
max_workers = max(1, min(len(scheduled_suites), suite_worker_cap))
```

- [x] **Step 4: Add the wait rule**

In `skills/dev-implementation/references/worker-execution-rules.md`, add a level-2 section
headed `Waiting on Background Commands` directly before the section
`Tri-Persona Subagent Execution Model`, with this body:

```markdown
For any long command a worker runs in the background:
- **Wait for the event**: wait for the process to exit (the harness's background-task completion, `wait <pid>`, or a loop on `kill -0 <pid>`), read the exit code, then read the log.
- **No text-only waits**: never wait on a pattern over the log text alone; a tool's final line changes with its flags (`pytest -q` prints no `=====` border).
- **Unavoidable pattern wait**: pair it with a liveness check of the process and a deadline.

```

If the file's table of contents lists its sections, add the matching entry.

- [x] **Step 5: Document settings and tokens**

In `skills/quality_check/references/gate4-speed-guide.md`, add the table of contents entry
`- [Host load gate and worktree tokens](#host-load-gate-and-worktree-tokens)` after the entry
for `Reading timings and declaring speed-ups`, and add a level-2 section headed
`Host load gate and worktree tokens` directly after that section's last line, with this body:

```markdown
Before a heavy capability starts, and after it holds its host heavy slot, the runner samples the
host every 5 s. While the host is busy it waits and prints heartbeat lines ending in
`[waiting for host load]`. When the wait budget of the run is used up, the capability is
`BLOCKED` with blocker code `host_busy`: the candidate was not evaluated, so retry when the host
is idle and do not change code in response. The gate does not protect a capability that is
already running.

| Setting | Default | Meaning |
|---|---|---|
| `D3NEXUS_HOST_LOAD_MAX` | `1.0` | Highest allowed 1-minute load divided by the CPU count; `0` turns the load signal off |
| `D3NEXUS_HOST_MEMORY_GATE` | `2` | macOS memory pressure level that blocks: `2` warning or above, `4` critical only, `0` off |
| `D3NEXUS_HOST_LOAD_WAIT` | `600` | Seconds one runner process may wait in total, across all its capabilities |
| `VERIFY_SH_WORKERS` | CPU count | Suite workers of the kit's own `scripts/verify.sh` |

The gate is off wherever host heavy slots are off, and under `VERIFY_SH_ACTIVE=1` or pytest
unless `D3NEXUS_HOST_LOAD_MAX` or `D3NEXUS_HOST_MEMORY_GATE` is set explicitly.

Every child process of the quality runner, of `run_task_checks.py` and of a kit dispatch gets:

| Variable | Value |
|---|---|
| `D3NEXUS_WORKTREE_ID` | Eight hex characters, unique per working tree on the host |
| `D3NEXUS_SLOT` | The slot number, only inside a pool slot worktree |

Key shared test state on `D3NEXUS_WORKTREE_ID`: a database or schema suffix, a port offset, a
temp directory name. A test that asserts a millisecond budget stays sensitive to host load even
with the gate; run such tests in a serial step or assert a bound that does not depend on load.
```

- [x] **Step 6: Add the adoption step to the five prompts**

In each of the five `docs/tmp/*-gate4-speed-plan-prompt.md` files, append one numbered item at
the end of the `## Scope` list, using the next number in that file:

```markdown
N. **Isolate shared test state.** Read "Host load gate and worktree tokens" in the speed guide.
   Key every resource the test suites share at run time (database or schema name, fixed port,
   temp path) on `D3NEXUS_WORKTREE_ID`, falling back to a constant when the variable is unset.
```

In `docs/tmp/lyrics-sync-gate4-speed-plan-prompt.md` only, append one more item after it:

```markdown
N. **Take wall-clock budgets out of the parallel run.** On 2026-12-02 a gate run passed 7,545
   tests and failed two on millisecond budgets (61 ms against 50 ms; 659 ms against 150 ms).
   List the tests that assert a wall-clock budget, mark them, and run them in a serial step
   outside `-n`, or replace the assertion with a bound that does not depend on host load.
```

Replace `N` with the real numbers.

- [x] **Step 7: Write the Gate 1 refinements back into the spec**

In `docs/superpowers/specs/2026-12-02-gate4-host-contention-design.md`:

1. In the settings table of "Placement and settings", replace the `D3NEXUS_HOST_MEMORY_GATE`
   row with
   `| `D3NEXUS_HOST_MEMORY_GATE` | `2` | Memory pressure level that blocks: `2` warning or above, `4` critical only, `0` off |`
   and change the `D3NEXUS_HOST_LOAD_WAIT` meaning to
   `Wait budget in seconds for one runner process, shared by all its capabilities`.
2. Under that table add: `Host signals are sampled every 5 s. Under `VERIFY_SH_ACTIVE=1` or
   pytest the gate is off unless `D3NEXUS_HOST_LOAD_MAX` or `D3NEXUS_HOST_MEMORY_GATE` is set
   explicitly.`
3. In "Component 3", replace the sentence `Explicit values already present in the environment
   win.` with `The values are always recomputed from the working tree; an inherited value is
   replaced.` and replace the description of where the tokens are set with: `one function,
   `worktree_tokens`, in `scripts/_worktree_storage.py`, applied by `agy_dispatch.py`,
   `run_task_checks.py` and the quality runner's entry point`.
4. In the Verification Plan, replace `preset values are kept` with `inherited values are
   replaced`, and replace the memory test line with `memory pressure at or above the configured
   level with low load: waits; with `D3NEXUS_HOST_MEMORY_GATE=0`: runs`.

- [x] **Step 8: Run the tests and the document checks**

Run:

```bash
python3 -m pytest tests/test_ghc_docs_and_rules.py tests/test_workflow_anti_rationalization.py tests/test_lte_skill_mass.py tests/test_lte_docs_and_rules.py -q
python3 skills/doc_quality_check/resources/scripts/check_document.py --require-toc docs/superpowers/specs/2026-12-02-gate4-host-contention-design.md
python3 skills/doc_quality_check/resources/scripts/check_document.py skills/quality_check/references/gate4-speed-guide.md skills/dev-implementation/references/worker-execution-rules.md
VERIFY_SH_WORKERS=2 bash scripts/verify.sh --suites-only 2>&1 | tail -3
VERIFY_SH_WORKERS=abc bash scripts/verify.sh --suites-only 2>&1 | tail -3
ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py
mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py
```

Expected: tests pass; both document checks report `0 findings`; the registered `lint` and
`type_check` commands report no new findings compared with `main`; the first `verify.sh` run ends
with `across 2 workers` and `PASS`; the second ends with `across <cpu count> workers` and `PASS`.

- [x] **Step 9: Register the suite and commit**

In `scripts/verify.sh`, add under the section 36 rows:

```python
    ("36", "pytest", "tests/test_ghc_docs_and_rules.py", 15, False),
```

```bash
git add scripts/verify.sh skills/dev-implementation/references/worker-execution-rules.md skills/quality_check/references/gate4-speed-guide.md docs/superpowers/specs/2026-12-02-gate4-host-contention-design.md docs/tmp tests/test_ghc_docs_and_rules.py
git commit -m "[GATE4_HOST_CONTENTION] Document the load gate and add the worker wait rule" -m "- Honour VERIFY_SH_WORKERS in the suite scheduler
- Tell workers to wait on the process, not on log text
- Document settings and tokens in the speed guide and the five prompts
- Write the Gate 1 refinements back into the spec"
```

---

### Task 5: Measurement and Final Gate

**Files:**

- Modify: `docs/superpowers/plans/2026-12-02-gate4-host-contention.md` (record the numbers below)
- Modify: `skill-observations/observation-log/2136-wait-on-process-exit-not-on-an-output-pattern.md`,
  `skill-observations/observation-log/2120-full-suite-gate-ignores-host-load-from-other-sessions.md`,
  `skill-observations/observation-log/2111-pool-slots-run-suites-concurrently-against-shared-test-state.md`

**Interfaces:**

- Consumes: everything from Tasks 1 to 4.
- Produces: the measured Goal 4 result and the final gate verdict.

- [x] **Step 1: Confirm the host is idle and sample its resting state**

Run:

```bash
sysctl -n vm.loadavg kern.memorystatus_vm_pressure_level
```

Expected: 1-minute load under 4 and pressure level `1`. If Docker and the IDE are open and the
level is `2` or higher while the host is otherwise idle, stop and report it: the default
`D3NEXUS_HOST_MEMORY_GATE=2` would then produce false `host_busy` results and must become `4`.

- [x] **Step 2: Measure Gate 4 without the gate**

Run three times, on the branch head, and note the wall time of each:

```bash
time D3NEXUS_HOST_LOAD_MAX=0 D3NEXUS_HOST_MEMORY_GATE=0 python3 skills/quality_check/resources/scripts/verify_polyglot_registry.py .agents/quality/check_quality.json --profile epic --execute --compact
```

- [x] **Step 3: Measure Gate 4 with the default gate**

Run three times and note the wall time of each:

```bash
time python3 skills/quality_check/resources/scripts/verify_polyglot_registry.py .agents/quality/check_quality.json --profile epic --execute --compact
```

Expected: every run reports PASS. The median of these three is at most 10% above the median of
Step 2 (spec Goal 4). If it is higher, count the `[waiting for host load]` lines in the output:
they are self-inflicted waits. Raise `DEFAULT_HOST_LOAD_MAX` in `_host_heavy_semaphore.py` to
`1.25`, update the default in `tests/test_ghc_load_gate.py`, the guide and the spec, re-run
Steps 2 and 3 once, and report both sets of numbers.

- [x] **Step 4: Prove the busy path on the real kit**

Run:

```bash
D3NEXUS_HOST_LOAD_MAX=0.000000001 D3NEXUS_HOST_LOAD_WAIT=0 python3 skills/quality_check/resources/scripts/verify_polyglot_registry.py .agents/quality/check_quality.json --profile epic --execute --compact; echo "exit $?"
```

Expected: a non-zero exit, a `BLOCKED` verdict, a `host_busy` blocker on the first heavy
capability, and a total run time of seconds.

- [x] **Step 5: Record the numbers**

Append a `## Measured Results` section to this plan with a table of the six wall times, the two
medians, the percentage difference, and the Step 1 and Step 4 output. Add the section to the
table of contents.

- [x] **Step 6: Update the observations**

- `2136`: set `status: resolved`, `resolved: <today>`, `resolution:` naming the wait rule section.
- `2120`: keep `status: open`; add a `reference:` line stating that the load gate and
  `VERIFY_SH_WORKERS` are delivered and that condition-based waits for the browser tests remain.
- `2111`: keep `status: open`; add a `reference:` line stating that the tokens are delivered and
  that fixture adoption per repository and the rerun rule remain.

- [x] **Step 7: Run the full verification**

Run:

```bash
bash scripts/verify.sh
python3 skills/doc_quality_check/resources/scripts/check_document.py --require-toc docs/superpowers/plans/2026-12-02-gate4-host-contention.md
```

Expected: `PASS — safe to publish`, with four section 36 suites listed as `ok`; `0 findings`.
Then run `/d3nexus:quality_check` with profile `epic`; expected verdict PASS.

- [x] **Step 8: Commit**

```bash
git add docs/superpowers/plans/2026-12-02-gate4-host-contention.md skill-observations/observation-log/2136-wait-on-process-exit-not-on-an-output-pattern.md skill-observations/observation-log/2120-full-suite-gate-ignores-host-load-from-other-sessions.md skill-observations/observation-log/2111-pool-slots-run-suites-concurrently-against-shared-test-state.md
git commit -m "[GATE4_HOST_CONTENTION] Record measured results and update observations" -m "- Record Gate 4 timings with and without the host load gate
- Resolve observation 2136 and annotate 2120 and 2111"
```

## Measured Results

Measured by the session controller on 2026-12-02 on the 14-core reference host, kit Gate 4
(`verify_polyglot_registry.py .agents/quality/check_quality.json --profile epic --execute --compact`).
Other sessions were active on the host during both measurements.

### Host resting state

`kern.memorystatus_vm_pressure_level` read `1` (normal) at every sample, with Docker and the IDE
open, including directly after a full run with a 1-minute load of 22.8. The default
`D3NEXUS_HOST_MEMORY_GATE=2` therefore produced no false `host_busy` result.

### Measurement 1: check before every heavy capability (head `bf199f87`)

Runs back to back, gate off and on interleaved.

| Run | Gate off (s) | Gate on (s) | Heartbeat lines waiting for host load |
|---|---|---|---|
| 1 | 107.6 (FAIL: `test` exit 1) | 197.8 (PASS) | 4 |
| 2 | 114.5 (PASS) | 247.3 (PASS) | 7 |
| 3 | 113.6 (PASS) | 200.5 (PASS) | 5 |
| Median | 113.6 | 200.5 (+76%) | |

Goal 4 failed. Every gate-on run waited 30 to 45 s before `test` (load left by the previous
back-to-back run) and 30 to 60 s before `architecture` (load left by the run's own `test`).
The 1-minute load before the gate-on runs was 22.5 to 31.9. This led to the once-per-process
check (commit `453f3fcd`).

### Measurement 2: check once per runner process (head `453f3fcd`)

Each run started only after the 1-minute load had fallen below 6 (110 to 150 s of settling).

| Run | Gate off (s) | Gate on (s) | Heartbeat lines waiting for host load |
|---|---|---|---|
| 1 | 114.8 (PASS) | 119.9 (PASS) | 0 |
| 2 | 117.3 (PASS) | 116.1 (PASS) | 0 |
| 3 | 116.3 (PASS) | 111.5 (PASS) | 0 |
| Median | 116.3 | 116.1 (-0.2%) | |

Goal 4 met: the median with the gate is within 10% of the median without it.

### Busy path on the real kit

With `D3NEXUS_HOST_LOAD_MAX=0.000000001 D3NEXUS_HOST_LOAD_WAIT=0` the run ended in about 1 s with
`GATE_VERDICT: BLOCKED`, a `host_busy` blocker on `test` ("test not evaluated; load ratio 1.63
above 0.00 after waiting 0s; retry when the host is idle") and `architecture` skipped after it.

### Known limits found during execution

- `tests/test_tasks_dashboard_pool_persona_e2e.py` is load-sensitive independently of this
  change: with `VERIFY_SH_WORKERS=6` it failed in four of four full runs, and alone it failed in
  two of eight runs at a 1-minute load of 8 to 13. It is one of the browser tests named in
  observation `2120`; giving it condition-based waits is outside this plan.
- The observation log is not tracked by git in this repository, so Task 5 Step 6 edits it in
  place and Step 8 does not commit it. The observations stay `open` with a `reference` line
  until this branch is merged.
