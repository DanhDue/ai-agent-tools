"""Shared support for the reviewer isolation tests: hermetic environments, temporary repositories and stand-in programs.

Everything is built inside the `tmp_path` of the calling test. The module uses the standard
library and `pytest`, and it holds no test.
"""

from __future__ import annotations

import contextlib
import importlib
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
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
    "tag.gpgsign=false",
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
    """Run `git <args>` in `folder` with a fixed identity and return its output; a failure raises.

    The configuration files of the home and of the system are not read, so no signing setting of the host applies.
    """
    env = {
        name: value for name, value in os.environ.items() if not name.startswith("GIT_")
    }
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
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


# --- Review runs: a repository with the epic `demo`, stand-in reviewers and a command line run ---------------

DEV_SCRIPTS = KIT / "skills" / "dev-implementation" / "resources" / "scripts"
REVIEW_SCRIPT = DEV_SCRIPTS / "run_external_review.py"
EPIC = "demo"
PROGRAMS = {"claude": "claude", "kiro": "kiro-cli", "codex": "codex", "agy": "agy"}
# The place where the sandbox lets a stand-in reviewer write evidence; the other two have no sandbox.
_STATE_FOLDERS = {"claude": "claude-cli-nodejs", "kiro": "kiro-cli"}
_FENCE = "`" * 3
_EPIC_FILES = {
    "demo.en.md": "# Demo\n\nIntegration test roots: scripts/\n\nIntegration results: {command} -> build/demo.xml\n",
    "bdd_scenarios.en.md": (
        f"# Scenarios\n\n{_FENCE}gherkin\nScenario: [DEMO-HP-01] [Tier C - Integration] Demo\n  Given a demo\n{_FENCE}\n"
    ),
    "design.en.md": "# Spec\n",
    "task_1_demo.md": '---\nid: "task_1_demo"\nstatus: "done"\n---\n\n# Task 1\n',
}
_REPORT = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<testsuites>\n  <testsuite name="demo" tests="1">\n'
    '    <testcase name="test_demo_hp_01" classname="test_demo"/>\n  </testsuite>\n</testsuites>\n'
)
# The cache folder, the files with a secret name and the folder for the writes of a stand-in reviewer are ignored by git.
_REVIEW_IGNORE = "target/\nlocal.properties\nrvi-out/\n"
# A driver that makes `sandbox-exec` unavailable for the runner, which loads the changed module and not its own.
_DRIVER = """
import sys

sys.path[:0] = sys.argv[1:3]
import reviewer_sandbox

reviewer_sandbox.SANDBOX_EXEC = "/nonexistent/sandbox-exec"
import run_external_review

sys.exit(run_external_review.main(sys.argv[3:]))
"""


def state_folder(home: Path, provider: str) -> Path:
    """Where a stand-in reviewer of `provider` may write evidence under `home`, also inside the sandbox; the folder exists."""
    folder = (
        home
        / "Library"
        / "Caches"
        / _STATE_FOLDERS.get(provider, f"{provider}-evidence")
    )
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def review_repository(folder: Path, command: str = "true") -> Path:
    """`folder/repo` on the branch `epic/demo`, with the epic `demo` that the runner accepts; `main` holds the seed.

    The HLD runs `command` as its `Integration results:` check. The folders and files that the tests fill
    (`target`, `local.properties`, `secureFiles`, `rvi-out`) are ignored by git.
    """
    repo = repository(folder)
    git(repo, "checkout", "-q", "-b", "epic/demo")
    ignore = repo / ".gitignore"
    ignore.write_text(
        ignore.read_text(encoding="utf-8") + _REVIEW_IGNORE, encoding="utf-8"
    )
    epic = repo / ".devtool" / "epic" / EPIC
    epic.mkdir(parents=True)
    for name, text in _EPIC_FILES.items():
        (epic / name).write_text(text.replace("{command}", command), encoding="utf-8")
    (repo / "build").mkdir()
    (repo / "build" / "demo.xml").write_text(_REPORT, encoding="utf-8")
    (repo / "scripts").mkdir()
    (repo / "scripts" / "test_demo.py").write_text(
        "# [DEMO-HP-01]\ndef test_demo_hp_01(): pass\n", encoding="utf-8"
    )
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "epic")
    return repo


def principal_repository(folder: Path) -> Path:
    """`folder/repo` with the epic `demo_epic` that a principal review accepts, committed on `main`."""
    repo = folder / "repo"
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    if str(DEV_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(DEV_SCRIPTS))
    builder: Any = importlib.import_module("test_check_epic_readiness")
    builder.build_ready_epic(repo)
    ignore = repo / ".gitignore"
    ignore.write_text(
        ignore.read_text(encoding="utf-8") + "rvi-out/\n", encoding="utf-8"
    )
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "ready epic")
    return repo


def stub_bin(folder: Path, bodies: dict[str, str]) -> Path:
    """`folder/bin` with the programs that a review needs and a stand-in CLI for each provider in `bodies`.

    `@STATE@` in a body stands for the folder where the sandbox lets that CLI write (`state_folder`). Nothing
    else lies on the `PATH` of the run, so no real agent CLI can start.
    """
    bin_dir = folder / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    for tool in ("git", "bash", "cat", "sleep", "sh"):
        found = shutil.which(tool)
        if found is not None and not (bin_dir / tool).exists():
            (bin_dir / tool).symlink_to(found)
    if not (bin_dir / "python3").exists():
        (bin_dir / "python3").symlink_to(sys.executable)
    for provider, body in bodies.items():
        evidence = state_folder(folder / "home", provider)
        stub_cli(bin_dir, PROGRAMS[provider], body.replace("@STATE@", str(evidence)))
    return bin_dir


def review(
    repo: Path,
    folder: Path,
    bin_dir: Path,
    *args: str,
    kind: str = "code",
    without_sandbox: bool = False,
    variables: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run `run_external_review.py run --kind <kind> --base main <args>` in `repo` and return the finished process.

    `PATH` is `bin_dir` alone, and `HOME` and `REAL_HOME` lie in `folder`. `variables` are added to the
    environment. With `without_sandbox` the run starts through a driver that makes `sandbox-exec` unavailable.
    """
    environment_ = environment(folder, PATH=str(bin_dir), **(variables or {}))
    epic = EPIC if kind == "code" else "demo_epic"
    command = [
        sys.executable,
        *(
            ["-c", _DRIVER, str(KIT / "scripts"), str(DEV_SCRIPTS)]
            if without_sandbox
            else [str(REVIEW_SCRIPT)]
        ),
        "run",
        "--kind",
        kind,
        "--epic-dir",
        epic,
        "--base",
        "main",
        *args,
    ]
    return subprocess.run(
        command,
        cwd=repo,
        env=environment_,
        capture_output=True,
        text=True,
        timeout=240,
        check=False,
    )


def record(repo: Path, kind: str = "code") -> str:
    """The text of the last round of the review record of `repo`: the lines from the last `## Round` heading on."""
    name = "review_results.md" if kind == "code" else "principal_review.md"
    epic = EPIC if kind == "code" else "demo_epic"
    text = (repo / ".devtool" / "epic" / epic / name).read_text(encoding="utf-8")
    return "## Round" + text.rsplit("## Round", 1)[1]
