"""Tests for Python heavy-slot gating, `.mypy_cache` seeding and CoW-cloned pool `.venv`s."""

from __future__ import annotations

from collections.abc import Iterator
import importlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"


def _import(directory: Path, name: str) -> ModuleType:
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
    return importlib.import_module(name)


ws = _import(SCRIPTS_DIR, "_worktree_storage")
rtc = _import(DEV_IMPL_SCRIPTS, "run_task_checks")
reg = _import(DEV_IMPL_SCRIPTS, "_stack_lifecycle_registry")
sem = _import(QC_SCRIPTS, "_host_heavy_semaphore")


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
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=_git_env(),
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _python_repo(root: Path, ignored: str) -> Path:
    repo = root / "repo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "develop")
    _write(repo / "pyproject.toml", '[project]\nname = "demo"\nversion = "0"\n')
    _write(repo / ".gitignore", ignored)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    return repo


@pytest.fixture()
def short_root() -> Iterator[Path]:
    """A short real path so `<slot>/.venv/bin/python` fits a portable `#!` line."""
    root = Path(tempfile.mkdtemp(prefix="rwc-", dir="/tmp")).resolve()
    yield root
    shutil.rmtree(root, ignore_errors=True)


@pytest.mark.parametrize(
    ("command", "tool"),
    [
        ("uv run pytest -n 4 --dist loadscope", "pytest"),
        ("uv run mypy --strict src tests", "mypy"),
        ("python3 -m mypy src", "mypy"),
        (".venv/bin/pytest -q tests/unit", "pytest"),
        ("py.test tests", "pytest"),
        ("cd sub && pytest", "pytest"),
        ("(cd sub; mypy .)", "mypy"),
        ("UV_NO_SYNC=1 uv run pytest", "pytest"),
        ("cargo test", "cargo"),
        ("uv run ruff check .", None),
        ("pip install pytest-cov", None),
        ("dmypy run -- src", None),
        ("uv run ruff check tests/test_mypy.py", None),
        ("cat pytest.ini", None),
        ("echo mypy-report", None),
    ],
)
def test_heavy_command_tool(command: str, tool: str | None) -> None:
    assert rtc.heavy_command_tool(command) == tool
    assert rtc.is_heavy_command(command) is (tool is not None)


