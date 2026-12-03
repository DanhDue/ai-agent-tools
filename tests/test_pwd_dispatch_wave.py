"""Tests for `dev_config.py dispatch-wave`: one command that runs a wave's workers at the same time.

Covers:
- PWD-VAL: an invalid jobs file or option launches nothing and fails with exit 1
- PWD-OVERLAP: every worker of a wave is in flight before any is waited on
- PWD-EXIT: exit codes aggregate 0 / 1 / 2 (2 means a quota stop)
- PWD-SERIAL: agy in direct mode (empty profile pool) runs the jobs one after another
- PWD-OUT: one JSON document, results ordered by slot
- PWD-ARGV: each child is the existing `dispatch` subcommand
- PWD-SIGNAL: SIGTERM is forwarded to live children
"""

from __future__ import annotations

import contextlib
from datetime import datetime
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import textwrap
import threading
import time
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_CONFIG_SCRIPT = SCRIPTS_DIR / "dev_config.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import dev_config  # noqa: E402

DEADLINE_SECONDS = 20.0


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _use_claude_preset(project: Path) -> None:
    """Bind every persona to the claude CLI so the wave is not subject to the agy fallback."""
    _write_json(
        project / ".agents" / "config" / "personas.json",
        {"schema_version": 1, "active_preset": "all-claude"},
    )


def _write_agy_pool(real_home: Path, profiles: tuple[str, ...]) -> None:
    for name in profiles:
        (real_home / "antigravity_homes" / name).mkdir(parents=True, exist_ok=True)
    _write_json(
        real_home / ".d3nexus" / "agy_profiles.json",
        {
            "schema_version": 1,
            "pool": [
                {"profile": name, "priority": i + 1} for i, name in enumerate(profiles)
            ],
            "lease_ttl_seconds": 180,
            "heartbeat_seconds": 30,
            "exhausted_recheck_seconds": 600,
            "agy_extra_args": [],
        },
    )


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    root.mkdir()
    return root


@pytest.fixture
def real_home(tmp_path: Path) -> Path:
    home = tmp_path / "real_home"
    home.mkdir()
    return home


def _make_jobs(tmp_path: Path, slots: tuple[int, ...] = (1, 2)) -> list[dict[str, Any]]:
    jobs = []
    for slot in slots:
        slot_dir = tmp_path / f"slot{slot}"
        slot_dir.mkdir()
        prompt = tmp_path / f"prompt{slot}.md"
        prompt.write_text(f"do task {slot}\n", encoding="utf-8")
        jobs.append(
            {
                "slot": slot,
                "task": f"task_{slot:02d}",
                "prompt_file": str(prompt),
                "cwd": str(slot_dir),
                "log": str(tmp_path / f"slot{slot}.log"),
            }
        )
    return jobs


def _jobs_file(tmp_path: Path, jobs: Any) -> Path:
    path = tmp_path / "wave.json"
    path.write_text(json.dumps(jobs), encoding="utf-8")
    return path


def _slot_of(argv: list[str]) -> int:
    return int(argv[argv.index("--slot") + 1])


class FakeProc:
    """Popen stand-in: `communicate` returns a canned outcome after an optional gate."""

    def __init__(
        self,
        returncode: int = 0,
        stdout: str = "",
        stderr: str = "",
        gate: threading.Event | None = None,
    ) -> None:
        self._returncode = returncode
        self._stdout = stdout
        self._stderr = stderr
        self._gate = gate
        self.returncode: int | None = None
        self.terminated = threading.Event()

    def communicate(self) -> tuple[str, str]:
        if self._gate is not None:
            assert self._gate.wait(DEADLINE_SECONDS), "gate never opened"
        if self.terminated.is_set():
            self.returncode = -signal.SIGTERM
        else:
            self.returncode = self._returncode
        return self._stdout, self._stderr

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.terminated.set()
        if self._gate is not None:
            self._gate.set()


