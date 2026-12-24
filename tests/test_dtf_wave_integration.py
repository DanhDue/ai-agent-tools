"""Tier C integration tests for Task 07 of dispatch_truthfulness: the start and the end of a wave.

Covers BDD Scenarios:
- DTF-HP-07: a wave reports each slot at the moment it ends
- DTF-EC-07: the need of a slot is the cache size times 1.25 minus what the slot has built
- DTF-ST-07: a slot reset ends an orphan first and refuses a slot in use
- DTF-AR-07: the wave command and the runner decide with the same function
- DTF-FR-07: a wave that cannot fit starts nothing, one that fits in part warns, and an unknown size falls back to the floor
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
import contextlib
import json
import os
from pathlib import Path
import queue
import re
import shutil
import signal
import subprocess
import sys
import threading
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
POOL_SCRIPT = DEV_IMPL_SCRIPTS_DIR / "manage_worker_pool.py"

EPIC = "demo_epic"
TASKS = ("task_01_a", "task_02_b")
POOL_TASK = "task_02_x"
GIB = 1024**3
FLOOR = 5 * GIB
SUBPROCESS_TIMEOUT_SECONDS = 90
SLEEPER_SOURCE = "import time; time.sleep(120)"
AMBIENT_VARS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "AGY_PROFILE",
    "ANTIGRAVITY_PROFILE",
)


@pytest.fixture(autouse=True)
def real_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The temporary home, and no disk variable: the floors are the defaults, so no test reaches the host's state."""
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
        "D3NEXUS_DISK_MIN_GB",
        "D3NEXUS_DISK_WARN_GB",
        "D3NEXUS_DISK_SLOT_GB",
    ):
        monkeypatch.delenv(name, raising=False)
    return home


def _wave_disk() -> ModuleType:
    """The module under test, imported in the test body so a missing one fails the test and not the collection."""
    if str(DEV_IMPL_SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(DEV_IMPL_SCRIPTS_DIR))
    import wave_disk

    return wave_disk


def _dev_config() -> ModuleType:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    import dev_config

    return dev_config


def _lifecycle_runner() -> ModuleType:
    for path in (DEV_IMPL_SCRIPTS_DIR, RUNNER_SCRIPTS_DIR):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    import lifecycle_runner as runner_module

    return runner_module


def _pool_module() -> Any:
    for path in (DEV_IMPL_SCRIPTS_DIR, SCRIPTS_DIR):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    import manage_worker_pool

    return manage_worker_pool


def _worker_records() -> ModuleType:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    import _worker_records

    return _worker_records


def _child_env() -> dict[str, str]:
    env = dict(os.environ)
    for name in AMBIENT_VARS:
        env.pop(name, None)
    return env


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=_child_env(),
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    return res.stdout.rstrip("\n")


def _write_bytes(path: Path, length: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * length)


def _slot_dir(repo: Path, number: int) -> Path:
    return repo / ".worktrees" / f"{EPIC}-slot-{number}"


def _make_wave_repo(base: Path) -> tuple[Path, Path]:
    """A repo whose epic worktree holds the ignored folder `target` of 4000 bytes: 3000 in a subfolder, 1000 beside it."""
    repo = base / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "DTF Test User")
    _git(repo, "config", "user.email", "dtf@example.invalid")
    (repo / ".gitignore").write_text(
        ".worktrees/\n.devtool/state/\n.devtool/logs/\nbuild/\ntarget/\nnode_modules/\n",
        encoding="utf-8",
    )
    (repo / "README.md").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Initial commit")
    main_wt = repo / ".worktrees" / EPIC
    main_wt.parent.mkdir(parents=True, exist_ok=True)
    _git(repo, "worktree", "add", "-q", str(main_wt), "-b", f"epic/{EPIC}", "main")
    _write_bytes(main_wt / "target" / "debug" / "lib.bin", 3000)
    _write_bytes(main_wt / "target" / "deps.bin", 1000)
    return repo, main_wt


def _copy_cache(main_wt: Path, slot: Path) -> None:
    """An unchanged copy of `target`: same lengths and the same modification times."""
    shutil.copytree(main_wt / "target", slot / "target", copy_function=shutil.copy2)


