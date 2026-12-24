"""Tier C integration tests for the fix round that follows the nine tasks of dispatch_truthfulness.

Each test pins one finding of the task reviews: the answer judge, the refusal of an agy reviewer,
the worker records, the saved work of a slot, the scope check of a dispatch and the disk need of a
wave. No test reaches the real `~/.d3nexus/`, a profile folder or a real agent CLI.
"""

from __future__ import annotations

from collections.abc import Iterator
import contextlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_IMPL_SCRIPTS_DIR = (
    REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
)
RUNNER_SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"
for _path in (str(REPO_ROOT / "tests"), str(DEV_IMPL_SCRIPTS_DIR), str(SCRIPTS_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

REFUSAL_LINE = (
    'jetski: no output produced — a tool required the "read_file" permission '
    "that headless mode cannot prompt for, so it was auto-denied."
)
SLEEPER_SOURCE = "import time; time.sleep(120)"
AMBIENT_VARS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "AGY_PROFILE",
    "ANTIGRAVITY_PROFILE",
)
_REVIEW_HOOKS = (
    "_pool_override",
    "_quota_fetcher_override",
    "_launcher_override",
    "_preflight_override",
    "_binary_resolver_override",
    "_resident_probe_override",
)


@pytest.fixture(autouse=True)
def real_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The temporary home: `REAL_HOME` and `HOME` name it, so no test reaches the host's state.

    The conftest of the suite gives every test its own lock, quota and worker folders.
    """
    home = tmp_path / "temporary_home"
    home.mkdir()
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    for name in (
        *AMBIENT_VARS,
        "D3NEXUS_AGY_DIRECT_LOCK_HELD",
        "D3NEXUS_DISPATCH_MIN_FREE_DISK_GB",
        "D3NEXUS_IDLE_TIMEOUT_SECONDS",
        "D3NEXUS_DISK_SLOT_GB",
    ):
        monkeypatch.delenv(name, raising=False)
    # The free space of the host is not under test: with `0` the disk floors never block or warn.
    monkeypatch.setenv("D3NEXUS_DISK_MIN_GB", "0")
    monkeypatch.setenv("D3NEXUS_DISK_WARN_GB", "0")
    return home


@pytest.fixture
def review_hooks() -> Iterator[None]:
    """Clear the launcher and pool hooks that the review runner keeps at module level."""
    try:
        yield
    finally:
        import run_external_review as rer

        for attr in _REVIEW_HOOKS:
            if hasattr(rer, attr):
                setattr(rer, attr, None)


def _answer() -> ModuleType:
    import _dispatch_answer

    return _dispatch_answer


def _agy_dispatch() -> ModuleType:
    import agy_dispatch

    return agy_dispatch


def _worker_records() -> ModuleType:
    import _worker_records

    return _worker_records


def _lifecycle_runner() -> ModuleType:
    for path in (str(DEV_IMPL_SCRIPTS_DIR), str(RUNNER_SCRIPTS_DIR)):
        if path not in sys.path:
            sys.path.insert(0, path)
    import lifecycle_runner as runner_module

    return runner_module


def _dev_config() -> ModuleType:
    import dev_config

    return dev_config


def _wave_disk() -> ModuleType:
    import wave_disk

    return wave_disk


def _pool_module() -> Any:
    import manage_worker_pool

    return manage_worker_pool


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


# --- The answer judge (F-01) -------------------------------------------------------------------


def test_a_deeply_nested_answer_is_no_json_object_and_not_a_traceback() -> None:
    """`json.loads` raises `RecursionError` for deep nesting: the text holds no JSON object."""
    answer = _answer()
    nested = "[" * 200_000

    assert answer.has_json_object(nested) is False
    assert answer.has_json_object(f"```json\n{nested}\n```") is False
    assert answer.classify_answer(nested, "", require_json=True) == (
        "no_summary",
        "no_json_object",
    )
    assert answer.classify_answer('{"status": "ok"}', "", require_json=True) == (
        "ok",
        None,
    )


def test_the_report_of_a_wrong_answer_quotes_the_stream_that_explains_it() -> None:
    """`no_summary` and `empty_reply` quote stderr only; `permission_denied` quotes the refusal and not stderr."""
    judge = _agy_dispatch()._judge_answer

    status, reason, report = judge(
        "The reply is prose.\n",
        "stderr note\n",
        require_json=True,
        teardown_warnings=[],
    )
    assert (status, reason) == ("no_summary", "no_json_object")
    assert report == ["no_summary: no_json_object", "stderr note"]

    status, reason, report = judge(
        " \n", "boom detail\n", require_json=False, teardown_warnings=["warned"]
    )
    assert (status, reason) == ("no_output", "empty_reply")
    assert report == ["no_output: empty_reply", "boom detail", "warned"]

    for out, err in ((REFUSAL_LINE + "\n", "stderr note\n"), ("", REFUSAL_LINE + "\n")):
        status, reason, report = judge(
            out, err, require_json=False, teardown_warnings=[]
        )
        assert (status, reason) == ("no_output", "permission_denied")
        assert report[0] == "no_output: permission_denied"
        assert REFUSAL_LINE in report
        assert "stderr note" not in report


# --- The refusal of an agy reviewer (F-02) -----------------------------------------------------


def test_only_an_agy_reply_that_quotes_the_refusal_is_a_refusal() -> None:
    """The marker is agy's own text: a codex or claude reply that quotes it is a review without a verdict."""
    import run_external_review as rer

    refusal = REFUSAL_LINE + "\n"
    reasons = {}
    for provider in ("agy", "codex", "claude", "kiro", "ollama"):
        cls = rer.classify_review_attempt(0, "", refusal, [], provider=provider)
        reasons[provider] = cls.kind
    assert reasons == {
        "agy": "permission_denied_plan_mode",
        "codex": "bad_review",
        "claude": "bad_review",
        "kiro": "bad_review",
        "ollama": "bad_review",
    }
    # A caller that names no provider keeps the answer it always had.
    assert rer.classify_review_attempt(0, "", refusal, []).kind == (
        "permission_denied_plan_mode"
    )


def test_the_critic_classifier_follows_the_provider_of_its_candidate(
    tmp_path: Path,
) -> None:
    """A critic candidate that is not agy is never labelled an agy refusal."""
    import run_external_review as rer

    eligibility: Any = SimpleNamespace(
        design_models=[], design_family=[], design_model_source="hld"
    )
    kinds = {}
    for provider in ("agy", "codex"):
        candidate = SimpleNamespace(
            provider=provider, model_id="m", family="f", profile=None
        )
        classify, _finish = rer._critic_hooks(
            tmp_path, "demo", "a" * 40, candidate, eligibility, "code"
        )
        kinds[provider] = classify(0, "", REFUSAL_LINE + "\n", []).kind
    assert kinds == {"agy": "permission_denied_plan_mode", "codex": "bad_review"}


def test_a_codex_reviewer_that_quotes_the_marker_is_not_skipped_as_a_refusal(
    tmp_path: Path, review_hooks: None
) -> None:
    """Through the runner: the same reply ends as a missing verdict for codex and as a refusal for agy."""
    import test_dtf_external_review_refusal_integration as refusal

    mrtr = refusal._mrtr()
    home = tmp_path / "home"
    mrtr._write_personas(home, priority=["agy", "codex"])
    repo = mrtr._init_epic_repo(tmp_path)
    refusal._install_launcher(lambda _provider: (0, "", REFUSAL_LINE + "\n"))

    codex_rc, _out, codex_err = mrtr._run_rer(
        repo, home, [*refusal._PRINCIPAL, "--cli", "codex"]
    )
    agy_rc, _out, agy_err = mrtr._run_rer(
        repo, home, [*refusal._PRINCIPAL, "--cli", "agy"]
    )

    assert codex_rc == 2, codex_err
    assert "agy refused a tool in plan mode" not in codex_err
    assert "completed exit 0 output missing Verdict line" in codex_err
    assert agy_rc == 2, agy_err
    assert "agy refused a tool in plan mode" in agy_err


# --- Worker records (F-04) ---------------------------------------------------------------------


def _claude_project(tmp_path: Path) -> tuple[Path, Path]:
    """A project whose personas all run on `claude`, and a prompt file for it."""
    project = tmp_path / "project"
    (project / ".agents" / "config").mkdir(parents=True)
    (project / ".agents" / "config" / "personas.json").write_text(
        json.dumps({"schema_version": 1, "active_preset": "all-claude"}) + "\n",
        encoding="utf-8",
    )
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("do the task\n", encoding="utf-8")
    return project, prompt


def _stays_alive(ps: ModuleType, asked: list[int]) -> Any:
    """A stand-in for `terminate_process_tree` that ends nothing and reports the root as surviving.

    The roots it was asked to end are appended to `asked`, so that the test can end them itself.
    """

    def terminate(root_pid: int, **_kw: Any) -> Any:
        asked.append(root_pid)
        return ps.TreeTerminationResult(
            discovery_ok=True,
            used_pgid_fallback=False,
            surviving_pids=frozenset({root_pid}),
        )

    return terminate


def _end_workers(pids: list[int]) -> None:
    """End exactly these processes and reap them if they are children of this one."""
    for pid in pids:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)
        with contextlib.suppress(ChildProcessError):
            os.waitpid(pid, 0)


