"""`integrate_branch.py land` deletes the Cargo `target/` of the landed branch and of its slots, and nothing else."""

from __future__ import annotations

from collections.abc import Callable
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
LAND = (
    REPO_ROOT
    / "skills/finishing-a-development-branch/resources/scripts/integrate_branch.py"
)
GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Test Dev",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test Dev",
    "GIT_COMMITTER_EMAIL": "test@example.com",
}
SLOT = "epic/demo-slot-1"


@pytest.fixture(autouse=True)
def _git_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in GIT_ENV.items():
        monkeypatch.setenv(key, value)


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def _commit(cwd: Path, path: str, text: str) -> str:
    (cwd / path).parent.mkdir(parents=True, exist_ok=True)
    (cwd / path).write_text(text, encoding="utf-8")
    _git(cwd, "add", "-f", path)
    _git(cwd, "commit", "-q", "-m", f"Write {path}")
    return _git(cwd, "rev-parse", "HEAD")


def _build(checkout: Path) -> Path:
    """The files that make a folder a Cargo target folder, with one artifact."""
    target = checkout / "target"
    (target / "debug").mkdir(parents=True, exist_ok=True)
    (target / "CACHEDIR.TAG").write_text("Signature: x\n", encoding="utf-8")
    (target / "debug" / ".cargo-lock").touch()
    (target / "debug" / "artifact").write_text("x", encoding="utf-8")
    return target


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    root = tmp_path.resolve() / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "develop")
    _commit(root, ".gitignore", "target\n.worktrees/\n")
    _commit(root, ".vscode/settings.json", "{}\n")
    _commit(root, "Cargo.toml", "[workspace]\nmembers = []\n")
    _build(root)
    return root


def _worktree(repo: Path, branch: str) -> Path:
    path = repo / ".worktrees" / branch.removeprefix("epic/")
    _git(repo, "worktree", "add", "-q", str(path), "-b", branch, "develop")
    _build(path)
    return path


@pytest.fixture()
def epic(repo: Path) -> Path:
    path = _worktree(repo, "epic/demo")
    _commit(path, "src/feature.rs", "// feature\n")
    return path


def _land(checkout: Path) -> dict[str, object]:
    sha = _git(checkout, "rev-parse", "HEAD")
    argv = [sys.executable, str(LAND), "land", "--no-fetch", "--verified", sha]
    done = subprocess.run(
        [*argv, "--title", "[DEMO] Merge demo", "--format", "json"],
        cwd=checkout,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert _git(checkout, "rev-parse", "develop^2") == sha
    report: dict[str, object] = json.loads(done.stdout)
    return report


def test_the_landed_worktree_loses_only_its_target(repo: Path, epic: Path) -> None:
    """The caller stands in the worktree, and untracked files and the IDE title do not hold the folder back."""
    (epic / "notes.txt").write_text("mine\n", encoding="utf-8")
    (epic / ".vscode/settings.json").write_text('{"window.title": "x"}\n')
    report = _land(epic)
    assert not (epic / "target").exists()
    assert (epic / "notes.txt").read_text(encoding="utf-8") == "mine\n"
    assert (epic / "src/feature.rs").is_file()
    assert (repo / "target/debug/artifact").is_file()
    assert report["build_cache"] == [f"removed {epic / 'target'}"]
    assert report["warnings"] == []


def test_a_merged_slot_that_stays_loses_its_target(repo: Path, epic: Path) -> None:
    slot = _worktree(repo, SLOT)
    (slot / "notes.txt").write_text("mine\n", encoding="utf-8")
    other = _worktree(repo, "epic/other")
    _land(epic)
    assert (slot / "notes.txt").is_file()
    assert not (slot / "target").exists()
    assert (other / "target/debug/artifact").is_file()


def test_an_unmerged_slot_keeps_its_target(repo: Path, epic: Path) -> None:
    slot = _worktree(repo, SLOT)
    _commit(slot, "src/late.rs", "// not merged\n")
    report = _land(epic)
    assert (slot / "target/debug/artifact").is_file()
    assert f"kept {slot / 'target'}: not merged into develop" in str(report)


def test_a_slot_that_somebody_uses_keeps_its_target(repo: Path, epic: Path) -> None:
    slot = _worktree(repo, SLOT)
    with subprocess.Popen(["sleep", "60"], cwd=slot) as user:
        try:
            report = _land(epic)
        finally:
            user.kill()
    assert (slot / "target/debug/artifact").is_file()
    assert f"kept {slot / 'target'}: in use by {user.pid}" in str(report)


def _changed_file(epic: Path) -> None:
    (epic / "src/feature.rs").write_text("// goes on\n", encoding="utf-8")


def _link(epic: Path) -> None:
    shutil.move(epic / "target", epic.parent / "shared")
    (epic / "target").symlink_to(epic.parent / "shared")


def _tracked_file(epic: Path) -> None:
    _commit(epic, "target/keep.txt", "tracked\n")


def _not_ignored(epic: Path) -> None:
    _commit(epic, ".gitignore", ".worktrees/\n")


def _not_cargo(epic: Path) -> None:
    (epic / "target/CACHEDIR.TAG").unlink()


@pytest.mark.parametrize(
    ("arrange", "reason"),
    [
        (_changed_file, "changed files"),
        (_link, "a link"),
        (_tracked_file, "not ignored by git"),
        (_not_ignored, "not ignored by git"),
        (_not_cargo, "not a Cargo build folder"),
    ],
)
def test_a_target_that_may_hold_more_than_a_cache_stays(
    epic: Path, arrange: Callable[[Path], None], reason: str
) -> None:
    arrange(epic)
    report = _land(epic)
    assert (epic / "target/debug/artifact").is_file()
    assert report["build_cache"] == [f"kept {epic / 'target'}: {reason}"]


def test_a_running_build_keeps_the_target(epic: Path) -> None:
    """Cargo holds an exclusive lock on `.cargo-lock` for as long as it builds."""
    with open(epic / "target/debug/.cargo-lock", "r+", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        report = _land(epic)
    assert (epic / "target/debug/artifact").is_file()
    assert "in use by" in str(report["build_cache"])


def test_a_program_started_from_the_target_keeps_it(epic: Path) -> None:
    """A local server that runs from `target/debug` holds no Cargo lock."""
    server = epic / "target/debug/server"
    server.write_text("#!/bin/sh\necho up\nread line\n", encoding="utf-8")
    server.chmod(0o755)
    with subprocess.Popen(
        ["target/debug/server"],
        cwd=epic,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as proc:
        assert proc.stdout is not None
        assert proc.stdout.readline() == "up\n"
        report = _land(epic)
        proc.communicate("\n")
    assert server.is_file()
    assert f"in use by {proc.pid}" in str(report["build_cache"])


def test_a_failed_deletion_is_a_warning_and_the_merge_stays(epic: Path) -> None:
    locked = epic / "target/debug"
    locked.chmod(0o500)
    try:
        report = _land(epic)
    finally:
        locked.chmod(0o700)
    warnings = report["warnings"]
    assert isinstance(warnings, list) and len(warnings) == 1
    assert str(epic / "target") in warnings[0]
    assert "could not be deleted" in warnings[0]


def test_the_main_checkout_keeps_its_target(repo: Path) -> None:
    """Its `target/` is the base that every new worktree is seeded from."""
    _git(repo, "checkout", "-q", "-b", "feature/solo")
    _commit(repo, "src/solo.rs", "// solo\n")
    report = _land(repo)
    assert (repo / "target/debug/artifact").is_file()
    assert report["build_cache"] == []
