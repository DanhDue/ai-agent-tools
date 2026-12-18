"""Unit tests for the host load gate in _host_heavy_semaphore.

Covers:
- GHC-HP-01: below the thresholds the gate returns at once
- GHC-HP-02: busy then idle waits, ticks, then returns
- GHC-EC-01: busy for the whole budget raises HostBusyError and never yields the slot
- GHC-EC-02: settings parsing, defaults and disabled signals
- GHC-HP-11: the host is checked once per process
- GHC-EC-03: a spent wait budget is not renewed after a busy result
- GHC-EC-08: two overlapping waits share one budget
- GHC-EC-09: a waiter returns when another wait confirms the host
- GHC-FR-01: unreadable host signals never block
- GHC-FR-02: an abort during the wait raises HeavySlotAbortedError
- GHC-AR-01: the gate is off in test environments unless set explicitly
- GHC-AR-02: a process inside a held heavy slot never gates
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

    if memory >= 2:
        assert caught.value.kind == "memory_pressure"
        assert caught.value.reason.startswith(expected)
    else:
        assert caught.value.kind == "load_ratio"
        assert caught.value.reason == expected
    assert 30.0 <= caught.value.waited_seconds <= 35.0


def test_ghc_ec_01_slot_is_released_and_body_never_runs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    sem = _sem()
    monkeypatch.setattr(sem, "_read_load_ratio", lambda: 9.0)
    monkeypatch.setattr(sem, "_read_memory_pressure_level", lambda: 1)
    entered: list[int] = []

    with (
        pytest.raises(sem.HostBusyError),
        sem.acquire_heavy_capability_slot(
            slot_count=1,
            lock_dir=tmp_path,
            load_gate=_gate(sem, wait_seconds=0.0),
        ),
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


def test_ghc_ec_03_spent_budget_is_not_renewed_after_a_busy_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sem = _sem()
    fake = FakeClock()
    monkeypatch.setattr(sem, "_read_load_ratio", lambda: 2.0)
    monkeypatch.setattr(sem, "_read_memory_pressure_level", lambda: 1)
    gate = _gate(sem, wait_seconds=30.0)
    with pytest.raises(sem.HostBusyError):
        sem.wait_for_host_capacity(gate, sleep=fake.sleep, clock=fake.clock)
    start = fake.now

    with pytest.raises(sem.HostBusyError) as caught:
        sem.wait_for_host_capacity(gate, sleep=fake.sleep, clock=fake.clock)

    assert fake.now == start
    assert caught.value.waited_seconds == 0.0


def test_ghc_ec_08_overlapping_waits_share_one_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sem = _sem()
    fake = FakeClock()
    monkeypatch.setattr(sem, "_read_load_ratio", lambda: 2.0)
    monkeypatch.setattr(sem, "_read_memory_pressure_level", lambda: 1)
    gate = _gate(sem, wait_seconds=30.0)
    nested_started_at: list[float] = []

    def _second_wait_while_first_is_in_flight() -> None:
        nested_started_at.append(fake.now)
        sem.wait_for_host_capacity(gate, sleep=fake.sleep, clock=fake.clock)

    with pytest.raises(sem.HostBusyError) as caught:
        sem.wait_for_host_capacity(
            gate,
            heartbeat_interval=15.0,
            on_wait_tick=_second_wait_while_first_is_in_flight,
            sleep=fake.sleep,
            clock=fake.clock,
        )

    assert nested_started_at == [15.0]
    assert caught.value.waited_seconds <= 20.0
    assert fake.now <= 35.0


def test_ghc_hp_11_host_is_checked_once_per_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sem = _sem()
    fake = FakeClock()
    monkeypatch.setattr(sem, "_read_load_ratio", lambda: 0.5)
    monkeypatch.setattr(sem, "_read_memory_pressure_level", lambda: 1)
    assert (
        sem.wait_for_host_capacity(_gate(sem), sleep=fake.sleep, clock=fake.clock)
        == 0.0
    )

    def _must_not_sample() -> float:
        raise AssertionError("host sampled again after it was confirmed idle")

    monkeypatch.setattr(sem, "_read_load_ratio", _must_not_sample)
    monkeypatch.setattr(sem, "_read_memory_pressure_level", _must_not_sample)

    assert (
        sem.wait_for_host_capacity(_gate(sem), sleep=fake.sleep, clock=fake.clock)
        == 0.0
    )
    assert fake.now == 0.0


def test_ghc_ec_09_waiter_returns_when_another_wait_confirms_the_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sem = _sem()
    fake = FakeClock()
    idle_for_nested_wait = [False]
    monkeypatch.setattr(
        sem, "_read_load_ratio", lambda: 0.4 if idle_for_nested_wait[0] else 2.0
    )
    monkeypatch.setattr(sem, "_read_memory_pressure_level", lambda: 1)
    gate = _gate(sem, wait_seconds=600.0)

    def _another_wait_confirms_the_host() -> None:
        idle_for_nested_wait[0] = True
        sem.wait_for_host_capacity(gate, sleep=fake.sleep, clock=fake.clock)
        idle_for_nested_wait[0] = False

    waited = sem.wait_for_host_capacity(
        gate,
        heartbeat_interval=15.0,
        on_wait_tick=_another_wait_confirms_the_host,
        sleep=fake.sleep,
        clock=fake.clock,
    )

    assert 15.0 <= waited <= 15.5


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


def test_ghc_ar_02_process_inside_a_held_slot_never_gates() -> None:
    sem = _sem()

    gate = sem.resolve_host_load_gate(
        {
            "D3NEXUS_HEAVY_SLOT_HELD_DIR": "/some/lock/dir",
            "D3NEXUS_HOST_LOAD_MAX": "1.0",
            "D3NEXUS_HOST_MEMORY_GATE": "2",
        }
    )

    assert gate is None
