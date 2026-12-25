"""Task 04 of reviewer_isolation: only a dead review loses its copy.

Covers BDD Scenarios:
- RVI-HP-04: a worktree that only looks like a review copy stays
- RVI-EC-04: only a marker that proves a dead owner makes a folder a dead review copy
- RVI-EC-06: a review does not replace a folder that is not its own
- RVI-ST-05: a killed review always leaves a copy that the next review removes
- RVI-FR-05: cancelling an epic in the dashboard keeps a worktree in use
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import rvi_support

SCRIPTS = rvi_support.KIT / "scripts"
DEV_SCRIPTS = (
    rvi_support.KIT / "skills" / "dev-implementation" / "resources" / "scripts"
)
TASKS_SCRIPTS = rvi_support.KIT / "skills" / "check-tasks" / "resources" / "scripts"
DASHBOARD = (
    rvi_support.KIT
    / "skills"
    / "check-tasks"
    / "resources"
    / "dashboard"
    / "tasks_dashboard.html"
)
GC_SCRIPT = SCRIPTS / "worktree_gc.py"
SLEEP = shutil.which("sleep") or "/bin/sleep"
MARKER = ".d3nexus_review_worktree"
OTHER_START = "Thu Jan  1 00:00:00 1970"

# A Python process that runs `review_worktree` and ends itself with SIGKILL at the point in `argv[3]`.
CHILD = """
import os
import signal
import sys
from pathlib import Path

sys.path[:0] = [sys.argv[1], sys.argv[2]]
import _worktree_usage
import proof_workspace as pw

point, repo = sys.argv[3], Path(sys.argv[4])


def die(*_args):
    os.kill(os.getpid(), signal.SIGKILL)


if point == "after-add":
    _worktree_usage.write_review_marker = die
elif point in ("after-marker", "after-caches"):
    real_seed = pw._seed_caches

    def seed(source, copy):
        if point == "after-marker":
            assert (copy / ".d3nexus_review_worktree").is_file()
            die()
        result = real_seed(source, copy)
        assert (copy / "secureFiles" / "key.jks").is_file()
        die()

    pw._seed_caches = seed
elif point == "during-removal":
    real_remove = _worktree_usage._remove

    def remove(path):
        real_remove(path)
        die()

    _worktree_usage._remove = remove
with pw.review_worktree(repo, "demo", seed_caches=True):
    pass
"""


@pytest.fixture(autouse=True)
def _own_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`HOME` and `REAL_HOME` of every test lie under its `tmp_path`, and no git pointer of the host reaches it."""
    env = rvi_support.environment(tmp_path)
    monkeypatch.setenv("HOME", env["HOME"])
    monkeypatch.setenv("REAL_HOME", env["REAL_HOME"])
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)


def _module(name: str, *folders: Path) -> ModuleType:
    """Import a script module of the kit inside the test, so that a missing one fails the test and not the collection."""
    for folder in folders:
        if str(folder) not in sys.path:
            sys.path.insert(0, str(folder))
    return importlib.import_module(name)


def _environment(tmp_path: Path) -> dict[str, str]:
    """The `rvi_support` environment with a lock and a worker folder of the test."""
    return rvi_support.environment(
        tmp_path,
        D3NEXUS_LOCK_DIR=str(tmp_path / "locks"),
        D3NEXUS_WORKER_DIR=str(tmp_path / "workers"),
    )


def _ended_pid() -> int:
    """The number of a process that has ended: no process holds it now."""
    done = subprocess.run(
        [sys.executable, "-c", "import os; print(os.getpid())"],
        capture_output=True,
        text=True,
        check=True,
    )
    return int(done.stdout)


