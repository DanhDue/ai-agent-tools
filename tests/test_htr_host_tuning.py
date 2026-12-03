"""Tier C1 tests for scripts/host_tuning.py: the host tuning report and the interleaved bench.

Covers BDD Scenarios:
- HTR-HP-01: The report totals heavy-slot and host-load waits per capability
- HTR-HP-02: The report totals test-state and heavy-slot waits per task row
- HTR-HP-03: The report measures how much of an epic's wall time had two workers running
- HTR-HP-04: The bench alternates the values, run by run, and summarises each value
- HTR-EC-01: A root with no recorded data yields a report that says so
- HTR-EC-02: A wait share maps to one of three findings
- HTR-EC-03: A bench run that starts on a busy host is flagged noisy and still runs
- HTR-EC-04: A bench run that exceeds its timeout is recorded without an exit code
- HTR-FR-01: A bench with no way to apply the value is refused
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
import importlib.util
import json
import os
from pathlib import Path
import sys
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "host_tuning.py"


@pytest.fixture(scope="module")
def ht() -> ModuleType:
    if not SCRIPT.is_file():
        pytest.fail(f"Expected module does not exist yet: {SCRIPT}")
    scripts_dir = str(SCRIPT.parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    spec = importlib.util.spec_from_file_location("_htr_host_tuning", str(SCRIPT))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _write_ledger(root: Path, epic: str, rows: Sequence[Mapping[str, Any]]) -> None:
    path = root / ".devtool" / "logs" / f"dispatch_{epic}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(dict(r)) + "\n" for r in rows), encoding="utf-8")


def _step(cap: str, elapsed: float, **waits: float) -> dict[str, Any]:
    return {"capability": cap, "status": "passed", "elapsed_sec": elapsed, **waits}


def _quality(root: Path, runs: Sequence[Sequence[dict[str, Any]]]) -> None:
    data = {
        "runs": {f"run-{i}": {"steps": list(steps)} for i, steps in enumerate(runs)}
    }
    _write_json(root / ".devtool" / "state" / "quality_active.json", data)


def _dispatch(start: float, end: float, mode: str = "write") -> dict[str, Any]:
    def iso(seconds: float) -> str:
        return f"2026-12-03T10:{int(seconds // 60):02d}:{int(seconds % 60):02d}+00:00"

    return {
        "ts_start": iso(start),
        "ts_end": iso(end),
        "mode": mode,
        "persona": "programmer",
    }


def test_htr_hp_01_quality_waits_are_totalled_per_capability(
    ht: ModuleType, tmp_path: Path
) -> None:
    _quality(
        tmp_path,
        [
            [
                _step("format", 1.0),
                _step("test", 100.0, slot_wait_seconds=0.0, host_load_wait_seconds=0.0),
            ],
            [_step("test", 100.0, slot_wait_seconds=3.0, host_load_wait_seconds=0.0)],
            [_step("test", 100.0, slot_wait_seconds=9.0, host_load_wait_seconds=30.0)],
        ],
    )

    cap = ht.collect_report(tmp_path)["quality_waits"]["by_capability"]

    assert set(cap) == {"test"}, (
        "a step with no wait fields never took a slot and is not counted"
    )
    test = cap["test"]
    assert test["steps"] == 3
    assert test["slot_wait"] == {"total": 12.0, "median": 3.0, "p90": 9.0, "max": 9.0}
    assert test["host_load_wait"]["total"] == 30.0
    assert test["wait_share"] == pytest.approx(42.0 / 300.0)


def test_htr_hp_02_task_row_waits_are_totalled(ht: ModuleType, tmp_path: Path) -> None:
    rows = [
        {
            "id": "V1",
            "phase": "GREEN",
            "slot_wait_seconds": 2.0,
            "test_state_wait_seconds": 5.0,
        },
        {
            "id": "V2",
            "phase": "REGRESSION",
            "slot_wait_seconds": 0.0,
            "test_state_wait_seconds": 0.0,
        },
        {"id": "SCOPE", "phase": "SCOPE"},
    ]
    _write_json(
        tmp_path / ".devtool" / "epic" / "demo" / "evidence" / "task_1.json",
        {"runs": {"verify": {"rows": rows}}},
    )

    waits = ht.collect_report(tmp_path)["task_row_waits"]

    assert waits["rows"] == 2
    assert waits["slot_wait"]["total"] == 2.0
    assert waits["test_state_wait"]["total"] == 5.0
    assert waits["test_state_wait"]["max"] == 5.0


@pytest.mark.parametrize(
    ("jobs", "peak", "two_or_more_share", "idle_seconds"),
    [
        pytest.param([(0, 100), (50, 150)], 2, 50 / 150, 0.0, id="overlap"),
        pytest.param([(0, 100), (120, 200)], 1, 0.0, 20.0, id="sequential"),
    ],
)
def test_htr_hp_03_dispatch_concurrency_is_measured(
    ht: ModuleType,
    tmp_path: Path,
    jobs: list[tuple[float, float]],
    peak: int,
    two_or_more_share: float,
    idle_seconds: float,
) -> None:
    _write_ledger(tmp_path, "demo", [_dispatch(s, e) for s, e in jobs])

    epic = ht.collect_report(tmp_path)["dispatch"]["demo"]

    assert epic["dispatches"] == 2
    assert epic["peak_concurrency"] == peak
    assert epic["share_with_two_or_more"] == pytest.approx(two_or_more_share, abs=1e-4)
    assert epic["idle_seconds"] == pytest.approx(idle_seconds)


def test_htr_hp_03_only_write_dispatches_count_as_workers(
    ht: ModuleType, tmp_path: Path
) -> None:
    rows = [_dispatch(0, 100), _dispatch(10, 90, mode="read-only")]
    _write_ledger(tmp_path, "demo", rows)

    assert ht.collect_report(tmp_path)["dispatch"]["demo"]["peak_concurrency"] == 1


def test_htr_ec_01_an_empty_root_says_so(ht: ModuleType, tmp_path: Path) -> None:
    report = ht.collect_report(tmp_path)

    assert report["quality_waits"]["by_capability"] == {}
    assert report["dispatch"] == {}
    assert any("no data" in line for line in report["findings"])
    assert "no data" in ht.render_report(report)


@pytest.mark.parametrize(
    ("wait", "expected"),
    [
        pytest.param(1.0, "not a bottleneck", id="under-two-percent"),
        pytest.param(5.0, "minor", id="two-to-ten-percent"),
        pytest.param(20.0, "candidate for tuning", id="ten-percent-or-more"),
    ],
)
def test_htr_ec_02_wait_share_maps_to_a_finding(
    ht: ModuleType, tmp_path: Path, wait: float, expected: str
) -> None:
    _quality(
        tmp_path,
        [[_step("test", 100.0, slot_wait_seconds=wait, host_load_wait_seconds=0.0)]],
    )

    findings = ht.collect_report(tmp_path)["findings"]

    assert any("test" in line and expected in line for line in findings), findings


def test_htr_hp_00_host_facts_describe_this_machine(
    ht: ModuleType, tmp_path: Path
) -> None:
    host = ht.collect_report(tmp_path)["host"]

    assert host["cpu_count"] == os.cpu_count()
    assert host["ram_gb"] > 0
    assert host["system"]


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _bench(
    ht: ModuleType,
    clock: _Clock,
    durations: Mapping[str, float],
    *,
    command: Sequence[str] = ("tool",),
    env_var: str | None = "JOBS",
    values: Sequence[str] = ("6", "10"),
    runs: int = 3,
    calls: list[tuple[list[str], str | None]] | None = None,
    load_reader: Callable[[], float] = lambda: 0.0,
    sleep: Callable[[float], None] = lambda _s: None,
    settle_seconds: float = 60.0,
    exit_codes: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    def runner(
        argv: list[str], env: Mapping[str, str], cwd: Path | None, timeout: float
    ) -> tuple[int | None, str]:
        value = env[env_var] if env_var else argv[-1]
        if calls is not None:
            calls.append((argv, env.get(env_var) if env_var else None))
        clock.now += durations[value]
        return (exit_codes or {}).get(value, 0), ""

    return ht.run_bench(
        list(command),
        list(values),
        runs=runs,
        env_var=env_var,
        cwd=None,
        max_load=1.0,
        settle_seconds=settle_seconds,
        timeout=100.0,
        load_reader=load_reader,
        sleep=sleep,
        clock=clock,
        runner=runner,
    )


def test_htr_hp_04_bench_alternates_values_and_summarises(ht: ModuleType) -> None:
    calls: list[tuple[list[str], str | None]] = []
    clock = _Clock()

    result = _bench(ht, clock, {"6": 45.0, "10": 35.0}, calls=calls)

    assert [value for _argv, value in calls] == ["6", "10", "6", "10", "6", "10"]
    six, ten = result["arms"]
    assert (six["value"], six["median"], six["min"], six["max"]) == (
        "6",
        45.0,
        45.0,
        45.0,
    )
    assert ten["median"] == 35.0
    assert six["passed"] == 3 and ten["passed"] == 3
    assert result["relative_difference"] == pytest.approx((35.0 - 45.0) / 45.0)


def test_htr_hp_04_a_failing_arm_is_visible_in_the_summary(ht: ModuleType) -> None:
    result = _bench(ht, _Clock(), {"6": 45.0, "10": 35.0}, exit_codes={"10": 1})

    assert result["arms"][0]["passed"] == 3
    assert result["arms"][1]["passed"] == 0
    assert result["arms"][1]["exit_codes"] == [1, 1, 1]


@pytest.mark.parametrize(
    ("env_var", "command", "expected_argv", "expected_env"),
    [
        pytest.param("JOBS", ("tool",), ["tool"], "6", id="env-variable"),
        pytest.param(
            None,
            ("tool", "--workers", "{value}"),
            ["tool", "--workers", "6"],
            None,
            id="placeholder",
        ),
    ],
)
def test_htr_hp_04_the_value_reaches_the_command(
    ht: ModuleType,
    env_var: str | None,
    command: tuple[str, ...],
    expected_argv: list[str],
    expected_env: str | None,
) -> None:
    calls: list[tuple[list[str], str | None]] = []

    _bench(
        ht,
        _Clock(),
        {"6": 1.0, "10": 1.0},
        command=command,
        env_var=env_var,
        calls=calls,
        runs=1,
    )

    assert calls[0] == (expected_argv, expected_env)


def test_htr_ec_03_a_busy_host_is_waited_for_then_the_run_is_flagged(
    ht: ModuleType,
) -> None:
    clock = _Clock()
    sleeps: list[float] = []

    def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        clock.now += seconds

    settled = _bench(
        ht,
        clock,
        {"6": 1.0, "10": 1.0},
        runs=1,
        values=("6",),
        sleep=sleep,
        load_reader=iter([9.0, 9.0, 0.5]).__next__,
    )
    assert settled["arms"][0]["noisy_runs"] == 0
    assert len(sleeps) == 2

    sleeps.clear()
    noisy = _bench(
        ht,
        clock,
        {"6": 1.0},
        runs=1,
        values=("6",),
        sleep=sleep,
        load_reader=lambda: 9.0,
        settle_seconds=30.0,
    )
    assert noisy["arms"][0]["noisy_runs"] == 1
    assert noisy["arms"][0]["median"] == 1.0, (
        "a noisy run still runs and is still timed"
    )


def test_htr_ec_04_a_timeout_is_recorded_without_an_exit_code(
    ht: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    code = ht.main(
        [
            "bench",
            "--values",
            "1",
            "--env",
            "HTR_X",
            "--runs",
            "1",
            "--max-load",
            "1000",
            "--timeout",
            "0.5",
            "--json",
            "--",
            sys.executable,
            "-c",
            "import time; time.sleep(30)",
        ]
    )

    arm = json.loads(capsys.readouterr().out)["arms"][0]
    assert code == 0
    assert arm["exit_codes"] == [None]
    assert arm["passed"] == 0


def test_htr_hp_04_the_cli_runs_a_real_command_per_value(
    ht: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    code = ht.main(
        [
            "bench",
            "--values",
            "1,2",
            "--env",
            "HTR_X",
            "--runs",
            "1",
            "--max-load",
            "1000",
            "--json",
            "--",
            sys.executable,
            "-c",
            "import os,sys; sys.exit(0 if os.environ['HTR_X'] in '12' else 3)",
        ]
    )

    arms = json.loads(capsys.readouterr().out)["arms"]
    assert code == 0
    assert [arm["value"] for arm in arms] == ["1", "2"]
    assert [arm["passed"] for arm in arms] == [1, 1]


def test_htr_fr_01_a_bench_with_no_way_to_apply_the_value_is_refused(
    ht: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    code = ht.main(["bench", "--values", "1,2", "--", "true"])

    assert code == 2
    assert "{value}" in capsys.readouterr().err


def test_htr_fr_01_a_bench_with_no_command_is_refused(
    ht: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    assert ht.main(["bench", "--values", "1,2", "--env", "X"]) == 2
    assert "command" in capsys.readouterr().err


def test_htr_hp_01_the_report_cli_prints_text_and_json(
    ht: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _quality(
        tmp_path,
        [[_step("test", 100.0, slot_wait_seconds=1.0, host_load_wait_seconds=0.0)]],
    )

    assert ht.main(["report", "--root", str(tmp_path)]) == 0
    assert "test" in capsys.readouterr().out

    assert ht.main(["report", "--root", str(tmp_path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["schema_version"] == 1