def _make_slots(repo: Path, main_wt: Path) -> list[Path]:
    """Slot 1 holds an unchanged copy, slot 2 a copy with one more file of 1000 bytes, slot 3 no copy."""
    slots = [_slot_dir(repo, number) for number in (1, 2, 3)]
    for slot in slots:
        slot.mkdir(parents=True)
    _copy_cache(main_wt, slots[0])
    _copy_cache(main_wt, slots[1])
    _write_bytes(slots[1] / "target" / "extra.bin", 1000)
    return slots


def _disk_reader(monkeypatch: pytest.MonkeyPatch, free_bytes: int) -> None:
    """Replace `shutil.disk_usage`; no test fills a disk."""
    monkeypatch.setattr(
        shutil,
        "disk_usage",
        lambda _path: SimpleNamespace(
            total=free_bytes * 2, used=free_bytes, free=free_bytes
        ),
    )


def _ignore_host_disk(monkeypatch: pytest.MonkeyPatch) -> None:
    """Set both disk floors to `0`, which turns them off: the free space of the host decides nothing."""
    monkeypatch.setenv("D3NEXUS_DISK_MIN_GB", "0")
    monkeypatch.setenv("D3NEXUS_DISK_WARN_GB", "0")


@contextlib.contextmanager
def _unreadable(folder: Path) -> Iterator[None]:
    """Make `folder` unreadable for the block, as a folder of another user is."""
    if os.geteuid() == 0:
        pytest.skip("a folder cannot be made unreadable for root")
    folder.chmod(0o000)
    try:
        yield
    finally:
        folder.chmod(0o755)


def _claude_project(tmp_path: Path) -> Path:
    """A project whose personas all run on `claude`."""
    project = tmp_path / "project"
    (project / ".agents" / "config").mkdir(parents=True)
    (project / ".agents" / "config" / "personas.json").write_text(
        json.dumps({"schema_version": 1, "active_preset": "all-claude"}) + "\n",
        encoding="utf-8",
    )
    return project


def _jobs_file(tmp_path: Path, slots: list[Path]) -> Path:
    """A wave file with one job per slot folder, slot numbers from 1."""
    jobs = []
    for number, slot in enumerate(slots, start=1):
        prompt = tmp_path / f"prompt{number}.md"
        prompt.write_text("do the task\n", encoding="utf-8")
        jobs.append(
            {
                "slot": number,
                "task": TASKS[number - 1],
                "prompt_file": str(prompt),
                "cwd": str(slot),
                "log": str(tmp_path / f"slot{number}.log"),
            }
        )
    path = tmp_path / "wave.json"
    path.write_text(json.dumps(jobs), encoding="utf-8")
    return path


class _FakeProc:
    """Popen stand-in whose child has ended with a canned answer."""

    def __init__(self, stdout: str = '{"status": "ok"}', code: int = 0) -> None:
        self._stdout = stdout
        self.returncode = code

    def communicate(self) -> tuple[str, str]:
        return self._stdout, ""

    def poll(self) -> int:
        return self.returncode

    def terminate(self) -> None:
        return None


def _counting_spawn() -> tuple[list[list[str]], Callable[[Any], _FakeProc]]:
    spawned: list[list[str]] = []

    def spawn(argv: Any) -> _FakeProc:
        spawned.append(list(argv))
        return _FakeProc()

    return spawned, spawn


def _run_wave(
    project: Path,
    jobs_file: Path,
    real_home: Path,
    spawn: Callable[[Any], Any],
) -> int:
    return int(
        _dev_config().cmd_dispatch_wave(
            project,
            persona="programmer",
            mode="write",
            jobs_file=jobs_file,
            epic=EPIC,
            wave=1,
            real_home=real_home,
            spawn=spawn,
        )
    )


def _write_stub_cli(bin_dir: Path, name: str, body: str) -> None:
    """An executable script named `name`; it drains stdin first, as a real CLI reads its prompt."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    stub = bin_dir / name
    stub.write_text(
        f"#!{sys.executable}\nimport sys\nsys.stdin.read()\n{body}", encoding="utf-8"
    )
    stub.chmod(0o755)


def _pump(stream: Any, sink: queue.Queue[str | None]) -> threading.Thread:
    """Move the lines of `stream` to `sink` as they arrive; `None` marks the end."""

    def run() -> None:
        for line in stream:
            sink.put(line.rstrip("\n"))
        sink.put(None)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread


def _read_until(
    sink: queue.Queue[str | None], seen: list[str], prefix: str, seconds: float
) -> str | None:
    """Collect lines into `seen` until one starts with `prefix`; `None` when the stream ends or time runs out."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            line = sink.get(timeout=max(0.05, deadline - time.monotonic()))
        except queue.Empty:
            return None
        if line is None:
            return None
        seen.append(line)
        if line.startswith(prefix):
            return line
    return None


