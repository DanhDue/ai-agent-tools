"""Task 02 of reviewer_isolation: a worktree that somebody uses is not removed.

Covers BDD Scenarios:
- RVI-HP-02: every kind of use of a worktree is found
- RVI-EC-02: only the exact path of a worktree matches
- RVI-EC-03: a caller is not taken for a user because it names the worktree
- RVI-ST-02: a process that starts after the listing protects its worktree
- RVI-ST-03: a merged worktree is removed only after a quiet period
- RVI-AR-02: the pool cleanup asks for the slot before it removes it
- RVI-FR-03: a worktree stays when the system gives no usable answer
"""

from __future__ import annotations

from collections.abc import Iterator
import contextlib
import importlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import time
from types import ModuleType
from typing import Any

import pytest

import rvi_support

SCRIPTS = rvi_support.KIT / "scripts"
GC_SCRIPT = SCRIPTS / "worktree_gc.py"
POOL_SCRIPT = (
    rvi_support.KIT
    / "skills"
    / "dev-implementation"
    / "resources"
    / "scripts"
    / "manage_worker_pool.py"
)
SLEEP = shutil.which("sleep") or "/bin/sleep"
SLOT_BRANCH = "epic/demo-slot-1"

# A Python process that keeps `_ASK_TIMEOUT_SECONDS` short, so that a slow `lsof` costs one second.
SHORT_LIMIT_GC = """
import sys
sys.path.insert(0, sys.argv[1])
import _worktree_usage
_worktree_usage._ASK_TIMEOUT_SECONDS = 1
import worktree_gc
sys.exit(worktree_gc.main(sys.argv[2:]))
"""
# A Python process that asks `in_use` about the worktree in `argv[2]` and prints its own number and the answer.
ASKER = """
import os
import sys
sys.path.insert(0, sys.argv[1])
import _worktree_usage
print(os.getpid(), _worktree_usage.in_use(sys.argv[2]))
"""
# A Python process that holds the write lock of the checkout in `argv[2]` until its input ends.
LOCK_HOLDER = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import _worker_records
with _worker_records.checkout_guard(Path(sys.argv[2]), real_home=None):
    print("held", flush=True)
    sys.stdin.read()
"""
KEEP_ALIVE = "import time; time.sleep(60)"


@pytest.fixture(autouse=True)
def _own_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`HOME` and `REAL_HOME` of every test lie under its `tmp_path`."""
    env = rvi_support.environment(tmp_path)
    monkeypatch.setenv("HOME", env["HOME"])
    monkeypatch.setenv("REAL_HOME", env["REAL_HOME"])


def _module(name: str) -> ModuleType:
    """Import a script module of the kit inside the test, so that a missing one fails the test and not the collection."""
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    return importlib.import_module(name)


def _environment(tmp_path: Path, **overrides: str) -> dict[str, str]:
    """The `rvi_support` environment with a lock and a worker folder of the test."""
    values = {
        "D3NEXUS_LOCK_DIR": str(tmp_path / "locks"),
        "D3NEXUS_WORKER_DIR": str(tmp_path / "workers"),
        **overrides,
    }
    return rvi_support.environment(tmp_path, **values)


def _sleeping(cwd: Path, **options: Any) -> contextlib.AbstractContextManager[Any]:
    """A `sleep` that works in `cwd` and is ended by its own process number."""
    return rvi_support.running([SLEEP, "60"], cwd, **options)


def _used(usage: ModuleType, folder: Path) -> str:
    """The answer of `in_use` for `folder`, once it names a process; `cannot check: ...` is no answer."""

    def names_a_process() -> str | None:
        answer: str | None = usage.in_use(folder)
        return (
            answer if answer is not None and answer.startswith("in use by ") else None
        )

    return str(rvi_support.until(names_a_process))


def _has_branch(repo: Path, branch: str) -> bool:
    done = subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "rev-parse",
            "--verify",
            "--quiet",
            f"refs/heads/{branch}",
        ],
        capture_output=True,
        check=False,
    )
    return done.returncode == 0