def _write_raw_record(workers: Path, **fields: Any) -> Path:
    path = workers / f"{fields['pid']}.json"
    workers.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(fields), encoding="utf-8")
    return path


def _dead_pid_and_start(wr: ModuleType) -> tuple[int, str]:
    """The id and start time of a process that has ended and has been reaped."""
    proc = _spawn_sleeper()
    started = wr.process_start_time(proc.pid)
    _end_process(proc)
    assert started
    return proc.pid, started


def test_a_record_is_removed_unless_the_root_process_of_the_worker_still_runs(
    tmp_path: Path, real_home: Path
) -> None:
    """A normal end removes the record; a worker that is still there after its teardown keeps it."""
    wr = _worker_records()
    sleeper = _spawn_sleeper()
    try:
        path = wr.write_record(
            sleeper.pid,
            cwd=tmp_path,
            owner={"epic": "demo", "task": "t1", "slot": 1},
            real_home=real_home,
        )
        assert path is not None and path.is_file()

        wr.remove_ended_record(path)
        assert path.is_file()

        # The id now belongs to another process: the worker is gone.
        record = json.loads(path.read_text(encoding="utf-8"))
        record["started"] = "Mon Jan  1 00:00:00 2001"
        path.write_text(json.dumps(record), encoding="utf-8")
        wr.remove_ended_record(path)
        assert not path.exists()

        path = wr.write_record(
            sleeper.pid, cwd=tmp_path, owner={"task": "t1"}, real_home=real_home
        )
        assert path is not None
        _end_process(sleeper)
        wr.remove_ended_record(path)
        assert not path.exists()
        wr.remove_ended_record(path)
        wr.remove_ended_record(None)
    finally:
        _end_process(sleeper)