def _run_wave(
    project: Path | None,
    real_home: Path,
    jobs_file: Path,
    spawn: Any,
    capsys: pytest.CaptureFixture[str],
    **overrides: Any,
) -> tuple[int, dict[str, Any]]:
    kwargs: dict[str, Any] = {
        "persona": "programmer",
        "jobs_file": jobs_file,
        "epic": "epic_a",
        "wave": 1,
        "real_home": real_home,
        "spawn": spawn,
    }
    kwargs.update(overrides)
    rc = dev_config.cmd_dispatch_wave(project, **kwargs)
    out = capsys.readouterr().out
    return rc, json.loads(out)


def _no_spawn(argv: list[str]) -> Any:
    raise AssertionError(f"nothing must be launched, got {argv}")


# --------------------------------------------------------------------------- validation


def _good(tmp_path: Path) -> list[dict[str, Any]]:
    return _make_jobs(tmp_path)


def _set(index: int, key: str, value: Any) -> Any:
    def mutate(jobs: list[dict[str, Any]], tmp_path: Path) -> Any:
        jobs[index][key] = value
        return jobs

    return mutate


def _drop(index: int, key: str) -> Any:
    def mutate(jobs: list[dict[str, Any]], tmp_path: Path) -> Any:
        del jobs[index][key]
        return jobs

    return mutate


def _same_log(jobs: list[dict[str, Any]], tmp_path: Path) -> Any:
    jobs[1]["log"] = jobs[0]["log"]
    return jobs


def _same_cwd_via_symlink(jobs: list[dict[str, Any]], tmp_path: Path) -> Any:
    alias = tmp_path / "slot1_alias"
    alias.symlink_to(Path(jobs[0]["cwd"]), target_is_directory=True)
    jobs[1]["cwd"] = str(alias)
    return jobs


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        pytest.param(lambda jobs, tmp: {"slot": 1}, "array", id="not-an-array"),
        pytest.param(lambda jobs, tmp: [], "non-empty", id="empty-array"),
        pytest.param(lambda jobs, tmp: ["x"], "object", id="item-not-object"),
        pytest.param(_drop(1, "task"), "task", id="missing-task"),
        pytest.param(_drop(0, "log"), "log", id="missing-log"),
        pytest.param(_set(0, "slot", "1"), "slot", id="slot-is-string"),
        pytest.param(_set(0, "slot", 0), "slot", id="slot-below-one"),
        pytest.param(_set(0, "slot", True), "slot", id="slot-is-bool"),
        pytest.param(_set(1, "task", ""), "task", id="empty-task"),
        pytest.param(_set(1, "cwd", 7), "cwd", id="cwd-not-string"),
        pytest.param(_set(1, "slot", 1), "slot", id="duplicate-slot"),
        pytest.param(_same_log, "log", id="duplicate-log"),
        pytest.param(_same_cwd_via_symlink, "cwd", id="same-cwd-via-symlink"),
        pytest.param(
            _set(1, "prompt_file", "/nonexistent/p.md"), "prompt", id="no-prompt"
        ),
        pytest.param(_set(0, "cwd", "/nonexistent/slot"), "cwd", id="cwd-not-a-dir"),
    ],
)
def test_pwd_val_invalid_jobs_launch_nothing(
    tmp_path: Path,
    project: Path,
    real_home: Path,
    mutate: Any,
    expected: str,
) -> None:
    jobs = mutate(_good(tmp_path), tmp_path)
    jobs_file = _jobs_file(tmp_path, jobs)
    with pytest.raises(dev_config.AgyPoolError, match=expected):
        dev_config.cmd_dispatch_wave(
            project,
            persona="programmer",
            jobs_file=jobs_file,
            real_home=real_home,
            spawn=_no_spawn,
        )


