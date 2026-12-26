"""Tests for the host budget of heavy steps: cores, memory and disk decide what runs side by side.

Two fixed slots let two repositories run heavy steps together whatever they needed, and commands
typed by hand took no slot at all. A slot now also says how many cores its step uses, and a step
starts beside others only when it fits.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
import contextlib
import fcntl
import importlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
HEAVY_RUN = REPO_ROOT / "scripts" / "heavy_run.py"
WAIT_SECONDS = 30.0


def _load(name: str) -> ModuleType:
    if str(QC_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(QC_SCRIPTS))
    return importlib.import_module(name)


sem = _load("_host_heavy_semaphore")


def _until(probe: Callable[[], Any], what: str) -> Any:
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        value = probe()
        if value:
            return value
        time.sleep(0.02)
    raise AssertionError(f"timed out waiting for {what}")


@pytest.fixture
def locks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A lock folder of its own, a budget of ten cores and no reading of the real host."""
    path = tmp_path / "locks"
    # `verify.sh` passes the first and the last one on when it runs from the queue itself.
    for name in (
        "D3NEXUS_HEAVY_SLOT_HELD_DIR",
        "D3NEXUS_HEAVY_QUALITY_SLOTS",
        "CARGO_BUILD_JOBS",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("D3NEXUS_LOCK_DIR", str(path))
    monkeypatch.setenv("D3NEXUS_HEAVY_CPU_BUDGET", "10")
    monkeypatch.setenv("D3NEXUS_SIMULATE_FREE_DISK_GB", "100")
    monkeypatch.setenv("D3NEXUS_SIMULATE_FREE_MEMORY_GB", "32")
    return path


@contextlib.contextmanager
def _step(locks: Path, cores: float | None = None, **options: Any) -> Iterator[int]:
    """A running heavy step."""
    options = {"slot_count": 4, "capability": "test", "poll_interval": 0.02, **options}
    with sem.acquire_heavy_capability_slot(
        lock_dir=locks, cores=cores, **options
    ) as slot:
        assert slot is not None
        yield slot


def _fits(locks: Path, cores: float | None = None, **options: Any) -> bool:
    """Whether a step starts at once beside the running ones."""
    polls: list[None] = []

    def second_poll() -> bool:
        polls.append(None)
        return len(polls) > 3

    try:
        with _step(locks, cores, is_aborted=second_poll, **options):
            return True
    except sem.HeavySlotAbortedError:
        return False


def test_steps_run_side_by_side_while_their_cores_fit(locks: Path) -> None:
    with _step(locks, 4), _step(locks, 4):
        assert not _fits(locks, 4)
        assert _fits(locks, 2)
    with _step(locks, 4):
        assert _fits(locks, 4)


def test_a_waiting_step_starts_when_a_running_one_ends(locks: Path) -> None:
    started = threading.Event()

    def wait_for_room() -> None:
        with _step(locks, 6):
            started.set()

    with _step(locks, 6):
        waiter = threading.Thread(target=wait_for_room)
        waiter.start()
        assert not started.wait(timeout=0.3)
    assert started.wait(timeout=WAIT_SECONDS)
    waiter.join(timeout=WAIT_SECONDS)


@pytest.mark.parametrize(("free_disk", "starts"), [("100", True), ("1", False)])
def test_a_large_step_is_not_overtaken_for_ever(
    locks: Path, monkeypatch: pytest.MonkeyPatch, free_disk: str, starts: bool
) -> None:
    """After the wait limit a free slot is enough, but never on a host short of disk."""
    monkeypatch.setattr(sem, "BUDGET_WAIT_SECONDS", 0.2)
    monkeypatch.setenv("D3NEXUS_SIMULATE_FREE_DISK_GB", free_disk)
    began = time.monotonic()
    started = False
    with (
        contextlib.suppress(sem.HeavySlotAbortedError),
        _step(locks, 4),
        _step(locks, 9, is_aborted=lambda: time.monotonic() - began > 1),
    ):
        started = True
        assert time.monotonic() - began >= 0.2
    assert started is starts


def test_a_step_larger_than_the_budget_runs_alone(locks: Path) -> None:
    with _step(locks, 99):
        assert not _fits(locks, 1)
    with _step(locks, 1):
        assert not _fits(locks, 99)


def test_zero_turns_the_budget_off_and_leaves_the_slot_count(
    locks: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("D3NEXUS_HEAVY_CPU_BUDGET", "0")
    monkeypatch.setenv("D3NEXUS_SIMULATE_FREE_DISK_GB", "1")
    with _step(locks, 99, slot_count=2):
        assert _fits(locks, 99, slot_count=2)
        with _step(locks, 99, slot_count=2):
            assert not _fits(locks, 1, slot_count=2)


def test_a_project_with_fewer_slots_is_not_shut_out_by_others(locks: Path) -> None:
    """Steps with four slots take the high ones first, so slots 1 and 2 stay for a limit of two."""
    with _step(locks, 2), _step(locks, 2):
        assert _fits(locks, 2, slot_count=2)


@pytest.mark.parametrize(
    ("name", "value"),
    [("D3NEXUS_SIMULATE_FREE_DISK_GB", "6"), ("D3NEXUS_SIMULATE_FREE_MEMORY_GB", "5")],
)
def test_low_disk_or_memory_leaves_one_heavy_step_at_a_time(
    locks: Path, monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with _step(locks, 1):
        assert not _fits(locks, 1)
    assert _fits(locks, 1)


def test_a_killed_step_gives_its_cores_back(locks: Path) -> None:
    code = (
        "import sys, time, pathlib\n"
        f"sys.path.insert(0, {str(QC_SCRIPTS)!r})\n"
        "import _host_heavy_semaphore as sem\n"
        f"lock_dir = pathlib.Path({str(locks)!r})\n"
        "with sem.acquire_heavy_capability_slot(slot_count=4, lock_dir=lock_dir, cores=9):\n"
        "    print('held', flush=True)\n"
        "    time.sleep(60)\n"
    )
    holder = subprocess.Popen(
        [sys.executable, "-c", code], stdout=subprocess.PIPE, text=True
    )
    try:
        assert holder.stdout is not None
        assert holder.stdout.readline() == "held\n"
        assert not _fits(locks, 4)
    finally:
        holder.kill()
        holder.communicate(timeout=WAIT_SECONDS)
    assert _fits(locks, 4)


def test_a_slot_held_by_an_older_kit_counts_as_an_ordinary_step(locks: Path) -> None:
    locks.mkdir()
    with (locks / "heavy_quality_slot_1.lock").open("w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        assert not _fits(locks, 6)
        assert _fits(locks, 5)


def test_a_step_that_needs_more_than_the_default_is_charged_what_it_used(
    tmp_path: Path, locks: Path
) -> None:
    """The cost belongs to the project, so a measurement in one worktree serves the others."""
    repo = tmp_path / "app"
    slot = repo / ".worktrees" / "epic-a"
    step = {"provider_id": "web", "capability": "test_e2e"}
    sem.record_step_cores(locks, repo_root=slot, cores=8.0, **step)
    with _step(locks, 4):
        assert not _fits(locks, repo_root=repo, **step)
        assert _fits(locks, repo_root=tmp_path / "other", **step)

    # One unusual run moves the cost half way, not all the way.
    sem.record_step_cores(locks, repo_root=repo, cores=4.0, **step)
    with _step(locks, 4):
        assert _fits(locks, repo_root=repo, **step)
        assert not _fits(locks, 7)


def test_a_low_measurement_never_lowers_the_charge(tmp_path: Path, locks: Path) -> None:
    """Processes that ended between two samples are not in the measured value."""
    step = {"repo_root": tmp_path, "provider_id": "rust", "capability": "coverage"}
    sem.record_step_cores(locks, cores=0.5, **step)
    with _step(locks, 6):
        assert not _fits(locks, **step)


def test_an_unreadable_cost_file_means_the_default_cost(
    tmp_path: Path, locks: Path
) -> None:
    locks.mkdir()
    (locks / "heavy_step_costs.json").write_text('{"x/": [', encoding="utf-8")
    with _step(locks, 5):
        assert _fits(locks, repo_root=tmp_path)
    sem.record_step_cores(
        locks, repo_root=tmp_path, provider_id="p", capability="test", cores=1.0
    )
    costs = json.loads((locks / "heavy_step_costs.json").read_text(encoding="utf-8"))
    assert costs == {f"{tmp_path.name}/p/test": 1.0}


def test_the_load_gate_does_not_count_the_load_of_known_steps(
    locks: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A gate must not wait ten minutes for the load of a step the budget has let in."""
    cpus = os.cpu_count() or 1
    gate = sem.HostLoadGate(max_load_ratio=1.0, memory_level=0, wait_seconds=0.0)
    sem.reset_host_wait_budget()
    monkeypatch.setattr(sem, "_read_load_ratio", lambda: 1.0 + 3.0 / cpus)
    with pytest.raises(sem.HostBusyError), _step(locks, 1, load_gate=gate):
        pass
    with _step(locks, 4), _step(locks, 1, load_gate=gate):
        pass
    sem.reset_host_wait_budget()


def test_other_heavy_steps_names_what_runs_beside(tmp_path: Path, locks: Path) -> None:
    assert sem.other_heavy_steps(locks) == []
    with _step(locks, 3, repo_root=tmp_path / "app" / ".worktrees" / "x") as slot:
        assert sem.other_heavy_steps(locks, own_slot=slot) == []
        assert [s["step"] for s in sem.other_heavy_steps(locks)] == ["app:test"]
    assert sem.other_heavy_steps(locks) == []


def test_a_lone_cargo_step_gets_more_jobs(locks: Path) -> None:
    with _step(locks, 6) as slot:
        alone = sem.cargo_jobs(locks, slot)
        with _step(locks, 2):
            assert sem.cargo_jobs(locks, slot) == 6
    assert alone == min(8, os.cpu_count() or 1)


# --- commands typed by hand -------------------------------------------------------------------


def _heavy_run(*args: str, **env: str) -> subprocess.CompletedProcess[str]:
    clean = {k: v for k, v in os.environ.items() if k != "PYTEST_CURRENT_TEST"}
    return subprocess.run(
        [sys.executable, str(HEAVY_RUN), *args],
        env={**clean, "VERIFY_SH_ACTIVE": "", **env},
        capture_output=True,
        text=True,
        check=False,
        timeout=WAIT_SECONDS,
    )


SHOW_ENV = (
    "import json, os; print(json.dumps({k: os.environ.get(k) for k in "
    "('D3NEXUS_HEAVY_SLOT_HELD_DIR', 'CARGO_BUILD_JOBS')} | {'nice': os.getpriority(os.PRIO_PROCESS, 0)}))"
)


def test_heavy_run_holds_a_slot_and_returns_the_exit_code(locks: Path) -> None:
    probe = (
        f"import sys; sys.path.insert(0, {str(QC_SCRIPTS)!r})\n"
        "import pathlib, _host_heavy_semaphore as sem\n"
        f"print([s['cores'] for s in sem.other_heavy_steps(pathlib.Path({str(locks)!r}))])\n"
        "sys.exit(7)\n"
    )
    done = _heavy_run("--cores", "3", "--", sys.executable, "-c", probe)
    assert (done.returncode, done.stdout) == (7, "[3.0]\n"), done.stderr

    shown = json.loads(_heavy_run("--", sys.executable, "-c", SHOW_ENV).stdout)
    assert shown["D3NEXUS_HEAVY_SLOT_HELD_DIR"] == str(locks.resolve())
    assert shown["CARGO_BUILD_JOBS"] == str(min(8, os.cpu_count() or 1))


def test_heavy_run_stops_waiting_and_runs_with_low_priority(locks: Path) -> None:
    with _step(locks, 10):
        done = _heavy_run("--max-wait", "0.5", "--", sys.executable, "-c", SHOW_ENV)
    assert done.returncode == 0, done.stderr
    shown = json.loads(done.stdout)
    assert shown["nice"] >= 10
    assert shown["CARGO_BUILD_JOBS"] == "4"
    assert shown["D3NEXUS_HEAVY_SLOT_HELD_DIR"] is None
    assert "low priority" in done.stderr


def test_heavy_run_inside_a_heavy_step_takes_no_second_slot(locks: Path) -> None:
    with _step(locks, 10):
        done = _heavy_run(
            "--",
            sys.executable,
            "-c",
            "print('ran')",
            D3NEXUS_HEAVY_SLOT_HELD_DIR=str(locks.resolve()),
        )
    assert (done.returncode, done.stdout) == (0, "ran\n"), done.stderr


def test_heavy_run_passes_a_stop_signal_on(locks: Path) -> None:
    child = (
        "import signal, sys, time\n"
        "signal.signal(signal.SIGTERM, lambda *_: sys.exit(5))\n"
        "print('up', flush=True)\n"
        "time.sleep(60)\n"
    )
    proc = subprocess.Popen(
        [sys.executable, str(HEAVY_RUN), "--", sys.executable, "-c", child],
        stdout=subprocess.PIPE,
        text=True,
    )
    assert proc.stdout is not None
    assert proc.stdout.readline() == "up\n"
    proc.send_signal(signal.SIGTERM)
    proc.communicate(timeout=WAIT_SECONDS)
    assert proc.returncode == 5


def test_heavy_run_reports_a_missing_command(locks: Path) -> None:
    assert _heavy_run("--", "no-such-command-here").returncode == 127
    assert _heavy_run().returncode == 2


@pytest.mark.parametrize(
    ("args", "env", "wrapped"),
    [
        pytest.param(["--full"], {}, True, id="by-hand"),
        pytest.param(["--full"], {"VERIFY_SH_WORKERS": "3"}, True, id="workers"),
        pytest.param(["--full"], {"VERIFY_SH_WORKERS": "auto"}, True, id="no-number"),
        pytest.param(["--full"], {"VERIFY_SH_WORKERS": "-1"}, True, id="negative"),
        pytest.param(["--static-only"], {}, False, id="static-only"),
        pytest.param(
            ["--full"], {"D3NEXUS_HEAVY_SLOT_HELD_DIR": "/held"}, False, id="in-a-gate"
        ),
        pytest.param(["--full"], {"VERIFY_SH_ACTIVE": "1"}, False, id="nested"),
    ],
)
def test_verify_sh_queues_as_a_heavy_step(
    tmp_path: Path, args: list[str], env: Mapping[str, str], wrapped: bool
) -> None:
    """The first Python call shows whether the script restarted itself through `heavy_run.py`."""
    calls = tmp_path / "calls"
    stub = tmp_path / "bin" / "python3"
    stub.parent.mkdir()
    # The stub ends the script at its first Python call, so no suite ever runs.
    stub.write_text(
        f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{calls}"\n'
        'case "$1" in *heavy_run.py) exit 0;; esac\nkill -9 $PPID\n',
        encoding="utf-8",
    )
    stub.chmod(0o755)
    clean = {
        k: v
        for k, v in os.environ.items()
        if k
        not in ("VERIFY_SH_ACTIVE", "D3NEXUS_HEAVY_SLOT_HELD_DIR", "VERIFY_SH_WORKERS")
    }
    subprocess.run(
        ["bash", str(REPO_ROOT / "scripts" / "verify.sh"), *args],
        env={**clean, "PATH": f"{stub.parent}:{os.environ['PATH']}", **env},
        capture_output=True,
        check=False,
        timeout=WAIT_SECONDS,
    )
    first = calls.read_text(encoding="utf-8").splitlines()[0]
    assert ("heavy_run.py" in first) is wrapped, first
    if wrapped:
        workers = env.get("VERIFY_SH_WORKERS", "")
        assert f"--cores {workers if workers.isdigit() else 6} " in first
        assert first.endswith("scripts/verify.sh --full")


def test_verify_sh_still_checks_the_host_load_after_it_queued(tmp_path: Path) -> None:
    """The slot it took for itself must not count as a gate that has checked the load."""
    scripts = tmp_path / "kit" / "scripts"
    scripts.mkdir(parents=True)
    verify = (REPO_ROOT / "scripts" / "verify.sh").read_text(encoding="utf-8")
    # Everything after the load check would start the suites.
    head, mark, _ = verify.partition("  gate_rc=$?\n")
    assert mark
    (scripts / "verify.sh").write_text(
        head + mark + '  echo "load gate: $gate_rc"\nfi\nfi\n', encoding="utf-8"
    )
    (scripts / "heavy_run.py").write_text(
        "import os, subprocess, sys\n"
        "command = sys.argv[sys.argv.index('--') + 1 :]\n"
        "env = {**os.environ, 'D3NEXUS_HEAVY_SLOT_HELD_DIR': '/held'}\n"
        "sys.exit(subprocess.run(command, env=env).returncode)\n",
        encoding="utf-8",
    )
    clean = {
        k: v
        for k, v in os.environ.items()
        if k not in ("VERIFY_SH_ACTIVE", "D3NEXUS_HEAVY_SLOT_HELD_DIR")
    }
    done = subprocess.run(
        ["bash", str(scripts / "verify.sh"), "--suites-only", "--host-load-gate"],
        env={
            **clean,
            "D3NEXUS_VERIFY_HOST_LOAD_MAX": "0.000001",
            "D3NEXUS_VERIFY_HOST_LOAD_WAIT": "0",
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=WAIT_SECONDS,
    )
    assert "load gate: 75" in done.stdout, done.stdout + done.stderr


# --- the command guard ------------------------------------------------------------------------


def _guard(command: str) -> dict[str, Any]:
    spec = importlib.util.spec_from_file_location(
        "pre_tool_command_guard", REPO_ROOT / "hooks" / "pre_tool_command_guard.py"
    )
    assert spec is not None
    assert spec.loader is not None
    guard = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = guard
    spec.loader.exec_module(guard)
    payload = {
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "cwd": str(REPO_ROOT),
    }
    result: dict[str, Any] = guard.evaluate_hook_payload(payload)
    return result.get("hookSpecificOutput", {})


@pytest.mark.parametrize(
    "command",
    [
        "cargo test --workspace",
        "cargo test",
        "RUST_LOG=debug cargo +nightly build --release",
        "cd crates && cargo clippy --all-targets -- -D warnings",
        "cargo nextest run --workspace | tail -5",
        "cargo llvm-cov --workspace --lcov",
    ],
)
def test_the_guard_sends_a_full_cargo_command_to_the_queue(command: str) -> None:
    """It names the command to run and never approves one by itself."""
    answer = _guard(command)
    assert answer["permissionDecision"] == "deny"
    assert "heavy_run.py" in answer["permissionDecisionReason"]
    assert "-- cargo" in answer["permissionDecisionReason"]


@pytest.mark.parametrize(
    "command",
    [
        "cargo test -p server a_bookmark",
        "cargo check --package=server",
        "cargo build --bin api",
        "cargo test --manifest-path tools/x/Cargo.toml",
        "cargo fmt --all",
        "cargo run -p xtask -- provider-check",
        "cargo test --help",
        "cargo clippy --version",
        "cargo clippy -V",
        "cargo nextest show-config version",
        "cargo llvm-cov report --lcov",
        "cargo llvm-cov clean --workspace",
        "d3nexus heavy-run -- cargo test --workspace",
        f'python3 "{HEAVY_RUN}" -- cargo test --workspace',
    ],
)
def test_the_guard_leaves_other_cargo_commands_alone(command: str) -> None:
    assert _guard(command) == {}
