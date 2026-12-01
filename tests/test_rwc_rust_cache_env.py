"""Tests for canonical Rust homes, sccache wiring and their use in the subprocess env hooks."""

from __future__ import annotations

import importlib
import os
from pathlib import Path
import stat
import subprocess
import sys
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
CACHE_KEYS = (
    "CARGO_HOME",
    "RUSTUP_HOME",
    "RUSTC_WRAPPER",
    "SCCACHE_DIR",
    "SCCACHE_CACHE_SIZE",
    "D3NEXUS_SCCACHE",
    "D3NEXUS_CACHE_ROOT",
    "REAL_HOME",
    "CARGO_INCREMENTAL",
)


def _import(directory: Path, name: str) -> ModuleType:
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
    return importlib.import_module(name)


ws = _import(SCRIPTS_DIR, "_worktree_storage")
rtc = _import(DEV_IMPL_SCRIPTS, "run_task_checks")
vpr = _import(QC_SCRIPTS, "verify_polyglot_registry")
agy = _import(SCRIPTS_DIR, "agy_dispatch")


@pytest.fixture(autouse=True)
def _clear_cache_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in CACHE_KEYS:
        monkeypatch.delenv(key, raising=False)


@pytest.fixture()
def homes(tmp_path: Path) -> dict[str, Path]:
    """A real home with shared toolchains and a profile home that symlinks to them."""
    real = tmp_path / "real"
    (real / ".cargo").mkdir(parents=True)
    (real / ".rustup").mkdir()
    profile = real / "antigravity_homes" / "p1"
    profile.mkdir(parents=True)
    (profile / ".cargo").symlink_to("../../.cargo")
    (profile / ".rustup").symlink_to("../../.rustup")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    sccache = bin_dir / "sccache"
    sccache.write_text('#!/bin/sh\nexec "$@"\n', encoding="utf-8")
    sccache.chmod(sccache.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return {"real": real, "profile": profile, "bin": bin_dir, "sccache": sccache}


def _profile_env(homes: dict[str, Path], **extra: str) -> dict[str, str]:
    env = {"HOME": str(homes["profile"]), "PATH": f"{homes['bin']}:/usr/bin:/bin"}
    env.update(extra)
    return env


class TestCanonicalHomes:
    def test_profile_symlink_paths_become_canonical(
        self, homes: dict[str, Path]
    ) -> None:
        env = _profile_env(
            homes,
            CARGO_HOME=str(homes["profile"] / ".cargo"),
            RUSTUP_HOME=str(homes["profile"] / ".rustup"),
        )

        out = ws.build_rust_cache_env(env)

        assert out["CARGO_HOME"] == str(homes["real"] / ".cargo")
        assert out["RUSTUP_HOME"] == str(homes["real"] / ".rustup")

    def test_unset_homes_default_to_real_home(self, homes: dict[str, Path]) -> None:
        out = ws.build_rust_cache_env(_profile_env(homes))

        assert out["CARGO_HOME"] == str(homes["real"] / ".cargo")
        assert out["RUSTUP_HOME"] == str(homes["real"] / ".rustup")

    def test_deliberate_other_cargo_home_is_kept(
        self, homes: dict[str, Path], tmp_path: Path
    ) -> None:
        other = tmp_path / "custom-cargo"
        other.mkdir()

        out = ws.build_rust_cache_env(_profile_env(homes, CARGO_HOME=str(other)))

        assert out["CARGO_HOME"] == str(other)

    def test_missing_toolchain_dirs_are_not_invented(self, tmp_path: Path) -> None:
        out = ws.build_rust_cache_env({"HOME": str(tmp_path), "PATH": "/usr/bin"})

        assert "CARGO_HOME" not in out
        assert "RUSTUP_HOME" not in out


class TestSccache:
    def test_wrapper_is_absolute_and_dir_is_shared(
        self, homes: dict[str, Path]
    ) -> None:
        out = ws.build_rust_cache_env(_profile_env(homes))

        assert out["RUSTC_WRAPPER"] == str(homes["sccache"])
        assert out["SCCACHE_DIR"] == str(
            homes["real"] / ".cache" / "d3nexus" / "rust" / "sccache"
        )
        assert out["SCCACHE_CACHE_SIZE"] == "40G"

    def test_same_dir_from_every_profile(self, homes: dict[str, Path]) -> None:
        from_profile = ws.build_rust_cache_env(_profile_env(homes))
        from_real = ws.build_rust_cache_env(
            {"HOME": str(homes["real"]), "PATH": f"{homes['bin']}:/usr/bin"}
        )

        assert from_profile["SCCACHE_DIR"] == from_real["SCCACHE_DIR"]

    def test_no_wrapper_when_sccache_missing(self, homes: dict[str, Path]) -> None:
        out = ws.build_rust_cache_env(
            {"HOME": str(homes["profile"]), "PATH": "/usr/bin:/bin"}
        )

        assert "RUSTC_WRAPPER" not in out
        assert "SCCACHE_DIR" not in out

    def test_explicit_wrapper_kept(self, homes: dict[str, Path]) -> None:
        out = ws.build_rust_cache_env(_profile_env(homes, RUSTC_WRAPPER="/opt/other"))

        assert out["RUSTC_WRAPPER"] == "/opt/other"
        assert "SCCACHE_DIR" not in out

    def test_explicit_sccache_dir_kept(self, homes: dict[str, Path]) -> None:
        out = ws.build_rust_cache_env(_profile_env(homes, SCCACHE_DIR="/x/cache"))

        assert out["SCCACHE_DIR"] == "/x/cache"

    def test_opt_out(self, homes: dict[str, Path]) -> None:
        out = ws.build_rust_cache_env(_profile_env(homes, D3NEXUS_SCCACHE="0"))

        assert "RUSTC_WRAPPER" not in out
        assert "SCCACHE_DIR" not in out

    def test_incremental_never_touched(self, homes: dict[str, Path]) -> None:
        assert "CARGO_INCREMENTAL" not in ws.build_rust_cache_env(_profile_env(homes))


def test_job_limits_optional(homes: dict[str, Path]) -> None:
    with_limits = ws.build_rust_cache_env(_profile_env(homes))
    without = ws.build_rust_cache_env(_profile_env(homes), job_limits=False)

    assert "CARGO_BUILD_JOBS" in with_limits
    assert "CARGO_BUILD_JOBS" not in without


class TestHooks:
    @pytest.fixture()
    def profile_process(
        self, homes: dict[str, Path], monkeypatch: pytest.MonkeyPatch
    ) -> dict[str, Path]:
        monkeypatch.setenv("HOME", str(homes["profile"]))
        monkeypatch.setenv("PATH", f"{homes['bin']}{os.pathsep}{os.environ['PATH']}")
        return homes

    def _assert_cache_env(self, env: dict[str, str], homes: dict[str, Path]) -> None:
        assert env["CARGO_HOME"] == str(homes["real"] / ".cargo")
        assert env["RUSTC_WRAPPER"] == str(homes["sccache"])
        assert env["SCCACHE_DIR"].startswith(str(homes["real"]))
        assert env.get("CARGO_BUILD_JOBS")

    def test_agy_dispatch(
        self, profile_process: dict[str, Path], tmp_path: Path
    ) -> None:
        env = agy._isolate_launch_env(tmp_path, dict(os.environ))

        self._assert_cache_env(env, profile_process)

    def test_run_task_checks(
        self, profile_process: dict[str, Path], tmp_path: Path
    ) -> None:
        self._assert_cache_env(rtc.kit_env(tmp_path, "cargo test"), profile_process)

    def test_verify_polyglot_rust_provider(
        self, profile_process: dict[str, Path], tmp_path: Path
    ) -> None:
        env = vpr._build_capability_env(
            ["cargo", "test"], root=tmp_path, rust_provider=True
        )

        assert env is not None
        self._assert_cache_env(env, profile_process)

    def test_warm_runner_uses_cache_env_without_job_limits(
        self,
        profile_process: dict[str, Path],
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        seen: dict[str, Any] = {}
        for name, _value in ws.RUST_JOB_LIMIT_DEFAULTS:
            monkeypatch.delenv(name, raising=False)

        def fake_run(
            argv: list[str], **kwargs: Any
        ) -> subprocess.CompletedProcess[str]:
            seen["env"] = kwargs["env"]
            return subprocess.CompletedProcess(argv, 0)

        monkeypatch.setattr(ws.subprocess, "run", fake_run)

        assert ws._default_warm_runner(("cargo", "build"), tmp_path) == 0
        assert seen["env"]["RUSTC_WRAPPER"] == str(profile_process["sccache"])
        assert "CARGO_BUILD_JOBS" not in seen["env"]
