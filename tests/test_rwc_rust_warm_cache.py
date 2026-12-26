"""Tests for source-mtime mirroring, base-pool warming and the bootstrap-seed warm trigger."""

from __future__ import annotations

import fcntl
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
STORAGE_PATH = REPO_ROOT / "scripts" / "_worktree_storage.py"
OLD_NS = 1_000_000_000 * 1_000_000_000


def _load_storage() -> ModuleType:
    spec = importlib.util.spec_from_file_location("_rwc_worktree_storage", STORAGE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["_rwc_worktree_storage"] = module
    spec.loader.exec_module(module)
    return module


ws = _load_storage()


def _git_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_AUTHOR_NAME="RWC Test",
        GIT_AUTHOR_EMAIL="rwc@example.invalid",
        GIT_COMMITTER_NAME="RWC Test",
        GIT_COMMITTER_EMAIL="rwc@example.invalid",
    )
    return env


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=_git_env(),
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _make_repo(root: Path) -> Path:
    repo = root / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "Cargo.toml").write_text("[workspace]\n", encoding="utf-8")
    (repo / ".gitignore").write_text("/target\n", encoding="utf-8")
    for name in ("a.rs", "b.rs", "c.rs"):
        (repo / "src" / name).write_text(f"// {name}\n", encoding="utf-8")
    _git(repo, "init", "-q", "-b", "develop")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    return repo


def _age_tracked_files(repo: Path) -> None:
    for rel in _git(repo, "ls-files").splitlines():
        os.utime(repo / rel, ns=(OLD_NS, OLD_NS))


def _add_worktree(repo: Path, root: Path) -> Path:
    wt = root / "wt"
    _git(repo, "worktree", "add", "-q", "--detach", str(wt), "HEAD")
    return wt


def _mtime_ns(path: Path) -> int:
    return os.lstat(path).st_mtime_ns