def _write_marker(folder: Path, **fields: object) -> None:
    """The marker of a review copy, with the fields as given."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / MARKER).write_text(json.dumps(fields) + "\n", encoding="utf-8")


def _registered(repo: Path) -> str:
    """The output of `git worktree list --porcelain`."""
    return rvi_support.git(repo, "worktree", "list", "--porcelain")


def _gc_report(tmp_path: Path, repo: Path, *flags: str) -> dict[str, dict[str, Any]]:
    """Run `worktree_gc.py` on `repo` and return its entries by name."""
    done = subprocess.run(
        [
            sys.executable,
            str(GC_SCRIPT),
            "--repo-root",
            str(repo),
            "--quiet-hours",
            "0",
            "--json",
            *flags,
        ],
        env=_environment(tmp_path),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    entries = json.loads(done.stdout)["repos"][0]["entries"]
    return {entry["name"]: entry for entry in entries}


def _tasks_server() -> ModuleType:
    """Load the dashboard server by its path after `check_tasks`, as the dashboard does."""
    folder = str(TASKS_SCRIPTS)
    sys.path[:] = [folder, *(entry for entry in sys.path if entry != folder)]
    importlib.import_module("check_tasks")
    spec = importlib.util.spec_from_file_location(
        "rvi_tasks_server", TASKS_SCRIPTS / "tasks_server.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_rvi_hp_04_a_worktree_that_only_looks_like_a_review_copy_stays(
    tmp_path: Path,
) -> None:
    """[RVI-HP-04] [Tier C - Integration] a worktree that only looks like a review copy stays.

    The number in the name is one that no process holds, so that the result does not depend on the host.
    """
    pw = _module("proof_workspace", DEV_SCRIPTS, SCRIPTS)
    repo = rvi_support.repository(tmp_path)
    look_alike = repo / ".worktrees" / f"login-review-{_ended_pid()}"
    rvi_support.git(repo, "worktree", "add", "-q", "--detach", str(look_alike))
    notes = look_alike / "notes.txt"
    notes.write_text("my notes\n", encoding="utf-8")

    with pw.review_worktree(repo, "demo"):
        pass
    assert notes.read_text(encoding="utf-8") == "my notes\n"

    entry = _gc_report(tmp_path, repo, "--apply")[look_alike.name]

    assert notes.read_text(encoding="utf-8") == "my notes\n"
    assert look_alike.resolve().as_posix() in _registered(repo)
    assert entry["bucket"] == "DIRTY_PROTECTED"
    assert entry["reason"] == "uncommitted_changes"


def test_rvi_ec_04_only_a_marker_that_proves_a_dead_owner_makes_a_folder_a_dead_review_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[RVI-EC-04] [Tier C - Integration] only a marker that proves a dead owner makes a folder a dead review copy."""
    usage = _module("_worktree_usage", SCRIPTS)
    pw = _module("proof_workspace", DEV_SCRIPTS, SCRIPTS)
    gc = _module("worktree_gc", SCRIPTS)
    ended, other_ended = _ended_pid(), _ended_pid()
    assert ended != other_ended
    complete = {"kind": "review_worktree", "owner_pid": ended}
    judged: dict[str, tuple[Path, bool]] = {}

    def folder(case: str, pid: int) -> Path:
        return tmp_path / "cases" / case / f"e-review-{pid}"

    def add(case: str, pid: int, expected: bool, **marker: object) -> Path:
        path = folder(case, pid)
        _write_marker(path, **marker)
        judged[case] = (path, expected)
        return path

    add("complete", ended, True, **complete, owner_started=OTHER_START)
    add("without owner_started", ended, True, **complete)
    add("kind other", ended, False, **{**complete, "kind": "other"})
    add(
        "number of another ended process",
        ended,
        False,
        **{**complete, "owner_pid": other_ended},
    )
    add("pid one", 1, False, kind="review_worktree", owner_pid=1)
    not_json = add("not json", ended, False, **complete)
    (not_json / MARKER).write_text("not json\n", encoding="utf-8")
    linked = add("marker is a link", ended, False, **complete)
    (linked / MARKER).unlink()
    elsewhere = tmp_path / "cases" / "elsewhere"
    _write_marker(elsewhere, **complete)
    (linked / MARKER).symlink_to(elsewhere / MARKER)
    folder_link = folder("folder is a link", ended)
    folder_link.parent.mkdir(parents=True)
    folder_link.symlink_to(folder("complete", ended), target_is_directory=True)
    judged["folder is a link"] = (folder_link, False)

    with rvi_support.running([SLEEP, "60"], tmp_path) as running:
        pid = running.pid
        started = usage._worker_records.process_start_time(pid)
        assert started
        base = {"kind": "review_worktree", "owner_pid": pid}
        add("running, right start time", pid, False, **base, owner_started=started)
        add("running, other start time", pid, True, **base, owner_started=OTHER_START)
        unreadable = add(
            "running, start time cannot be read",
            pid,
            False,
            **base,
            owner_started=started,
        )
        for case, (path, expected) in judged.items():
            if case != "running, start time cannot be read":
                assert usage.is_dead_review_copy(path) is expected, case
        with monkeypatch.context() as patched:
            patched.setattr(
                usage._worker_records, "process_start_time", lambda _pid: ""
            )
            assert usage.is_dead_review_copy(unreadable) is False

    repo = rvi_support.repository(tmp_path)
    copy = repo / ".worktrees" / f"probe-review-{ended}"
    _write_marker(copy, **complete)
    asked: list[str] = []
    real = usage.is_dead_review_copy

    def spy(path: Path) -> bool:
        asked.append(Path(path).name)
        return bool(real(path))

    monkeypatch.setattr(usage, "is_dead_review_copy", spy)
    entries = {
        entry.name: entry for entry in gc.classify_worktrees(repo, quiet_hours=0)
    }
    assert copy.name in asked
    assert entries[copy.name].reason == "stale_dead_pid_review_worktree"
    asked.clear()
    assert pw.prune_dead_review_worktrees(repo) == [copy]
    assert copy.name in asked
    assert not copy.exists()