def test_the_agy_launch_keeps_the_record_of_a_worker_that_its_teardown_could_not_end(
    tmp_path: Path, real_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After a timeout the record is removed when the worker ended, and kept when it still runs."""
    agy = _agy_dispatch()
    wr = _worker_records()
    workers = wr.records_dir(real_home)

    def launch() -> int:
        rc, _out, _err = agy._execute_launch(
            [sys.executable, "-c", SLEEPER_SOURCE],
            cwd=tmp_path,
            env=dict(os.environ),
            stdin_text="",
            profile=None,
            via_ag_run=False,
            launcher=None,
            active_proc_holder=[None],
            timeout_seconds=1.0,
            real_home=real_home,
            worker_owner={"epic": "demo", "task": "t1", "slot": 1},
        )
        return int(rc)

    assert launch() == 124
    assert list(workers.glob("*.json")) == []

    asked: list[int] = []
    monkeypatch.setattr(agy._ps, "terminate_process_tree", _stays_alive(agy._ps, asked))
    try:
        assert launch() == 124
        records = list(workers.glob("*.json"))
        assert len(records) == 1
        recorded = json.loads(records[0].read_text(encoding="utf-8"))
        assert recorded["pid"] in asked
        assert wr.process_start_time(recorded["pid"]) == recorded["started"]
    finally:
        _end_workers(asked)


def test_the_runner_dispatch_keeps_the_record_of_a_worker_that_its_teardown_could_not_end(
    tmp_path: Path, real_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same rule in `ModelDispatcher.dispatch`: a timeout that ends the worker leaves no record."""
    runner_module = _lifecycle_runner()
    wr = _worker_records()
    workers = wr.records_dir(real_home)
    project, _prompt = _claude_project(tmp_path)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "claude"
    stub.write_text(
        f"#!{sys.executable}\nimport sys, time\nsys.stdin.read()\ntime.sleep(120)\n",
        encoding="utf-8",
    )
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    dispatcher = runner_module.ModelDispatcher(
        project, timeout_seconds=1, real_home=real_home
    )
    read_only = ["-p", "--permission-mode", "plan"]

    rc, _out, err = dispatcher.dispatch("claude", read_only, "brief")
    assert rc == 124, err
    assert list(workers.glob("*.json")) == []

    ps = runner_module._process_safety()
    asked: list[int] = []
    monkeypatch.setattr(ps, "terminate_process_tree", _stays_alive(ps, asked))
    try:
        rc, _out, err = dispatcher.dispatch("claude", read_only, "brief")
        assert rc == 124, err
        records = list(workers.glob("*.json"))
        assert len(records) == 1
        recorded = json.loads(records[0].read_text(encoding="utf-8"))
        assert recorded["pid"] in asked
        assert wr.process_start_time(recorded["pid"]) == recorded["started"]
    finally:
        _end_workers(asked)


def test_a_record_that_belongs_to_another_user_is_skipped_and_no_process_is_touched(
    tmp_path: Path, real_home: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    """`D3NEXUS_WORKER_DIR` can name a shared folder: a file of another user was not written by this kit."""
    wr = _worker_records()
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    workers = wr.records_dir(real_home)
    sleeper = _spawn_sleeper()
    try:
        dead_pid, dead_started = _dead_pid_and_start(wr)
        record = _write_raw_record(
            workers,
            cwd=os.path.realpath(checkout),
            epic="demo",
            pid=sleeper.pid,
            slot=1,
            started=wr.process_start_time(sleeper.pid),
            supervisor_pid=dead_pid,
            supervisor_started=dead_started,
            task="t1",
        )
        own_uid = os.getuid()
        capsys.readouterr()
        with monkeypatch.context() as patch:
            patch.setattr(os, "getuid", lambda: own_uid + 1)
            ended = wr.end_orphans(checkout, real_home=real_home)

        warnings = [
            line
            for line in capsys.readouterr().err.splitlines()
            if "unreadable worker record" in line
        ]
        assert ended == []
        assert len(warnings) == 1
        assert str(record) in warnings[0]
        assert "another user" in warnings[0]
        assert sleeper.poll() is None
        assert record.exists()

        # The same file of this user's own is ended as before.
        assert wr.end_orphans(checkout, real_home=real_home) == [sleeper.pid]
    finally:
        _end_process(sleeper)


def test_an_error_of_the_tree_teardown_is_a_busy_checkout_and_keeps_the_record(
    tmp_path: Path,
    real_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Any ordinary error of `terminate_process_tree` ends the dispatch as `slot_busy`, not as a traceback."""
    wr = _worker_records()
    project, prompt = _claude_project(tmp_path)
    workers = wr.records_dir(real_home)
    sleeper = _spawn_sleeper()
    try:
        dead_pid, dead_started = _dead_pid_and_start(wr)
        record = _write_raw_record(
            workers,
            cwd=os.path.realpath(project),
            epic="demo",
            pid=sleeper.pid,
            slot=1,
            started=wr.process_start_time(sleeper.pid),
            supervisor_pid=dead_pid,
            supervisor_started=dead_started,
            task="t1",
        )

        def failing(_pid: int, **_kw: Any) -> Any:
            raise RuntimeError("ps is not available")

        monkeypatch.setattr(
            sys.modules["_process_safety"], "terminate_process_tree", failing
        )
        with pytest.raises(wr.CheckoutBusy) as busy:
            wr.end_orphans(project, real_home=real_home)
        assert str(busy.value) == (
            f"orphan worker {sleeper.pid} could not be ended: ps is not available"
        )
        assert record.exists()

        launches: list[list[str]] = []

        def launcher(argv: list[str], **_kwargs: Any) -> tuple[int, str, str]:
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
            launcher=launcher,
        )
        result = json.loads(capsys.readouterr().out)
        assert rc == 1
        assert result["status"] == "slot_busy"
        assert result["reason"].endswith("could not be ended: ps is not available")
        assert launches == []
        assert record.exists()
        assert sleeper.poll() is None
    finally:
        _end_process(sleeper)


def test_a_process_id_that_no_process_can_have_is_gone(
    tmp_path: Path, real_home: Path
) -> None:
    """`os.kill` raises `OverflowError` for such an id: its record is dropped and no traceback follows."""
    wr = _worker_records()
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    workers = wr.records_dir(real_home)
    huge = 2**100
    assert wr._is_gone(huge) is True

    dead_pid, dead_started = _dead_pid_and_start(wr)
    record = _write_raw_record(
        workers,
        cwd=os.path.realpath(checkout),
        epic="demo",
        pid=huge,
        slot=1,
        started="Mon Jan  1 00:00:00 2001",
        supervisor_pid=dead_pid,
        supervisor_started=dead_started,
        task="t1",
    )

    assert wr.end_orphans(checkout, real_home=real_home) == []
    assert not record.exists()
