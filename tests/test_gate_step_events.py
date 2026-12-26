"""Tests for live gate step events, fast-first capability order, stall reports and `--watch`.

A gate run used to say only which step was running: a step that failed after 40 seconds became
known when the last of 41 steps had ended. These tests run the real runner in fixture
repositories; a step that must "still be running" waits for a file the test creates, so no
assertion depends on how fast the host is.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
import contextlib
from dataclasses import dataclass
import fcntl
import importlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
VERIFY_SCRIPT = QC_SCRIPTS / "verify_polyglot_registry.py"
EVENTS_REL = Path("build") / "quality" / "gate_events.log"
WAIT_SECONDS = 60.0

PYTHON = ("python-core", "d3nexus:python-quality-check", "python-quality.json")
RUST = ("rust-core", "d3nexus:rust-quality-check", "rust-quality.json")
WEB = ("web-quality", "d3nexus:web-quality-check", "web-quality.json")


def _load(name: str) -> ModuleType:
    if str(QC_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(QC_SCRIPTS))
    return importlib.import_module(name)


def _until(probe: Callable[[], Any], what: str, seconds: float = WAIT_SECONDS) -> Any:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = probe()
        if value:
            return value
        time.sleep(0.05)
    raise AssertionError(f"timed out waiting for {what}")


def _py(code: str) -> list[str]:
    return [sys.executable, "-c", code]


def _exits(code: int, text: str = "") -> list[str]:
    return _py(f"import sys; print({text!r}); sys.exit({code})")


def _waits_for(path: Path) -> list[str]:
    """A silent command that sleeps until `path` exists."""
    return _py(
        "import pathlib, time\n"
        f"p = pathlib.Path({str(path)!r})\n"
        "while not p.exists():\n    time.sleep(0.05)\n"
    )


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


def _repo(
    root: Path,
    capabilities: Mapping[str, Any],
    *,
    provider: tuple[str, str, str] = PYTHON,
    heavy: Sequence[str] | None = None,
    cached: Sequence[str] = (),
) -> Path:
    provider_id, skill, manifest_name = provider
    quality = root / ".agents" / "quality"
    quality.mkdir(parents=True)
    manifest: dict[str, Any] = {
        "schema_version": 1,
        # The epic profile of a non-web provider must declare an architecture command.
        "capabilities": {
            **capabilities,
            **({} if provider is WEB else {"architecture": _exits(0)}),
        },
        "profiles": {
            name: list(capabilities) for name in ("pr", "epic", "scheduled", "release")
        },
        "capability_cache": {name: {"closure": [".agents"]} for name in cached},
    }
    if heavy is not None:
        manifest["heavy_capabilities"] = list(heavy)
    (quality / manifest_name).write_text(json.dumps(manifest), encoding="utf-8")
    (quality / "check_quality.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "base_ref": "main",
                "providers": [
                    {
                        "id": provider_id,
                        "skill": skill,
                        "required": True,
                        "profiles": ["pr", "epic", "scheduled", "release"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (root / ".gitignore").write_text("build/\n.devtool/\n", encoding="utf-8")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "fixture")
    return root


@dataclass
class _Run:
    proc: subprocess.Popen[str]
    repo: Path
    stdout_file: Path
    stderr_file: Path

    @property
    def stderr(self) -> str:
        return self.stderr_file.read_text(encoding="utf-8")

    @property
    def stdout(self) -> str:
        return self.stdout_file.read_text(encoding="utf-8")

    @property
    def events(self) -> list[str]:
        path = self.repo / EVENTS_REL
        return path.read_text(encoding="utf-8").splitlines() if path.is_file() else []

    def event(self, *parts: str) -> str:
        """The first event line that holds every part, or an empty string."""
        return next((e for e in self.events if all(p in e for p in parts)), "")


def _runner_command(repo: Path, *flags: str) -> list[str]:
    return [
        sys.executable,
        str(VERIFY_SCRIPT),
        str(repo / ".agents" / "quality" / "check_quality.json"),
        *flags,
    ]


def _runner_env(repo: Path) -> dict[str, str]:
    dropped = (
        "D3NEXUS_HEAVY_SLOT_HELD_DIR",
        "D3NEXUS_HOST_HEAVY_CONCURRENCY",
        "CARGO_BUILD_JOBS",
    )
    env = {k: v for k, v in os.environ.items() if k not in dropped}
    return {**env, "D3NEXUS_LOCK_DIR": str(repo.parent / "locks")}


@contextlib.contextmanager
def _started(repo: Path, *flags: str) -> Iterator[_Run]:
    """Start an epic run in the background; stop it if the test ends early."""
    out, err = repo.parent / "stdout.txt", repo.parent / "stderr.txt"
    with out.open("w") as out_fh, err.open("w") as err_fh:
        proc = subprocess.Popen(
            _runner_command(repo, "--profile", "epic", "--execute", *flags),
            cwd=repo,
            env=_runner_env(repo),
            stdout=out_fh,
            stderr=err_fh,
            text=True,
        )
        try:
            yield _Run(proc, repo, out, err)
        finally:
            if proc.poll() is None:
                proc.terminate()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=15)
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def _watch(repo: Path, *flags: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        _runner_command(repo, "--watch", *flags),
        cwd=repo,
        env=_runner_env(repo),
        capture_output=True,
        text=True,
        check=False,
        timeout=WAIT_SECONDS,
    )


def _result(proc: subprocess.CompletedProcess[str]) -> dict[str, str]:
    last = proc.stdout.splitlines()[-1]
    assert last.startswith("GATE_WATCH: "), proc.stdout + proc.stderr
    return dict(part.split("=", 1) for part in last.split()[1:])


# --- 1. A finished step is reported at once ---------------------------------------------------


@pytest.mark.parametrize("provider", [PYTHON, WEB], ids=["generic", "web"])
def test_failed_step_is_reported_while_a_later_step_still_runs(
    tmp_path: Path, provider: tuple[str, str, str]
) -> None:
    release = tmp_path / "release"
    repo = _repo(
        tmp_path / "repo",
        {
            "lint": _exits(0),
            "type_check": _exits(3, "2 orphaned_class"),
            "test_unit": _waits_for(release),
            "test_e2e": _exits(0),
        },
        provider=provider,
    )
    step = f"step={provider[0]}:type_check "

    with _started(repo, "--compact", "--no-fail-fast") as run:
        line = _until(lambda: run.event("GATE_STEP: status=FAIL", step), "FAIL line")

        assert run.proc.poll() is None
        assert not run.event(f"step={provider[0]}:test_unit ")
        assert line in run.stderr
        assert run.stdout == ""
        match = re.fullmatch(
            r"GATE_STEP: status=FAIL step=\S+ elapsed=[\d.]+s run_elapsed=[\d.]+s "
            r"log=(\S+) run=(\S+)",
            line,
        )
        assert match is not None, line
        assert "2 orphaned_class" in (repo / match[1]).read_text(encoding="utf-8")

        release.touch()
        assert run.proc.wait(timeout=WAIT_SECONDS) == 1

    assert run.event("GATE_STEP: status=PASS", f"step={provider[0]}:test_unit ")
    assert run.event("GATE_RUN: status=FAIL", f"run={match[2]}")
    assert run.stdout.splitlines()[-1] == "GATE_VERDICT: FAIL"


def test_step_events_name_blocked_and_skipped_steps_and_leave_stdout_json(
    tmp_path: Path,
) -> None:
    repo = _repo(
        tmp_path / "repo",
        {"lint": _exits(1), "docs": _exits(75), "test": _exits(0)},
    )

    proc = subprocess.run(
        _runner_command(repo, "--profile", "epic", "--execute"),
        cwd=repo,
        env=_runner_env(repo),
        capture_output=True,
        text=True,
        check=False,
    )

    steps = {
        m[2]: (m[1], m[3])
        for m in re.finditer(
            r"^GATE_STEP: status=(\S+) step=python-core:(\S+) .*?(?: reason=(\S+))?$",
            proc.stderr,
            re.MULTILINE,
        )
    }
    assert steps == {
        "lint": ("FAIL", None),
        "docs": ("BLOCKED", "host_busy"),
        "test": ("BLOCKED", "skipped_after_failure"),
    }
    assert json.loads(proc.stdout)["status"] == "FAIL"


@pytest.mark.parametrize("provider", [PYTHON, WEB], ids=["generic", "web"])
def test_reused_pass_is_reported_with_no_time_of_its_own(
    tmp_path: Path, provider: tuple[str, str, str]
) -> None:
    names = ["lint", "type_check", "test_unit", "test_e2e"]
    repo = _repo(
        tmp_path / "repo",
        {name: _exits(0) for name in names},
        provider=provider,
        cached=["type_check"],
    )
    for _ in range(2):
        with _started(repo, "--compact") as run:
            run.proc.wait(timeout=WAIT_SECONDS)

    first, second = (e for e in run.events if f"step={provider[0]}:type_check " in e)
    assert "status=PASS" in first and "reason=" not in first
    assert "status=PASS" in second and " elapsed=0.0s " in second
    assert second.endswith(" reason=cache_hit")


@pytest.mark.parametrize(
    "sign",
    ["GATE_RUN: status=STARTED", "[quality_check] 1/1"],
    ids=["at-start", "in-step"],
)
def test_terminated_run_ends_with_an_aborted_event(tmp_path: Path, sign: str) -> None:
    release = tmp_path / "release"
    repo = _repo(tmp_path / "repo", {"lint": _waits_for(release)})

    with _started(repo, "--compact", "--heartbeat-interval", "0.2") as run:
        _until(lambda: sign in run.stderr, sign)
        run.proc.terminate()
        assert run.proc.wait(timeout=WAIT_SECONDS) == 143

    assert run.events[-1].startswith("GATE_RUN: status=ABORTED ")
    assert not run.event("GATE_STEP: status=FAIL")


# --- 2. Fast steps first ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("declared", "heavy", "expected"),
    [
        pytest.param(
            ["type_check", "lint", "coverage", "test_e2e", "ui_review", "contracts"],
            None,
            ["type_check", "lint", "ui_review", "contracts", "coverage", "test_e2e"],
            id="late-static-steps-move-before-the-first-heavy-one",
        ),
        pytest.param(
            ["format", "check", "coverage", "acceptance", "db_hygiene"],
            ["check", "coverage", "acceptance"],
            ["format", "check", "coverage", "acceptance", "db_hygiene"],
            id="a-light-step-outside-the-fast-set-keeps-its-place",
        ),
        pytest.param(
            ["format", "coverage", "type_check", "contracts"],
            ["coverage", "type_check"],
            ["format", "contracts", "coverage", "type_check"],
            id="a-fast-name-declared-heavy-stays",
        ),
        pytest.param(
            ["schema", "lint", "contracts"],
            None,
            ["schema", "lint", "contracts"],
            id="no-heavy-step-no-change",
        ),
    ],
)
def test_fast_steps_run_before_the_first_heavy_step(
    declared: list[str], heavy: list[str] | None, expected: list[str]
) -> None:
    vpr = _load("verify_polyglot_registry")
    manifest: dict[str, Any] = {"profiles": {"epic": declared}}
    if heavy is not None:
        manifest["heavy_capabilities"] = heavy

    assert vpr._effective_profile_capabilities(manifest, "epic") == expected


def test_pr_expansion_puts_the_added_static_steps_before_heavy_ones() -> None:
    vpr = _load("verify_polyglot_registry")
    manifest = {
        "profiles": {
            "pr": ["lint", "test"],
            "epic": ["lint", "test", "security", "ui_review"],
        }
    }

    # `ui_review` is ordered, never added: the profile alone decides which steps run.
    assert vpr._effective_profile_capabilities(manifest, "pr") == [
        "lint",
        "security",
        "test",
    ]


@pytest.mark.parametrize("provider", [PYTHON, WEB], ids=["generic", "web"])
def test_steps_really_run_in_the_planned_order(
    tmp_path: Path, provider: tuple[str, str, str]
) -> None:
    names = ["lint", "test_unit", "test_e2e", "type_check", "ui_review", "contracts"]
    repo = _repo(tmp_path / "repo", {n: _exits(0) for n in names}, provider=provider)
    expected = ["lint", *names[3:], "test_unit", "test_e2e"]

    plan = subprocess.run(
        _runner_command(repo, "--profile", "epic", "--plan", "--compact"),
        cwd=repo,
        env=_runner_env(repo),
        capture_output=True,
        text=True,
        check=False,
    )
    with _started(repo, "--compact") as run:
        run.proc.wait(timeout=WAIT_SECONDS)

    assert re.findall(r"^PLAN: \S+?:(\S+) ", plan.stdout, re.MULTILINE) == expected
    done = [e for e in run.events if e.startswith("GATE_STEP: ")]
    assert [re.findall(r"step=\S+?:(\S+) ", e)[0] for e in done] == expected


# --- 3. Stall reports -------------------------------------------------------------------------

STALL = ("--stall-after", "1", "--heartbeat-interval", "0.2")


@pytest.mark.parametrize("provider", [PYTHON, WEB], ids=["generic", "web"])
def test_silent_idle_step_is_reported_as_stalled_and_not_ended(
    tmp_path: Path, provider: tuple[str, str, str]
) -> None:
    release = tmp_path / "release"
    command = _waits_for(release)
    command[-1] = "print('waiting for file lock', flush=True)\n" + command[-1]
    others = {name: _exits(0) for name in ("type_check", "test_unit", "test_e2e")}
    repo = _repo(tmp_path / "repo", {"lint": command, **others}, provider=provider)

    with _started(repo, "--compact", *STALL) as run:
        line = _until(lambda: run.event("GATE_STALL: status=STALLED"), "stall line")
        assert f"step={provider[0]}:lint " in line
        assert line.endswith('last="waiting for file lock"')
        assert line in run.stderr
        assert run.proc.poll() is None

        release.touch()
        run.proc.wait(timeout=WAIT_SECONDS)

    assert run.event("GATE_STEP: status=PASS", f"step={provider[0]}:lint ")


@pytest.mark.parametrize(
    "body",
    [
        pytest.param("sum(range(20000))", id="silent-but-computing"),
        pytest.param("print('tick', flush=True); time.sleep(0.1)", id="writing-output"),
    ],
)
def test_long_step_that_makes_progress_is_not_stalled(
    tmp_path: Path, body: str
) -> None:
    code = f"import time\nend = time.time() + 6\nwhile time.time() < end:\n    {body}\n"
    repo = _repo(tmp_path / "repo", {"lint": _py(code)})

    with _started(
        repo, "--compact", "--stall-after", "2", "--heartbeat-interval", "0.2"
    ) as run:
        _until(lambda: run.event("GATE_RUN: status=STARTED"), "run start")
        # The heartbeats of the runner keep the watcher from calling the run silent.
        watched = _watch(repo, "--stall-after", "3")

    assert _result(watched)["status"] == "RUN_PASS"
    assert not run.event("GATE_STALL:")


def test_wait_for_a_host_slot_is_not_stalled(tmp_path: Path) -> None:
    locks = tmp_path / "locks"
    locks.mkdir()
    repo = _repo(tmp_path / "repo", {"test": _exits(0)})

    with contextlib.ExitStack() as held:
        for index in (1, 2):
            handle = held.enter_context(
                (locks / f"heavy_quality_slot_{index}.lock").open("w")
            )
            fcntl.flock(handle, fcntl.LOCK_EX)
        with _started(repo, "--compact", *STALL) as run:
            # Ten heartbeats of 0.2 s are twice the stall limit of 1 s.
            _until(
                lambda: run.stderr.count("[waiting for host slot]") >= 10, "slot wait"
            )
            assert not run.event("GATE_STALL:")
            held.close()
            assert run.proc.wait(timeout=WAIT_SECONDS) == 0

    assert not run.event("GATE_STALL:")


def test_zero_turns_the_stall_report_off(tmp_path: Path) -> None:
    release = tmp_path / "release"
    repo = _repo(tmp_path / "repo", {"lint": _waits_for(release)})

    with _started(
        repo, "--compact", "--stall-after", "0", "--heartbeat-interval", "0.2"
    ) as run:
        _until(lambda: run.stderr.count("[quality_check]") >= 10, "heartbeats")
        release.touch()
        assert run.proc.wait(timeout=WAIT_SECONDS) == 0

    assert not run.event("GATE_STALL:")


def test_stall_tracker_reads_cpu_per_process(tmp_path: Path) -> None:
    """Short-lived children: a compiler that forks workers progresses, a sleep loop does not."""
    events = _load("_gate_events")
    log = tmp_path / "step.log"
    log.write_text("start\n", encoding="utf-8")

    def states(samples: Sequence[Mapping[int, float] | None]) -> list[str | None]:
        tracker = events.StallTracker(log, stall_after=60.0, now=0.0)
        return [
            tracker.observe(now=(i + 1) * 15.0, cpu_by_pid=cpu)
            for i, cpu in enumerate(samples)
        ]

    # Every sample shows other children; the CPU total of the live ones even falls.
    assert states([{10: 1.0, 20 + i: 12.0 - i} for i in range(8)]) == [None] * 8
    assert states([{10: 1.0, 20 + i: 0.0} for i in range(6)]) == [
        None,
        None,
        None,
        "STALLED",
        None,
        None,
    ]
    # The process table could not be read: nothing is known, so nothing is claimed.
    assert states([None] * 8) == [None] * 8


def test_stall_tracker_reports_resumed_progress_once(tmp_path: Path) -> None:
    events = _load("_gate_events")
    log = tmp_path / "step.log"
    log.write_text("start\n", encoding="utf-8")
    tracker = events.StallTracker(log, stall_after=30.0, now=0.0)
    idle = {10: 1.0}

    assert [tracker.observe(now=t, cpu_by_pid=idle) for t in (15.0, 30.0, 45.0)] == [
        None,
        "STALLED",
        None,
    ]
    log.write_text("start\nmore\n", encoding="utf-8")
    assert tracker.observe(now=60.0, cpu_by_pid=idle) == "RESUMED"
    assert tracker.observe(now=75.0, cpu_by_pid=idle) is None


# --- 4. The watcher ---------------------------------------------------------------------------


def test_watch_returns_at_the_first_failure_and_continues_from_its_offset(
    tmp_path: Path,
) -> None:
    release = tmp_path / "release"
    repo = _repo(
        tmp_path / "repo",
        {"lint": _exits(1), "docs": _exits(0), "test": _waits_for(release)},
    )

    with _started(repo, "--compact", "--no-fail-fast") as run:
        first = _watch(repo)
        assert run.proc.poll() is None
        seen = _result(first)
        assert first.returncode == 1
        assert seen["status"] == "STEP_FAILED"
        assert "GATE_STEP: status=FAIL step=python-core:lint " in first.stdout
        assert "status=PASS" not in first.stdout

        release.touch()
        second = _watch(repo, "--watch-from", seen["next"])
        run.proc.wait(timeout=WAIT_SECONDS)

    assert second.returncode == 1
    assert _result(second)["status"] == "RUN_FAIL"
    assert "GATE_STEP:" not in second.stdout


def test_watch_waits_for_the_next_run_and_ignores_the_finished_one(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path / "repo", {"lint": _exits(0)})
    with _started(repo, "--compact") as run:
        run.proc.wait(timeout=WAIT_SECONDS)

    idle = _watch(repo, "--watch-start-timeout", "0.5")
    assert idle.returncode == 2
    assert _result(idle)["status"] == "NOT_STARTED"

    watcher = subprocess.Popen(
        _runner_command(repo, "--watch"),
        cwd=repo,
        env=_runner_env(repo),
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        # The watcher fixes its start position before the second run begins.
        time.sleep(1.5)
        with _started(repo, "--compact") as run:
            run.proc.wait(timeout=WAIT_SECONDS)
        stdout, _ = watcher.communicate(timeout=WAIT_SECONDS)
    finally:
        if watcher.poll() is None:
            watcher.kill()
            watcher.wait()

    assert watcher.returncode == 0
    assert stdout.splitlines()[-1].startswith("GATE_WATCH: status=RUN_PASS ")


def test_watch_reports_a_killed_runner(tmp_path: Path) -> None:
    release = tmp_path / "release"
    repo = _repo(tmp_path / "repo", {"lint": _waits_for(release)})

    with _started(repo, "--compact") as run:
        _until(lambda: run.event("GATE_RUN: status=STARTED"), "run start")
        offset = "0"
        run.proc.kill()
        run.proc.wait()
        release.touch()
        proc = _watch(repo, "--watch-from", offset)

    assert proc.returncode == 1
    dead = _result(proc)
    assert dead["status"] == "RUN_DEAD"

    # A new watch waits for the next run, and neither way of watching goes back to the dead one.
    idle = _watch(repo, "--watch-start-timeout", "0.5")
    assert _result(idle)["status"] == "NOT_STARTED"
    with _started(repo, "--compact") as run:
        run.proc.wait(timeout=WAIT_SECONDS)
    after = _result(_watch(repo, "--watch-from", dead["next"]))
    assert after["status"] == "RUN_PASS"
    assert after["run"] != dead["run"]


def test_watch_reports_a_runner_that_gives_no_sign_of_life(tmp_path: Path) -> None:
    """Heartbeats touch the event file; a live process that stops doing so is stuck."""
    events = _load("_gate_events")
    path = tmp_path / EVENTS_REL
    path.parent.mkdir(parents=True)
    path.write_text(
        f"GATE_RUN: status=STARTED run=r1 pid={os.getpid()} profile=epic steps=3\n",
        encoding="utf-8",
    )
    lines: list[str] = []
    now = [0.0]
    beats = iter(range(1, 21))

    def _ten_seconds_later(_seconds: float) -> None:
        now[0] += 10.0
        beat = next(beats, None)
        if beat is not None:
            os.utime(path, (beat, beat))

    code = events.watch(
        path,
        stall_after=60.0,
        start_timeout=1.0,
        emit=lines.append,
        sleep=_ten_seconds_later,
        clock=lambda: now[0],
    )

    assert code == 1
    assert [line.split(" run=")[0] for line in lines] == [
        "GATE_WATCH: status=RUN_SILENT"
    ]
    # Twenty heartbeats kept it quiet for 200 s; the limit of 60 s counts from the last one.
    assert now[0] == 260.0


# --- 5. The verifier brief --------------------------------------------------------------------


def test_gate4_verifier_brief_names_only_the_epic_profile() -> None:
    spec = importlib.util.spec_from_file_location(
        "_gse_resume_context", REPO_ROOT / "scripts" / "resume_context.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
        objective = module._BRIEF_ROLE_CONTRACTS["gate4-verifier"][0]
    finally:
        sys.modules.pop(spec.name, None)

    assert re.findall(r"--profile (\w+)", objective) == ["epic"]


# --- 6. What competed for the host ------------------------------------------------------------


@contextlib.contextmanager
def _other_project_runs(tmp_path: Path, cores: float) -> Iterator[None]:
    """A heavy step of another project, held by this process."""
    sem = _load("_host_heavy_semaphore")
    with sem.acquire_heavy_capability_slot(
        slot_count=4,
        lock_dir=tmp_path / "locks",
        capability="test",
        repo_root=tmp_path / "other",
        cores=cores,
    ):
        yield


@pytest.mark.parametrize("provider", [PYTHON, WEB], ids=["generic", "web"])
def test_a_failed_step_names_the_heavy_steps_that_ran_beside_it(
    tmp_path: Path, provider: tuple[str, str, str]
) -> None:
    names = {name: _exits(0) for name in ("lint", "type_check", "test_e2e")}
    repo = _repo(
        tmp_path / "repo", {**names, "test_unit": _exits(1)}, provider=provider
    )
    with _other_project_runs(tmp_path, cores=1), _started(repo, "--compact") as run:
        assert run.proc.wait(timeout=WAIT_SECONDS) == 1

    failed = run.event("GATE_STEP: status=FAIL", ":test_unit ")
    assert failed.endswith(" beside=other:test")
    assert "beside=" not in run.event("GATE_STEP: status=PASS")
    assert run.stdout.splitlines()[-1] == "GATE_VERDICT: FAIL"

    with _started(repo, "--compact") as alone:
        assert alone.proc.wait(timeout=WAIT_SECONDS) == 1
    failures = [e for e in alone.events if e.startswith("GATE_STEP: status=FAIL")]
    assert len(failures) == 2
    assert "beside=" not in failures[1]


def test_a_neighbour_that_left_before_the_failure_is_still_named(
    tmp_path: Path,
) -> None:
    release = tmp_path / "release"
    code = (
        "import pathlib, sys, time\n"
        f"p = pathlib.Path({str(release)!r})\n"
        "while not p.exists():\n    time.sleep(0.05)\n"
        "sys.exit(1)\n"
    )
    repo = _repo(tmp_path / "repo", {"test": _py(code)})
    with contextlib.ExitStack() as neighbour:
        neighbour.enter_context(_other_project_runs(tmp_path, cores=1))
        with _started(repo, "--compact") as run:
            _until(lambda: "python-core:test" in run.stderr, "running step")
            _until(lambda: _slots_in_use(tmp_path) == 2, "second slot")
            neighbour.close()
            release.touch()
            assert run.proc.wait(timeout=WAIT_SECONDS) == 1

    assert run.event("GATE_STEP: status=FAIL").endswith(" beside=other:test")


def _slots_in_use(tmp_path: Path) -> int:
    return len(_load("_host_heavy_semaphore").other_heavy_steps(tmp_path / "locks"))


def test_a_run_warns_when_the_disk_is_nearly_full(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path / "repo", {"lint": _exits(1)})
    for free, expected in (("4.1", '"free disk 4.1 GiB"'), ("50", "")):
        monkeypatch.setenv("D3NEXUS_SIMULATE_FREE_DISK_GB", free)
        (repo / EVENTS_REL).unlink(missing_ok=True)
        with _started(repo, "--compact") as run:
            run.proc.wait(timeout=WAIT_SECONDS)
        warning = run.event("GATE_WARN: ")
        assert (f"short={expected}" in warning) is bool(expected), run.events
        assert (f"short={expected}" in run.event("status=FAIL step=")) is bool(expected)


def test_a_lone_cargo_step_gets_more_jobs_than_one_beside_another(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("D3NEXUS_HEAVY_CPU_BUDGET", "10")
    shown = tmp_path / "jobs"
    code = (
        "import os, pathlib\n"
        f"pathlib.Path({str(shown)!r}).write_text(os.environ['CARGO_BUILD_JOBS'])\n"
    )
    repo = _repo(tmp_path / "repo", {"test": _py(code)}, provider=RUST)
    cpus = os.cpu_count() or 1

    def jobs() -> int:
        with _started(repo, "--compact", "--no-cache") as run:
            assert run.proc.wait(timeout=WAIT_SECONDS) == 0, run.stderr
        return int(shown.read_text(encoding="utf-8"))

    assert jobs() == min(8, cpus)
    with _other_project_runs(tmp_path, cores=1):
        assert jobs() == min(6, cpus)
    monkeypatch.setattr(sys.modules[__name__], "_runner_env", _with_three_jobs)
    assert jobs() == 3


def _with_three_jobs(repo: Path) -> dict[str, str]:
    locks = str(repo.parent / "locks")
    return {**os.environ, "D3NEXUS_LOCK_DIR": locks, "CARGO_BUILD_JOBS": "3"}


def test_the_cores_a_step_used_are_kept_for_the_next_run(tmp_path: Path) -> None:
    code = "import time\nend = time.time() + 3\nwhile time.time() < end:\n    pass\n"
    repo = _repo(tmp_path / "repo", {"test": _py(code), "lint": _exits(0)})
    with _started(repo, "--compact", "--stall-after", "4") as run:
        assert run.proc.wait(timeout=WAIT_SECONDS) == 0

    stored = json.loads(
        (tmp_path / "locks" / "heavy_step_costs.json").read_text(encoding="utf-8")
    )
    assert list(stored) == ["repo/python-core/test"]
    assert 0.1 < stored["repo/python-core/test"] < 2.0
    state = json.loads(
        (repo / ".devtool" / "state" / "quality_active.json").read_text("utf-8")
    )
    (step,) = (
        s
        for s in next(iter(state["runs"].values()))["steps"]
        if s["capability"] == "test"
    )
    assert step["cores"] == pytest.approx(stored["repo/python-core/test"], abs=0.01)