def test_pwd_val_unreadable_or_non_json_jobs_file_launches_nothing(
    tmp_path: Path, project: Path, real_home: Path
) -> None:
    for jobs_file in (tmp_path / "absent.json", tmp_path / "bad.json"):
        if jobs_file.name == "bad.json":
            jobs_file.write_text("{not json", encoding="utf-8")
        with pytest.raises(dev_config.AgyPoolError):
            dev_config.cmd_dispatch_wave(
                project,
                persona="programmer",
                jobs_file=jobs_file,
                real_home=real_home,
                spawn=_no_spawn,
            )


@pytest.mark.parametrize(
    "overrides",
    [
        {"persona": "nobody"},
        {"mode": "sideways"},
        {"role": "boss"},
        {"wait": -1.0},
    ],
)
def test_pwd_val_invalid_options_launch_nothing(
    tmp_path: Path, project: Path, real_home: Path, overrides: dict[str, Any]
) -> None:
    jobs_file = _jobs_file(tmp_path, _good(tmp_path))
    kwargs: dict[str, Any] = {"persona": "programmer"}
    kwargs.update(overrides)
    with pytest.raises((dev_config.AgyPoolError, dev_config.PersonaConfigError)):
        dev_config.cmd_dispatch_wave(
            project,
            jobs_file=jobs_file,
            real_home=real_home,
            spawn=_no_spawn,
            **kwargs,
        )


