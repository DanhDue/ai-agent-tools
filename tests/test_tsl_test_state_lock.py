"""Tests for the per-repository test-state lock of run_task_checks.

Covers:
- TSL-HP-01: a second process blocks until the first releases the lock
- TSL-HP-02: RED, GREEN, REGRESSION and TIER-C rows of a pool slot want the lock
- TSL-EC-01: TIER-B and MEASURE rows never take it
- TSL-EC-02: the registry key `test_state_isolation` opts a project out
- TSL-EC-03: `D3NEXUS_TEST_STATE_LOCK` disables the lock or forces it outside a slot
- TSL-EC-04: tests and verify.sh never touch the real lock directory unless told to
- TSL-EC-05: the lock file holds diagnostic metadata
- TSL-AR-01: a nested run under the held lock does not deadlock
- TSL-AR-02: the state lock is taken before the heavy slot and released after it, and the
  row's process (whose timeout clock starts at launch) starts only once both are held
- TSL-AR-03: a row waiting for the state lock holds no heavy slot
- TSL-AR-04: two repositories do not block each other; worktrees of one share a lock
- TSL-FR-01: an unsupported flock warns once and runs unlocked
- TSL-ST-01: the registry validator and schema accept `test_state_isolation`
"""

from __future__ import annotations

import contextlib
import errno
import fcntl
import importlib
import json
import os
import re
import select
import shlex
import stat
import subprocess
import sys
import textwrap
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
SCHEMA = (
    REPO_ROOT
    / "skills"
    / "quality_check"
    / "resources"
    / "schemas"
    / "check-quality.schema.json"
)
WAIT_MESSAGE = "run_task_checks: waiting for the repository test-state lock"
DEADLINE_SECONDS = 30.0
LOCK_NAME = re.compile(r"test-state-[0-9a-f]{16}\.lock")


def _import(directory: Path, name: str) -> ModuleType:
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
    return importlib.import_module(name)


rtc = _import(DEV_IMPL_SCRIPTS, "run_task_checks")
sem = _import(QC_SCRIPTS, "_host_heavy_semaphore")
vqc = _import(QC_SCRIPTS, "validate_quality_contract")


def _git(path: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(path), *args], check=True, capture_output=True, text=True
    )


def _repo(path: Path) -> Path:
    path.mkdir(parents=True)
    _git(path, "init", "-q")
    return path


def _registry(root: Path, text: str) -> None:
    target = root / ".agents" / "quality" / "check_quality.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


@pytest.fixture(autouse=True)
def lock_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for key in (
        "D3NEXUS_TEST_STATE_LOCK",
        "D3NEXUS_TEST_STATE_LOCK_HELD",
        "D3NEXUS_HEAVY_SLOT_HELD_DIR",
        "D3NEXUS_HEAVY_QUALITY_SLOTS",
        "VERIFY_SH_ACTIVE",
    ):
        monkeypatch.delenv(key, raising=False)
    directory = tmp_path / "locks"
    monkeypatch.setenv("D3NEXUS_LOCK_DIR", str(directory))
    return directory


@pytest.fixture()
def slot(tmp_path: Path) -> Path:
    return _repo(tmp_path / "epic-slot-1")


def _spawn(script: str, root: Path, lock_dir: Path) -> subprocess.Popen[bytes]:
    code = textwrap.dedent(script) % {
        "scripts": str(DEV_IMPL_SCRIPTS),
        "root": str(root),
    }
    env = {
        **os.environ,
        "D3NEXUS_LOCK_DIR": str(lock_dir),
        "D3NEXUS_TEST_STATE_LOCK": "1",
    }
    return subprocess.Popen(
        [sys.executable, "-c", code],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
        env=env,
    )


def _read_until(proc: subprocess.Popen[bytes], stream: Any, needle: bytes) -> bytes:
    seen = b""
    deadline = time.monotonic() + DEADLINE_SECONDS
    while needle not in seen:
        remaining = deadline - time.monotonic()
        assert remaining > 0, f"timed out waiting for {needle!r}; saw {seen!r}"
        ready, _, _ = select.select([stream], [], [], min(remaining, 0.5))
        if ready:
            chunk = os.read(stream.fileno(), 4096)
            assert chunk or needle in seen, f"stream closed before {needle!r}: {seen!r}"
            seen += chunk
        else:
            assert proc.poll() is None, f"process exited early; saw {seen!r}"
    return seen


HOLDER = """
import sys
from pathlib import Path
sys.path.insert(0, %(scripts)r)
import run_task_checks as rtc
with rtc.state_lock(Path(%(root)r), "GREEN"):
    print("HELD", flush=True)
    sys.stdin.readline()
"""