def test_rvi_ec_06_a_review_does_not_replace_a_folder_that_is_not_its_own(
    tmp_path: Path,
) -> None:
    """[RVI-EC-06] [Tier C - Integration] a review does not replace a folder that is not its own."""
    pw = _module("proof_workspace", DEV_SCRIPTS, SCRIPTS)
    repo = rvi_support.repository(tmp_path)
    foreign = repo / ".worktrees" / f"demo-review-{os.getpid()}"
    foreign.mkdir(parents=True)
    notes = foreign / "notes.txt"
    notes.write_text("my notes\n", encoding="utf-8")

    with (
        pytest.raises(pw.ProofBlocked) as blocked,
        pw.review_worktree(repo, "demo"),
    ):
        pytest.fail("the review must not start")

    message = str(blocked.value)
    assert str(foreign) in message
    assert message.endswith("exists and is not a review copy")
    assert notes.read_text(encoding="utf-8") == "my notes\n"


@pytest.mark.parametrize(
    ("point", "gone"),
    [
        ("after-add", False),
        ("after-marker", True),
        ("after-caches", True),
        ("during-removal", True),
    ],
)
def test_rvi_st_05_a_killed_review_always_leaves_a_copy_that_the_next_review_removes(
    tmp_path: Path, point: str, gone: bool
) -> None:
    """[RVI-ST-05] [Tier C - Integration] a killed review always leaves a copy that the next review removes."""
    pw = _module("proof_workspace", DEV_SCRIPTS, SCRIPTS)
    repo = rvi_support.repository(tmp_path)
    (repo / "secureFiles").mkdir()
    (repo / "secureFiles" / "key.jks").write_text("not a key\n", encoding="utf-8")
    script = tmp_path / "child.py"
    script.write_text(CHILD, encoding="utf-8")
    command: list[str | os.PathLike[str]] = [
        sys.executable,
        script,
        SCRIPTS,
        DEV_SCRIPTS,
        point,
        repo,
    ]

    with rvi_support.running(
        command,
        repo,
        env=_environment(tmp_path),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as child:
        _, errors = child.communicate(timeout=120)
    assert child.returncode == -signal.SIGKILL, errors
    copy = repo / ".worktrees" / f"demo-review-{child.pid}"
    assert copy.is_dir()

    with pw.review_worktree(repo, "next"):
        pass

    if gone:
        assert not copy.exists()
        assert copy.resolve().as_posix() not in _registered(repo)
    else:
        assert copy.name in _gc_report(tmp_path, repo)
        assert not (copy / "secureFiles").exists()
        assert not list(copy.rglob("key.jks"))


def test_rvi_fr_05_cancelling_an_epic_in_the_dashboard_keeps_a_worktree_in_use(
    tmp_path: Path,
) -> None:
    """[RVI-FR-05] [Tier C - Integration] cancelling an epic in the dashboard keeps a worktree in use."""
    usage = _module("_worktree_usage", SCRIPTS)
    server = _tasks_server()
    repo = rvi_support.repository(tmp_path)
    epic = rvi_support.worktree(repo, "demo", "epic/demo")

    def cancel() -> dict[str, Any]:
        done = server.set_epic_execution_state_for_repo(
            tmp_path, repo.name, "demo", "cancelled", "probe", remove_worktree=True
        )
        return dict(done["worktree_cleanup"])

    with rvi_support.running([SLEEP, "60"], epic) as working:
        rvi_support.until(lambda: usage.in_use(epic))
        first = cancel()
        assert first["removed"] == []
        assert [entry["path"] for entry in first["skipped_in_use"]] == [str(epic)]
        assert re.fullmatch(
            rf"in use by {working.pid} \(sleep\)", first["skipped_in_use"][0]["reason"]
        )
        assert epic.is_dir()
        working.terminate()
        working.wait(timeout=10)

    second = cancel()
    assert second["removed"] == [str(epic)]
    assert second["skipped_in_use"] == []
    assert not epic.exists()
    page = DASHBOARD.read_text(encoding="utf-8")
    assert "skipped_in_use" in page
    assert "worktree(s) in use" in page


def test_a_copy_that_another_process_removed_is_gone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The removal answers `True` for a folder that another process removed in between, and `False` while an entry is left; this test carries no scenario id."""
    usage = _module("_worktree_usage", SCRIPTS)
    real_remove = usage._remove

    def copy(name: str) -> Path:
        folder = tmp_path / name / "demo-review-4242"
        _write_marker(folder, kind="review_worktree", owner_pid=4242)
        (folder / ".git").write_text("gitdir: nowhere\n", encoding="utf-8")
        (folder / "notes.txt").write_text("notes\n", encoding="utf-8")
        return folder

    # 1. another process removes the whole folder while its entries are removed
    gone = copy("gone")

    def removed_by_another_process(path: Path) -> None:
        if gone.exists():
            shutil.rmtree(gone)
        real_remove(path)

    with monkeypatch.context() as patched:
        patched.setattr(usage, "_remove", removed_by_another_process)
        assert usage.remove_review_copy(gone, lambda *args: None) is True
    assert not gone.exists()

    # 2. an entry stays: the marker and `.git` stay too, and the answer is `False`
    stays = copy("stays")

    def refused(path: Path) -> None:
        if path.name == "notes.txt":
            raise PermissionError(path.name)
        real_remove(path)

    with monkeypatch.context() as patched:
        patched.setattr(usage, "_remove", refused)
        assert usage.remove_review_copy(stays, lambda *args: None) is False
    assert (stays / "notes.txt").is_file()
    assert (stays / MARKER).is_file() and (stays / ".git").is_file()


def test_a_marked_copy_that_stays_is_named_as_such(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A review copy that the prune step could not remove is not called a folder that is no review copy; this test carries no scenario id."""
    usage = _module("_worktree_usage", SCRIPTS)
    pw = _module("proof_workspace", DEV_SCRIPTS, SCRIPTS)
    repo = rvi_support.repository(tmp_path)
    # The number of this process with another start time: the owner is gone, and the copy is marked.
    stale = repo / ".worktrees" / f"demo-review-{os.getpid()}"
    _write_marker(
        stale, kind="review_worktree", owner_pid=os.getpid(), owner_started=OTHER_START
    )
    (stale / "notes.txt").write_text("notes\n", encoding="utf-8")

    def refused(path: Path) -> None:
        raise PermissionError(path.name)

    monkeypatch.setattr(usage, "_remove", refused)
    with (
        pytest.raises(pw.ProofBlocked) as blocked,
        pw.review_worktree(repo, "demo"),
    ):
        pytest.fail("the review must not start")

    message = str(blocked.value)
    assert str(stale) in message
    assert "is a review copy that the prune step could not remove" in message
    assert "not a review copy" not in message


def test_a_review_removes_only_the_copy_that_it_added(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A folder that somebody else created while the copy was added stays when the add fails; this test carries no scenario id."""
    pw = _module("proof_workspace", DEV_SCRIPTS, SCRIPTS)
    repo = rvi_support.repository(tmp_path)
    foreign = repo / ".worktrees" / f"demo-review-{os.getpid()}"
    real_git = pw._git

    def somebody_creates_the_folder(cwd: Path, *args: str, **options: Any) -> str:
        if args[:2] == ("worktree", "add"):
            foreign.mkdir(parents=True)
            (foreign / "notes.txt").write_text("my notes\n", encoding="utf-8")
        return str(real_git(cwd, *args, **options))

    monkeypatch.setattr(pw, "_git", somebody_creates_the_folder)
    with (
        pytest.raises(RuntimeError, match="worktree add"),
        pw.review_worktree(repo, "demo"),
    ):
        pytest.fail("the review must not start")

    assert (foreign / "notes.txt").read_text(encoding="utf-8") == "my notes\n"


def test_a_used_copy_is_renewed_only_when_no_program_uses_it(tmp_path: Path) -> None:
    """A program that the earlier reviewer left in a group of its own keeps the copy, and a short-lived one does not; this test carries no scenario id."""
    usage = _module("_worktree_usage", SCRIPTS)
    pw = _module("proof_workspace", DEV_SCRIPTS, SCRIPTS)
    repo = rvi_support.repository(tmp_path)
    (repo / "secureFiles").mkdir()
    (repo / "secureFiles" / "key.jks").write_text("not a key\n", encoding="utf-8")
    sha = rvi_support.git(repo, "rev-parse", "HEAD")

    with pw.review_worktree(repo, "demo", seed_caches=True) as copy:
        notes = copy.path / "notes.txt"
        notes.write_text("left by the reviewer\n", encoding="utf-8")

        # 1. a program in a process group of its own works in the copy: it stays, with the answer of the question
        with rvi_support.running(
            [SLEEP, "60"], copy.path, start_new_session=True
        ) as user:
            rvi_support.until(lambda: usage.in_use(copy.path))
            began = time.monotonic()
            with pytest.raises(pw.ProofBlocked) as blocked:
                pw.renew_review_worktree(repo, copy.path, sha, seed_caches=True)
            assert time.monotonic() - began >= 2
            assert str(blocked.value).endswith(f"in use by {user.pid} (sleep)")
            assert user.poll() is None
        assert notes.is_file()

        # 2. a program that ends while the question is repeated: the copy is renewed, with the mounts of the new copy
        with rvi_support.running(
            [SLEEP, "1.2"], copy.path, start_new_session=True
        ) as short:
            rvi_support.until(lambda: usage.in_use(copy.path))
            mounts = pw.renew_review_worktree(repo, copy.path, sha, seed_caches=True)
            assert short.poll() is not None
        assert not notes.exists()
        assert (copy.path / MARKER).is_file()
        assert mounts == copy.cache_mounts
        assert (copy.path / "secureFiles").exists()
