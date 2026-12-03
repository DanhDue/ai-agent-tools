"""Tests for the heavy-wait telemetry.

Covers:
- HWT-HP-01: an uncontended acquisition reports 0.0 for both waits
- HWT-HP-02: a contended acquisition reports a positive `slot_wait_seconds`
- HWT-HP-03: the host load gate wait is reported as `host_load_wait_seconds`
- HWT-EC-01: the known waits are filled when HostBusyError is raised
- HWT-EC-02: the known waits are filled when HeavySlotAbortedError is raised
- HWT-EC-03: no acquisition leaves the out-parameter untouched; omitting it is allowed
- HWT-HP-04: the quality runner puts both waits on the check and on the quality_active.json step
- HWT-EC-04: a capability without an acquisition carries neither field
- HWT-HP-05: the web capability loop puts both waits on its check
- HWT-HP-06: run_task_checks puts `slot_wait_seconds` and `test_state_wait_seconds` on the row
- HWT-EC-05: rows that took neither wait carry neither field
- HWT-AR-01: the evidence stays valid for the done gate and the check schema allows the fields
"""

from __future__ import annotations

import importlib
import json
import os
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
WEB_SCRIPTS = REPO_ROOT / "skills" / "web-quality-check" / "resources" / "scripts"
RESULT_SCHEMA = (
    REPO_ROOT
    / "skills"
    / "quality_check"
    / "resources"
    / "schemas"
    / "provider-result.schema.json"
)
DEADLINE_SECONDS = 60.0
WAIT_FIELDS = ("slot_wait_seconds", "host_load_wait_seconds", "test_state_wait_seconds")


def _import(directory: Path, name: str) -> ModuleType:
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
    return importlib.import_module(name)


sem = _import(QC_SCRIPTS, "_host_heavy_semaphore")
vpr = _import(QC_SCRIPTS, "verify_polyglot_registry")
web = _import(WEB_SCRIPTS, "validate_web_quality")
rtc = _import(DEV_IMPL_SCRIPTS, "run_task_checks")
tc = _import(DEV_IMPL_SCRIPTS, "task_contract")
trc = _import(DEV_IMPL_SCRIPTS, "test_run_task_checks")


@pytest.fixture(autouse=True)
def lock_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for key in (
        "D3NEXUS_TEST_STATE_LOCK",
        "D3NEXUS_TEST_STATE_LOCK_HELD",
        "D3NEXUS_HEAVY_SLOT_HELD_DIR",
        "D3NEXUS_HOST_LOAD_MAX",
        "D3NEXUS_HOST_MEMORY_GATE",
        "VERIFY_SH_ACTIVE",
    ):
        monkeypatch.delenv(key, raising=False)
    directory = tmp_path / "locks"
    monkeypatch.setenv("D3NEXUS_LOCK_DIR", str(directory))
    monkeypatch.setenv("D3NEXUS_HEAVY_QUALITY_SLOTS", "1")
    sem.reset_host_wait_budget()
    return directory


def _git(path: Path, *args: str) -> None:
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test Engineer",
            "-c",
            "user.email=test@example.com",
            "-c",
            "commit.gpgsign=false",
            "-C",
            str(path),
            *args,
        ],
        check=True,
        capture_output=True,
        text=True,
    )