def _stand_ins(tmp_path: Path, log: Path, names: tuple[str, ...]) -> Path:
    """Stand-ins that write `<name> <arguments>` to `log` and then start the real program."""
    folder = tmp_path / "stand-ins"
    for name in names:
        real = shutil.which(name)
        assert real is not None, f"{name} is not on the PATH of the host"
        rvi_support.stub(
            folder,
            name,
            f'echo "{name} $*" >> {shlex.quote(str(log))}\nexec {shlex.quote(real)} "$@"',
        )
    return folder


def _calls_before_remove(log: Path) -> list[str]:
    """The two program names right before the last `git ... worktree remove` in `log`."""
    lines = log.read_text(encoding="utf-8").splitlines()
    index = max(i for i, line in enumerate(lines) if " worktree remove " in line)
    return [line.split()[0] for line in lines[index - 2 : index]]


def _rewrite_head_time(worktree: Path, seconds_ago: int) -> None:
    """Move the time of the last line of the log of HEAD of `worktree` to `seconds_ago` seconds before now."""
    git_dir = Path(rvi_support.git(worktree, "rev-parse", "--absolute-git-dir"))
    reflog = git_dir / "logs" / "HEAD"
    lines = reflog.read_text(encoding="utf-8").splitlines(keepends=True)
    stamp = str(int(time.time()) - seconds_ago)
    lines[-1] = re.sub(r"(>\s+)\d+(\s+[+-]\d{4})", rf"\g<1>{stamp}\g<2>", lines[-1])
    reflog.write_text("".join(lines), encoding="utf-8")


