"""Tier C integration tests for Task 04 of dispatch_truthfulness: worker records, orphans and one lock.

Covers BDD Scenarios:
- DTF-HP-04: A running worker has one record and a finished one has none
- DTF-EC-04: Only a recorded worker with a matching start time and a dead supervisor is ended
- DTF-ST-04: A worker whose supervisor was killed is ended by the next dispatch
- DTF-AR-04: The runner and the dispatch command share one lock per checkout
- DTF-FR-04: An orphan that cannot be ended stops the dispatch
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_CONFIG_SCRIPT = SCRIPTS_DIR / "dev_config.py"
RUNNER_SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"
DEV_IMPL_SCRIPTS_DIR = (
    REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
)

SUBPROCESS_TIMEOUT_SECONDS = 90
RECORD_KEYS = {
    "cwd",
    "epic",
    "pid",
    "slot",
    "started",
    "supervisor_pid",
    "supervisor_started",
    "task",
}
SLEEPER_SOURCE = "import time; time.sleep(120)"


@pytest.fixture(autouse=True)
def real_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The temporary home: `REAL_HOME` and `HOME` both name it, so no test reaches the host's state."""
    home = tmp_path / "temporary_home"
    home.mkdir()
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("HOME", str(home))
    for name in (
        "AGY_PROFILE",
        "ANTIGRAVITY_PROFILE",
        "D3NEXUS_AGY_DIRECT_LOCK_HELD",
        "D3NEXUS_DISPATCH_MIN_FREE_DISK_GB",
        "D3NEXUS_IDLE_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(name, raising=False)
    return home


def _modules() -> SimpleNamespace:
    """The modules under test, imported in the test body so a missing one fails the test and not the collection."""
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    import _process_safety
    import _worker_records

    return SimpleNamespace(wr=_worker_records, ps=_process_safety)


def _lifecycle_runner() -> ModuleType:
    for path in (DEV_IMPL_SCRIPTS_DIR, RUNNER_SCRIPTS_DIR):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    import lifecycle_runner as runner_module

    return runner_module


def _dev_config() -> ModuleType:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    import dev_config

    return dev_config


def _workers_dir() -> Path:
    return Path(os.environ["D3NEXUS_WORKER_DIR"])


def _lock_dir() -> Path:
    return Path(os.environ["D3NEXUS_LOCK_DIR"])


def _record_files(workers: Path) -> list[Path]:
    return sorted(workers.glob("*.json")) if workers.is_dir() else []


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _write_stub_cli(bin_dir: Path, name: str, body: str) -> None:
    """An executable script named `name`; it drains stdin first, as a real CLI reads its prompt."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    stub = bin_dir / name
    stub.write_text(
        f"#!{sys.executable}\nimport sys\nsys.stdin.read()\n{body}", encoding="utf-8"
    )
    stub.chmod(0o755)


def _env_with(bin_dir: Path) -> dict[str, str]:
    return {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
    }


def _claude_project(tmp_path: Path) -> tuple[Path, Path]:
    """A project whose personas all run on `claude`, and a prompt file for it."""
    project = tmp_path / "project"
    project.mkdir()
    _write_json(
        project / ".agents" / "config" / "personas.json",
        {"schema_version": 1, "active_preset": "all-claude"},
    )
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("do the task\n", encoding="utf-8")
    return project, prompt


def _dispatch_argv(project: Path, prompt: Path, log: Path, *extra: str) -> list[str]:
    return [
        sys.executable,
        str(DEV_CONFIG_SCRIPT),
        "--project-root",
        str(project),
        "dispatch",
        "--persona",
        "programmer",
        "--prompt-file",
        str(prompt),
        "--cwd",
        str(project),
        "--log",
        str(log),
        *extra,
    ]


def _run_dispatch(
    project: Path,
    prompt: Path,
    log: Path,
    *extra: str,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        _dispatch_argv(project, prompt, log, *extra),
        env=env if env is not None else dict(os.environ),
        capture_output=True,
        text=True,
        check=False,
        timeout=SUBPROCESS_TIMEOUT_SECONDS,
    )


def _wait_for(check: Callable[[], bool], seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.05)
    return check()


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _spawn_sleeper() -> subprocess.Popen[bytes]:
    """A process of its own session that sleeps; the test that starts it ends it by its process id."""
    return subprocess.Popen(
        [sys.executable, "-c", SLEEPER_SOURCE],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def _end_process(proc: subprocess.Popen[Any]) -> None:
    """End exactly this process and reap it; a process that has ended already is left alone."""
    if proc.poll() is None:
        os.kill(proc.pid, signal.SIGKILL)
    proc.wait(timeout=10)


def _dead_supervisor(wr: ModuleType) -> tuple[int, str]:
    """The id and recorded start time of a process that has ended and has been reaped."""
    proc = _spawn_sleeper()
    started = wr.process_start_time(proc.pid)
    _end_process(proc)
    assert started
    assert wr.process_start_time(proc.pid) == ""
    return proc.pid, started


def _hour_earlier(started: str) -> str:
    moment = datetime.strptime(started, "%a %b %d %H:%M:%S %Y") - timedelta(hours=1)
    return f"{moment:%a %b} {moment.day} {moment:%H:%M:%S %Y}"


def _write_raw_record(
    workers: Path,
    *,
    pid: int,
    started: str,
    supervisor_pid: int,
    supervisor_started: str,
    cwd: Path,
) -> Path:
    path = workers / f"{pid}.json"
    _write_json(
        path,
        {
            "cwd": os.path.realpath(cwd),
            "epic": "demo_epic",
            "pid": pid,
            "slot": 1,
            "started": started,
            "supervisor_pid": supervisor_pid,
            "supervisor_started": supervisor_started,
            "task": "task_01_a",
        },
    )
    return path


def test_dtf_hp_04_a_running_worker_has_one_record_and_a_finished_one_has_none(
    tmp_path: Path,
) -> None:
    """[DTF-HP-04] A running worker has one record and a finished one has none."""
    project, prompt = _claude_project(tmp_path)
    marker = tmp_path / "go.marker"
    bin_dir = tmp_path / "bin"
    _write_stub_cli(
        bin_dir,
        "claude",
        "import time\nfrom pathlib import Path\n"
        f"marker = Path({str(marker)!r})\n"
        "deadline = time.time() + 60\n"
        "while not marker.exists() and time.time() < deadline:\n"
        "    time.sleep(0.05)\n"
        "print('Done.')\n",
    )
    workers = _workers_dir()
    proc = subprocess.Popen(
        _dispatch_argv(
            project,
            prompt,
            tmp_path / "run.log",
            "--mode",
            "write",
            "--epic",
            "demo_epic",
            "--task",
            "task_01_a",
            "--slot",
            "1",
        ),
        env=_env_with(bin_dir),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert _wait_for(lambda: len(_record_files(workers)) == 1, 30), (
            "no worker record appeared while the worker ran"
        )
        files = _record_files(workers)
        assert len(files) == 1
        record = json.loads(files[0].read_text(encoding="utf-8"))
        assert set(record) == RECORD_KEYS
        assert record["cwd"] == os.path.realpath(project)
        assert record["task"] == "task_01_a"
        assert record["epic"] == "demo_epic"
        assert record["slot"] == 1
        assert record["supervisor_pid"] == proc.pid
        assert files[0].name == f"{record['pid']}.json"
        assert record["started"] and record["supervisor_started"]
    finally:
        marker.write_text("go\n", encoding="utf-8")
        try:
            stdout, stderr = proc.communicate(timeout=60)
        except subprocess.TimeoutExpired:
            os.kill(proc.pid, signal.SIGKILL)
            stdout, stderr = proc.communicate(timeout=10)
    assert proc.returncode == 0, (stdout, stderr)
    assert _record_files(workers) == []


def test_dtf_ec_04_only_a_recorded_worker_with_a_matching_start_time_and_a_dead_supervisor_is_ended(
    tmp_path: Path, real_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """[DTF-EC-04] Only a recorded worker with a matching start time and a dead supervisor is ended."""
    mods = _modules()
    wr = mods.wr
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    workers = wr.records_dir(real_home)
    assert workers == _workers_dir()
    workers.mkdir(parents=True)
    sleepers = [_spawn_sleeper() for _ in range(4)]
    try:
        dead_pid, dead_started = _dead_supervisor(wr)
        own_started = wr.process_start_time(os.getpid())
        started = [wr.process_start_time(p.pid) for p in sleepers]
        assert all(started) and own_started
        pids = [p.pid for p in sleepers]
        paths = [
            _write_raw_record(
                workers,
                pid=pids[0],
                started=_hour_earlier(started[0]),
                supervisor_pid=dead_pid,
                supervisor_started=dead_started,
                cwd=checkout,
            ),
            _write_raw_record(
                workers,
                pid=pids[1],
                started=started[1],
                supervisor_pid=os.getpid(),
                supervisor_started=own_started,
                cwd=checkout,
            ),
            _write_raw_record(
                workers,
                pid=pids[2],
                started=started[2],
                supervisor_pid=dead_pid,
                supervisor_started=dead_started,
                cwd=elsewhere,
            ),
            _write_raw_record(
                workers,
                pid=pids[3],
                started=started[3],
                supervisor_pid=dead_pid,
                supervisor_started=dead_started,
                cwd=checkout,
            ),
        ]
        junk = workers / "junk.json"
        junk.write_text("not json", encoding="utf-8")
        capsys.readouterr()

        ended = wr.end_orphans(checkout, real_home=real_home)

        err = capsys.readouterr().err
        assert ended == [pids[3]]
        assert sleepers[3].wait(timeout=15) is not None
        assert all(p.poll() is None for p in sleepers[:3])
        assert [p.exists() for p in paths] == [False, True, True, False]
        assert junk.exists()
        assert err.count(str(junk)) == 1
        assert err.count("dropped worker record") == 1
        assert f"dropped worker record {pids[0]}: start time changed" in err
        assert f"ended orphan worker {pids[3]}" in err
    finally:
        for sleeper in sleepers:
            _end_process(sleeper)


def test_dtf_st_04_orphan_of_a_killed_supervisor_is_ended_by_the_next_dispatch(
    tmp_path: Path,
) -> None:
    """[DTF-ST-04] A worker whose supervisor was killed is ended by the next dispatch."""
    project, prompt = _claude_project(tmp_path)
    workers = _workers_dir()
    pid_file = tmp_path / "first_stub.pid"
    late = project / "late.txt"
    first_bin = tmp_path / "bin_first"
    _write_stub_cli(
        first_bin,
        "claude",
        "import os, time\nfrom pathlib import Path\n"
        f"Path({str(pid_file)!r}).write_text(str(os.getpid()))\n"
        "time.sleep(5)\n"
        f"Path({str(late)!r}).write_text('late')\n"
        "print('Done.')\n",
    )
    second_bin = tmp_path / "bin_second"
    _write_stub_cli(second_bin, "claude", "print('Done.')\n")
    first = subprocess.Popen(
        _dispatch_argv(project, prompt, tmp_path / "first.log", "--mode", "write"),
        env=_env_with(first_bin),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    stub_pid = 0
    try:
        assert _wait_for(
            lambda: pid_file.is_file() and pid_file.read_text().strip().isdigit(), 30
        ), "the first stub did not start"
        stub_started = time.monotonic()
        stub_pid = int(pid_file.read_text().strip())
        assert _wait_for(lambda: len(_record_files(workers)) == 1, 10), (
            "no worker record appeared while the first stub ran"
        )
        os.kill(first.pid, signal.SIGKILL)
        first.wait(timeout=10)
        assert _pid_alive(stub_pid), "the first stub ended with its supervisor"

        second = _run_dispatch(
            project,
            prompt,
            tmp_path / "second.log",
            "--mode",
            "write",
            env=_env_with(second_bin),
        )

        assert second.returncode == 0, (second.stdout, second.stderr)
        assert json.loads(second.stdout)["status"] == "ok"
        assert f"ended orphan worker {stub_pid}" in second.stderr
        assert _wait_for(lambda: not _pid_alive(stub_pid), 10)
        stub_pid = 0  # the stub has ended: its id may belong to another process by now
        time.sleep(max(0.0, stub_started + 7 - time.monotonic()))
        assert not late.exists()
        assert _record_files(workers) == []
    finally:
        if first.poll() is None:
            os.kill(first.pid, signal.SIGKILL)
            first.wait(timeout=10)
        if stub_pid and _pid_alive(stub_pid):
            os.kill(stub_pid, signal.SIGKILL)


def test_dtf_ar_04_the_runner_and_the_dispatch_command_share_one_lock_per_checkout(
    tmp_path: Path, real_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[DTF-AR-04] The runner and the dispatch command share one lock per checkout."""
    wr = _modules().wr
    project, prompt = _claude_project(tmp_path)
    started = tmp_path / "stub_starts.txt"
    bin_dir = tmp_path / "bin"
    _write_stub_cli(
        bin_dir,
        "claude",
        f"with open({str(started)!r}, 'a') as handle:\n"
        "    handle.write('start\\n')\n"
        "print('Done.')\n",
    )
    monkeypatch.setenv("PATH", _env_with(bin_dir)["PATH"])
    dispatcher = _lifecycle_runner().ModelDispatcher(
        project, timeout_seconds=60, real_home=real_home
    )

    with wr.checkout_guard(project, real_home=real_home):
        write_rc, _write_out, write_err = dispatcher.dispatch("claude", ["-p"], "brief")
        assert write_rc == 1
        assert write_err.startswith("slot_busy: ")
        assert not started.exists()

        read_rc, _read_out, read_err = dispatcher.dispatch(
            "claude", ["-p", "--permission-mode", "plan"], "brief"
        )
        assert read_rc == 0, read_err
        assert started.read_text().count("start") == 1

        command = _run_dispatch(
            project, prompt, tmp_path / "command.log", "--mode", "write"
        )

    assert command.returncode == 1, (command.stdout, command.stderr)
    result = json.loads(command.stdout)
    assert result["status"] == "slot_busy"
    assert result["reason"] == "another write-mode dispatch holds this checkout"
    assert started.read_text().count("start") == 1
    lock_files = sorted(p.name for p in _lock_dir().iterdir())
    assert len(lock_files) == 1
    assert lock_files[0].startswith("dispatch-write-")
    assert _record_files(_workers_dir()) == []


def test_dtf_fr_04_an_orphan_that_cannot_be_ended_stops_the_dispatch(
    tmp_path: Path,
    real_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[DTF-FR-04] An orphan that cannot be ended stops the dispatch."""
    mods = _modules()
    wr = mods.wr
    project, prompt = _claude_project(tmp_path)
    workers = _workers_dir()
    workers.mkdir(parents=True)
    survivor = _spawn_sleeper()
    try:
        dead_pid, dead_started = _dead_supervisor(wr)
        record = _write_raw_record(
            workers,
            pid=survivor.pid,
            started=wr.process_start_time(survivor.pid),
            supervisor_pid=dead_pid,
            supervisor_started=dead_started,
            cwd=project,
        )
        monkeypatch.setattr(
            mods.ps,
            "terminate_process_tree",
            lambda pid, **_kw: mods.ps.TreeTerminationResult(
                discovery_ok=True,
                used_pgid_fallback=False,
                surviving_pids=frozenset({pid}),
            ),
        )
        launches: list[list[str]] = []

        def counting_launcher(argv: list[str], **_kwargs: Any) -> tuple[int, str, str]:
            launches.append(argv)
            return 0, "Done.", ""

        capsys.readouterr()
        rc = _dev_config().cmd_dispatch(
            project,
            persona="programmer",
            mode="write",
            prompt_file=prompt,
            cwd=project,
            log=tmp_path / "blocked.log",
            real_home=real_home,
            launcher=counting_launcher,
        )

        result = json.loads(capsys.readouterr().out)
        assert rc == 1
        assert result["status"] == "slot_busy"
        assert "orphan worker" in result["reason"]
        assert str(survivor.pid) in result["reason"]
        assert launches == []
        assert record.exists()
    finally:
        _end_process(survivor)


def _blank_start_time_for(
    wr: ModuleType, monkeypatch: pytest.MonkeyPatch, pid: int
) -> None:
    """Make the start-time probe answer `""` for `pid` alone, as a failed `ps` does."""
    real = wr.process_start_time
    monkeypatch.setattr(
        wr, "process_start_time", lambda target: "" if target == pid else real(target)
    )


def _signal_probe_raises(
    monkeypatch: pytest.MonkeyPatch, pid: int, error: Exception
) -> None:
    """Make `os.kill(pid, 0)` raise `error`; every other call goes to the real `os.kill`."""
    real_kill = os.kill

    def probe(target: int, sig: int) -> None:
        if target == pid and sig == 0:
            raise error
        real_kill(target, sig)

    monkeypatch.setattr(os, "kill", probe)


@pytest.mark.parametrize("probe_error", [None, PermissionError])
def test_end_orphans_keeps_the_worker_of_a_supervisor_whose_start_time_cannot_be_read(
    tmp_path: Path,
    real_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    probe_error: type[Exception] | None,
) -> None:
    """An empty start time of a supervisor that exists is unknown, not dead: its worker is left alone."""
    wr = _modules().wr
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    workers = wr.records_dir(real_home)
    workers.mkdir(parents=True)
    sleeper = _spawn_sleeper()
    try:
        own_started = wr.process_start_time(os.getpid())
        started = wr.process_start_time(sleeper.pid)
        assert own_started and started
        record = _write_raw_record(
            workers,
            pid=sleeper.pid,
            started=started,
            supervisor_pid=os.getpid(),
            supervisor_started=own_started,
            cwd=checkout,
        )
        _blank_start_time_for(wr, monkeypatch, os.getpid())
        if probe_error is not None:
            _signal_probe_raises(monkeypatch, os.getpid(), probe_error("not allowed"))
        capsys.readouterr()

        ended = wr.end_orphans(checkout, real_home=real_home)

        assert ended == []
        assert sleeper.poll() is None
        assert record.exists()
        assert "ended orphan worker" not in capsys.readouterr().err
    finally:
        _end_process(sleeper)


def test_end_orphans_ends_a_worker_whose_supervisor_id_has_another_start_time(
    tmp_path: Path, real_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A supervisor id that now belongs to a younger process is dead: its worker is ended."""
    wr = _modules().wr
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    workers = wr.records_dir(real_home)
    workers.mkdir(parents=True)
    sleeper = _spawn_sleeper()
    try:
        own_started = wr.process_start_time(os.getpid())
        started = wr.process_start_time(sleeper.pid)
        assert own_started and started
        record = _write_raw_record(
            workers,
            pid=sleeper.pid,
            started=started,
            supervisor_pid=os.getpid(),
            supervisor_started=_hour_earlier(own_started),
            cwd=checkout,
        )
        capsys.readouterr()

        ended = wr.end_orphans(checkout, real_home=real_home)

        assert ended == [sleeper.pid]
        assert sleeper.wait(timeout=15) is not None
        assert not record.exists()
    finally:
        _end_process(sleeper)


@pytest.mark.parametrize("probe_error", [None, PermissionError])
def test_end_orphans_keeps_a_record_whose_worker_start_time_cannot_be_read(
    tmp_path: Path,
    real_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    probe_error: type[Exception] | None,
) -> None:
    """An empty start time of a worker that exists is unknown: keep the record, touch nothing, warn once."""
    wr = _modules().wr
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    workers = wr.records_dir(real_home)
    workers.mkdir(parents=True)
    sleeper = _spawn_sleeper()
    try:
        dead_pid, dead_started = _dead_supervisor(wr)
        started = wr.process_start_time(sleeper.pid)
        assert started
        record = _write_raw_record(
            workers,
            pid=sleeper.pid,
            started=started,
            supervisor_pid=dead_pid,
            supervisor_started=dead_started,
            cwd=checkout,
        )
        _blank_start_time_for(wr, monkeypatch, sleeper.pid)
        if probe_error is not None:
            _signal_probe_raises(monkeypatch, sleeper.pid, probe_error("not allowed"))
        capsys.readouterr()

        ended = wr.end_orphans(checkout, real_home=real_home)

        err = capsys.readouterr().err
        assert ended == []
        assert sleeper.poll() is None
        assert record.exists()
        naming_the_worker = [
            line for line in err.splitlines() if str(sleeper.pid) in line
        ]
        assert len(naming_the_worker) == 1
        assert naming_the_worker[0].startswith("warning: ")
        assert "ended orphan worker" not in err
    finally:
        _end_process(sleeper)


def test_end_orphans_drops_the_record_of_a_worker_that_is_gone(
    tmp_path: Path, real_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An empty start time of a process that does not exist drops the record, with no warning and no signal."""
    wr = _modules().wr
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    workers = wr.records_dir(real_home)
    workers.mkdir(parents=True)
    dead_pid, dead_started = _dead_supervisor(wr)
    gone_pid, gone_started = _dead_supervisor(wr)
    record = _write_raw_record(
        workers,
        pid=gone_pid,
        started=gone_started,
        supervisor_pid=dead_pid,
        supervisor_started=dead_started,
        cwd=checkout,
    )
    capsys.readouterr()

    ended = wr.end_orphans(checkout, real_home=real_home)

    assert ended == []
    assert not record.exists()
    assert capsys.readouterr().err == ""


def test_write_record_turns_an_unexpandable_folder_into_one_warning(
    tmp_path: Path,
    real_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`expanduser()` raises `RuntimeError` for an unknown user: the worker still runs, and the caller gets `None`."""
    wr = _modules().wr
    monkeypatch.setenv("D3NEXUS_WORKER_DIR", "~dtf_no_such_user_zz/workers")
    capsys.readouterr()

    path = wr.write_record(
        os.getpid(), cwd=tmp_path, owner={"epic": "demo_epic"}, real_home=real_home
    )

    lines = capsys.readouterr().err.splitlines()
    assert path is None
    assert len(lines) == 1
    assert lines[0].startswith("warning: worker record not written: ")


def test_write_record_turns_an_error_of_ps_into_one_warning(
    tmp_path: Path,
    real_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An ordinary error while the start time is read gives one warning and `None`, never a raise."""
    wr = _modules().wr

    def failing_ps(_pid: int) -> str:
        raise RuntimeError("ps exploded")

    monkeypatch.setattr(wr, "process_start_time", failing_ps)
    capsys.readouterr()

    path = wr.write_record(
        os.getpid(), cwd=tmp_path, owner={"epic": "demo_epic"}, real_home=real_home
    )

    lines = capsys.readouterr().err.splitlines()
    assert path is None
    assert len(lines) == 1
    assert lines[0].startswith("warning: worker record not written: ")
    assert "ps exploded" in lines[0]
    assert _record_files(_workers_dir()) == []


@pytest.mark.parametrize("interrupt", [KeyboardInterrupt, SystemExit])
def test_write_record_lets_an_interrupt_pass(
    tmp_path: Path,
    real_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    interrupt: type[BaseException],
) -> None:
    """`KeyboardInterrupt` and `SystemExit` are not errors of the record: they reach the caller."""
    wr = _modules().wr

    def interrupted_ps(_pid: int) -> str:
        raise interrupt()

    monkeypatch.setattr(wr, "process_start_time", interrupted_ps)

    with pytest.raises(interrupt):
        wr.write_record(
            os.getpid(), cwd=tmp_path, owner={"epic": "demo_epic"}, real_home=real_home
        )