def _head(path: Path) -> str:
    return subprocess.run(
        ["git", "-C", str(path), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _run_in_thread(target: Callable[[], None]) -> threading.Thread:
    worker = threading.Thread(target=target, daemon=True)
    worker.start()
    return worker


def _hold_slot_until_waiter_blocks(
    lock_dir: Path, waiting: threading.Event, worker: Callable[[], None]
) -> threading.Thread:
    """Hold the only heavy slot, start `worker`, and release once it reports waiting."""
    with sem.acquire_heavy_capability_slot(slot_count=1, lock_dir=lock_dir):
        thread = _run_in_thread(worker)
        assert waiting.wait(timeout=DEADLINE_SECONDS), "the waiter never queued"
    return thread


def _spy_on_acquire(
    monkeypatch: pytest.MonkeyPatch, module: ModuleType, waiting: threading.Event
) -> None:
    """Make `module`'s heavy-slot acquisition tick every 10 ms and signal its first tick."""
    real = sem.acquire_heavy_capability_slot

    def spy(**kwargs: Any) -> Any:
        original = kwargs.get("on_wait_tick")

        def tick() -> None:
            waiting.set()
            if original is not None:
                original()

        kwargs["on_wait_tick"] = tick
        kwargs["heartbeat_interval"] = 0.01
        kwargs["poll_interval"] = 0.01
        return real(**kwargs)

    monkeypatch.setattr(module, "acquire_heavy_capability_slot", spy)


# --- the semaphore -------------------------------------------------------------------


def test_hwt_hp_01_uncontended_acquisition_waits_zero(lock_dir: Path) -> None:
    stats: dict[str, float] = {}

    with sem.acquire_heavy_capability_slot(
        slot_count=1, lock_dir=lock_dir, wait_stats=stats
    ) as held:
        assert held == 1

    assert stats == {"slot_wait_seconds": 0.0, "host_load_wait_seconds": 0.0}


def test_hwt_hp_02_contended_acquisition_reports_the_queue_time(lock_dir: Path) -> None:
    stats: dict[str, float] = {}
    waiting = threading.Event()

    def acquire() -> None:
        with sem.acquire_heavy_capability_slot(
            slot_count=1,
            lock_dir=lock_dir,
            poll_interval=0.01,
            heartbeat_interval=0.01,
            on_wait_tick=waiting.set,
            wait_stats=stats,
        ):
            pass

    thread = _hold_slot_until_waiter_blocks(lock_dir, waiting, acquire)
    thread.join(timeout=DEADLINE_SECONDS)

    assert not thread.is_alive()
    assert stats["slot_wait_seconds"] > 0
    assert stats["slot_wait_seconds"] == round(stats["slot_wait_seconds"], 3)
    assert stats["host_load_wait_seconds"] == 0.0


def _busy_then_idle(busy_calls: int) -> Callable[[Any], str | None]:
    calls = {"n": 0}

    def reason(gate: Any) -> str | None:
        calls["n"] += 1
        return "load ratio 9.00 above 1.00" if calls["n"] <= busy_calls else None

    return reason


def test_hwt_hp_03_load_gate_wait_is_reported(
    lock_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sem, "host_busy_reason", _busy_then_idle(3))
    gate = sem.HostLoadGate(
        max_load_ratio=1.0, memory_level=0, wait_seconds=60.0, poll_seconds=0.01
    )
    stats: dict[str, float] = {}

    with sem.acquire_heavy_capability_slot(
        slot_count=1, lock_dir=lock_dir, load_gate=gate, wait_stats=stats
    ):
        pass

    assert stats["slot_wait_seconds"] == 0.0
    assert stats["host_load_wait_seconds"] > 0


def test_hwt_ec_01_waits_are_filled_when_the_host_stays_busy(
    lock_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sem, "host_busy_reason", _busy_then_idle(10**9))
    gate = sem.HostLoadGate(
        max_load_ratio=1.0, memory_level=0, wait_seconds=0.05, poll_seconds=0.01
    )
    stats: dict[str, float] = {}

    with (
        pytest.raises(sem.HostBusyError),
        sem.acquire_heavy_capability_slot(
            slot_count=1, lock_dir=lock_dir, load_gate=gate, wait_stats=stats
        ),
    ):
        raise AssertionError("the body must not run")

    assert stats["slot_wait_seconds"] == 0.0
    assert stats["host_load_wait_seconds"] > 0


def test_hwt_ec_02_waits_are_filled_when_the_wait_is_aborted(lock_dir: Path) -> None:
    stats: dict[str, float] = {}
    ticks: list[int] = []
    outcome: list[BaseException] = []

    def acquire() -> None:
        try:
            with sem.acquire_heavy_capability_slot(
                slot_count=1,
                lock_dir=lock_dir,
                poll_interval=0.01,
                heartbeat_interval=0.01,
                on_wait_tick=lambda: ticks.append(1),
                is_aborted=lambda: bool(ticks),
                wait_stats=stats,
            ):
                pass
        except sem.HeavySlotAbortedError as aborted:
            outcome.append(aborted)

    with sem.acquire_heavy_capability_slot(slot_count=1, lock_dir=lock_dir):
        thread = _run_in_thread(acquire)
        thread.join(timeout=DEADLINE_SECONDS)

    assert not thread.is_alive()
    assert len(outcome) == 1
    assert stats["slot_wait_seconds"] > 0
    assert stats["host_load_wait_seconds"] == 0.0


def test_hwt_ec_03_no_acquisition_leaves_the_stats_untouched(
    lock_dir: Path, tmp_path: Path
) -> None:
    stats: dict[str, float] = {}

    with sem.acquire_heavy_capability_slot(
        slot_count=0, lock_dir=lock_dir, wait_stats=stats
    ) as held:
        assert held is None
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("file", encoding="utf-8")
    with sem.acquire_heavy_capability_slot(
        slot_count=1, lock_dir=blocker / "locks", wait_stats=stats
    ) as held:
        assert held is None
    with sem.acquire_heavy_capability_slot(slot_count=1, lock_dir=lock_dir) as held:
        assert held == 1

    assert stats == {}


# --- the quality runner --------------------------------------------------------------


def _python_repo(root: Path) -> tuple[Path, dict[str, Any]]:
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    registry: dict[str, Any] = {
        "schema_version": 1,
        "providers": [
            {
                "id": "python-core",
                "skill": "d3nexus:python-quality-check",
                "required": True,
                "profiles": ["pr", "epic"],
            }
        ],
    }
    command = [sys.executable, "-c", "print('ok')"]
    manifest = {
        "schema_version": 1,
        "capabilities": {"architecture": command, "lint": command, "test": command},
        "profiles": {"pr": ["lint", "test"], "epic": ["lint", "test"]},
    }
    quality = root / ".agents" / "quality"
    quality.mkdir(parents=True)
    (quality / "check_quality.json").write_text(json.dumps(registry), encoding="utf-8")
    (quality / "python-quality.json").write_text(json.dumps(manifest), encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "Initial fixture")
    return root, registry


def _execute_provider(repo: Path, registry: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = vpr.execute_provider(
        registry["providers"][0],
        "pr",
        _head(repo),
        "main",
        repo,
        heartbeat_interval=0.01,
        registry_data=registry,
    )
    return result


def _steps(repo: Path) -> dict[str, dict[str, Any]]:
    state = json.loads(
        (repo / ".devtool" / "state" / "quality_active.json").read_text("utf-8")
    )
    (run,) = state["runs"].values()
    return {step["capability"]: step for step in run["steps"]}


def _checks(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {check["id"]: check for check in result["checks"]}


def test_hwt_hp_04_runner_records_the_waits_on_the_check_and_the_step(
    tmp_path: Path, lock_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, registry = _python_repo(tmp_path / "repo")
    waiting = threading.Event()
    real_emit = vpr._QualityRunCoordinator.emit_heartbeat

    def emit(self: Any, *args: Any, **kwargs: Any) -> None:
        if kwargs.get("waiting_for_host_slot"):
            waiting.set()
        real_emit(self, *args, **kwargs)

    monkeypatch.setattr(vpr._QualityRunCoordinator, "emit_heartbeat", emit)
    result: dict[str, Any] = {}

    def run() -> None:
        result["provider"] = _execute_provider(repo, registry)

    thread = _hold_slot_until_waiter_blocks(lock_dir, waiting, run)
    thread.join(timeout=DEADLINE_SECONDS)

    checks = _checks(result["provider"])
    assert checks["test"]["status"] == "PASS"
    assert checks["test"]["slot_wait_seconds"] > 0
    assert checks["test"]["host_load_wait_seconds"] == 0.0
    step = _steps(repo)["test"]
    assert step["slot_wait_seconds"] == checks["test"]["slot_wait_seconds"]
    assert step["host_load_wait_seconds"] == 0.0
    # a capability that is not heavy never queues, so it carries no wait fields
    for record in (checks["lint"], _steps(repo)["lint"]):
        assert not set(WAIT_FIELDS) & set(record)


def test_hwt_hp_04_runner_records_the_load_gate_wait(
    tmp_path: Path, lock_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, registry = _python_repo(tmp_path / "repo")
    gate = sem.HostLoadGate(
        max_load_ratio=1.0, memory_level=0, wait_seconds=60.0, poll_seconds=0.01
    )
    monkeypatch.setattr(vpr, "resolve_host_load_gate", lambda: gate)
    monkeypatch.setattr(sem, "host_busy_reason", _busy_then_idle(3))

    checks = _checks(_execute_provider(repo, registry))

    assert checks["test"]["slot_wait_seconds"] == 0.0
    assert checks["test"]["host_load_wait_seconds"] > 0
    step = _steps(repo)["test"]
    assert step["host_load_wait_seconds"] == checks["test"]["host_load_wait_seconds"]


def test_hwt_ec_04_runner_without_heavy_slots_records_no_waits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("D3NEXUS_HEAVY_QUALITY_SLOTS", "0")
    repo, registry = _python_repo(tmp_path / "repo")

    result = _execute_provider(repo, registry)

    assert result["status"] == "PASS"
    for check in result["checks"]:
        assert not set(WAIT_FIELDS) & set(check)
    for step in _steps(repo).values():
        assert not set(WAIT_FIELDS) & set(step)


# --- the web capability loop ---------------------------------------------------------


def _web_run(repo: Path) -> dict[str, Any]:
    command = [sys.executable, "-c", "print('ok')"]
    config = {
        "schema_version": 1,
        "capabilities": {"type_check": command, "lint": command, "test_unit": command},
        "profiles": {"pr": ["type_check", "lint", "test_unit"]},
    }
    result: dict[str, Any] = web.run_capabilities(
        config, "pr", _head(repo), repo, host_slot_count=1
    )
    return result


def _web_repo(root: Path) -> Path:
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    (root / "README.md").write_text("web\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "Initial fixture")
    return root


def test_hwt_hp_05_web_loop_records_the_waits_on_the_check(
    tmp_path: Path, lock_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _web_repo(tmp_path / "web")
    waiting = threading.Event()
    _spy_on_acquire(monkeypatch, web, waiting)
    gate = sem.HostLoadGate(
        max_load_ratio=1.0, memory_level=0, wait_seconds=60.0, poll_seconds=0.01
    )
    monkeypatch.setattr(web, "resolve_host_load_gate", lambda: gate)
    monkeypatch.setattr(sem, "host_busy_reason", _busy_then_idle(0))
    result: dict[str, Any] = {}

    def run() -> None:
        result["web"] = _web_run(repo)

    thread = _hold_slot_until_waiter_blocks(lock_dir, waiting, run)
    thread.join(timeout=DEADLINE_SECONDS)

    checks = _checks(result["web"])
    assert checks["test_unit"]["status"] == "PASS"
    assert checks["test_unit"]["slot_wait_seconds"] > 0
    assert checks["test_unit"]["host_load_wait_seconds"] == 0.0
    assert not set(WAIT_FIELDS) & set(checks["lint"])


def test_hwt_hp_05_web_loop_records_the_load_gate_wait(
    tmp_path: Path, lock_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _web_repo(tmp_path / "web")
    gate = sem.HostLoadGate(
        max_load_ratio=1.0, memory_level=0, wait_seconds=60.0, poll_seconds=0.01
    )
    monkeypatch.setattr(web, "resolve_host_load_gate", lambda: gate)
    monkeypatch.setattr(sem, "host_busy_reason", _busy_then_idle(3))

    checks = _checks(_web_run(repo))

    assert checks["test_unit"]["slot_wait_seconds"] == 0.0
    assert checks["test_unit"]["host_load_wait_seconds"] > 0


# --- run_task_checks -----------------------------------------------------------------


def _slot_repo(root: Path) -> Path:
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    return root


def _fake_pytest(directory: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    script = directory / "pytest"
    script.write_text("#!/bin/sh\necho ran\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("PATH", f"{directory}{os.pathsep}{os.environ['PATH']}")


def _row(phase: str, command: str, needs: str = "—") -> Any:
    rows, _ = tc.parse_verification(
        trc.task_text(f"| V1 | {phase} | `{command}` | exit 0 | {needs} |\n")
    )
    return rows[0]


def test_hwt_hp_06_row_records_the_heavy_slot_queue_time(
    tmp_path: Path, lock_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _slot_repo(tmp_path / "demo-slot-1")
    _fake_pytest(tmp_path / "bin", monkeypatch)
    monkeypatch.setenv("D3NEXUS_TEST_STATE_LOCK", "1")
    waiting = threading.Event()
    _spy_on_acquire(monkeypatch, sem, waiting)
    result: dict[str, Any] = {}

    def run() -> None:
        result["row"] = rtc.run_row(_row("GREEN", "pytest -q"), root, 60, [])

    thread = _hold_slot_until_waiter_blocks(lock_dir, waiting, run)
    thread.join(timeout=DEADLINE_SECONDS)

    record = result["row"]
    assert record["outcome"] == "PASS"
    assert record["slot_wait_seconds"] > 0
    assert record["test_state_wait_seconds"] == 0.0
    assert "host_load_wait_seconds" not in record


def test_hwt_hp_06_row_records_the_test_state_queue_time(
    tmp_path: Path,
    lock_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _slot_repo(tmp_path / "demo-slot-1")
    _fake_pytest(tmp_path / "bin", monkeypatch)
    result: dict[str, Any] = {}

    def run() -> None:
        result["row"] = rtc.run_row(_row("GREEN", "pytest -q"), root, 60, [])

    with rtc.state_lock(root, "GREEN"):
        thread = _run_in_thread(run)
        seen = ""
        deadline = time.monotonic() + DEADLINE_SECONDS
        while "test-state lock" not in seen:
            assert time.monotonic() < deadline, "the row never queued"
            seen += capsys.readouterr().err
            time.sleep(0.02)
    thread.join(timeout=DEADLINE_SECONDS)

    record = result["row"]
    assert record["outcome"] == "PASS"
    assert record["test_state_wait_seconds"] > 0
    assert record["slot_wait_seconds"] == 0.0


@pytest.mark.parametrize(
    ("phase", "command", "lock", "expected"),
    [
        ("GREEN", "true", "1", {"test_state_wait_seconds"}),
        ("GREEN", "pytest -q", "1", {"test_state_wait_seconds", "slot_wait_seconds"}),
        ("GREEN", "pytest -q", "0", {"slot_wait_seconds"}),
        ("TIER-B", "true", "1", set()),
        ("TIER-B", "pytest -q", "1", {"slot_wait_seconds"}),
        ("MEASURE", "true", "1", set()),
        ("GREEN", "true", "0", set()),
    ],
)
def test_hwt_ec_05_only_rows_that_took_a_wait_carry_its_field(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    phase: str,
    command: str,
    lock: str,
    expected: set[str],
) -> None:
    root = _slot_repo(tmp_path / "demo-slot-1")
    _fake_pytest(tmp_path / "bin", monkeypatch)
    monkeypatch.setenv("D3NEXUS_TEST_STATE_LOCK", lock)

    record = rtc.run_row(_row(phase, command), root, 60, [])

    assert record["outcome"] == "PASS"
    assert {key for key in WAIT_FIELDS if key in record} == expected
    assert all(record[key] == 0.0 for key in expected)


def test_hwt_ec_05_a_blocked_row_carries_no_wait_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _slot_repo(tmp_path / "demo-slot-1")
    monkeypatch.setenv("D3NEXUS_TEST_STATE_LOCK", "1")
    monkeypatch.delenv("DEMO_UNSET_VARIABLE", raising=False)

    record = rtc.run_row(_row("GREEN", "true", "DEMO_UNSET_VARIABLE"), root, 60, [])

    assert record["outcome"] == "BLOCKED"
    assert not set(WAIT_FIELDS) & set(record)


def _slot_epic(root: Path, rows: str) -> Path:
    for name, text in (
        (f"{trc.EPIC}/demo.en.md", trc.hld_text()),
        (f"{trc.EPIC}/bdd_scenarios.en.md", "# Scenarios\n"),
        (trc.TASK, trc.task_text(rows)),
    ):
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    return root / trc.TASK


def test_hwt_ar_01_evidence_with_wait_fields_still_passes_the_integrity_checks(
    tmp_path: Path,
    lock_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _slot_repo(tmp_path / "demo-slot-1")
    _fake_pytest(tmp_path / "bin", monkeypatch)
    rows = (
        '| V1 | GREEN | `pytest -q` | exit 0; contains "ran" | — |\n'
        "| V2 | TIER-B | `true` | exit 0 | — |\n"
    )
    task = _slot_epic(root, rows)
    (root / "feature.txt").write_text("hello\n", encoding="utf-8")
    tree_before = tc.fingerprint(root)

    assert rtc.main(["verify", str(task)]) == 0

    evidence = json.loads((root / trc.EVIDENCE).read_text(encoding="utf-8"))
    run = evidence["runs"]["verify"]
    by_id = {row["id"]: row for row in run["rows"]}
    assert by_id["V1"]["slot_wait_seconds"] == 0.0
    assert by_id["V1"]["test_state_wait_seconds"] == 0.0
    for other in ("V2", "SCOPE"):
        assert not set(WAIT_FIELDS) & set(by_id[other])
    parsed, _ = tc.parse_verification(trc.task_text(rows))
    assert tc.row_problems(parsed, evidence["runs"]) == []
    assert tc.fingerprint(root) == tree_before
    assert run["tree"] == tree_before[0] and run["patch_id"] == tree_before[1]
    capsys.readouterr()
    assert rtc.main(["status", str(task)]) in (0, 1)
    status_output = capsys.readouterr().out
    assert "condition 2: row" not in status_output
    assert "wait_seconds" not in status_output


def test_hwt_ar_01_check_schema_allows_the_wait_fields_as_optional_numbers() -> None:
    schema = json.loads(RESULT_SCHEMA.read_text(encoding="utf-8"))
    check = schema["properties"]["checks"]["items"]

    for field in ("slot_wait_seconds", "host_load_wait_seconds"):
        assert check["properties"][field] == {"type": "number", "minimum": 0}
        assert field not in check["required"]
    assert check["additionalProperties"] is False


def test_hwt_ar_01_check_with_wait_fields_passes_the_contract_validator() -> None:
    vqc = _import(QC_SCRIPTS, "validate_quality_contract")
    sha = "a" * 40
    result = {
        "provider_id": "python-core",
        "contract_version": 1,
        "profile": "pr",
        "repository_sha": sha,
        "status": "PASS",
        "checks": [
            {
                "id": "test",
                "category": "quality-check",
                "status": "PASS",
                "source": "pytest",
                "duration": 1.5,
                "summary": "test: passed",
                "evidence_refs": ["test-evidence"],
                "slot_wait_seconds": 3.0,
                "host_load_wait_seconds": 0.0,
            }
        ],
        "coverage": {},
        "evidence": [
            {
                "id": "test-evidence",
                "type": "command",
                "source": "pytest",
                "location": "build/quality/test.log",
            }
        ],
        "started_head": sha,
        "finished_head": sha,
        "duration": 1.5,
        "blockers": [],
        "warnings": [],
    }
    invocation = {
        "contract_version": 1,
        "profile": "pr",
        "base_ref": "main",
        "repository_sha": sha,
        "provider_id": "python-core",
        "required": True,
    }

    checked = vqc.validate_provider_result(result, invocation)

    assert checked["status"] == "PASS", checked
    assert checked["findings"] == []