WAITER = """
import sys
from pathlib import Path
sys.path.insert(0, %(scripts)r)
import run_task_checks as rtc
with rtc.state_lock(Path(%(root)r), "GREEN"):
    Path(%(root)r, "acquired.marker").write_text("yes")
"""


def test_tsl_hp_01_second_process_blocks_until_the_first_releases(
    slot: Path, lock_dir: Path
) -> None:
    holder = _spawn(HOLDER, slot, lock_dir)
    waiter: subprocess.Popen[bytes] | None = None
    try:
        assert holder.stdout is not None
        _read_until(holder, holder.stdout, b"HELD")
        waiter = _spawn(WAITER, slot, lock_dir)
        assert waiter.stderr is not None
        _read_until(waiter, waiter.stderr, WAIT_MESSAGE.encode())
        assert not (slot / "acquired.marker").exists()
        assert waiter.poll() is None

        assert holder.stdin is not None
        holder.stdin.write(b"\n")
        holder.stdin.close()

        assert waiter.wait(timeout=DEADLINE_SECONDS) == 0
        assert (slot / "acquired.marker").read_text() == "yes"
        assert holder.wait(timeout=DEADLINE_SECONDS) == 0
    finally:
        for proc in (holder, waiter):
            if proc is not None and proc.poll() is None:
                proc.kill()
            if proc is not None:
                proc.wait()
                for stream in (proc.stdin, proc.stdout, proc.stderr):
                    if stream is not None:
                        stream.close()


@pytest.mark.parametrize(
    ("phase", "expected"),
    [
        ("RED", True),
        ("GREEN", True),
        ("REGRESSION", True),
        ("TIER-C", True),
        ("TIER-B", False),
        ("MEASURE", False),
        (None, False),
    ],
)
def test_tsl_hp_02_phases_that_execute_tests_want_the_lock(
    slot: Path, phase: str | None, expected: bool
) -> None:
    assert rtc.state_lock_wanted(slot, phase, {"D3NEXUS_LOCK_DIR": "x"}) is expected