def test_dtf_hp_07_wave_reports_each_slot_at_the_moment_it_ends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[DTF-HP-07] A wave reports each slot at the moment it ends."""
    _ignore_host_disk(monkeypatch)
    project = _claude_project(tmp_path)
    slots = [tmp_path / f"{EPIC}-slot-{number}" for number in (1, 2)]
    for slot in slots:
        slot.mkdir()
    jobs_file = _jobs_file(tmp_path, slots)
    marker = tmp_path / "go.marker"
    bin_dir = tmp_path / "bin"
    _write_stub_cli(
        bin_dir,
        "claude",
        "import os, time\nfrom pathlib import Path\n"
        f"marker = Path({str(marker)!r})\n"
        "if os.getcwd().endswith('-slot-2'):\n"
        "    deadline = time.time() + 60\n"
        "    while not marker.exists() and time.time() < deadline:\n"
        "        time.sleep(0.05)\n"
        "print('Done.')\n",
    )
    env = _child_env()
    env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
    proc = subprocess.Popen(
        [
            sys.executable,
            str(DEV_CONFIG_SCRIPT),
            "--project-root",
            str(project),
            "dispatch-wave",
            "--persona",
            "programmer",
            "--mode",
            "write",
            "--jobs-file",
            str(jobs_file),
            "--epic",
            EPIC,
            "--wave",
            "1",
        ],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    err_lines: queue.Queue[str | None] = queue.Queue()
    out_chunks: list[str] = []
    assert proc.stdout is not None and proc.stderr is not None
    stdout_stream = proc.stdout
    threads = [
        _pump(proc.stderr, err_lines),
        threading.Thread(
            target=lambda: out_chunks.append(stdout_stream.read()), daemon=True
        ),
    ]
    threads[1].start()
    seen: list[str] = []
    try:
        first = _read_until(err_lines, seen, "[dispatch-wave] slot=1 ", 30)
        assert first is not None, f"no line for slot 1 while slot 2 waited: {seen}"
        assert proc.poll() is None, "the wave had ended before slot 2 was released"
        marker.write_text("go\n", encoding="utf-8")
        second = _read_until(err_lines, seen, "[dispatch-wave] slot=2 ", 60)
        assert second is not None, f"no line for slot 2: {seen}"
        assert proc.wait(timeout=60) == 0
    finally:
        marker.write_text("go\n", encoding="utf-8")
        if proc.poll() is None:
            os.kill(proc.pid, signal.SIGKILL)
            proc.wait(timeout=10)
        for thread in threads:
            thread.join(timeout=10)

    assert re.fullmatch(
        r"\[dispatch-wave\] slot=1 task=task_01_a exit=0 status=ok elapsed=\d+s log="
        + re.escape(str(tmp_path / "slot1.log")),
        first,
    ), first
    assert re.fullmatch(
        r"\[dispatch-wave\] slot=2 task=task_02_b exit=0 status=ok elapsed=\d+s log="
        + re.escape(str(tmp_path / "slot2.log")),
        second,
    ), second
    assert seen.index(first) < seen.index(second)
    report = json.loads("".join(out_chunks))
    assert [result["slot"] for result in report["results"]] == [1, 2]
    assert [result["exit_code"] for result in report["results"]] == [0, 0]


def test_dtf_ec_07_the_need_of_a_slot_is_the_cache_size_times_1_25_minus_what_the_slot_has_built(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """[DTF-EC-07] The need of a slot is the cache size times 1.25 minus what the slot has built."""
    wave_disk = _wave_disk()
    repo, main_wt = _make_wave_repo(tmp_path)
    slots = _make_slots(repo, main_wt)

    needs = [wave_disk.slot_need_bytes(slot) for slot in slots]
    checkout_need = wave_disk.slot_need_bytes(main_wt)

    assert needs == [5000, 4000, 5000]
    assert checkout_need == 0
    capsys.readouterr()
    assert (
        wave_disk.slot_need_bytes(slots[0], env={"D3NEXUS_DISK_SLOT_GB": "2"})
        == 2 * GIB
    )
    assert wave_disk.slot_need_bytes(slots[0], env={"D3NEXUS_DISK_SLOT_GB": "0"}) == 0
    assert capsys.readouterr().err == ""
    assert (
        wave_disk.slot_need_bytes(slots[0], env={"D3NEXUS_DISK_SLOT_GB": "many"})
        == 5000
    )
    warnings = capsys.readouterr().err.splitlines()
    assert len(warnings) == 1
    assert "D3NEXUS_DISK_SLOT_GB" in warnings[0]


def test_slot_need_counts_a_changed_time_and_follows_no_link(tmp_path: Path) -> None:
    """A file with the same length but another time counts as built; links and symlink mounts are not measured."""
    wave_disk = _wave_disk()
    repo, main_wt = _make_wave_repo(tmp_path)
    slots = _make_slots(repo, main_wt)
    outside = tmp_path / "outside.bin"
    _write_bytes(outside, 100_000)
    (main_wt / "target" / "linked.bin").symlink_to(outside)
    _write_bytes(main_wt / "node_modules" / "pkg" / "index.js", 50_000)
    assert wave_disk.slot_need_bytes(slots[2]) == 5000

    changed = slots[0] / "target" / "deps.bin"
    stat = changed.stat()
    os.utime(changed, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))

    assert wave_disk.slot_need_bytes(slots[0]) == 4000


def test_slot_need_is_zero_without_the_epic_worktree_and_for_a_tracked_folder(
    tmp_path: Path,
) -> None:
    """A folder that is not `<epic>-slot-<n>`, a slot without an epic worktree beside it, and a tracked cache folder need nothing."""
    wave_disk = _wave_disk()
    repo, main_wt = _make_wave_repo(tmp_path)
    lonely = tmp_path / "other-slot-1"
    lonely.mkdir()
    plain = tmp_path / "plain_folder"
    plain.mkdir()
    slot = _slot_dir(repo, 1)
    slot.mkdir()
    assert wave_disk.slot_need_bytes(slot) == 5000

    _git(main_wt, "add", "-f", "target")
    _git(main_wt, "commit", "-q", "-m", "Track the cache folder")

    assert wave_disk.slot_need_bytes(lonely) == 0
    assert wave_disk.slot_need_bytes(plain) == 0
    assert wave_disk.slot_need_bytes(slot) == 0


def test_slot_need_raises_for_a_folder_that_cannot_be_read(tmp_path: Path) -> None:
    """A cache folder that cannot be read is an `OSError`, so that the caller can fall back to the floor."""
    wave_disk = _wave_disk()
    repo, main_wt = _make_wave_repo(tmp_path)
    slot = _slot_dir(repo, 1)
    slot.mkdir()

    with _unreadable(main_wt / "target" / "debug"), pytest.raises(OSError):
        wave_disk.slot_need_bytes(slot)


def _pool_cli(
    main_wt: Path, command: str, *args: str
) -> subprocess.CompletedProcess[str]:
    env = _child_env()
    env["WORKSPACE_ROOT"] = str(main_wt)
    return subprocess.run(
        [
            sys.executable,
            "-B",
            str(POOL_SCRIPT),
            command,
            "--epic-dir",
            EPIC,
            "--epic-slug",
            EPIC,
            *args,
        ],
        cwd=main_wt,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


def _open_pool_slot(base: Path) -> tuple[Path, Path, Path]:
    """Return (repo, epic worktree, slot 1): one real slot, `working`, with a changed file that a reset would drop."""
    repo, main_wt = _make_wave_repo(base)
    assert _pool_cli(main_wt, "init", "--pool-size", "1").returncode == 0
    started = _pool_cli(main_wt, "sync", "--slot", "1", "--task", POOL_TASK)
    assert started.returncode == 0, started.stderr
    slot = _slot_dir(repo, 1)
    (slot / "README.md").write_text("changed by the worker\n", encoding="utf-8")
    return repo, main_wt, slot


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
    return proc.pid, started


def _record_orphan(wr: ModuleType, slot: Path) -> subprocess.Popen[bytes]:
    """Start a sleeper and write the record of a worker of `slot` whose supervisor is dead."""
    dead_pid, dead_started = _dead_supervisor(wr)
    sleeper = _spawn_sleeper()
    workers = wr.records_dir(None)
    workers.mkdir(parents=True, exist_ok=True)
    (workers / f"{sleeper.pid}.json").write_text(
        json.dumps(
            {
                "cwd": os.path.realpath(slot),
                "epic": EPIC,
                "pid": sleeper.pid,
                "slot": 1,
                "started": wr.process_start_time(sleeper.pid),
                "supervisor_pid": dead_pid,
                "supervisor_started": dead_started,
                "task": POOL_TASK,
            }
        ),
        encoding="utf-8",
    )
    return sleeper


def _slot_files(slot: Path) -> dict[str, str]:
    """The tracked-and-changed files of a slot by name and text, without git's own folder."""
    return {
        path.relative_to(slot).as_posix(): path.read_text(errors="replace")
        for path in sorted(slot.rglob("*"))
        if path.is_file()
        and ".git" not in path.relative_to(slot).parts
        and "target" not in path.relative_to(slot).parts
    }