def _gc(
    repo: Path, env: dict[str, str], *flags: str, wrapper: bool = False
) -> dict[str, Any]:
    """Run `worktree-gc --json` on `repo` and return its report; `wrapper` keeps the limit of `lsof` at one second."""
    command = (
        [sys.executable, "-c", SHORT_LIMIT_GC, str(SCRIPTS)]
        if wrapper
        else [sys.executable, str(GC_SCRIPT)]
    )
    done = subprocess.run(
        [*command, "--repo-root", str(repo), "--json", *flags],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    report: dict[str, Any] = json.loads(done.stdout)
    return report


def test_rvi_hp_02_every_kind_of_use_of_a_worktree_is_found(tmp_path: Path) -> None:
    """[RVI-HP-02] [Tier C - Integration] every kind of use of a worktree is found"""
    compiler = shutil.which("cc") or pytest.skip(
        "cc is missing, so the compiled program of this scenario cannot be built"
    )
    usage = _module("_worktree_usage")
    repo = rvi_support.repository(tmp_path)
    worktree = rvi_support.worktree(repo)
    source = tmp_path / "rvijob.c"
    source.write_text(
        "#include <unistd.h>\nint main(void) {\n    sleep(60);\n    return 0;\n}\n",
        encoding="utf-8",
    )
    program = worktree / "rvijob"
    subprocess.run(
        [compiler, str(source), "-o", str(program)], check=True, capture_output=True
    )
    here = Path("/")

    # 1. a process that works in the worktree
    with _sleeping(worktree) as proc:
        assert _used(usage, worktree) == f"in use by {proc.pid} (sleep)"
    assert usage.in_use(worktree) is None

    # 2. a process that works in "/" and has "job.log" of the worktree open
    with (
        (worktree / "job.log").open("w", encoding="utf-8") as log,
        _sleeping(here, stdout=log) as proc,
    ):
        log.close()
        assert _used(usage, worktree) == f"in use by {proc.pid} (sleep)"
    assert usage.in_use(worktree) is None

    # 3. a program that was compiled into the worktree and works in "/"
    with rvi_support.running([program], here) as proc:
        assert _used(usage, worktree) == f"in use by {proc.pid} (rvijob)"
    assert usage.in_use(worktree) is None

    # 4. a process in "/" that only names the worktree and a secret in its arguments
    command = [sys.executable, "-c", KEEP_ALIVE, "hunter2", str(worktree)]
    with rvi_support.running(command, here) as proc:
        answer = _used(usage, worktree)
        assert re.fullmatch(rf"in use by {proc.pid} \([^()/]+\)", answer), answer
        assert "hunter2" not in answer and "/" not in answer
    assert usage.in_use(worktree) is None


def test_rvi_ec_02_only_the_exact_path_of_a_worktree_matches(tmp_path: Path) -> None:
    """[RVI-EC-02] [Tier C - Integration] only the exact path of a worktree matches"""
    usage = _module("_worktree_usage")
    repo = rvi_support.repository(tmp_path)
    names = ("epic", "epic-slot-1", "my job", "dự án")
    folders = {name: repo / ".worktrees" / name for name in names}
    for folder in folders.values():
        folder.mkdir(parents=True)
    link = tmp_path / "link"
    link.symlink_to(repo, target_is_directory=True)

    with contextlib.ExitStack() as stack:
        users = {
            "epic-slot-1": stack.enter_context(_sleeping(folders["epic-slot-1"])),
            "my job": stack.enter_context(_sleeping(link / ".worktrees" / "my job")),
            "dự án": stack.enter_context(_sleeping(folders["dự án"])),
        }
        rvi_support.until(lambda: all(usage.in_use(folders[name]) for name in users))
        snapshot = usage.take_snapshot()
        assert usage.in_use(folders["epic"], snapshot) is None
        for name, proc in users.items():
            assert (
                usage.in_use(folders[name], snapshot) == f"in use by {proc.pid} (sleep)"
            )
        # the same folder through the link of the repository
        through_link = link / ".worktrees" / "my job"
        assert (
            usage.in_use(through_link, snapshot)
            == f"in use by {users['my job'].pid} (sleep)"
        )

    # a process in the repository that names the folder as a relative path, and one that names another repository
    for argument, expected in (
        (".worktrees/epic", True),
        ("./.worktrees/epic", True),
        ("/elsewhere/.worktrees/epic", False),
        (".worktrees/epic-slot-1", False),
    ):
        with rvi_support.running(
            [sys.executable, "-c", KEEP_ALIVE, argument], repo
        ) as proc:
            answer = usage.in_use(folders["epic"])
            if expected:
                assert answer is not None and answer.startswith(
                    f"in use by {proc.pid} ("
                ), argument
            else:
                assert answer is None, argument


def test_rvi_ec_03_a_caller_is_not_taken_for_a_user_because_it_names_the_worktree(
    tmp_path: Path,
) -> None:
    """[RVI-EC-03] [Tier C - Integration] a caller is not taken for a user because it names the worktree"""
    repo = rvi_support.repository(tmp_path)
    worktree = rvi_support.worktree(repo)
    asker = tmp_path / "asker.py"
    asker.write_text(ASKER, encoding="utf-8")
    env = _environment(tmp_path)

    def ask(cwd: Path) -> tuple[int, str]:
        done = subprocess.run(
            [sys.executable, str(asker), str(SCRIPTS), str(worktree)],
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert done.returncode == 0, done.stderr
        pid, _, answer = done.stdout.strip().partition(" ")
        return int(pid), answer

    _, in_repository = ask(repo)
    assert in_repository == "None"
    pid, in_worktree = ask(worktree)
    assert in_worktree.startswith(f"in use by {pid} ("), in_worktree


def test_rvi_st_02_a_process_that_starts_after_the_listing_protects_its_worktree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[RVI-ST-02] [Tier C - Integration] a process that starts after the listing protects its worktree"""
    gc = _module("worktree_gc")
    repo = rvi_support.repository(tmp_path)
    first = rvi_support.worktree(repo, "one-slot-1", "epic/one-slot-1")
    second = rvi_support.worktree(repo, "two-slot-1", "epic/two-slot-1")
    entries = gc.classify_worktrees(repo, base_ref="main", quiet_hours=0)
    assert [(entry.name, entry.bucket) for entry in entries] == [
        ("one-slot-1", "MERGED_CLEAN"),
        ("two-slot-1", "MERGED_CLEAN"),
    ]
    log = tmp_path / "calls.log"
    stand_ins = _stand_ins(tmp_path, log, ("lsof", "ps", "git"))
    monkeypatch.setenv("PATH", f"{stand_ins}{os.pathsep}{os.environ['PATH']}")

    with _sleeping(first):
        gc.apply_removals(repo, entries, dry_run=False, base_ref="main")

    assert first.is_dir() and _has_branch(repo, "epic/one-slot-1")
    assert entries[0].actions == ["skipped:changed_since_classification"]
    assert not second.exists() and not _has_branch(repo, "epic/two-slot-1")
    assert _calls_before_remove(log) == ["lsof", "ps"]


def test_rvi_st_03_a_merged_worktree_is_removed_only_after_a_quiet_period(
    tmp_path: Path,
) -> None:
    """[RVI-ST-03] [Tier C - Integration] a merged worktree is removed only after a quiet period"""
    env = _environment(tmp_path)
    cases = (
        ("young", 3600, ()),
        ("old", 7 * 3600, ()),
        ("young-quiet-off", 3600, ("--quiet-hours", "0")),
    )
    reports: dict[str, Any] = {}
    worktrees: dict[str, Path] = {}
    for name, seconds_ago, flags in cases:
        repo = rvi_support.repository(tmp_path / name)
        worktrees[name] = rvi_support.worktree(repo, "demo-slot-1", SLOT_BRANCH)
        _rewrite_head_time(worktrees[name], seconds_ago)
        reports[name] = _gc(repo, env, "--apply", *flags)["repos"][0]["entries"][0]

    assert reports["young"]["bucket"] == "IN_USE_PROTECTED"
    assert reports["young"]["reason"] == "HEAD moved 60 min ago"
    assert worktrees["young"].is_dir()
    for name in ("old", "young-quiet-off"):
        assert "removed" in reports[name]["actions"], name
        assert not worktrees[name].exists(), name


def test_rvi_ar_02_the_pool_cleanup_asks_for_the_slot_before_it_removes_it(
    tmp_path: Path,
) -> None:
    """[RVI-AR-02] [Tier C - Integration] the pool cleanup asks for the slot before it removes it"""
    in_use = f"Preserved slot(s) in use: {SLOT_BRANCH}: "

    def build(name: str) -> tuple[Path, Path, Path, dict[str, str]]:
        """A repository with a merged, clean slot, a log of the calls and the environment of the cleanup."""
        case = tmp_path / name
        repo = rvi_support.repository(case)
        slot = rvi_support.worktree(repo, "demo-slot-1", SLOT_BRANCH)
        log = case / "calls.log"
        stand_ins = _stand_ins(case, log, ("lsof", "ps", "git"))
        env = _environment(case, PATH=f"{stand_ins}{os.pathsep}{os.environ['PATH']}")
        return repo, slot, log, env

    def cleanup(
        repo: Path, env: dict[str, str], *flags: str
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(POOL_SCRIPT),
                "cleanup",
                "--epic-dir",
                "demo",
                "--epic-slug",
                "demo",
                "--pool-size",
                "1",
                "--base",
                "main",
                *flags,
            ],
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

    # 1. the write lock of the slot is held by another process
    repo, slot, _, env = build("locked")
    holder = [sys.executable, "-c", LOCK_HOLDER, str(SCRIPTS), str(slot)]
    with rvi_support.running(
        holder,
        tmp_path,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as lock_holder:
        assert (
            lock_holder.stdout is not None
            and lock_holder.stdout.readline().strip() == "held"
        )
        done = cleanup(repo, env)
        if lock_holder.stdin is not None:
            lock_holder.stdin.close()
    assert done.returncode != 0, done.stderr
    assert in_use + "another write-mode dispatch holds this checkout" in done.stderr
    assert slot.is_dir() and _has_branch(repo, SLOT_BRANCH)

    # 2. and 3. a process works in the slot, without and with "--discard-unmerged"
    for name, flags in (("used", ()), ("used-discard", ("--discard-unmerged",))):
        repo, slot, _, env = build(name)
        with _sleeping(slot) as proc:
            done = cleanup(repo, env, *flags)
        assert done.returncode != 0, done.stderr
        assert in_use + f"in use by {proc.pid} (sleep)" in done.stderr, name
        assert slot.is_dir() and _has_branch(repo, SLOT_BRANCH), name

    # 4. nobody uses the slot
    repo, slot, log, env = build("free")
    done = cleanup(repo, env)
    assert done.returncode == 0, done.stderr
    assert "Preserved slot(s) in use" not in done.stderr
    assert not slot.exists() and not _has_branch(repo, SLOT_BRANCH)
    assert _calls_before_remove(log) == ["lsof", "ps"]


def test_rvi_fr_03_a_worktree_stays_when_the_system_gives_no_usable_answer(
    tmp_path: Path,
) -> None:
    """[RVI-FR-03] [Tier C - Integration] a worktree stays when the system gives no usable answer"""
    no_process = "printf 'p1\\ncinit\\nfcwd\\nn/\\n'"
    cases = (
        # name, stub of lsof, stub of ps, the cause that the reason names, the tool whose stub counts
        ("no-process", no_process, None, "lsof does not list this process", "lsof"),
        ("no-output", "exit 1", None, "lsof exit 1", "lsof"),
        ("list-and-fail", f"{no_process}\nexit 1", None, "lsof exit 1", "lsof"),
        ("slow", "exec sleep 5", None, "lsof gave no answer in 1 s", "lsof"),
        ("no-lsof", None, None, "lsof not found", None),
        ("ps-fails", None, "exit 1", "ps exit 1", "ps"),
    )
    for name, lsof_body, ps_body, cause, counted in cases:
        case = tmp_path / name
        repo = rvi_support.repository(case)
        worktree = rvi_support.worktree(repo, "demo-slot-1", SLOT_BRANCH)
        counts = {tool: case / f"{tool}.count" for tool in ("lsof", "ps")}
        stand_ins = case / "stand-ins"
        for tool, body in (("lsof", lsof_body), ("ps", ps_body)):
            if body is not None:
                rvi_support.stub(
                    stand_ins,
                    tool,
                    f"echo x >> {shlex.quote(str(counts[tool]))}\n{body}",
                )
        if lsof_body is None and ps_body is None:
            # a PATH that holds git and ps but no lsof
            stand_ins.mkdir(parents=True, exist_ok=True)
            for tool in ("git", "ps"):
                (stand_ins / tool).symlink_to(shutil.which(tool) or tool)
            path = str(stand_ins)
        else:
            path = f"{stand_ins}{os.pathsep}{os.environ['PATH']}"
        env = _environment(case, PATH=path)

        # Only the slow stand-in needs the short limit; a real `lsof` may take longer than one second.
        report = _gc(
            repo, env, "--apply", "--quiet-hours", "0", wrapper=(name == "slow")
        )
        entry = report["repos"][0]["entries"][0]

        assert worktree.is_dir(), name
        assert entry["bucket"] == "IN_USE_PROTECTED", name
        assert entry["reason"] == f"cannot check: {cause}", name
        if counted is not None:
            assert len(counts[counted].read_text(encoding="utf-8").splitlines()) == 2, (
                name
            )


def test_a_cache_stays_while_its_worktree_is_in_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The caches of a used worktree stay, also when the use starts after the listing; this test carries no scenario id."""
    gc = _module("worktree_gc")
    usage = _module("_worktree_usage")
    repo = rvi_support.repository(tmp_path)
    worktree = rvi_support.worktree(repo, "demo-slot-1", SLOT_BRANCH)
    (worktree / "src" / "extra.py").write_text("VALUE = 2\n", encoding="utf-8")
    rvi_support.git(worktree, "add", "-A")
    rvi_support.git(worktree, "commit", "-q", "-m", "unmerged work")
    # `target` is untracked and ignored, so the worktree stays clean.
    with (repo / ".git" / "info" / "exclude").open("a", encoding="utf-8") as exclude:
        exclude.write("target/\n")
    artifact = worktree / "target" / "debug" / "artifact.o"

    def build_cache() -> None:
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_bytes(b"artifact")

    def listed() -> Any:
        entry = gc.classify_worktrees(repo, base_ref="main", quiet_hours=0)[0]
        assert entry.bucket == "INACTIVE_UNMERGED", entry.bucket
        return entry

    @contextlib.contextmanager
    def use_starts_after_the_lock_check() -> Iterator[None]:
        """A process starts to work in the worktree right after the check for the writer lock."""
        real_probe = gc._worktree_storage.probe_active_writer_lock
        started: list[subprocess.Popen[Any]] = []
        with contextlib.ExitStack() as stack, monkeypatch.context() as patch:

            def probe_then_start(target: Path) -> bool:
                busy: bool = real_probe(target)
                if not started:
                    started.append(stack.enter_context(_sleeping(worktree)))
                    rvi_support.until(lambda: usage.in_use(worktree))
                return busy

            patch.setattr(
                gc._worktree_storage, "probe_active_writer_lock", probe_then_start
            )
            yield

    # 1. a process works in the worktree before the command runs
    build_cache()
    with _sleeping(worktree):
        rvi_support.until(lambda: usage.in_use(worktree))
        report = _gc(
            repo,
            _environment(tmp_path),
            "--apply",
            "--quiet-hours",
            "0",
            "--prune-caches",
            "--prune-cache-dir",
            "target",
        )["repos"][0]
    assert report["entries"][0]["bucket"] == "IN_USE_PROTECTED"
    assert artifact.is_file()

    # 2. a process starts after the listing, between the check for the lock and the removal
    entry = listed()
    with use_starts_after_the_lock_check():
        gc.prune_caches(repo, entry, dry_run=False, base_ref="main")
    assert entry.actions == ["skipped:in_use:target"]
    assert artifact.is_file()

    with use_starts_after_the_lock_check():
        named = gc.prune_named_cache_dirs(
            repo, [listed()], ["target"], dry_run=False, base_ref="main"
        )
    assert named == ["skipped:in_use:demo-slot-1:target"]
    assert artifact.is_file()

    # 3. nobody uses the worktree any more
    named = gc.prune_named_cache_dirs(
        repo, [listed()], ["target"], dry_run=False, base_ref="main"
    )
    assert named == ["pruned:demo-slot-1:target"]
    assert not (worktree / "target").exists()


def _commit_unmerged(worktree: Path) -> None:
    """Give `worktree` one commit that `main` lacks, so that it is `INACTIVE_UNMERGED`."""
    (worktree / "src" / "extra.py").write_text("VALUE = 2\n", encoding="utf-8")
    rvi_support.git(worktree, "add", "-A")
    rvi_support.git(worktree, "commit", "-q", "-m", "unmerged work")


def _ignore_target(repo: Path) -> None:
    """`target` is untracked and ignored, so a worktree with it stays clean."""
    with (repo / ".git" / "info" / "exclude").open("a", encoding="utf-8") as exclude:
        exclude.write("target/\n")


def _build_cache(worktree: Path) -> Path:
    artifact = worktree / "target" / "debug" / "artifact.o"
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_bytes(b"artifact")
    return artifact


def test_a_worktree_called_repo_root_is_asked_about_its_users(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the checkout of the repository is exempt from the question about users, not a folder with its label; this test carries no scenario id."""
    gc = _module("worktree_gc")
    usage = _module("_worktree_usage")
    repo = rvi_support.repository(tmp_path)
    worktree = rvi_support.worktree(repo, "repo_root", "epic/repo_root")
    _commit_unmerged(worktree)
    _ignore_target(repo)
    artifact = _build_cache(worktree)
    entries = gc.classify_worktrees(repo, base_ref="main", quiet_hours=0)
    assert [(e.name, e.bucket) for e in entries] == [("repo_root", "INACTIVE_UNMERGED")]
    real_probe = gc._worktree_storage.probe_active_writer_lock
    started: list[subprocess.Popen[Any]] = []

    with contextlib.ExitStack() as stack:

        def probe_then_start(target: Path) -> bool:
            """A process starts to work in the worktree right after the check for the writer lock."""
            busy: bool = real_probe(target)
            if not started:
                started.append(stack.enter_context(_sleeping(worktree)))
                _used(usage, worktree)
            return busy

        monkeypatch.setattr(
            gc._worktree_storage, "probe_active_writer_lock", probe_then_start
        )
        named = gc.prune_named_cache_dirs(
            repo, entries, ["target"], dry_run=False, base_ref="main"
        )

    assert named == ["skipped:in_use:repo_root:target"]
    assert artifact.is_file()


def _pool_module() -> ModuleType:
    """The worker pool script as a module; a missing one fails the test and not the collection."""
    sys.path.insert(0, str(POOL_SCRIPT.parent))
    try:
        return importlib.import_module("manage_worker_pool")
    finally:
        sys.path.remove(str(POOL_SCRIPT.parent))


def test_a_slot_that_appears_after_the_lock_decision_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cleanup removes no slot whose write lock it did not take; this test carries no scenario id."""
    pool = _pool_module()
    monkeypatch.setenv("D3NEXUS_LOCK_DIR", str(tmp_path / "locks"))
    monkeypatch.setenv("D3NEXUS_WORKER_DIR", str(tmp_path / "workers"))
    repo = rvi_support.repository(tmp_path)
    slot = rvi_support.worktree(repo, "demo-slot-1", SLOT_BRANCH)
    rvi_support.git(repo, "worktree", "remove", str(slot))
    assert _has_branch(repo, SLOT_BRANCH) and not slot.exists()
    real_lock = pool._pool_state_lock
    created: list[bool] = []

    @contextlib.contextmanager
    def lock_after_the_slot_appears(repo_root: Path) -> Iterator[None]:
        """The folder of the slot is created after the check for the write lock and before the state lock."""
        if not created:
            created.append(True)
            rvi_support.git(repo, "worktree", "add", "-q", str(slot), SLOT_BRANCH)
        with real_lock(repo_root):
            yield

    monkeypatch.setattr(pool, "_pool_state_lock", lock_after_the_slot_appears)
    report = pool.cleanup_slots_report(repo, "demo", "demo", 1, base_ref="main")

    assert slot.is_dir() and _has_branch(repo, SLOT_BRANCH)
    assert report["ok"] is False and report["removed"] == []
    assert len(report["preserved_in_use"]) == 1
    assert report["preserved_in_use"][0].startswith(f"{SLOT_BRANCH}: ")


def test_a_ghost_folder_that_a_program_uses_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A ghost folder is removed only when nobody uses it, and without a question it is removed as before; this test carries no scenario id."""
    pool = _pool_module()
    storage = _module("_worktree_storage")
    usage = _module("_worktree_usage")
    monkeypatch.setenv("D3NEXUS_LOCK_DIR", str(tmp_path / "locks"))
    monkeypatch.setenv("D3NEXUS_WORKER_DIR", str(tmp_path / "workers"))
    repo = rvi_support.repository(tmp_path)
    ghost = repo / ".worktrees" / "ghost"
    (ghost / "target" / "debug").mkdir(parents=True)
    (ghost / "target" / "debug" / "artifact.o").write_bytes(b"artifact")

    # 1. a process works in the ghost folder: the cleanup of the pool keeps it, and the question reaches the sweep
    with _sleeping(ghost):
        _used(usage, ghost)
        report = pool.cleanup_slots_report(repo, "demo", "demo", 1, base_ref="main")
        assert report["ghosts_removed"] == []
        assert storage.sweep_ghost_worktrees(repo, keep=usage.in_use) == []
    assert ghost.is_dir()

    # 2. a question that keeps the folder, and one that does not
    assert storage.sweep_ghost_worktrees(repo, keep=lambda folder: "yes") == []
    assert ghost.is_dir()
    assert storage.sweep_ghost_worktrees(repo, keep=lambda folder: None) == ["ghost"]
    assert not ghost.exists()

    # 3. nobody asks: the folder is removed as before
    (ghost / "target").mkdir(parents=True)
    (ghost / "target" / "artifact.o").write_bytes(b"artifact")
    assert storage.sweep_ghost_worktrees(repo) == ["ghost"]
