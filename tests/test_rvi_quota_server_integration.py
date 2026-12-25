"""Task 03 of reviewer_isolation: stopping the quota server stops only the server.

Covers BDD Scenarios:
- RVI-HP-03: stopping the quota server leaves its clients alone
- RVI-EC-05: a stale pid file does not point at another program
- RVI-ST-04: a server that ignores the polite signal is ended, and a taken-over port is not touched
- RVI-AR-03: a protected process is never stopped
- RVI-FR-04: the server is not stopped when nobody can say who listens
"""

from __future__ import annotations

import contextlib
import os
import signal
import socket
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import rvi_support

# The stand-in quota server: the file is named `agy_quota.py`, it listens on a free port and writes the port down.
_SERVER = """\
import os
import random
import signal
import socket
import sys
import time

mode, port_file = sys.argv[1], sys.argv[2]
if mode == "ignore-term":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
while True:
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    port = random.randrange(20000, 40000)
    try:
        sock.bind(("127.0.0.1", port))
        break
    except OSError:
        sock.close()
sock.listen(8)
with open(port_file + ".tmp", "w") as handle:
    handle.write(str(port))
os.replace(port_file + ".tmp", port_file)
while True:
    time.sleep(0.1)
"""

# A program that is not the quota server: it waits until it can bind the port (0: it binds nothing),
# and it writes down each signal that it gets instead of ending.
_OTHER = """\
import signal
import socket
import sys
import time
from pathlib import Path

port, record, state = int(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])


def note(signum, frame):
    with record.open("a") as handle:
        handle.write(f"{signum}\\n")


for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
    signal.signal(number, note)
state.write_text("waiting")
bound = None
while port and bound is None:
    candidate = socket.socket()
    candidate.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        candidate.bind(("127.0.0.1", port))
    except OSError:
        candidate.close()
        time.sleep(0.01)
        continue
    candidate.listen(8)
    bound = candidate
state.write_text("listening" if port else "running")
while True:
    time.sleep(0.1)
"""

# A client that holds an open connection to the server.
_CLIENT = """\
import socket
import sys
import time
from pathlib import Path

connection = socket.create_connection(("127.0.0.1", int(sys.argv[1])))
Path(sys.argv[2]).write_text("connected")
time.sleep(600)
"""

# The start time that a newer quota server with the same process number has.
_LATER = "Fri Jan  1 00:00:00 2100"


class _Signals:
    """A stand-in for `os.kill` that sends each signal on and lists those that are not the existence check."""

    def __init__(self, send: Callable[[int, int], None]) -> None:
        self.send = send
        self.sent: list[tuple[int, int]] = []

    def __call__(self, pid: int, sig: int) -> None:
        if sig != 0:
            self.sent.append((pid, int(sig)))
        self.send(pid, sig)