def _fake_tool(bin_dir: Path, name: str) -> None:
    bin_dir.mkdir(parents=True, exist_ok=True)
    script = bin_dir / name
    script.write_text(
        "#!/bin/sh\n"
        'echo "held=${D3NEXUS_HEAVY_SLOT_HELD_DIR:-none} '
        'omp=${OMP_NUM_THREADS:-unset} offline=${HF_HUB_OFFLINE:-unset}"\n',
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class TestTaskCheckPythonHeavySlot:
    @pytest.fixture()
    def lock_env(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        lock_dir = tmp_path / "locks"
        monkeypatch.setenv("D3NEXUS_LOCK_DIR", str(lock_dir))
        monkeypatch.setenv("D3NEXUS_HEAVY_QUALITY_SLOTS", "1")
        for key in ("D3NEXUS_HEAVY_SLOT_HELD_DIR", "OMP_NUM_THREADS", "HF_HUB_OFFLINE"):
            monkeypatch.delenv(key, raising=False)
        bin_dir = tmp_path / "bin"
        for name in ("pytest", "mypy", "ruff"):
            _fake_tool(bin_dir, name)
        monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
        return lock_dir

    @pytest.mark.parametrize("command", ["pytest -q", "mypy --strict src"])
    def test_python_row_runs_inside_slot_with_quality_limits(
        self, command: str, tmp_path: Path, lock_env: Path
    ) -> None:
        code, out = rtc.run_command(command, tmp_path, 30)

        text = out.decode()
        assert code == 0
        assert f"held={lock_env.resolve()}" in text
        assert "omp=2" in text and "offline=1" in text

    def test_light_python_row_skips_slot_but_keeps_limits(
        self, tmp_path: Path, lock_env: Path
    ) -> None:
        code, out = rtc.run_command("ruff check .", tmp_path, 30)

        assert code == 0
        assert "held=none" in out.decode()
        assert "omp=2" in out.decode()


def test_lyrics_style_manifest_gates_type_check_as_heavy() -> None:
    manifest = {
        "heavy_capabilities": [
            "test",
            "coverage",
            "diff_coverage",
            "acceptance",
            "type_check",
        ]
    }

    assert sem.is_heavy_capability("type_check", manifest)
    assert sem.is_heavy_capability("coverage", manifest)
    assert not sem.is_heavy_capability("lint", manifest)
    assert not sem.is_heavy_capability("type_check", {})


class TestMypyCacheSeeding:
    def test_ignored_mypy_cache_is_cloned_and_isolated(self, tmp_path: Path) -> None:
        repo = _python_repo(tmp_path, ".mypy_cache/\n")
        _write(repo / ".mypy_cache" / "3.12" / "demo.meta.json", '{"warm": 1}\n')
        worktree = tmp_path / "wt"
        worktree.mkdir()
        _write(worktree / "pyproject.toml", '[project]\nname = "demo"\nversion = "0"\n')

        results = ws.seed_build_caches(repo, worktree)

        assert results[".mypy_cache"].status in ("cloned", "copied_fallback")
        seeded = worktree / ".mypy_cache" / "3.12" / "demo.meta.json"
        assert seeded.read_text(encoding="utf-8") == '{"warm": 1}\n'
        seeded.write_text('{"warm": 0}\n', encoding="utf-8")
        assert (repo / ".mypy_cache" / "3.12" / "demo.meta.json").read_text(
            encoding="utf-8"
        ) == '{"warm": 1}\n'

    def test_tracked_mypy_cache_is_never_seeded(self, tmp_path: Path) -> None:
        repo = _python_repo(tmp_path, "")
        _write(repo / ".mypy_cache" / "x.json", "{}\n")
        worktree = tmp_path / "wt"
        worktree.mkdir()

        assert ".mypy_cache" not in ws.seed_build_caches(repo, worktree)

    def test_non_python_repo_does_not_seed_mypy_cache(self, tmp_path: Path) -> None:
        repo = _python_repo(tmp_path, ".mypy_cache/\n")
        (repo / "pyproject.toml").unlink()
        _write(repo / ".mypy_cache" / "x.json", "{}\n")
        worktree = tmp_path / "wt"
        worktree.mkdir()

        assert ".mypy_cache" not in ws.seed_build_caches(repo, worktree)

    def test_existing_worktree_cache_is_kept(self, tmp_path: Path) -> None:
        repo = _python_repo(tmp_path, ".mypy_cache/\n")
        _write(repo / ".mypy_cache" / "x.json", '{"main": 1}\n')
        worktree = tmp_path / "wt"
        _write(worktree / ".mypy_cache" / "x.json", '{"own": 1}\n')

        assert ".mypy_cache" not in ws.seed_build_caches(repo, worktree)
        assert (worktree / ".mypy_cache" / "x.json").read_text(
            encoding="utf-8"
        ) == '{"own": 1}\n'


def _fake_venv(main_wt: Path) -> None:
    venv = main_wt / ".venv"
    python = venv / "bin" / "python"
    _write(python, "#!/bin/sh\n")
    python.chmod(0o755)
    _write(venv / "bin" / "pytest", f"#!{main_wt}/.venv/bin/python\nimport pytest\n")
    site = venv / "lib" / "python3.12" / "site-packages"
    _write(site / "_editable_impl_demo.pth", f"{main_wt}/src\n")
    _write(
        site / "demo-0.dist-info" / "direct_url.json",
        json.dumps({"url": f"file://{main_wt}", "dir_info": {"editable": True}}),
    )


class TestPoolVenvCowClone:
    def test_defaults_never_symlink_a_venv(self) -> None:
        assert ".venv" not in reg.DEFAULT_SYMLINK_MOUNTS
        assert "apps/*/.venv" not in reg.DEFAULT_SYMLINK_MOUNTS
        assert ".venv" in reg.DEFAULT_COW_COPY_MOUNTS
        assert "apps/*/.venv" in reg.DEFAULT_COW_COPY_MOUNTS

    def test_slot_venv_is_relinked_clone_isolated_from_main(
        self, short_root: Path
    ) -> None:
        main_wt = _python_repo(short_root, ".venv/\n")
        _fake_venv(main_wt)
        slot = short_root / "slot-1"
        slot.mkdir()

        mounted = reg.PoolWorkspaceStrategy.materialize_mounts(main_wt, slot)

        venv = slot / ".venv"
        assert ".venv" in mounted["cow_copy"] and ".venv" not in mounted["symlink"]
        assert venv.is_dir() and not venv.is_symlink()
        site = venv / "lib" / "python3.12" / "site-packages"
        assert (
            (venv / "bin" / "pytest")
            .read_text(encoding="utf-8")
            .startswith(f"#!{slot}/.venv/bin/python\n")
        )
        assert (site / "_editable_impl_demo.pth").read_text(
            encoding="utf-8"
        ) == f"{slot}/src\n"
        url = json.loads((site / "demo-0.dist-info" / "direct_url.json").read_text())
        assert url["url"] == f"file://{slot}"

        # What a `uv sync` in the slot does must never reach the main checkout
        (site / "_editable_impl_demo.pth").write_text("/elsewhere\n", encoding="utf-8")
        main_site = main_wt / ".venv" / "lib" / "python3.12" / "site-packages"
        assert (main_site / "_editable_impl_demo.pth").read_text(
            encoding="utf-8"
        ) == f"{main_wt}/src\n"

    def test_legacy_slot_symlink_is_replaced_by_clone(self, short_root: Path) -> None:
        main_wt = _python_repo(short_root, ".venv/\n")
        _fake_venv(main_wt)
        slot = short_root / "slot-1"
        slot.mkdir()
        (slot / ".venv").symlink_to(main_wt / ".venv")

        reg.PoolWorkspaceStrategy.materialize_mounts(main_wt, slot)

        assert (slot / ".venv").is_dir() and not (slot / ".venv").is_symlink()

    def test_nonrelocatable_slot_gets_no_venv_and_no_symlink(
        self, short_root: Path
    ) -> None:
        main_wt = _python_repo(short_root, ".venv/\n")
        _fake_venv(main_wt)
        slot = short_root / ("s" * 120)
        slot.mkdir()
        assert not ws.venv_path_relocatable(slot)

        mounted = reg.PoolWorkspaceStrategy.materialize_mounts(main_wt, slot)

        assert ".venv" not in mounted["cow_copy"]
        assert not (slot / ".venv").exists() and not (slot / ".venv").is_symlink()


@pytest.mark.parametrize(
    ("suffix", "relocatable"),
    [("ok", True), ("has space", False), ("x" * 120, False)],
)
def test_venv_path_relocatable(
    short_root: Path, suffix: str, relocatable: bool
) -> None:
    assert ws.venv_path_relocatable(short_root / suffix) is relocatable
