"""Shared support for the reviewer isolation tests: hermetic environments, temporary repositories and stand-in programs.

Everything is built inside the `tmp_path` of the calling test. The module uses the standard
library and `pytest`, and it holds no test.
"""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

KIT = Path(__file__).resolve().parents[1]

# Process variables that a script under test must not inherit from the host session.
_HOST_VARIABLES = ("AGY_PROFILE", "CLAUDECODE", "CLAUDE_CODE_TMPDIR")
_GIT_CONFIG = (
    "[user]\n"
    "\tname = Rvi Test\n"
    "\temail = rvi@example.invalid\n"
    "[commit]\n"
    "\tgpgsign = false\n"
    "[tag]\n"
    "\tgpgsign = false\n"
    "[init]\n"
    "\tdefaultBranch = main\n"
)
_GIT_IDENTITY = (
    "-c",
    "user.name=Rvi Test",
    "-c",
    "user.email=rvi@example.invalid",
    "-c",
    "commit.gpgsign=false",
    "-c",
    "init.defaultBranch=main",
)
_GITIGNORE = (
    ".worktrees/\n"
    "secureFiles/\n"
    ".devtool/state/\n"
    ".devtool/logs/\n"
    ".devtool/assistant_state.md\n"
    ".devtool/.memory.lock\n"
)


def environment(tmp_path: Path, **overrides: str) -> dict[str, str]:
    """The process environment for a script run: a temporary home with a git identity, no git pointers, no host session.

    `HOME` and `REAL_HOME` both name `tmp_path/home`. A name in `overrides` replaces the value that it has here.
    """
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    (home / ".gitconfig").write_text(_GIT_CONFIG, encoding="utf-8")
    merged = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith("GIT_") and name not in _HOST_VARIABLES
    }
    merged.update({"HOME": str(home), "REAL_HOME": str(home)})
    merged.update(overrides)
    return merged


def git(folder: Path, *args: str) -> str:
    """Run `git <args>` in `folder` with a fixed identity and return its output; a failure raises."""
    env = {
        name: value for name, value in os.environ.items() if not name.startswith("GIT_")
    }
    proc = subprocess.run(
        ["git", *_GIT_IDENTITY, *args],
        cwd=folder,
        capture_output=True,
        text=True,
        check=True,
        env=env,
    )
    return proc.stdout.strip()


def repository(tmp_path: Path) -> Path:
    """A temporary git repository `tmp_path/repo` on the branch `main` with `src/app.py` and the usual ignore rules."""
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repo / ".gitignore").write_text(_GITIGNORE, encoding="utf-8")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "seed")
    return repo


def worktree(repo: Path, name: str = "demo", branch: str = "epic/demo") -> Path:
    """The linked worktree `.worktrees/<name>` of `repo` on the new branch `branch`."""
    path = repo / ".worktrees" / name
    git(repo, "worktree", "add", "-q", "-b", branch, str(path))
    return path


@contextlib.contextmanager
def running(
    command: Sequence[str | os.PathLike[str]], cwd: Path, **options: Any
) -> Iterator[subprocess.Popen[Any]]:
    """Start `command` in `cwd`, yield the process and end it by its own process number, also after a failure."""
    proc = subprocess.Popen(command, cwd=cwd, **options)
    try:
        yield proc
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def until(condition: Callable[[], Any], seconds: float = 10) -> Any:
    """Poll `condition` until it gives a true value, return that value, and fail the test when `seconds` are over."""
    deadline = time.monotonic() + seconds
    while True:
        value = condition()
        if value:
            return value
        if time.monotonic() >= deadline:
            pytest.fail(f"the condition did not hold within {seconds} seconds")
        time.sleep(0.05)


def stub(folder: Path, name: str, body: str) -> Path:
    """Write the executable shell script `folder/name` that runs `body`, and return its path."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def stub_cli(folder: Path, name: str, body: str) -> Path:
    """Write the stand-in CLI `folder/name`: it reads its input to the end, then runs `body`.

    A terminal is not read, so a stub that is started by hand does not wait. A test that starts it
    gives `stdin` a file or a pipe.
    """
    return stub(folder, name, f"[ -t 0 ] || cat >/dev/null\n{body}")


def _sandbox_missing_reason() -> str:
    """Why `sandbox-exec` cannot start here, or an empty string when it can (one trial start)."""
    if sys.platform != "darwin":
        return "not macOS"
    trial = [
        "/usr/bin/sandbox-exec",
        "-p",
        "(version 1)(allow default)",
        "/usr/bin/true",
    ]
    try:
        done = subprocess.run(trial, capture_output=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return "the test itself runs in a sandbox"
    return "" if done.returncode == 0 else "the test itself runs in a sandbox"


_SANDBOX_MISSING = _sandbox_missing_reason()
needs_sandbox = pytest.mark.skipif(bool(_SANDBOX_MISSING), reason=_SANDBOX_MISSING)