def _heartbeat(repo: Path) -> bytes:
    return (repo / ".devtool" / "state" / f"{EPIC}.heartbeat.json").read_bytes()


def _saved_refs(repo: Path) -> list[str]:
    return [
        line
        for line in _git(
            repo, "for-each-ref", "--format=%(refname)", "refs/d3nexus/saved/"
        ).splitlines()
        if line
    ]


def _sync_in_process(main_wt: Path, monkeypatch: pytest.MonkeyPatch, *args: str) -> int:
    """Run `sync --slot 1` through `main` in this process, so a test can replace what the pool calls."""
    monkeypatch.chdir(main_wt)
    monkeypatch.setenv("WORKSPACE_ROOT", str(main_wt))
    return int(
        _pool_module().main(
            [
                "sync",
                "--epic-dir",
                EPIC,
                "--epic-slug",
                EPIC,
                "--slot",
                "1",
                "--task",
                POOL_TASK,
                *args,
            ]
        )
    )


def test_dtf_st_07_a_slot_reset_ends_an_orphan_first_and_refuses_a_slot_in_use(
    tmp_path: Path,
    real_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[DTF-ST-07] A slot reset ends an orphan first and refuses a slot in use."""
    _ignore_host_disk(monkeypatch)
    wr = _worker_records()
    repo, main_wt, slot = _open_pool_slot(tmp_path)
    runner_module = _lifecycle_runner()

    # Case 1: an orphan of the slot is ended by the reset, which then goes ahead.
    orphan = _record_orphan(wr, slot)
    try:
        first = _pool_cli(main_wt, "sync", "--slot", "1", "--task", POOL_TASK)
        assert first.returncode == 0, first.stderr
        assert f"ended orphan worker {orphan.pid}" in first.stderr
        assert orphan.wait(timeout=15) is not None
        assert list(wr.records_dir(real_home).glob("*.json")) == []
        assert (slot / "README.md").read_text(encoding="utf-8") == "base\n"
    finally:
        _end_process(orphan)

    # Case 2: a slot whose checkout lock is held is refused and left as it was.
    (slot / "README.md").write_text("changed by the worker\n", encoding="utf-8")
    files_before, beat_before = _slot_files(slot), _heartbeat(repo)
    refs_before = _saved_refs(repo)
    with wr.checkout_guard(slot, real_home=real_home):
        busy = _pool_cli(main_wt, "sync", "--slot", "1", "--task", POOL_TASK)
    assert busy.returncode == 1
    assert "SLOT_BUSY" in busy.stderr
    assert _slot_files(slot) == files_before
    assert _heartbeat(repo) == beat_before
    assert _saved_refs(repo) == refs_before

    # Case 3: an orphan that survives the end of its process tree refuses the slot.
    survivor = _record_orphan(wr, slot)
    try:
        import _process_safety

        with monkeypatch.context() as patch:
            patch.setattr(
                _process_safety,
                "terminate_process_tree",
                lambda pid, **_kw: _process_safety.TreeTerminationResult(
                    discovery_ok=True,
                    used_pgid_fallback=False,
                    surviving_pids=frozenset({pid}),
                ),
            )
            capsys.readouterr()
            rc = _sync_in_process(main_wt, patch, "--status", "working")
        err = capsys.readouterr().err
        assert rc == 1
        assert "SLOT_BUSY" in err
        assert str(survivor.pid) in err
        assert _slot_files(slot) == files_before
        assert _heartbeat(repo) == beat_before
        assert _saved_refs(repo) == refs_before
        assert survivor.poll() is None
    finally:
        _end_process(survivor)
        for record in wr.records_dir(real_home).glob("*.json"):
            record.unlink()

    # The start of the pool: a fresh orphan is ended before the slots are looked at.
    fresh = _record_orphan(wr, slot)
    try:
        runner = runner_module.LifecycleRunner(root=repo, epic_slug=EPIC)
        pool_mod = runner._load_pool_module()
        ok = runner._init_pool_slots(pool_mod, repo, main_wt, f"epic/{EPIC}", 1)
        assert ok is True
        assert fresh.wait(timeout=15) is not None
    finally:
        _end_process(fresh)


def test_init_pool_slots_records_slot_busy_and_returns_false(
    tmp_path: Path, real_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A slot whose lock is held stops the start of the pool: `SLOT_BUSY` goes to `last_error` and nothing is reset."""
    _ignore_host_disk(monkeypatch)
    wr = _worker_records()
    repo, main_wt, slot = _open_pool_slot(tmp_path)
    files_before, beat_before = _slot_files(slot), _heartbeat(repo)
    runner = _lifecycle_runner().LifecycleRunner(root=repo, epic_slug=EPIC)
    pool_mod = runner._load_pool_module()

    with wr.checkout_guard(slot, real_home=real_home):
        ok = runner._init_pool_slots(pool_mod, repo, main_wt, f"epic/{EPIC}", 1)

    assert ok is False
    assert "SLOT_BUSY" in (runner.state.last_error or "")
    assert _slot_files(slot) == files_before
    assert _heartbeat(repo) == beat_before


def test_a_call_that_does_not_reset_takes_no_lock(
    tmp_path: Path, real_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A heartbeat update without a reset touches no checkout, so a held lock does not refuse it."""
    _ignore_host_disk(monkeypatch)
    wr = _worker_records()
    _repo, main_wt, slot = _open_pool_slot(tmp_path)

    with wr.checkout_guard(slot, real_home=real_home):
        marked = _pool_cli(
            main_wt,
            "sync",
            "--slot",
            "1",
            "--task",
            POOL_TASK,
            "--status",
            "working",
            "--no-reset",
        )

    assert marked.returncode == 0, marked.stderr
    assert "SLOT_BUSY" not in marked.stderr


def _runner_halt_reason(runner: Any, repo: Path) -> tuple[str | None, str]:
    envelope = _lifecycle_runner()._state_envelope()
    decisions = envelope.read_json_safe(
        repo / ".devtool" / "state" / "pending_decision.json", {}
    ).get("decisions", {})
    return runner.state.halt_reason, str(decisions.get(EPIC, {}).get("reason", ""))


def test_dtf_ar_07_the_wave_command_and_the_runner_decide_with_the_same_function(
    tmp_path: Path,
    real_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[DTF-AR-07] The wave command and the runner decide with the same function."""
    wave_disk = _wave_disk()
    repo, main_wt = _make_wave_repo(tmp_path)
    slots = _make_slots(repo, main_wt)
    _disk_reader(monkeypatch, FLOOR + 4000)

    verdict = wave_disk.check_wave_disk([slots[0]])

    assert verdict.status == "BLOCK"
    assert verdict.message
    assert verdict.free_bytes == FLOOR + 4000

    spawned, spawn = _counting_spawn()
    project = _claude_project(tmp_path)
    capsys.readouterr()
    rc = _run_wave(project, _jobs_file(tmp_path, [slots[0]]), real_home, spawn)
    report = json.loads(capsys.readouterr().out)
    assert rc == 1
    assert report["reason"] == verdict.message
    assert report["status"] == "low_disk"
    assert spawned == []

    runner = _lifecycle_runner().LifecycleRunner(root=repo, epic_slug=EPIC)
    stopped = runner._check_disk_budget_stop(
        slots=[slots[0]], wave=1, context="before wave 1"
    )
    halt, reason = _runner_halt_reason(runner, repo)
    assert stopped is True
    assert halt == "LOW_DISK_SPACE"
    assert verdict.message in reason


def test_the_runner_goes_on_when_the_slots_fit_and_prints_a_warning_when_not_all_do(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """With slots the runner asks `check_wave_disk`: a fit goes on in silence, a partial fit prints the message."""
    wave_disk = _wave_disk()
    repo, main_wt = _make_wave_repo(tmp_path)
    slots = _make_slots(repo, main_wt)
    runner = _lifecycle_runner().LifecycleRunner(root=repo, epic_slug=EPIC)

    _disk_reader(monkeypatch, 20 * GIB)
    capsys.readouterr()
    assert runner._check_disk_budget_stop(slots=slots[:1], wave=1) is False
    assert capsys.readouterr().out == ""

    _disk_reader(monkeypatch, 15 * GIB)
    assert runner._check_disk_budget_stop(slots=slots[:1], wave=1) is False
    assert capsys.readouterr().out == ""

    _disk_reader(monkeypatch, FLOOR + 6000)
    verdict = wave_disk.check_wave_disk([slots[0], slots[2]])
    assert verdict.status == "WARN"
    assert runner._check_disk_budget_stop(slots=[slots[0], slots[2]], wave=1) is False
    assert verdict.message in capsys.readouterr().out
    assert runner.state.halt_reason is None


def test_dtf_fr_07_a_wave_that_cannot_fit_starts_nothing_one_that_fits_in_part_warns_and_an_unknown_size_falls_back_to_the_floor(
    tmp_path: Path,
    real_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[DTF-FR-07] A wave that cannot fit starts nothing, one that fits in part warns, and an unknown size falls back to the floor."""
    repo, main_wt = _make_wave_repo(tmp_path)
    slots = [_slot_dir(repo, number) for number in (1, 2)]
    for slot in slots:
        slot.mkdir(parents=True)
    project = _claude_project(tmp_path)
    jobs_file = _jobs_file(tmp_path, slots)

    # The floor plus 4000 bytes: one slot needs 5000, so nothing starts.
    _disk_reader(monkeypatch, FLOOR + 4000)
    spawned, spawn = _counting_spawn()
    capsys.readouterr()
    rc = _run_wave(project, jobs_file, real_home, spawn)
    captured = capsys.readouterr()
    refused = json.loads(captured.out)
    assert rc == 1
    assert spawned == []
    assert refused["status"] == "low_disk"
    assert refused["results"] == []
    assert "one slot needs" in refused["reason"]
    assert "D3NEXUS_DISK_SLOT_GB" in refused["reason"]

    # The floor plus 6000 bytes: each slot fits, both together do not.
    _disk_reader(monkeypatch, FLOOR + 6000)
    spawned, spawn = _counting_spawn()
    rc = _run_wave(project, jobs_file, real_home, spawn)
    captured = capsys.readouterr()
    assert rc == 0
    assert len(spawned) == 2
    assert len(json.loads(captured.out)["results"]) == 2
    partial = [
        line for line in captured.err.splitlines() if "not all slots fit" in line
    ]
    assert len(partial) == 1
    assert "could not be measured" not in captured.err

    # The floor plus one byte and a cache folder that cannot be measured: the floor decides.
    _disk_reader(monkeypatch, FLOOR + 1)
    spawned, spawn = _counting_spawn()
    with _unreadable(main_wt / "target" / "debug"):
        rc = _run_wave(project, jobs_file, real_home, spawn)
    captured = capsys.readouterr()
    assert rc == 0
    assert len(spawned) == 2
    unknown = [
        line for line in captured.err.splitlines() if "could not be measured" in line
    ]
    assert len(unknown) == 1
    assert "not all slots fit" not in captured.err


def test_a_wave_announces_a_child_that_could_not_start_and_one_without_a_status(
    tmp_path: Path,
    real_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The line of a child that did not start says `launch_failed`; a child whose answer has no status says `unknown`."""
    _disk_reader(monkeypatch, 20 * GIB)
    slots = [tmp_path / f"{EPIC}-slot-{number}" for number in (1, 2)]
    for slot in slots:
        slot.mkdir()
    project = _claude_project(tmp_path)
    jobs_file = _jobs_file(tmp_path, slots)

    def spawn(argv: Any) -> _FakeProc:
        if argv[argv.index("--slot") + 1] == "1":
            raise OSError("no such interpreter")
        return _FakeProc(stdout="not json", code=3)

    capsys.readouterr()
    rc = _run_wave(project, jobs_file, real_home, spawn)

    lines = [
        line
        for line in capsys.readouterr().err.splitlines()
        if line.startswith("[dispatch-wave]")
    ]
    assert rc == 1
    assert len(lines) == 2
    assert re.fullmatch(
        r"\[dispatch-wave\] slot=1 task=task_01_a exit=1 status=launch_failed elapsed=\d+s log=.*slot1\.log",
        lines[0],
    ), lines
    assert re.fullmatch(
        r"\[dispatch-wave\] slot=2 task=task_02_b exit=3 status=unknown elapsed=\d+s log=.*slot2\.log",
        lines[1],
    ), lines