def test_pwd_val_cli_exits_1_with_stderr_and_no_stdout(
    tmp_path: Path, project: Path, real_home: Path
) -> None:
    jobs = _good(tmp_path)
    jobs[1]["prompt_file"] = str(tmp_path / "missing.md")
    jobs_file = _jobs_file(tmp_path, jobs)
    env = dict(os.environ, HOME=str(real_home), REAL_HOME=str(real_home))
    proc = subprocess.run(
        [
            sys.executable,
            str(DEV_CONFIG_SCRIPT),
            "--project-root",
            str(project),
            "dispatch-wave",
            "--persona",
            "programmer",
            "--jobs-file",
            str(jobs_file),
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 1
    assert "missing.md" in proc.stderr
    assert proc.stdout == ""


def test_pwd_val_parser_accepts_the_documented_flags(tmp_path: Path) -> None:
    argv = [
        "dispatch-wave",
        "--persona",
        "programmer",
        "--mode",
        "read-only",
        "--jobs-file",
        str(tmp_path / "wave.json"),
        "--epic",
        "E",
        "--wave",
        "3",
        "--role",
        "runner",
        "--wait",
        "45",
    ]
    args = dev_config._build_parser().parse_args(dev_config._normalize_argv(argv))
    assert args.command == "dispatch-wave"
    assert (args.mode, args.epic, args.wave, args.role, args.wait) == (
        "read-only",
        "E",
        3,
        "runner",
        45.0,
    )


# --------------------------------------------------------------------------- overlap

_OVERLAP_CHILD = textwrap.dedent(
    """
    import json, pathlib, sys, time

    marker_dir, slot, expected = pathlib.Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
    (marker_dir / f"started_{slot}").touch()
    deadline = time.monotonic() + float(sys.argv[4])
    while len(list(marker_dir.glob("started_*"))) < expected:
        if time.monotonic() > deadline:
            print(json.dumps({"status": "no_overlap", "slot": slot}))
            sys.exit(3)
        time.sleep(0.02)
    print(json.dumps({"status": "ok", "slot": slot}))
    """
)


def test_pwd_overlap_real_children_are_in_flight_together(
    tmp_path: Path,
    project: Path,
    real_home: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Each child exits 0 only after it saw the other child's start marker."""
    _use_claude_preset(project)
    markers = tmp_path / "markers"
    markers.mkdir()
    jobs = _make_jobs(tmp_path)

    def spawn(argv: list[str]) -> subprocess.Popen[str]:
        return subprocess.Popen(
            [
                sys.executable,
                "-c",
                _OVERLAP_CHILD,
                str(markers),
                str(_slot_of(argv)),
                str(len(jobs)),
                str(DEADLINE_SECONDS),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    rc, report = _run_wave(
        project, real_home, _jobs_file(tmp_path, jobs), spawn, capsys
    )

    assert rc == 0
    assert report["concurrency"] == "parallel"
    assert [r["exit_code"] for r in report["results"]] == [0, 0]
    assert [r["result"]["status"] for r in report["results"]] == ["ok", "ok"]
    starts = [datetime.fromisoformat(r["started_at"]) for r in report["results"]]
    ends = [datetime.fromisoformat(r["ended_at"]) for r in report["results"]]
    assert max(starts) < min(ends)


def test_pwd_overlap_every_child_starts_before_any_is_waited_on(
    tmp_path: Path,
    project: Path,
    real_home: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _use_claude_preset(project)
    jobs = _make_jobs(tmp_path)
    all_started = threading.Event()
    started: list[int] = []

    def spawn(argv: list[str]) -> FakeProc:
        started.append(_slot_of(argv))
        if len(started) == len(jobs):
            all_started.set()
        return FakeProc(gate=all_started)

    rc, report = _run_wave(
        project, real_home, _jobs_file(tmp_path, jobs), spawn, capsys
    )

    assert rc == 0
    assert sorted(started) == [1, 2]
    assert report["concurrency"] == "parallel"


# --------------------------------------------------------------------------- exit codes


@pytest.mark.parametrize(
    ("codes", "expected"),
    [
        ((0, 0), 0),
        ((0, 1), 1),
        ((1, 1), 1),
        ((0, 2), 2),
        ((2, 0), 2),
        ((1, 2), 2),
        ((2, 2), 2),
        ((0, 3), 1),
        ((0, -9), 1),
    ],
)
def test_pwd_exit_code_aggregation(
    tmp_path: Path,
    project: Path,
    real_home: Path,
    capsys: pytest.CaptureFixture[str],
    codes: tuple[int, int],
    expected: int,
) -> None:
    _use_claude_preset(project)
    jobs = _make_jobs(tmp_path)
    by_slot = dict(zip((1, 2), codes, strict=True))

    def spawn(argv: list[str]) -> FakeProc:
        return FakeProc(returncode=by_slot[_slot_of(argv)])

    rc, report = _run_wave(
        project, real_home, _jobs_file(tmp_path, jobs), spawn, capsys
    )

    assert rc == expected
    assert [r["exit_code"] for r in report["results"]] == list(codes)


def test_pwd_exit_code_spawn_failure_is_reported_and_other_jobs_still_run(
    tmp_path: Path,
    project: Path,
    real_home: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _use_claude_preset(project)
    jobs = _make_jobs(tmp_path)

    def spawn(argv: list[str]) -> FakeProc:
        if _slot_of(argv) == 1:
            raise OSError("exec format error")
        return FakeProc(returncode=0)

    rc, report = _run_wave(
        project, real_home, _jobs_file(tmp_path, jobs), spawn, capsys
    )

    assert rc == 1
    first, second = report["results"]
    assert first["exit_code"] == 1
    assert "exec format error" in first["stderr_tail"]
    assert first["result"] is None
    assert second["exit_code"] == 0


# --------------------------------------------------------------------------- serial fallback


class _OrderedSpawn:
    """Records spawn/finish order so a test can tell serial from parallel runs."""

    def __init__(self) -> None:
        self.events: list[tuple[str, int]] = []
        self._lock = threading.Lock()

    def record(self, name: str, slot: int) -> None:
        with self._lock:
            self.events.append((name, slot))

    def __call__(self, argv: list[str]) -> Any:
        slot = _slot_of(argv)
        self.record("spawn", slot)
        owner = self

        class _Proc(FakeProc):
            def communicate(self) -> tuple[str, str]:
                owner.record("done", slot)
                return super().communicate()

        return _Proc()


def test_pwd_serial_for_agy_with_empty_pool(
    tmp_path: Path,
    project: Path,
    real_home: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The default programmer is agy; with no pool the host profile cannot take two launches."""
    jobs = _make_jobs(tmp_path)
    spawn = _OrderedSpawn()

    rc, report = _run_wave(
        project, real_home, _jobs_file(tmp_path, jobs), spawn, capsys
    )

    assert rc == 0
    assert report["concurrency"] == "serial"
    assert isinstance(report["concurrency_reason"], str)
    assert "pool" in report["concurrency_reason"]
    assert spawn.events == [
        ("spawn", 1),
        ("done", 1),
        ("spawn", 2),
        ("done", 2),
    ]


def test_pwd_serial_stops_launching_after_a_signal(
    tmp_path: Path,
    project: Path,
    real_home: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    jobs = _make_jobs(tmp_path)
    launched: list[int] = []
    seen: list[int] = []

    def recorder(signum: int, _frame: Any) -> None:
        seen.append(signum)

    previous = signal.signal(signal.SIGTERM, recorder)
    try:

        def spawn(argv: list[str]) -> FakeProc:
            launched.append(_slot_of(argv))
            os.kill(os.getpid(), signal.SIGTERM)
            return FakeProc(returncode=0)

        rc, report = _run_wave(
            project, real_home, _jobs_file(tmp_path, jobs), spawn, capsys
        )
    finally:
        signal.signal(signal.SIGTERM, previous)

    assert launched == [1]
    assert seen == []
    assert report["interrupted"] is True
    assert rc != 0


def test_pwd_serial_not_used_for_agy_with_a_pool(
    tmp_path: Path,
    project: Path,
    real_home: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _write_agy_pool(real_home, ("p1", "p2"))
    jobs = _make_jobs(tmp_path)
    all_started = threading.Event()
    started: list[int] = []

    def spawn(argv: list[str]) -> FakeProc:
        started.append(_slot_of(argv))
        if len(started) == len(jobs):
            all_started.set()
        return FakeProc(gate=all_started)

    rc, report = _run_wave(
        project, real_home, _jobs_file(tmp_path, jobs), spawn, capsys
    )

    assert rc == 0
    assert report["concurrency"] == "parallel"
    assert report["concurrency_reason"] is None


def test_pwd_serial_not_used_for_other_clis_even_with_empty_pool(
    tmp_path: Path,
    project: Path,
    real_home: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _use_claude_preset(project)
    jobs = _make_jobs(tmp_path)
    _, report = _run_wave(
        project,
        real_home,
        _jobs_file(tmp_path, jobs),
        lambda argv: FakeProc(),
        capsys,
    )
    assert report["concurrency"] == "parallel"


# --------------------------------------------------------------------------- output


def test_pwd_out_single_json_document_ordered_by_slot(
    tmp_path: Path,
    project: Path,
    real_home: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _use_claude_preset(project)
    jobs = list(reversed(_make_jobs(tmp_path)))  # slot 2 listed first
    child_result = {"status": "ok", "profile_used": None, "attempts": 1, "exit_code": 0}
    noisy_stderr = "\n".join(f"line {i}" for i in range(100))

    def spawn(argv: list[str]) -> FakeProc:
        if _slot_of(argv) == 1:
            return FakeProc(stdout=json.dumps(child_result, indent=2))
        return FakeProc(returncode=1, stdout="not json at all", stderr=noisy_stderr)

    rc, report = _run_wave(
        project, real_home, _jobs_file(tmp_path, jobs), spawn, capsys
    )

    assert rc == 1
    assert set(report) >= {
        "epic",
        "wave",
        "concurrency",
        "concurrency_reason",
        "interrupted",
        "elapsed_seconds",
        "results",
    }
    assert (report["epic"], report["wave"], report["interrupted"]) == (
        "epic_a",
        1,
        False,
    )
    assert isinstance(report["elapsed_seconds"], float)
    first, second = report["results"]
    assert (first["slot"], first["task"]) == (1, "task_01")
    assert (second["slot"], second["task"]) == (2, "task_02")
    assert set(first) == {
        "slot",
        "task",
        "exit_code",
        "started_at",
        "ended_at",
        "result",
        "stderr_tail",
    }
    assert first["result"] == child_result
    assert second["result"] is None
    assert second["exit_code"] == 1
    assert "line 99" in second["stderr_tail"]
    assert "line 0\n" not in second["stderr_tail"]
    for res in (first, second):
        assert datetime.fromisoformat(res["started_at"]) <= datetime.fromisoformat(
            res["ended_at"]
        )


# --------------------------------------------------------------------------- argv


def _expected_dispatch_argv(job: dict[str, Any], root: Path | None) -> list[str]:
    root_args = ["--project-root", str(root)] if root is not None else []
    return [
        sys.executable,
        str(DEV_CONFIG_SCRIPT),
        *root_args,
        "dispatch",
        "--persona",
        "programmer",
        "--mode",
        "write",
        "--prompt-file",
        job["prompt_file"],
        "--cwd",
        job["cwd"],
        "--log",
        job["log"],
        "--epic",
        "epic_a",
        "--task",
        "task_02",
        "--slot",
        "2",
        "--role",
        "runner",
        "--wait",
        "30.0",
    ]


@pytest.mark.parametrize("explicit_root", [False, True])
def test_pwd_argv_is_the_existing_dispatch_subcommand(
    tmp_path: Path,
    project: Path,
    real_home: Path,
    capsys: pytest.CaptureFixture[str],
    explicit_root: bool,
) -> None:
    """`--project-root` reaches the child only when the caller gave one."""
    (job,) = _make_jobs(tmp_path, slots=(2,))
    _use_claude_preset(project if explicit_root else Path(job["cwd"]))
    captured: list[list[str]] = []

    def spawn(argv: list[str]) -> FakeProc:
        captured.append(list(argv))
        return FakeProc()

    _run_wave(
        project if explicit_root else None,
        real_home,
        _jobs_file(tmp_path, [job]),
        spawn,
        capsys,
        mode="write",
        role="runner",
        wait=30.0,
    )

    expected = _expected_dispatch_argv(job, project if explicit_root else None)
    assert captured == [expected]
    assert ("--project-root" in captured[0]) is explicit_root
    args = dev_config._build_parser().parse_args(
        dev_config._normalize_argv(expected[2:])
    )
    assert (args.command, args.slot, args.task, args.role) == (
        "dispatch",
        2,
        "task_02",
        "runner",
    )


def test_pwd_argv_omits_epic_when_not_given(
    tmp_path: Path,
    project: Path,
    real_home: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _use_claude_preset(project)
    jobs = _make_jobs(tmp_path)
    captured: list[list[str]] = []

    def spawn(argv: list[str]) -> FakeProc:
        captured.append(list(argv))
        return FakeProc()

    _run_wave(
        project,
        real_home,
        _jobs_file(tmp_path, jobs),
        spawn,
        capsys,
        epic=None,
        wave=None,
    )

    assert len(captured) == 2
    assert all("--epic" not in argv for argv in captured)


# --------------------------------------------------------------------------- binding root


def _wave_with_job_presets(
    tmp_path: Path, claude_slots: tuple[int, ...]
) -> list[dict[str, Any]]:
    """Two jobs; the listed slots get a claude persona layer in their own checkout."""
    jobs = _make_jobs(tmp_path)
    for job in jobs:
        if job["slot"] in claude_slots:
            _use_claude_preset(Path(job["cwd"]))
    return jobs


def test_pwd_root_binding_is_resolved_from_each_job_cwd_when_no_root_is_given(
    tmp_path: Path,
    project: Path,
    real_home: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Like plain `dispatch --cwd <job cwd>`: the orchestrator's own cwd (agy by default) is ignored."""
    jobs = _wave_with_job_presets(tmp_path, claude_slots=(1, 2))
    monkeypatch.chdir(project)
    all_started = threading.Event()
    started: list[int] = []

    def spawn(argv: list[str]) -> FakeProc:
        started.append(_slot_of(argv))
        if len(started) == len(jobs):
            all_started.set()
        return FakeProc(gate=all_started)

    rc, report = _run_wave(None, real_home, _jobs_file(tmp_path, jobs), spawn, capsys)

    assert rc == 0
    assert report["concurrency"] == "parallel"


def test_pwd_root_wave_is_serial_when_any_job_resolves_to_agy_with_an_empty_pool(
    tmp_path: Path,
    project: Path,
    real_home: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    jobs = _wave_with_job_presets(tmp_path, claude_slots=(2,))  # slot 1 stays on agy
    monkeypatch.chdir(project)
    _use_claude_preset(project)  # the orchestrator's cwd would say "all claude"
    spawn = _OrderedSpawn()

    rc, report = _run_wave(None, real_home, _jobs_file(tmp_path, jobs), spawn, capsys)

    assert rc == 0
    assert report["concurrency"] == "serial"
    assert [name for name, _slot in spawn.events] == ["spawn", "done", "spawn", "done"]


def test_pwd_root_explicit_root_wins_over_the_job_cwd(
    tmp_path: Path,
    project: Path,
    real_home: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    jobs = _wave_with_job_presets(tmp_path, claude_slots=(1, 2))
    _, report = _run_wave(
        project,  # no persona layer there: agy default, empty pool
        real_home,
        _jobs_file(tmp_path, jobs),
        _OrderedSpawn(),
        capsys,
    )
    assert report["concurrency"] == "serial"


# --------------------------------------------------------------------------- signals


def test_pwd_signal_sigterm_is_forwarded_to_live_children(
    tmp_path: Path,
    project: Path,
    real_home: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _use_claude_preset(project)
    jobs = _make_jobs(tmp_path)
    procs: list[FakeProc] = []
    all_started = threading.Event()
    seen: list[int] = []

    def recorder(signum: int, _frame: Any) -> None:
        seen.append(signum)

    previous = signal.signal(signal.SIGTERM, recorder)

    def spawn(argv: list[str]) -> FakeProc:
        proc = FakeProc(gate=threading.Event())  # blocks until terminate()
        procs.append(proc)
        if len(procs) == len(jobs):
            all_started.set()
        return proc

    def deliver() -> None:
        assert all_started.wait(DEADLINE_SECONDS)
        os.kill(os.getpid(), signal.SIGTERM)

    sender = threading.Thread(target=deliver, daemon=True)
    sender.start()
    try:
        rc, report = _run_wave(
            project, real_home, _jobs_file(tmp_path, jobs), spawn, capsys
        )
        handler_after = signal.getsignal(signal.SIGTERM)
    finally:
        signal.signal(signal.SIGTERM, previous)
    sender.join(DEADLINE_SECONDS)

    assert rc != 0
    assert report["interrupted"] is True
    assert all(proc.terminated.is_set() for proc in procs)
    assert seen == []  # the wave's own handler consumed the signal
    assert handler_after is recorder  # and the previous handler was restored


# --------------------------------------------------------------------------- end to end

_FAKE_CLAUDE = textwrap.dedent(
    """\
    #!/bin/sh
    # Stand-in worker: block until both slots of the wave have started.
    cat > /dev/null
    slot_dir=$(basename "$PWD")
    marker_dir=$(dirname "$PWD")/markers
    mkdir -p "$marker_dir"
    : > "$marker_dir/started_$slot_dir"
    i=0
    while [ "$(ls "$marker_dir" | wc -l)" -lt 2 ]; do
      i=$((i + 1))
      if [ "$i" -gt 1000 ]; then echo "peer never started" >&2; exit 3; fi
      sleep 0.02
    done
    echo worker-done
    """
)


def test_pwd_end_to_end_real_dispatch_children_overlap(
    tmp_path: Path, project: Path, real_home: Path
) -> None:
    """The real script, real `dispatch` children, a fake `claude` CLI that needs its peer running."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "claude"
    fake.write_text(_FAKE_CLAUDE, encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    jobs = _make_jobs(tmp_path)
    for job in (
        jobs
    ):  # the persona layer lives in the slot checkouts, not at the orchestrator's cwd
        _use_claude_preset(Path(job["cwd"]))
    jobs_file = _jobs_file(tmp_path, jobs)
    env = dict(os.environ)
    env.update(
        HOME=str(real_home),
        REAL_HOME=str(real_home),
        PATH=f"{bin_dir}{os.pathsep}{env.get('PATH', '')}",
    )
    for key in ("AGY_PROFILE", "ANTIGRAVITY_PROFILE"):
        env.pop(key, None)

    proc = subprocess.run(
        [
            sys.executable,
            str(DEV_CONFIG_SCRIPT),
            "dispatch-wave",
            "--persona",
            "programmer",
            "--jobs-file",
            str(jobs_file),
            "--epic",
            "epic_a",
            "--wave",
            "1",
        ],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    assert report["concurrency"] == "parallel"
    assert [r["exit_code"] for r in report["results"]] == [0, 0]
    assert [r["result"]["status"] for r in report["results"]] == ["ok", "ok"]
    assert [r["slot"] for r in report["results"]] == [1, 2]


# --------------------------------------------------------------------------- SIGTERM on the direct path

_FAKE_CLAUDE_SLEEPER = textwrap.dedent(
    """\
    #!/bin/sh
    # Stand-in worker: record its pid and a child's pid, then wait.
    cat > /dev/null
    sleep 300 &
    echo $! > "$PWD/child.pid"
    echo $$ > "$PWD/worker.pid"
    wait
    """
)


def _wait_for(predicate: Any, what: str) -> None:
    deadline = time.monotonic() + DEADLINE_SECONDS
    while not predicate():
        assert time.monotonic() < deadline, f"timed out waiting for {what}"
        time.sleep(0.02)


def _pid_gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def test_pwd_sigterm_on_direct_dispatch_kills_the_worker_process_group(
    tmp_path: Path, project: Path, real_home: Path
) -> None:
    """A SIGTERMed `dispatch` on the direct (non-pool) path must not orphan its worker CLI."""
    _use_claude_preset(project)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "claude"
    fake.write_text(_FAKE_CLAUDE_SLEEPER, encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    (job,) = _make_jobs(tmp_path, slots=(1,))
    env = dict(os.environ)
    env.update(
        HOME=str(real_home),
        REAL_HOME=str(real_home),
        PATH=f"{bin_dir}{os.pathsep}{env.get('PATH', '')}",
    )
    for key in ("AGY_PROFILE", "ANTIGRAVITY_PROFILE"):
        env.pop(key, None)
    slot_dir = Path(job["cwd"])
    pids: list[int] = []

    dispatch = subprocess.Popen(
        [
            sys.executable,
            str(DEV_CONFIG_SCRIPT),
            "--project-root",
            str(project),
            "dispatch",
            "--persona",
            "programmer",
            "--mode",
            "write",
            "--prompt-file",
            job["prompt_file"],
            "--cwd",
            job["cwd"],
            "--log",
            job["log"],
        ],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        _wait_for(
            lambda: (
                (slot_dir / "worker.pid").exists()
                and (slot_dir / "child.pid").exists()
                and (slot_dir / "worker.pid").read_text().strip() != ""
            ),
            "the worker to start",
        )
        pids = [
            int((slot_dir / "worker.pid").read_text()),
            int((slot_dir / "child.pid").read_text()),
        ]
        dispatch.send_signal(signal.SIGTERM)
        dispatch.communicate(timeout=DEADLINE_SECONDS)

        for pid in pids:
            _wait_for(lambda pid=pid: _pid_gone(pid), f"worker process {pid} to exit")
        assert dispatch.returncode == 128 + signal.SIGTERM
    finally:
        for pid in pids:
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)
        if dispatch.poll() is None:
            dispatch.kill()
            dispatch.communicate()