class TestMirrorSourceMtimes:
    def test_mirrors_identical_files_and_keeps_changed_ones(
        self, tmp_path: Path
    ) -> None:
        repo = _make_repo(tmp_path)
        wt = _add_worktree(repo, tmp_path)
        _age_tracked_files(repo)
        (wt / "src" / "b.rs").write_text("// changed in worktree\n", encoding="utf-8")
        (repo / "src" / "c.rs").write_text("// dirty in base\n", encoding="utf-8")
        os.utime(repo / "src" / "c.rs", ns=(OLD_NS, OLD_NS))
        b_before = _mtime_ns(wt / "src" / "b.rs")
        c_before = _mtime_ns(wt / "src" / "c.rs")

        result = ws.mirror_source_mtimes(repo, wt)

        assert result.status == "mirrored"
        assert _mtime_ns(wt / "src" / "a.rs") == OLD_NS
        assert _mtime_ns(wt / "Cargo.toml") == OLD_NS
        assert _mtime_ns(wt / "src" / "b.rs") == b_before
        assert _mtime_ns(wt / "src" / "c.rs") == c_before
        assert result.mirrored == 3  # .gitignore, Cargo.toml, src/a.rs

    def test_mirrors_a_folder_only_when_both_sides_list_the_same_names(
        self, tmp_path: Path
    ) -> None:
        """Cargo takes the folder time for `rerun-if-changed=<folder>`; a file more or less must still rebuild."""
        repo = _make_repo(tmp_path)
        for folder in ("same", "added", "removed", "extra_in_base"):
            (repo / folder).mkdir()
            for name in ("1.sql", "2.sql"):
                (repo / folder / name).write_text("select 1;\n", encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "folders")
        wt = _add_worktree(repo, tmp_path)
        (wt / "added" / "3.sql").write_text("select 3;\n", encoding="utf-8")
        (wt / "removed" / "2.sql").unlink()
        (repo / "extra_in_base" / "3.sql").write_text("select 3;\n", encoding="utf-8")
        _age_tracked_files(repo)
        for folder in ("same", "added", "removed", "extra_in_base"):
            os.utime(repo / folder, ns=(OLD_NS, OLD_NS))

        ws.mirror_source_mtimes(repo, wt)

        assert _mtime_ns(wt / "same") == OLD_NS
        for folder in ("added", "removed", "extra_in_base"):
            assert _mtime_ns(wt / folder) != OLD_NS, folder

    def test_excludes_files_committed_after_base_head(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        wt = _add_worktree(repo, tmp_path)
        (wt / "src" / "a.rs").write_text("// committed on branch\n", encoding="utf-8")
        _git(wt, "commit", "-q", "-am", "branch change")
        _age_tracked_files(repo)
        a_before = _mtime_ns(wt / "src" / "a.rs")

        result = ws.mirror_source_mtimes(repo, wt)

        assert result.status == "mirrored"
        assert _mtime_ns(wt / "src" / "a.rs") == a_before
        assert _mtime_ns(wt / "src" / "b.rs") == OLD_NS

    def test_dirty_paths_include_both_sides_of_a_rename(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        _git(repo, "mv", "src/a.rs", "src/renamed.rs")

        dirty = ws._git_dirty_paths(repo)

        assert dirty == {"src/a.rs", "src/renamed.rs"}

    def test_skips_when_base_is_not_a_git_checkout(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        wt = _add_worktree(repo, tmp_path)
        not_git = tmp_path / "plain"
        not_git.mkdir()

        result = ws.mirror_source_mtimes(not_git, wt)

        assert result.status == "skipped_git"
        assert result.mirrored == 0


class TestWarmBase:
    @staticmethod
    def _env(tmp_path: Path) -> dict[str, str]:
        return {"D3NEXUS_CACHE_ROOT": str(tmp_path / "cache")}

    def test_success_writes_stamp_with_head_sha(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        calls: list[tuple[str, ...]] = []

        def runner(argv: tuple[str, ...], cwd: Path) -> int:
            calls.append(argv)
            return 0

        result = ws.warm_base(
            repo,
            stack="rust",
            branch="develop",
            steps=((("cargo", "build"), True),),
            env=self._env(tmp_path),
            runner=runner,
        )

        assert result.status == "warmed"
        assert calls == [("cargo", "build")]
        stamp = json.loads((repo / ws.WARM_STAMP_REL).read_text(encoding="utf-8"))
        assert stamp["sha"] == _git(repo, "rev-parse", "HEAD")
        assert stamp["branch"] == "develop"
        assert stamp["stack"] == "rust"
        assert stamp["finished_at"] >= stamp["started_at"]

    def test_required_failure_removes_stale_stamp(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        stamp_path = repo / ws.WARM_STAMP_REL
        stamp_path.parent.mkdir(parents=True)
        stamp_path.write_text('{"sha": "stale"}', encoding="utf-8")

        result = ws.warm_base(
            repo,
            steps=((("cargo", "build"), True),),
            env=self._env(tmp_path),
            runner=lambda argv, cwd: 101,
        )

        assert result.status == "failed"
        assert not stamp_path.exists()

    def test_optional_failure_still_stamps(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)

        result = ws.warm_base(
            repo,
            steps=((("cargo", "build"), True), (("cargo", "clippy"), False)),
            env=self._env(tmp_path),
            runner=lambda argv, cwd: 1 if argv[1] == "clippy" else 0,
        )

        assert result.status == "warmed"
        stamp = json.loads((repo / ws.WARM_STAMP_REL).read_text(encoding="utf-8"))
        assert stamp["optional_failures"] == ["cargo clippy"]

    def test_skips_other_branch(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)

        result = ws.warm_base(
            repo,
            branch="main",
            steps=(),
            env=self._env(tmp_path),
            runner=lambda a, c: 0,
        )

        assert result.status == "skipped_branch"

    def test_skips_dirty_tree(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        (repo / "src" / "a.rs").write_text("// dirty\n", encoding="utf-8")

        result = ws.warm_base(
            repo, steps=(), env=self._env(tmp_path), runner=lambda a, c: 0
        )

        assert result.status == "skipped_dirty"

    def test_skips_when_another_warm_holds_the_lock(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        env = self._env(tmp_path)
        lock_path = ws.warm_lock_path(repo, "rust", env)
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with lock_path.open("a") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = ws.warm_base(repo, steps=(), env=env, runner=lambda a, c: 0)

        assert result.status == "skipped_running"


class TestWarmTrigger:
    @staticmethod
    def _env(tmp_path: Path, **extra: str) -> dict[str, str]:
        return {"D3NEXUS_CACHE_ROOT": str(tmp_path / "cache"), **extra}

    def test_disabled_by_env(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        env = self._env(tmp_path, D3NEXUS_WARM_BASE="0")

        assert (
            ws.maybe_trigger_warm_base(repo, env=env, spawn=pytest.fail) == "disabled"
        )

    def test_disabled_under_pytest_unless_forced(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        env = self._env(tmp_path, PYTEST_CURRENT_TEST="x")

        assert (
            ws.maybe_trigger_warm_base(repo, env=env, spawn=pytest.fail) == "disabled"
        )

    def test_not_rust_without_cargo_manifest(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        (repo / "Cargo.toml").unlink()

        status = ws.maybe_trigger_warm_base(
            repo, env=self._env(tmp_path), spawn=pytest.fail
        )

        assert status == "not_rust"

    def test_skips_other_branch(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        env = self._env(tmp_path, D3NEXUS_WARM_BRANCH="main")

        assert (
            ws.maybe_trigger_warm_base(repo, env=env, spawn=pytest.fail)
            == "skipped_branch"
        )

    def test_fresh_stamp_does_not_spawn(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        stamp_path = repo / ws.WARM_STAMP_REL
        stamp_path.parent.mkdir(parents=True)
        stamp_path.write_text(
            json.dumps({"sha": _git(repo, "rev-parse", "HEAD")}), encoding="utf-8"
        )

        status = ws.maybe_trigger_warm_base(
            repo, env=self._env(tmp_path), spawn=pytest.fail
        )

        assert status == "fresh"

    def test_lagging_stamp_spawns_detached_warm(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        spawned: list[tuple[list[str], Path, Path]] = []

        status = ws.maybe_trigger_warm_base(
            repo,
            env=self._env(tmp_path),
            spawn=lambda argv, cwd, log: spawned.append((argv, cwd, log)),
        )

        assert status == "spawned"
        argv, cwd, log = spawned[0]
        assert argv[1:4] == [str(STORAGE_PATH.resolve()), "warm-base", "--repo-root"]
        assert "--branch" in argv and argv[argv.index("--branch") + 1] == "develop"
        assert cwd == repo
        assert log.parent == tmp_path / "cache" / "rust" / "warm"


def test_bootstrap_seed_mirrors_mtimes_after_seeding_target(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    (repo / "target" / "debug").mkdir(parents=True)
    (repo / "target" / "debug" / "marker").write_text("x", encoding="utf-8")
    wt = _add_worktree(repo, tmp_path)
    _age_tracked_files(repo)
    env = _git_env()
    env.update(D3NEXUS_WARM_BASE="0", D3NEXUS_CACHE_ROOT=str(tmp_path / "cache"))

    proc = subprocess.run(
        [
            sys.executable,
            str(STORAGE_PATH),
            "bootstrap-seed",
            "--repo-root",
            str(repo),
            "--worktree",
            str(wt),
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    assert "MTIME_MIRROR_STATUS=mirrored" in lines
    assert "WARM_BASE_TRIGGER=disabled" in lines
    assert (wt / "target" / "debug" / "marker").exists()
    assert _mtime_ns(wt / "src" / "a.rs") == OLD_NS
