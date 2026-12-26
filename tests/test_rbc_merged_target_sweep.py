"""Seeding a new worktree first deletes the Cargo `target/` of merged worktrees that nobody uses any more."""

from __future__ import annotations

from collections.abc import Callable
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import worktree_gc as gc  # noqa: E402

BOOTSTRAP = (
    REPO_ROOT / "skills/dev-implementation/resources/scripts/bootstrap_worktree.sh"
)
LONG_AGO = int(time.time()) - 48 * 3600


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every git command of a test happens two days ago, unless the test says otherwise."""
    for key, value in {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Test Dev",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test Dev",
        "GIT_COMMITTER_EMAIL": "test@example.com",
        "GIT_COMMITTER_DATE": f"{LONG_AGO} +0000",
        "D3NEXUS_WARM_BASE": "0",
    }.items():
        monkeypatch.setenv(key, value)


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def _commit(cwd: Path, path: str, text: str) -> None:
    (cwd / path).write_text(text, encoding="utf-8")
    _git(cwd, "add", "-f", path)
    _git(cwd, "commit", "-q", "-m", f"Write {path}")


def _build(checkout: Path, when: float = LONG_AGO) -> Path:
    deps = checkout / "target" / "debug" / "deps"
    deps.mkdir(parents=True)
    (checkout / "target" / "CACHEDIR.TAG").write_text("Signature: x\n")
    (deps.parent / ".cargo-lock").touch()
    (deps / "artifact").write_text("x", encoding="utf-8")
    for path in (deps, deps.parent, checkout / "target"):
        os.utime(path, (when, when))
    return checkout / "target"


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    root = tmp_path.resolve() / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "develop")
    _commit(root, ".gitignore", "target\n.worktrees/\n.devtool/\n")
    _commit(root, "Cargo.toml", "[workspace]\nmembers = []\n")
    _build(root)
    return root


@pytest.fixture()
def merged(repo: Path) -> Path:
    path = repo / ".worktrees" / "fix-demo"
    _git(repo, "worktree", "add", "-q", str(path), "-b", "fix/demo", "develop")
    _build(path)
    return path


def test_a_merged_idle_worktree_loses_only_its_target(repo: Path, merged: Path) -> None:
    assert gc.sweep_merged_rust_targets(repo) == ["fix-demo"]
    assert not (merged / "target").exists()
    assert (merged / "Cargo.toml").is_file()
    assert (repo / "target/debug/deps/artifact").is_file()


def test_the_worktree_that_is_being_set_up_is_left_out(
    repo: Path, merged: Path
) -> None:
    assert gc.sweep_merged_rust_targets(repo, keep=merged) == []
    assert (merged / "target/debug/deps/artifact").is_file()


def _unmerged(repo: Path, merged: Path) -> None:
    _commit(merged, "late.rs", "// not merged\n")


def _changed(repo: Path, merged: Path) -> None:
    (merged / "Cargo.toml").write_text("[workspace]\n", encoding="utf-8")


def _untracked(repo: Path, merged: Path) -> None:
    (merged / "notes.txt").write_text("mine\n", encoding="utf-8")


def _recent_build(repo: Path, merged: Path) -> None:
    os.utime(merged / "target/debug/deps")


def _recent_checkout(repo: Path, merged: Path) -> None:
    env = {**os.environ, "GIT_COMMITTER_DATE": f"{int(time.time())} +0000"}
    subprocess.run(
        ["git", "switch", "-q", "-c", "fix/next"], cwd=merged, env=env, check=True
    )


def _not_cargo(repo: Path, merged: Path) -> None:
    (merged / "target/CACHEDIR.TAG").unlink()


def _link(repo: Path, merged: Path) -> None:
    (merged / "target").rename(repo / ".worktrees" / "shared")
    (merged / "target").symlink_to(repo / ".worktrees" / "shared")


@pytest.mark.parametrize(
    "arrange",
    [
        _unmerged,
        _changed,
        _untracked,
        _recent_build,
        _recent_checkout,
        _not_cargo,
        _link,
    ],
)
def test_a_worktree_that_may_still_be_needed_keeps_its_target(
    repo: Path, merged: Path, arrange: Callable[[Path, Path], None]
) -> None:
    arrange(repo, merged)
    assert gc.sweep_merged_rust_targets(repo) == []
    assert (merged / "target/debug/deps/artifact").is_file()


def test_a_worktree_in_use_keeps_its_target(repo: Path, merged: Path) -> None:
    with subprocess.Popen(["sleep", "60"], cwd=merged) as user:
        try:
            assert gc.sweep_merged_rust_targets(repo) == []
        finally:
            user.kill()
    assert (merged / "target/debug/deps/artifact").is_file()


def test_the_setup_of_a_worktree_runs_the_sweep_and_keeps_the_new_one(
    repo: Path, merged: Path
) -> None:
    """The new worktree has no commit of its own, so it counts as merged too."""
    new = repo / ".worktrees" / "new"
    _git(repo, "worktree", "add", "-q", str(new), "-b", "feature/new", "develop")
    _build(new)
    done = subprocess.run(
        ["bash", str(BOOTSTRAP), str(new)],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert "MERGED_TARGETS_REMOVED=fix-demo\n" in done.stdout, done.stderr
    assert not (merged / "target").exists()
    assert (new / "target/debug/deps/artifact").is_file()
