"""Tier C integration tests for the fix round that follows the nine tasks of dispatch_truthfulness.

Each test pins one finding of the task reviews: the answer judge, the refusal of an agy reviewer,
the worker records, the saved work of a slot, the scope check of a dispatch and the disk need of a
wave. No test reaches the real `~/.d3nexus/`, a profile folder or a real agent CLI.
"""

from __future__ import annotations

from collections.abc import Iterator
import contextlib
from dataclasses import replace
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


def test_a_record_is_kept_while_the_worker_exists_and_its_start_time_cannot_be_read(
    tmp_path: Path, real_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed `ps` proves nothing: the record goes only for a worker that is gone or has another start."""
    wr = _worker_records()
    sleeper = _spawn_sleeper()
    try:
        path = wr.write_record(
            sleeper.pid, cwd=tmp_path, owner={"task": "t1"}, real_home=real_home
        )
        assert path is not None
        monkeypatch.setattr(wr, "process_start_time", lambda _pid: "")

        wr.remove_ended_record(path)
        assert path.is_file()

        _end_process(sleeper)
        wr.remove_ended_record(path)
        assert not path.exists()

        # A record that cannot be read, or names no process that could be a worker, is removed.
        path.write_text("{not json", encoding="utf-8")
        wr.remove_ended_record(path)
        assert not path.exists()
        no_process = _write_raw_record(
            wr.records_dir(real_home), pid=0, started="Mon Jan  1 00:00:00 2001"
        )
        wr.remove_ended_record(no_process)
        assert not no_process.exists()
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


# --- Saved work of a slot (F-05) ---------------------------------------------------------------

SAVED_PREFIX = "refs/d3nexus/saved/"
NEXT_TASK = "task_03_next"
IDE_SETTINGS = ".vscode/settings.json"


def _saved_work_repo(base: Path, home: Path, *, track_settings: bool = False) -> Any:
    """A repo with an epic worktree and one pool slot from `init`; its heartbeat entry names no task.

    The settings of the IDE are tracked in the epic branch when `track_settings` is set.
    """
    import test_dtf_saved_work_integration as saved

    repo, main_wt = saved._make_repo(base, home)
    if track_settings:
        settings = main_wt / IDE_SETTINGS
        settings.parent.mkdir(parents=True)
        settings.write_text(
            json.dumps({"editor.tabSize": 2, "window.title": "plain"}, indent=2) + "\n",
            encoding="utf-8",
        )
        saved._git(main_wt, "add", IDE_SETTINGS, home=home)
        saved._git(main_wt, "commit", "-q", "-m", "Track IDE settings", home=home)
    assert saved._pool(main_wt, home, "init", "--pool-size", "1").returncode == 0
    slot = _pool_module().get_slot_path(repo, saved.EPIC_DIR, 1)
    return SimpleNamespace(
        saved=saved, repo=repo, main_wt=main_wt, slot=slot, home=home
    )


def _reset_for(box: Any, task: str) -> subprocess.CompletedProcess[str]:
    return box.saved._pool(box.main_wt, box.home, "sync", "--slot", "1", "--task", task)


def test_work_in_a_slot_without_a_task_is_not_filed_under_the_task_that_starts(
    tmp_path: Path, real_home: Path
) -> None:
    """The brief of the next task must not say that its own earlier attempt did not finish."""
    box = _saved_work_repo(tmp_path, real_home)
    (box.slot / "e.txt").write_text("left by nobody we know\n", encoding="utf-8")

    done = _reset_for(box, NEXT_TASK)

    assert done.returncode == 0, done.stderr
    refs = box.saved._saved_refs(box.repo, real_home)
    assert len(refs) == 1
    assert refs[0].startswith(f"{SAVED_PREFIX}{box.saved.EPIC_DIR}/unknown/")
    brief = box.saved._emit_brief(box.repo, real_home, NEXT_TASK, "task-implementer")
    assert brief.returncode == 0, brief.stderr
    assert "SAVED WORK OF AN EARLIER ATTEMPT" not in brief.stdout
    assert "That attempt did not finish" not in brief.stdout


def test_work_is_filed_under_the_task_of_the_heartbeat_entry(
    tmp_path: Path, real_home: Path
) -> None:
    """A slot whose entry names a task still files its work under that task."""
    box = _saved_work_repo(tmp_path, real_home)
    assert _reset_for(box, box.saved.TASK).returncode == 0
    (box.slot / "e.txt").write_text("half done\n", encoding="utf-8")

    done = _reset_for(box, NEXT_TASK)

    assert done.returncode == 0, done.stderr
    refs = box.saved._saved_refs(box.repo, real_home)
    assert len(refs) == 1
    assert refs[0].startswith(f"{SAVED_PREFIX}{box.saved.EPIC_DIR}/{box.saved.TASK}/")


def _title_noise(slot: Path) -> None:
    """What the IDE does to the settings of a window: it writes its title."""
    path = slot / IDE_SETTINGS
    data = json.loads(path.read_text(encoding="utf-8"))
    data["window.title"] = "written by the IDE"
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def test_a_slot_whose_only_change_is_the_ide_title_saves_nothing(
    tmp_path: Path, real_home: Path
) -> None:
    """The title that the IDE writes is no work: no saved ref at the reset."""
    box = _saved_work_repo(tmp_path, real_home, track_settings=True)
    _title_noise(box.slot)
    assert box.saved._git(box.slot, "status", "--porcelain", home=real_home) != ""

    done = _reset_for(box, NEXT_TASK)

    assert done.returncode == 0, done.stderr
    assert box.saved._saved_refs(box.repo, real_home) == []
    assert "saved:" not in done.stdout + done.stderr


def test_any_other_change_of_the_ide_settings_is_still_saved(
    tmp_path: Path, real_home: Path
) -> None:
    """Only the title and the managed colours are noise: another key of the file is work."""
    box = _saved_work_repo(tmp_path, real_home, track_settings=True)
    path = box.slot / IDE_SETTINGS
    data = json.loads(path.read_text(encoding="utf-8"))
    data["editor.tabSize"] = 8
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    done = _reset_for(box, NEXT_TASK)

    assert done.returncode == 0, done.stderr
    refs = box.saved._saved_refs(box.repo, real_home)
    assert len(refs) == 1
    kept = box.saved._git(box.repo, "show", f"{refs[0]}:{IDE_SETTINGS}", home=real_home)
    assert json.loads(kept)["editor.tabSize"] == 8


def test_work_next_to_the_ide_title_is_saved_without_the_title(
    tmp_path: Path, real_home: Path
) -> None:
    """A slot with real work and the title noise saves the work, and the saved file has no title."""
    box = _saved_work_repo(tmp_path, real_home, track_settings=True)
    _title_noise(box.slot)
    (box.slot / "e.txt").write_text("real work\n", encoding="utf-8")

    done = _reset_for(box, NEXT_TASK)

    assert done.returncode == 0, done.stderr
    refs = box.saved._saved_refs(box.repo, real_home)
    assert len(refs) == 1
    files = box.saved._git(
        box.repo, "ls-tree", "-r", "--name-only", refs[0], home=real_home
    ).splitlines()
    assert "e.txt" in files
    kept = box.saved._git(box.repo, "show", f"{refs[0]}:{IDE_SETTINGS}", home=real_home)
    assert json.loads(kept)["window.title"] == "plain"


# --- The scope check of a dispatch (F-06) -------------------------------------------------------


class _ScriptedDispatcher:
    """A dispatcher that answers every call with one canned failure."""

    def __init__(self, stderr: str) -> None:
        self.stderr = stderr

    def dispatch(self, cli: str, args: list[str], prompt: str) -> tuple[int, str, str]:
        return 1, "", self.stderr


def _runner_after_one_dispatch(tmp_path: Path, stderr: str) -> tuple[Any, int]:
    """Run `_dispatch_persona` once against a dispatcher that fails with `stderr`; return the runner and the exit code."""
    runner_module = _lifecycle_runner()
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    runner = runner_module.LifecycleRunner(root=repo, epic_slug="demo_epic")
    runner.state.active_stage = runner_module.StageName.IMPLEMENTATION.value
    runner.checkpoint_writer = lambda _root, _epic, checkpoint: checkpoint
    exit_code, _out, _err, _ok = runner._dispatch_persona(
        "programmer",
        "write",
        "probe",
        brief_role="task-implementer",
        task_id="task_02",
        wave=1,
        dispatcher=_ScriptedDispatcher(stderr),
    )
    return runner, int(exit_code)


def test_a_scope_violation_is_a_task_failure_even_when_the_earlier_stderr_names_a_limit(
    tmp_path: Path,
) -> None:
    """The stderr of the successful run comes back after a scope violation; it must not halt the run."""
    earlier = "You have reached your usage limit"
    report = (
        "scope_violation: 1 paths outside Allowed files\n"
        "outside Allowed files: src/b.py\n"
        f"{earlier}"
    )

    runner, exit_code = _runner_after_one_dispatch(tmp_path / "violation", report)
    assert exit_code == 1
    assert runner.state.halt_reason is None

    # The same lines without the heading are a model that has run out of quota.
    halted, _code = _runner_after_one_dispatch(tmp_path / "limit", earlier)
    assert halted.state.halt_reason == "MODEL_UNAVAILABLE"


def test_a_result_without_a_worker_reports_the_scope_as_not_checked() -> None:
    """With no attempt no worker ran: the scope is `not_checked`, whatever the tree says."""
    agy = _agy_dispatch()
    idle = agy.DispatchResult(
        status="no_profile",
        profile_used=None,
        attempts=0,
        exit_code=2,
        reason="pool_exhausted",
        report=["pool empty"],
    )

    for scope, outside in (("ok", []), ("violation", ["src/b.py"])):
        scoped = agy._with_scope(idle, scope, None, outside)
        assert (scoped.scope, scoped.scope_note) == (
            "not_checked",
            "no worker started",
        )
        assert (scoped.status, scoped.exit_code, scoped.reason, scoped.report) == (
            "no_profile",
            2,
            "pool_exhausted",
            ["pool empty"],
        )

    ran = agy._with_scope(replace(idle, attempts=1), "ok", None, [])
    assert (ran.scope, ran.scope_note) == ("ok", None)


def test_a_pattern_that_starts_with_a_dash_reaches_the_wave_child_as_one_argument(
    tmp_path: Path,
) -> None:
    """`--allowed=<pattern>` is one argument, so the child reads the pattern and not an option."""
    dev_config = _dev_config()
    job = dev_config._WaveJob(
        slot=1,
        task="task_01_a",
        prompt_file=str(tmp_path / "prompt.md"),
        cwd=str(tmp_path),
        log=str(tmp_path / "slot1.log"),
    )

    argv = dev_config._wave_child_argv(
        None,
        job,
        persona="programmer",
        mode="write",
        epic=None,
        role="runner",
        wait=0.0,
        allowed=("-lead.py", "src/*.py"),
    )

    assert "--allowed=-lead.py" in argv
    assert "--allowed=src/*.py" in argv
    assert "--allowed" not in argv
    parsed = dev_config._build_parser().parse_args(argv[2:])
    assert parsed.allowed == ["-lead.py", "src/*.py"]


# --- The disk need of a wave (F-07) -------------------------------------------------------------


def _wave_fixture() -> ModuleType:
    import test_dtf_wave_integration as wave

    return wave


def _second_epic(wave: Any, repo: Path) -> Path:
    """A second epic worktree beside the first, with its own cache folder of 2000 bytes."""
    other = repo / ".worktrees" / "other_epic"
    wave._git(
        repo, "worktree", "add", "-q", str(other), "-b", "epic/other_epic", "main"
    )
    wave._write_bytes(other / "target" / "deps.bin", 2000)
    slot = repo / ".worktrees" / "other_epic-slot-1"
    slot.mkdir()
    return slot


def test_the_caches_of_one_epic_worktree_are_measured_once_per_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Three slots of one epic cost one measurement; a second epic costs one more."""
    wave = _wave_fixture()
    wave_disk = _wave_disk()
    repo, main_wt = wave._make_wave_repo(tmp_path)
    slots = wave._make_slots(repo, main_wt)
    wave._disk_reader(monkeypatch, 20 * wave.GIB)
    measured: list[Path] = []
    real_tree_bytes = wave_disk._tree_bytes

    def counting(folder: Path) -> int:
        measured.append(folder)
        return int(real_tree_bytes(folder))

    monkeypatch.setattr(wave_disk, "_tree_bytes", counting)

    verdict = wave_disk.check_wave_disk(slots, env={})
    assert verdict.status == "OK"
    assert measured == [main_wt / "target"]

    measured.clear()
    other_slot = _second_epic(wave, repo)
    verdict = wave_disk.check_wave_disk([*slots, other_slot], env={})
    assert verdict.status == "OK"
    assert sorted(measured) == sorted(
        [main_wt / "target", repo / ".worktrees" / "other_epic" / "target"]
    )
    # The results of the single-slot function are those of the wave function.
    assert [wave_disk.slot_need_bytes(slot, env={}) for slot in slots] == [
        5000,
        4000,
        5000,
    ]


def test_a_wrong_slot_estimate_warns_once_per_call_and_not_once_per_slot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`D3NEXUS_DISK_SLOT_GB=many` is ignored with one warning for the wave."""
    wave = _wave_fixture()
    wave_disk = _wave_disk()
    repo, main_wt = wave._make_wave_repo(tmp_path)
    slots = wave._make_slots(repo, main_wt)
    wave._disk_reader(monkeypatch, 20 * wave.GIB)
    capsys.readouterr()

    wave_disk.check_wave_disk(slots, env={"D3NEXUS_DISK_SLOT_GB": "many"})

    warnings = [
        line
        for line in capsys.readouterr().err.splitlines()
        if "D3NEXUS_DISK_SLOT_GB" in line
    ]
    assert len(warnings) == 1

    wave_disk.check_wave_disk(slots, env={"D3NEXUS_DISK_SLOT_GB": "2"})
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("error", [RuntimeError("boom"), ValueError("bad value")])
def test_any_ordinary_error_of_the_measuring_step_leaves_the_floor_to_decide(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    """An error that is no `OSError` is the same warning as an unreadable folder; the floor still decides."""
    wave = _wave_fixture()
    wave_disk = _wave_disk()
    repo, main_wt = wave._make_wave_repo(tmp_path)
    slots = wave._make_slots(repo, main_wt)

    def failing(_folder: Path) -> int:
        raise error

    monkeypatch.setattr(wave_disk, "_tree_bytes", failing)

    wave._disk_reader(monkeypatch, 20 * wave.GIB)
    verdict = wave_disk.check_wave_disk(slots, env={})
    assert verdict.status == "WARN"
    assert f"could not be measured ({error})" in verdict.message

    # The floor is not touched: below it the wave is blocked before anything is measured.
    wave._disk_reader(monkeypatch, 1 * wave.GIB)
    blocked = wave_disk.check_wave_disk(slots, env={})
    assert blocked.status == "BLOCK"
    assert "could not be measured" not in blocked.message


# --- The sweep of the runner (F-07) -------------------------------------------------------------


def _preserved_slot(tmp_path: Path) -> tuple[Any, Path, Path, Path]:
    """A pool slot that holds failed work: `(runner, repo, epic worktree, slot)`."""
    wave = _wave_fixture()
    repo, main_wt, slot = wave._open_pool_slot(tmp_path)
    failed = wave._pool_cli(main_wt, "sync", "--slot", "1", "--status", "failed")
    assert failed.returncode == 0, failed.stderr
    runner = _lifecycle_runner().LifecycleRunner(root=repo, epic_slug=wave.EPIC)
    return runner, repo, main_wt, slot


def test_the_runner_ends_the_orphans_of_a_slot_before_it_judges_the_slot(
    tmp_path: Path, real_home: Path
) -> None:
    """A slot that holds failed work stops the pool; its orphan is ended all the same.

    `init_slots` sweeps too, but it is never reached when the slot is preserved. This test fails
    when the runner's own `sweep_slot_orphans` call in `_init_pool_slots` is removed, or moved
    behind the halt on a preserved slot (the `return False` after `_find_preserved_failed_slot`).
    """
    wave = _wave_fixture()
    wr = _worker_records()
    runner, repo, main_wt, slot = _preserved_slot(tmp_path)
    orphan = wave._record_orphan(wr, slot)
    try:
        ok = runner._init_pool_slots(
            runner._load_pool_module(), repo, main_wt, f"epic/{wave.EPIC}", 1
        )

        assert ok is False
        assert "SLOT_PRESERVED_FAILED" in (runner.state.last_error or "")
        assert orphan.wait(timeout=15) is not None
        assert list(wr.records_dir(real_home).glob("*.json")) == []
    finally:
        wave._end_process(orphan)


def test_the_runner_reports_a_slot_in_use_before_it_judges_the_slot(
    tmp_path: Path, real_home: Path
) -> None:
    """A slot with failed work and a held lock is busy, and its work is not judged as preserved.

    This test fails for the same two changes of `_init_pool_slots` as the one above.
    """
    wave = _wave_fixture()
    wr = _worker_records()
    runner, repo, main_wt, slot = _preserved_slot(tmp_path)

    with wr.checkout_guard(slot, real_home=real_home):
        ok = runner._init_pool_slots(
            runner._load_pool_module(), repo, main_wt, f"epic/{wave.EPIC}", 1
        )

    assert ok is False
    assert "SLOT_BUSY" in (runner.state.last_error or "")
    assert "SLOT_PRESERVED_FAILED" not in (runner.state.last_error or "")


# --- Cross-model review, round 1 -----------------------------------------------------------------


def _fenced(body: str) -> str:
    return f"```json\n{body}\n```"


@pytest.mark.parametrize(
    "text",
    [
        _fenced('{"summary": "wrap code in ``` fences", "ok": true}'),
        'Here is my answer:\n\n```json\n{"summary": "``` inside", "n": 1}\n```\nDone.',
        '```json\r\n{"summary": "``` inside"}\r\n```\r\n',
        _fenced('[1, "```"]') + "\nand then\n" + _fenced('{"ok": true}'),
    ],
    ids=[
        "fence-in-a-value",
        "after-prose",
        "crlf-line-ends",
        "second-block-is-the-object",
    ],
)
def test_a_fenced_json_block_ends_at_a_fence_that_starts_its_own_line(
    text: str,
) -> None:
    """Three backticks inside a string value do not cut the block short."""
    answer = _answer()

    assert answer.has_json_object(text) is True
    assert answer.classify_answer(text, "", require_json=True) == ("ok", None)


@pytest.mark.parametrize(
    "text",
    [
        '   ```json\n   {"ok": true}\n   ```\n',
        '```json\r\n{"ok": true}\r\n```\r\n',
        '```json {"ok": true}\n```',
        '```JSON\n{"ok": true}\n   ```',
    ],
    ids=[
        "indented-fence",
        "crlf-line-ends",
        "object-on-the-fence-line",
        "indented-closing-fence",
    ],
)
def test_an_indented_fence_and_crlf_line_ends_are_still_accepted(text: str) -> None:
    assert _answer().has_json_object(text) is True


@pytest.mark.parametrize(
    "text",
    [
        '```json\n{"ok": true}\n',
        '```json\n{"summary": "``` inside"}\n',
        _fenced("[1, 2]") + "\nand then\n" + _fenced('"text"'),
    ],
    ids=["unclosed", "unclosed-with-a-fence-in-a-value", "no-block-is-an-object"],
)
def test_a_block_without_a_closing_fence_of_its_own_line_or_an_object_is_no_summary(
    text: str,
) -> None:
    answer = _answer()

    assert answer.has_json_object(text) is False
    assert answer.classify_answer(text, "", require_json=True) == (
        "no_summary",
        "no_json_object",
    )


def _blank_start_time_for(
    wr: ModuleType, monkeypatch: pytest.MonkeyPatch, pid: int
) -> None:
    real = wr.process_start_time
    monkeypatch.setattr(
        wr, "process_start_time", lambda target: "" if target == pid else real(target)
    )


@pytest.mark.parametrize("unreadable", ["worker", "this-process"])
def test_a_running_worker_whose_record_cannot_be_made_gives_one_warning(
    tmp_path: Path,
    real_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    unreadable: str,
) -> None:
    """With no start time to record, orphan protection is off for a worker that runs: say so."""
    wr = _worker_records()
    sleeper = _spawn_sleeper()
    whose = f"worker {sleeper.pid}" if unreadable == "worker" else "this process"
    try:
        _blank_start_time_for(
            wr, monkeypatch, sleeper.pid if unreadable == "worker" else os.getpid()
        )
        capsys.readouterr()

        path = wr.write_record(
            sleeper.pid, cwd=tmp_path, owner={"epic": "demo_epic"}, real_home=real_home
        )

        lines = capsys.readouterr().err.splitlines()
        assert path is None
        assert len(lines) == 1
        assert lines[0].startswith("warning: worker record not written: ")
        assert lines[0].endswith(f"the start time of {whose} could not be read")
        assert not any(wr.records_dir(real_home).glob("*.json"))
    finally:
        _end_process(sleeper)


def test_a_worker_that_has_ended_needs_no_record_and_gives_no_warning(
    tmp_path: Path, real_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    wr = _worker_records()
    pid, _started = _dead_pid_and_start(wr)
    capsys.readouterr()

    path = wr.write_record(
        pid, cwd=tmp_path, owner={"epic": "demo_epic"}, real_home=real_home
    )

    assert path is None
    assert capsys.readouterr().err == ""


# --- Cross-model review, round 2 -----------------------------------------------------------------


def _pool_box(tmp_path: Path, home: Path, *, existing: bool) -> Any:
    """A repo with an epic worktree; when `existing`, a first pool start has made two slots."""
    import test_dtf_saved_work_integration as saved

    pool = _pool_module()
    repo, main_wt = saved._make_repo(tmp_path, home)
    box = SimpleNamespace(
        pool=pool,
        wr=_worker_records(),
        repo=repo,
        epic=saved.EPIC_DIR,
        slug=saved.EPIC_SLUG,
        home=home,
        slots=[pool.get_slot_path(repo, saved.EPIC_DIR, n) for n in (1, 2)],
    )
    if existing:
        _start_pool(box)
    return box


def _start_pool(box: Any) -> list[Path]:
    return box.pool.init_slots(
        box.repo, box.epic, box.slug, pool_size=2, real_home=box.home
    )


def _refused_locks(box: Any) -> tuple[bool, ...]:
    """For each slot: whether another holder is refused its write lock at this moment."""
    refused: list[bool] = []
    for slot in box.slots:
        try:
            with box.wr.checkout_guard(slot, real_home=box.home):
                refused.append(False)
        except box.wr.CheckoutBusy:
            refused.append(True)
    return tuple(refused)


def _probe_pool_start(
    box: Any, monkeypatch: pytest.MonkeyPatch
) -> list[tuple[str, tuple[bool, ...]]]:
    """Start the pool and record, at each step after the early sweep, which slot locks are refused."""
    pool = box.pool
    probes: list[tuple[str, tuple[bool, ...]]] = []

    def probing(owner: Any, name: str, label: Any) -> None:
        real = getattr(owner, name)

        def probe(*args: Any, **kwargs: Any) -> Any:
            found = label(*args, **kwargs)
            if found:
                probes.append((found, _refused_locks(box)))
            return real(*args, **kwargs)

        monkeypatch.setattr(owner, name, probe)

    probing(pool._ws, "sweep_ghost_worktrees", lambda *a, **k: "ghost sweep")
    probing(pool, "_emit_pool_heartbeat", lambda *a, **k: k.get("last_event"))
    probing(pool, "link_shared_caches", lambda main, slot: f"link {slot.name}")
    probing(
        pool.subprocess,
        "run",
        lambda cmd, **k: (
            f"add {Path(cmd[3]).name}"
            if list(cmd[:3]) == ["git", "worktree", "add"]
            else None
        ),
    )
    _start_pool(box)
    return probes


@pytest.mark.parametrize("existing", [False, True], ids=["new-slots", "existing-slots"])
def test_every_slot_stays_locked_from_the_block_check_to_the_last_heartbeat(
    tmp_path: Path, real_home: Path, monkeypatch: pytest.MonkeyPatch, existing: bool
) -> None:
    """The pool start holds the write lock of all slots, also of a slot that it is about to create.

    Each step is probed from the inside, so a worker that starts in the gap between two steps, on
    its own slot or on a slot that has not been linked yet, finds the lock held.
    """
    box = _pool_box(tmp_path, real_home, existing=existing)

    probes = _probe_pool_start(box, monkeypatch)

    steps = {label for label, _ in probes}
    expected = {
        "ghost sweep",
        "Initializing 2 worker slots",
        "link demo_epic-slot-1",
        "link demo_epic-slot-2",
        "Initialized 2 worker slots",
    }
    if not existing:
        expected |= {"add demo_epic-slot-1", "add demo_epic-slot-2"}
    assert steps == expected
    assert [(label, held) for label, held in probes if not all(held)] == []


@pytest.mark.parametrize("existing", [False, True], ids=["new-slots", "existing-slots"])
def test_a_pool_start_that_finds_a_slot_in_use_changes_no_slot_and_frees_the_others(
    tmp_path: Path, real_home: Path, monkeypatch: pytest.MonkeyPatch, existing: bool
) -> None:
    box = _pool_box(tmp_path, real_home, existing=existing)
    touched: list[str] = []
    for owner, name in (
        (box.pool, "_emit_pool_heartbeat"),
        (box.pool, "link_shared_caches"),
    ):
        monkeypatch.setattr(
            owner, name, lambda *a, _name=name, **k: touched.append(_name)
        )

    with (
        box.wr.checkout_guard(box.slots[1], real_home=real_home),
        pytest.raises(box.pool.PoolError) as refused,
    ):
        _start_pool(box)

    assert refused.value.code == "SLOT_BUSY"
    assert str(refused.value).startswith("SLOT_BUSY: slot 2: ")
    assert touched == []
    assert box.slots[0].is_dir() is existing
    assert _refused_locks(box) == (False, False)


@pytest.mark.parametrize("link_raises", [False, True], ids=["normal-run", "link-fails"])
def test_no_slot_stays_locked_after_the_pool_start(
    tmp_path: Path, real_home: Path, monkeypatch: pytest.MonkeyPatch, link_raises: bool
) -> None:
    box = _pool_box(tmp_path, real_home, existing=False)
    if link_raises:

        def boom(main: Path, slot: Path) -> list[str]:
            raise RuntimeError("link failed")

        monkeypatch.setattr(box.pool, "link_shared_caches", boom)
        with pytest.raises(RuntimeError, match="link failed"):
            _start_pool(box)
    else:
        _start_pool(box)

    assert _refused_locks(box) == (False, False)