@pytest.mark.parametrize("phase", ["TIER-B", "MEASURE"])
def test_tsl_ec_01_static_and_measure_rows_never_take_the_lock(
    slot: Path, phase: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("D3NEXUS_TEST_STATE_LOCK", "1")
    result: dict[str, Any] = {}

    def run_row() -> None:
        result["done"] = rtc.run_command("true", slot, 30, phase)

    with rtc.state_lock(slot, "GREEN"):
        worker = threading.Thread(target=run_row, daemon=True)
        worker.start()
        worker.join(timeout=DEADLINE_SECONDS)
        assert not worker.is_alive(), f"{phase} row blocked on the test-state lock"
    assert result["done"][0] == 0


@pytest.mark.parametrize(
    ("registry", "wanted"),
    [
        (None, True),
        ('{"schema_version": 1}', True),
        ('{"test_state_isolation": "shared"}', True),
        ('{"test_state_isolation": "slot"}', False),
        ('{"test_state_isolation": "bogus"}', True),
        ('{"test_state_isolation": true}', True),
        ("not json", True),
        ("[]", True),
    ],
)
def test_tsl_ec_02_registry_key_opts_a_project_out(
    slot: Path, registry: str | None, wanted: bool
) -> None:
    if registry is not None:
        _registry(slot, registry)

    assert rtc.state_lock_wanted(slot, "GREEN", {"D3NEXUS_LOCK_DIR": "x"}) is wanted


def test_tsl_ec_03_environment_disables_or_forces_the_lock(
    tmp_path: Path, slot: Path
) -> None:
    primary = _repo(tmp_path / "project")
    explicit = {"D3NEXUS_LOCK_DIR": "x"}

    assert rtc.state_lock_wanted(primary, "GREEN", explicit) is False
    assert rtc.state_lock_wanted(slot, "GREEN", explicit) is True
    assert (
        rtc.state_lock_wanted(
            slot, "GREEN", {**explicit, "D3NEXUS_TEST_STATE_LOCK": "0"}
        )
        is False
    )
    assert (
        rtc.state_lock_wanted(
            primary, "GREEN", {**explicit, "D3NEXUS_TEST_STATE_LOCK": "1"}
        )
        is True
    )
    _registry(slot, '{"test_state_isolation": "slot"}')
    assert (
        rtc.state_lock_wanted(
            slot, "GREEN", {**explicit, "D3NEXUS_TEST_STATE_LOCK": "1"}
        )
        is True
    )
    assert (
        rtc.state_lock_wanted(primary, "TIER-B", {"D3NEXUS_TEST_STATE_LOCK": "1"})
        is False
    )


@pytest.mark.parametrize(
    "hermetic", [{"PYTEST_CURRENT_TEST": "t"}, {"VERIFY_SH_ACTIVE": "1"}]
)
def test_tsl_ec_04_hermetic_runs_never_lock_unless_told_to(
    slot: Path, hermetic: dict[str, str]
) -> None:
    assert rtc.state_lock_wanted(slot, "GREEN", dict(hermetic)) is False
    assert (
        rtc.state_lock_wanted(slot, "GREEN", {**hermetic, "D3NEXUS_LOCK_DIR": "x"})
        is True
    )
    assert (
        rtc.state_lock_wanted(
            slot, "GREEN", {**hermetic, "D3NEXUS_TEST_STATE_LOCK": "1"}
        )
        is True
    )
    assert (
        rtc.state_lock_wanted(
            slot, "GREEN", {**hermetic, "D3NEXUS_TEST_STATE_LOCK": "0"}
        )
        is False
    )


def test_tsl_ec_05_lock_file_names_its_holder(slot: Path, lock_dir: Path) -> None:
    with rtc.state_lock(slot, "GREEN") as held:
        assert held is not None
        assert held.parent == lock_dir
        assert LOCK_NAME.fullmatch(held.name)
        meta = json.loads(held.read_text(encoding="utf-8"))
        assert meta["pid"] == os.getpid()
        assert meta["slot"] == "1"
        assert Path(meta["worktree"]).resolve() == slot.resolve()


def test_tsl_ar_01_nested_run_under_the_held_lock_does_not_deadlock(
    slot: Path, tmp_path: Path, lock_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("D3NEXUS_TEST_STATE_LOCK", "1")
    child = tmp_path / "nested.py"
    child.write_text(
        textwrap.dedent(
            f"""
            import sys
            from pathlib import Path
            sys.path.insert(0, {str(DEV_IMPL_SCRIPTS)!r})
            import run_task_checks as rtc
            with rtc.state_lock(Path({str(slot)!r}), "GREEN") as held:
                print("NESTED-OK", held is not None)
            """
        ),
        encoding="utf-8",
    )
    command = f"{shlex.quote(sys.executable)} {shlex.quote(str(child))}"

    code, output = rtc.run_command(command, slot, DEADLINE_SECONDS, "GREEN")

    assert code == 0, output.decode()
    assert b"NESTED-OK True" in output
    assert "waiting" not in output.decode()


def test_tsl_ar_01_row_environment_names_the_held_lock(
    slot: Path, lock_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("D3NEXUS_TEST_STATE_LOCK", "1")

    code, output = rtc.run_command(
        'printf %s "$D3NEXUS_TEST_STATE_LOCK_HELD"', slot, DEADLINE_SECONDS, "GREEN"
    )

    assert code == 0
    expected = rtc.state_lock_path(slot, lock_dir)
    assert Path(output.decode()).resolve() == expected.resolve()
    code, output = rtc.run_command(
        'printf %s "${D3NEXUS_TEST_STATE_LOCK_HELD:-none}"',
        slot,
        DEADLINE_SECONDS,
        "TIER-B",
    )
    assert output == b"none"


def _fake_pytest(directory: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    script = directory / "pytest"
    script.write_text("#!/bin/sh\necho ran\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("PATH", f"{directory}{os.pathsep}{os.environ['PATH']}")


def _recording(
    name: str, real: Callable[..., Any], events: list[str]
) -> Callable[..., Any]:
    @contextlib.contextmanager
    def wrapper(*args: Any, **kwargs: Any) -> Iterator[Any]:
        events.append(f"{name}:request")
        with real(*args, **kwargs) as value:
            events.append(f"{name}:held")
            try:
                yield value
            finally:
                events.append(f"{name}:release")

    return wrapper


def test_tsl_ar_02_state_lock_comes_before_the_heavy_slot_and_outlives_it(
    slot: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("D3NEXUS_TEST_STATE_LOCK", "1")
    _fake_pytest(tmp_path / "bin", monkeypatch)
    events: list[str] = []
    real_popen = subprocess.Popen

    def popen(*args: Any, **kwargs: Any) -> Any:
        if args and args[0][:1] == ["bash"]:
            events.append("popen")
        return real_popen(*args, **kwargs)

    monkeypatch.setattr(rtc, "state_lock", _recording("state", rtc.state_lock, events))
    monkeypatch.setattr(rtc, "heavy_slot", _recording("heavy", rtc.heavy_slot, events))
    monkeypatch.setattr(rtc.subprocess, "Popen", popen)

    code, _ = rtc.run_command("pytest -q", slot, 30, "GREEN")

    assert code == 0
    assert events == [
        "state:request",
        "state:held",
        "heavy:request",
        "heavy:held",
        "popen",
        "heavy:release",
        "state:release",
    ]


def test_tsl_ar_03_a_row_waiting_for_the_state_lock_holds_no_heavy_slot(
    slot: Path,
    tmp_path: Path,
    lock_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("D3NEXUS_TEST_STATE_LOCK", "1")
    monkeypatch.setenv("D3NEXUS_HEAVY_QUALITY_SLOTS", "1")
    _fake_pytest(tmp_path / "bin", monkeypatch)
    result: dict[str, Any] = {}

    def run_row() -> None:
        result["done"] = rtc.run_command("pytest -q", slot, 30, "GREEN")

    with rtc.state_lock(slot, "GREEN"):
        worker = threading.Thread(target=run_row, daemon=True)
        worker.start()
        seen = ""
        deadline = time.monotonic() + DEADLINE_SECONDS
        while WAIT_MESSAGE not in seen:
            assert time.monotonic() < deadline, "row never reported waiting"
            seen += capsys.readouterr().err
            time.sleep(0.02)
        assert worker.is_alive()
        slot_file = lock_dir / "heavy_quality_slot_1.lock"
        fd = os.open(slot_file, os.O_CREAT | os.O_RDWR, 0o644)
        try:
            fcntl.flock(
                fd, fcntl.LOCK_EX | fcntl.LOCK_NB
            )  # raises when the row holds it
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)
    worker.join(timeout=DEADLINE_SECONDS)

    assert not worker.is_alive()
    assert result["done"][0] == 0


def test_tsl_ar_04_repositories_are_independent_and_worktrees_share_a_lock(
    tmp_path: Path, lock_dir: Path
) -> None:
    main = _repo(tmp_path / "main")
    _git(
        main,
        *("-c", "user.email=t@example.com", "-c", "user.name=T"),
        *("commit", "-q", "--allow-empty", "-m", "init"),
    )
    one = tmp_path / "main-slot-1"
    two = tmp_path / "main-slot-2"
    _git(main, "worktree", "add", "-q", str(one), "-b", "slot1")
    _git(main, "worktree", "add", "-q", str(two), "-b", "slot2")
    other = _repo(tmp_path / "other-slot-1")

    shared = {rtc.state_lock_path(path, lock_dir) for path in (main, one, two)}

    assert len(shared) == 1
    lock = next(iter(shared))
    assert lock.parent == lock_dir and LOCK_NAME.fullmatch(lock.name)
    assert rtc.state_lock_path(other, lock_dir) != lock

    done = threading.Event()

    def take_other() -> None:
        with rtc.state_lock(other, "GREEN") as held:
            assert held is not None
        done.set()

    with rtc.state_lock(one, "GREEN") as held:
        assert held == lock
        worker = threading.Thread(target=take_other, daemon=True)
        worker.start()
        assert done.wait(timeout=DEADLINE_SECONDS), "another repository was blocked"


def test_tsl_fr_01_unsupported_flock_warns_once_and_runs_unlocked(
    slot: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(rtc, "_STATE_LOCK_WARNED", [])

    def no_flock(fd: int, operation: int) -> None:
        raise OSError(errno.ENOSYS, "flock not supported")

    monkeypatch.setattr(rtc.fcntl, "flock", no_flock)
    for _ in range(2):
        with rtc.state_lock(slot, "GREEN") as held:
            assert held is None

    err = capsys.readouterr().err
    assert err.count("test-state lock unavailable") == 1


def test_tsl_st_01_registry_validator_and_schema_accept_the_key() -> None:
    provider = {
        "id": "python-core",
        "skill": "d3nexus:python-quality-check",
        "required": True,
        "profiles": ["pr", "epic"],
    }

    def check(value: Any) -> dict[str, Any]:
        result: dict[str, Any] = vqc.validate_registry(
            {
                "schema_version": 1,
                "test_state_isolation": value,
                "providers": [provider],
            },
            "epic",
            available_skills={"d3nexus:python-quality-check"},
        )
        return result

    for good in ("slot", "shared"):
        assert check(good)["status"] == "PASS", good
    for bad in ("Slot", "", "none", True, 1, None, ["slot"]):
        result = check(bad)
        assert result["status"] == "BLOCKED", bad
        assert "invalid_test_state_isolation" in [f["code"] for f in result["findings"]]

    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert schema["properties"]["test_state_isolation"] == {
        "type": "string",
        "enum": ["slot", "shared"],
    }