@pytest.fixture
def quota(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """`agy_quota` imported with a home below `tmp_path`, and with a pid file of its own."""
    env = rvi_support.environment(tmp_path)
    monkeypatch.setenv("HOME", env["HOME"])
    monkeypatch.setenv("REAL_HOME", env["REAL_HOME"])
    monkeypatch.syspath_prepend(str(rvi_support.KIT / "scripts"))
    import agy_quota

    monkeypatch.setattr(agy_quota, "PID_FILE", tmp_path / "quota.pid")
    return agy_quota


@pytest.fixture
def signals(monkeypatch: pytest.MonkeyPatch) -> _Signals:
    """Every signal that the code under test sends, as (process number, signal); `.send` is the real `os.kill`."""
    recorder = _Signals(os.kill)
    monkeypatch.setattr(os, "kill", recorder)
    return recorder


def _free_port() -> int:
    """A port below 60000 on which nobody listens."""
    while True:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = int(sock.getsockname()[1])
        if port < 60000:
            return port


@contextlib.contextmanager
def _program(
    command: list[str | Path], folder: Path, env: dict[str, str]
) -> Iterator[subprocess.Popen[Any]]:
    """Start `command`, and end it at once by its own process number: these programs ignore or only record SIGTERM."""
    with rvi_support.running(
        command,
        folder,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as proc:
        try:
            yield proc
        finally:
            proc.kill()
            proc.wait()


@contextlib.contextmanager
def _quota_server(
    tmp_path: Path, mode: str = "plain"
) -> Iterator[tuple[subprocess.Popen[Any], int]]:
    """The stand-in quota server, `plain` or `ignore-term` (it ignores SIGTERM); yields the process and its port."""
    folder = tmp_path / "quota"
    folder.mkdir()
    script = folder / "agy_quota.py"
    script.write_text(_SERVER, encoding="utf-8")
    port_file = folder / "port"
    command: list[str | Path] = [sys.executable, script, mode, port_file]
    with _program(command, folder, rvi_support.environment(tmp_path)) as server:
        port = int(
            rvi_support.until(lambda: port_file.exists() and port_file.read_text())
        )
        yield server, port


@contextlib.contextmanager
def _other_program(
    tmp_path: Path, port: int
) -> Iterator[tuple[subprocess.Popen[Any], Path, Path]]:
    """A program of another name that takes over `port`; yields the process, its signal record and its state file."""
    folder = tmp_path / "other"
    folder.mkdir()
    script = folder / "other.py"
    script.write_text(_OTHER, encoding="utf-8")
    record, state = folder / "signals", folder / "state"
    command: list[str | Path] = [sys.executable, script, str(port), record, state]
    with _program(command, folder, rvi_support.environment(tmp_path)) as other:
        rvi_support.until(lambda: state.exists() and state.read_text())
        yield other, record, state


@contextlib.contextmanager
def _client(tmp_path: Path, port: int) -> Iterator[subprocess.Popen[Any]]:
    """A process that holds an open connection to `port`."""
    folder = tmp_path / "client"
    folder.mkdir()
    script = folder / "client.py"
    script.write_text(_CLIENT, encoding="utf-8")
    connected = folder / "connected"
    command: list[str | Path] = [sys.executable, script, str(port), connected]
    with _program(command, folder, rvi_support.environment(tmp_path)) as client:
        rvi_support.until(connected.exists)
        yield client


@pytest.mark.parametrize(
    "moved", [False, True], ids=["on-the-port", "moved-to-a-later-port"]
)
def test_rvi_hp_03_stopping_the_quota_server_leaves_its_clients_alone(
    moved: bool, tmp_path: Path, quota: Any, signals: _Signals
) -> None:
    """[RVI-HP-03] [Tier C - Integration] stopping the quota server leaves its clients alone"""
    with _quota_server(tmp_path) as (server, port):
        asked = port
        if moved:
            # The server moved up to nine ports on; only the pid file knows it.
            asked = port - 3
            quota.PID_FILE.write_text(str(server.pid), encoding="utf-8")
        with _client(tmp_path, port) as client:
            assert quota.stop_server(asked) is True
            rvi_support.until(lambda: server.poll() is not None)
            assert client.poll() is None
            assert {pid for pid, _ in signals.sent} == {server.pid}
    assert not quota.PID_FILE.exists()


def test_rvi_ec_05_a_stale_pid_file_does_not_point_at_another_program(
    tmp_path: Path, quota: Any, signals: _Signals
) -> None:
    """[RVI-EC-05] [Tier C - Integration] a stale pid file does not point at another program"""
    port = _free_port()
    with _other_program(tmp_path, 0) as (other, record, _state):
        quota.PID_FILE.write_text(str(other.pid), encoding="utf-8")
        assert quota.get_server_pid(port) is None
        assert quota.PID_FILE.exists()
        assert quota.stop_server(port) is False
        assert other.poll() is None
        assert not record.exists()
        assert signals.sent == []
        assert not quota.PID_FILE.exists()


@pytest.mark.parametrize(
    ("case", "mode", "takeover", "expected", "runs"),
    [
        (
            "ignores-sigterm",
            "ignore-term",
            False,
            [signal.SIGTERM, signal.SIGKILL],
            False,
        ),
        (
            "ends-on-sigterm-and-the-port-is-taken",
            "plain",
            True,
            [signal.SIGTERM],
            False,
        ),
        ("ends-during-the-protection-check", "plain", True, [], False),
        ("reused-number-from-the-protection-check", "ignore-term", False, [], True),
        (
            "reused-number-from-the-first-signal",
            "ignore-term",
            False,
            [signal.SIGTERM],
            True,
        ),
    ],
    ids=[
        "ignores-sigterm",
        "ends-on-sigterm-and-the-port-is-taken",
        "ends-during-the-protection-check",
        "reused-number-from-the-protection-check",
        "reused-number-from-the-first-signal",
    ],
)
def test_rvi_st_04_a_server_that_ignores_the_polite_signal_is_ended_and_a_taken_over_port_is_not_touched(
    case: str,
    mode: str,
    takeover: bool,
    expected: list[signal.Signals],
    runs: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    quota: Any,
    signals: _Signals,
) -> None:
    """[RVI-ST-04] [Tier C - Integration] a server that ignores the polite signal is ended, and a taken-over port is not touched"""
    with contextlib.ExitStack() as stack:
        server, port = stack.enter_context(_quota_server(tmp_path, mode))
        other = None
        if takeover:
            other = stack.enter_context(_other_program(tmp_path, port))
        reused = {"now": False}
        real_listeners = quota._server_listeners

        def listeners(ports: str) -> dict[int, str] | None:
            found = real_listeners(ports)
            if found is None or not reused["now"]:
                return found
            return dict.fromkeys(found, _LATER)

        monkeypatch.setattr(quota, "_server_listeners", listeners)
        if case == "ends-during-the-protection-check":

            def end_server(pid: int) -> bool:
                signals.send(pid, signal.SIGKILL)
                server.wait()
                return False

            monkeypatch.setattr(quota, "_is_protected_quota_pid", end_server)
        elif case == "reused-number-from-the-protection-check":

            def reuse_number(pid: int) -> bool:
                reused["now"] = True
                return False

            monkeypatch.setattr(quota, "_is_protected_quota_pid", reuse_number)
        elif case == "reused-number-from-the-first-signal":

            def kill_then_reuse(pid: int, sig: int) -> None:
                signals(pid, sig)
                reused["now"] = True

            monkeypatch.setattr(os, "kill", kill_then_reuse)

        assert quota.stop_server(port) is True

        assert signals.sent == [(server.pid, number) for number in expected]
        if runs:
            assert server.poll() is None
        else:
            rvi_support.until(lambda: server.poll() is not None)
        if other is not None:
            proc, record, state = other
            rvi_support.until(lambda: state.read_text() == "listening")
            assert proc.poll() is None
            assert not record.exists()


@pytest.mark.parametrize(
    ("case", "shown"),
    [
        ("lsof-answers-nobody", "hiện không chạy trên cổng"),
        ("path-without-lsof", "không dừng gì"),
        ("lsof-runs-too-long", "không dừng gì"),
    ],
    ids=["lsof-answers-nobody", "path-without-lsof", "lsof-runs-too-long"],
)
def test_rvi_fr_04_the_server_is_not_stopped_when_nobody_can_say_who_listens(
    case: str,
    shown: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    quota: Any,
    signals: _Signals,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[RVI-FR-04] [Tier C - Integration] the server is not stopped when nobody can say who listens"""
    stubs = tmp_path / "stubs"
    path = os.pathsep.join([str(stubs), os.environ.get("PATH", "")])
    if case == "lsof-answers-nobody":
        rvi_support.stub(stubs, "lsof", "exit 1")
    elif case == "lsof-runs-too-long":
        rvi_support.stub(stubs, "lsof", "exec sleep 30")
    else:
        stubs.mkdir()
        path = str(stubs)
    with _quota_server(tmp_path) as (server, port):
        monkeypatch.setenv("PATH", path)
        assert quota.stop_server(port) is False
        assert shown in capsys.readouterr().out
        assert server.poll() is None
        # The only signal that may go out is the end of a stub `lsof` that ran over its limit.
        assert server.pid not in {pid for pid, _ in signals.sent}


def test_rvi_ar_03_a_protected_process_is_never_stopped(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    quota: Any,
    signals: _Signals,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[RVI-AR-03] [Tier C - Integration] a protected process is never stopped"""
    with _quota_server(tmp_path) as (server, port):
        monkeypatch.setattr(
            quota, "_is_protected_quota_pid", lambda pid: pid == server.pid
        )
        assert quota.stop_server(port) is False
        assert (
            f"PID {server.pid} là tiến trình được bảo vệ; không dừng."
            in capsys.readouterr().out
        )
        assert server.poll() is None
        assert signals.sent == []


@pytest.mark.parametrize(
    ("port_good", "range_good", "mode", "expected"),
    [
        (1, None, "plain", []),
        (None, 0, "plain", []),
        (None, 1, "plain", []),
        (None, 2, "ignore-term", [signal.SIGTERM]),
    ],
    ids=[
        "port-answer-fails-after-the-first",
        "range-answer-fails-at-the-start",
        "range-answer-fails-before-the-signal",
        "range-answer-fails-after-the-polite-signal",
    ],
)
def test_a_later_failure_of_lsof_or_ps_keeps_the_server_and_the_pid_file(
    port_good: int | None,
    range_good: int | None,
    mode: str,
    expected: list[signal.Signals],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    quota: Any,
    signals: _Signals,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """After a good first answer, an answer of `None` is no proof that nobody listens."""
    real_listeners = quota._server_listeners
    asked = {"port": 0, "range": 0}

    def listeners(ports: str) -> dict[int, str] | None:
        kind = "range" if "-" in ports else "port"
        asked[kind] += 1
        good = port_good if kind == "port" else range_good
        if good is not None and asked[kind] > good:
            return None
        return real_listeners(ports)

    with _quota_server(tmp_path, mode) as (server, port):
        quota.PID_FILE.write_text(str(server.pid), encoding="utf-8")
        monkeypatch.setattr(quota, "_server_listeners", listeners)
        assert quota.stop_server(port) is False
        assert "Không xác định được" in capsys.readouterr().out
        assert quota.PID_FILE.exists()
        assert server.poll() is None
        assert signals.sent == [(server.pid, number) for number in expected]


def test_a_listener_that_is_missing_for_a_moment_is_asked_for_again_after_a_second(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, quota: Any, signals: _Signals
) -> None:
    """A hot reload replaces the listener for a moment; `--stop` then does not say that no server runs."""
    real_listeners = quota._server_listeners
    asked = {"port": 0}
    slept: list[float] = []
    real_sleep = quota.time.sleep

    def listeners(ports: str) -> dict[int, str] | None:
        if "-" in ports:
            return real_listeners(ports)
        asked["port"] += 1
        return {} if asked["port"] == 2 else real_listeners(ports)

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        real_sleep(seconds)

    with _quota_server(tmp_path) as (server, port):
        monkeypatch.setattr(quota, "_server_listeners", listeners)
        monkeypatch.setattr(quota.time, "sleep", sleep)
        assert quota.stop_server(port) is True
        assert 1 in slept
        rvi_support.until(lambda: server.poll() is not None)
        assert {pid for pid, _ in signals.sent} == {server.pid}
