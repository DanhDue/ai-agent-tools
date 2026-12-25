"""Who uses a git worktree: open files and command lines from `lsof` and `ps`, and the time of the last HEAD move.

A command that removes a worktree of somebody else asks `in_use` first and keeps the worktree when the
answer is not `None`. The module uses the standard library only and has no command line.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import subprocess
import time

QUIET_HOURS = 6.0
_ASK_TIMEOUT_SECONDS = 10

# A path ends where the next characters cannot continue its last name.
_PATH_END = r"(?![\w\-]|\.\w)"
_ESCAPED_BYTES = re.compile(r"(?:\\x[0-9a-fA-F]{2})+")
_PS_LINE = re.compile(r"^\s*(\d+)\s+(\d+)\s*(.*)$")
_REFLOG_TIME = re.compile(r"\s(\d+)\s[+-]\d{4}$")


@dataclass
class _Process:
    pid: int
    name: str = ""
    parent: int = 0
    cwd: str = ""
    command: str = ""
    paths: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class Snapshot:
    """What `lsof` and `ps` said about all processes; a `problem` means that the answer is not usable."""

    processes: dict[int, _Process]
    problem: str = ""

    def user_of(self, worktree: Path | str) -> str | None:
        """`<pid> (<program>)` of the user of `worktree` with the lowest process number, or `None`."""
        forms = _forms(worktree)
        prefixes = tuple(forms)
        absolute = re.compile(
            "(?:" + "|".join(re.escape(form) for form in forms) + ")" + _PATH_END
        )
        relative = _relative_pattern(worktree)
        repositories = _repositories(worktree)
        callers = self._callers()
        for pid in sorted(self.processes):
            proc = self.processes[pid]
            if _in_files(proc, prefixes, absolute) or (
                pid not in callers
                and _in_command(proc, absolute, relative, repositories)
            ):
                return f"{pid} ({proc.name or 'unknown'})"
        return None

    def _callers(self) -> set[int]:
        """The asking process and its parents; their command lines name the worktree on purpose."""
        callers: set[int] = set()
        pid = os.getpid()
        while pid > 0 and pid not in callers:
            callers.add(pid)
            proc = self.processes.get(pid)
            pid = proc.parent if proc is not None else 0
        return callers


def _forms(path: Path | str) -> tuple[str, ...]:
    """The absolute path as given and the real path; macOS writes `/private/var` for `/var`."""
    given = os.path.abspath(path)
    return tuple(dict.fromkeys((given, os.path.realpath(path))))


def _repositories(worktree: Path | str) -> tuple[str, ...]:
    """The folders of the repository of `.worktrees/<name>` with a closing `/`, as given and real; empty for another place."""
    given = Path(os.path.abspath(worktree))
    if given.parent.name != ".worktrees":
        return ()
    repository = given.parent.parent
    return tuple(
        dict.fromkeys(
            (
                str(repository).rstrip("/") + "/",
                os.path.realpath(repository).rstrip("/") + "/",
            )
        )
    )


def _relative_pattern(worktree: Path | str) -> re.Pattern[str] | None:
    """`.worktrees/<name>` or `./.worktrees/<name>` as a relative path inside a command line."""
    given = Path(os.path.abspath(worktree))
    if given.parent.name != ".worktrees":
        return None
    return re.compile(
        r"(?<![\w\-./])(?:\./)?\.worktrees/" + re.escape(given.name) + _PATH_END
    )


def _in_files(
    proc: _Process, prefixes: tuple[str, ...], absolute: re.Pattern[str]
) -> bool:
    """An open file, the working folder or the program of `proc` lies in the worktree."""
    return any(
        path.startswith(prefixes) and absolute.match(path) is not None
        for path in (proc.cwd, *proc.paths)
    )


def _in_command(
    proc: _Process,
    absolute: re.Pattern[str],
    relative: re.Pattern[str] | None,
    repositories: tuple[str, ...],
) -> bool:
    """The command line of `proc` names the worktree by its absolute path, or relative to the repository."""
    if absolute.search(proc.command) is not None:
        return True
    return (
        relative is not None
        and (proc.cwd + "/").startswith(repositories)
        and relative.search(proc.command) is not None
    )


def _decode(text: str) -> str:
    """Decode the `\\xNN` bytes that `lsof` writes for characters that it does not print."""
    if "\\x" not in text:
        return text
    return _ESCAPED_BYTES.sub(
        lambda found: bytes.fromhex(found.group().replace("\\x", "")).decode(
            "utf-8", "replace"
        ),
        text,
    )


def _run(argv: list[str]) -> tuple[str, str]:
    """Run `argv` and return `(output, problem)`; the problem is empty when the output is usable."""
    tool = argv[0]
    try:
        done = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            env={**os.environ, "LC_ALL": "en_US.UTF-8"},
            timeout=_ASK_TIMEOUT_SECONDS,
            check=False,
        )
    except FileNotFoundError:
        return "", f"{tool} not found"
    except subprocess.TimeoutExpired:
        return "", f"{tool} gave no answer in {_ASK_TIMEOUT_SECONDS} s"
    except OSError as exc:
        return "", f"{tool}: {exc.strerror or exc}"
    if done.returncode != 0:
        return "", f"{tool} exit {done.returncode}"
    return done.stdout.decode("utf-8", "replace"), ""


def _parse_lsof(text: str) -> dict[int, _Process]:
    """Read the `-F pcfn` output: a `p` line starts a process, `c` names it, `f` and `n` give a file and its name."""
    processes: dict[int, _Process] = {}
    current: _Process | None = None
    descriptor = ""
    for line in text.split("\n"):
        tag, value = line[:1], line[1:]
        if tag == "p":
            current = (
                processes.setdefault(int(value), _Process(int(value)))
                if value.isdecimal()
                else None
            )
        elif current is None:
            continue
        elif tag == "c":
            current.name = _decode(value)
        elif tag == "f":
            descriptor = value
        elif tag == "n":
            current.paths.update((value, _decode(value)))
            if descriptor == "cwd":
                current.cwd = _decode(value)
    return processes


def _add_commands(processes: dict[int, _Process], text: str) -> set[int]:
    """Add parent and command line of every line of `ps` to `processes`; return the processes that `ps` listed."""
    listed: set[int] = set()
    for line in text.split("\n"):
        found = _PS_LINE.match(line)
        if found is None:
            continue
        pid = int(found.group(1))
        listed.add(pid)
        proc = processes.setdefault(pid, _Process(pid))
        proc.parent = int(found.group(2))
        proc.command = found.group(3)
        if not proc.name and proc.command:
            proc.name = Path(proc.command.split(None, 1)[0]).name
    return listed


def _ask() -> Snapshot:
    """One round of the question: `lsof` for the open files, then `ps` for the command lines."""
    me = os.getpid()
    output, problem = _run(["lsof", "-w", "-n", "-P", "-F", "pcfn"])
    if problem:
        return Snapshot({}, problem)
    processes = _parse_lsof(output)
    if me not in processes:
        return Snapshot({}, "lsof does not list this process")
    output, problem = _run(["ps", "-axww", "-o", "pid=,ppid=,command="])
    if problem:
        return Snapshot({}, problem)
    if me not in _add_commands(processes, output):
        return Snapshot({}, "ps does not list this process")
    return Snapshot(processes)


def take_snapshot() -> Snapshot:
    """Ask the system about all processes; after a problem the whole question is asked once more."""
    snapshot = _ask()
    return _ask() if snapshot.problem else snapshot


def in_use(worktree: Path | str, snapshot: Snapshot | None = None) -> str | None:
    """`cannot check: <problem>`, `in use by <pid> (<program>)` or `None` when nobody uses `worktree`."""
    current = snapshot if snapshot is not None else take_snapshot()
    if current.problem:
        return f"cannot check: {current.problem}"
    user = current.user_of(worktree)
    return None if user is None else f"in use by {user}"


def last_move(worktree: Path | str) -> float | None:
    """The time of the last line of the log of HEAD of `worktree`, in seconds since the epoch."""
    try:
        done = subprocess.run(
            ["git", "-C", str(worktree), "rev-parse", "--absolute-git-dir"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if done.returncode != 0 or not done.stdout.strip():
            return None
        reflog = Path(done.stdout.strip()) / "logs" / "HEAD"
        lines = reflog.read_text(encoding="utf-8", errors="replace").splitlines()
    except (OSError, subprocess.TimeoutExpired):
        return None
    last = next((line for line in reversed(lines) if line.strip()), None)
    found = _REFLOG_TIME.search(last.split("\t", 1)[0]) if last else None
    return float(found.group(1)) if found else None


def recent_activity(
    worktree: Path | str, quiet_hours: float, *, now: float | None = None
) -> str | None:
    """`HEAD moved <n> min ago` when HEAD moved less than `quiet_hours` ago, else `None`."""
    if quiet_hours <= 0:
        return None
    moved = last_move(worktree)
    if moved is None:
        return None
    age = (time.time() if now is None else now) - moved
    if age >= quiet_hours * 3600:
        return None
    return f"HEAD moved {max(0, int(age // 60))} min ago"
