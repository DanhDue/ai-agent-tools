"""Tests for Rust job limits in subprocess env hooks and heavy-slot gating of task-check cargo rows."""

from __future__ import annotations

import importlib
import os
from pathlib import Path
import stat
import sys
import threading
import time
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
JOB_KEYS = ("CARGO_BUILD_JOBS", "RUST_TEST_THREADS", "NEXTEST_TEST_THREADS")


def _import(directory: Path, name: str) -> ModuleType:
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
    return importlib.import_module(name)


ws = _import(SCRIPTS_DIR, "_worktree_storage")
rtc = _import(DEV_IMPL_SCRIPTS, "run_task_checks")
vpr = _import(QC_SCRIPTS, "verify_polyglot_registry")
agy = _import(SCRIPTS_DIR, "agy_dispatch")
sem = _import(QC_SCRIPTS, "_host_heavy_semaphore")


@pytest.fixture(autouse=True)
def _clear_job_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (*JOB_KEYS, "D3NEXUS_RUST_JOB_LIMITS", "D3NEXUS_HEAVY_SLOT_HELD_DIR"):
        monkeypatch.delenv(key, raising=False)


class TestApplyRustJobLimits:
    def test_sets_capped_defaults_without_mutating_input(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(ws.os, "cpu_count", lambda: 14)
        base = {"PATH": "/usr/bin"}

        out = ws.apply_rust_job_limits(base)

        assert out["CARGO_BUILD_JOBS"] == "6"
        assert out["RUST_TEST_THREADS"] == "4"
        assert out["NEXTEST_TEST_THREADS"] == "4"
        assert base == {"PATH": "/usr/bin"}

    def test_caps_to_cpu_count_on_small_hosts(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(ws.os, "cpu_count", lambda: 2)

        out = ws.apply_rust_job_limits({})

        assert [out[k] for k in JOB_KEYS] == ["2", "2", "2"]

    def test_keeps_explicit_values(self) -> None:
        out = ws.apply_rust_job_limits(
            {"CARGO_BUILD_JOBS": "12", "RUST_TEST_THREADS": "1"}
        )

        assert out["CARGO_BUILD_JOBS"] == "12"
        assert out["RUST_TEST_THREADS"] == "1"

    def test_opt_out(self) -> None:
        out = ws.apply_rust_job_limits({"D3NEXUS_RUST_JOB_LIMITS": "0"})

        assert not any(k in out for k in JOB_KEYS)


class TestEnvHooks:
    def test_agy_dispatch_launch_env_has_job_limits(self, tmp_path: Path) -> None:
        env = agy._isolate_launch_env(tmp_path, {"PATH": "/usr/bin"})

        assert all(env.get(k) for k in JOB_KEYS)

    def test_run_task_checks_kit_env_has_job_limits(self, tmp_path: Path) -> None:
        env = rtc.kit_env(tmp_path, "cargo test")

        assert all(env.get(k) for k in JOB_KEYS)

    def test_rust_capability_env_has_job_limits(self, tmp_path: Path) -> None:
        env = vpr._build_capability_env(
            ["cargo", "clippy"], {"A": "1"}, root=tmp_path, rust_provider=True
        )

        assert env is not None
        assert env["A"] == "1"
        assert all(env.get(k) for k in JOB_KEYS)

    def test_non_rust_capability_env_is_unchanged(self, tmp_path: Path) -> None:
        assert (
            vpr._build_capability_env(["uv", "sync"], {"A": "1"}, root=tmp_path) is None
        )


@pytest.mark.parametrize(
    ("command", "heavy"),
    [
        ("cargo test --workspace --lib", True),
        ("cargo clippy -p foo -- -D warnings", True),
        ("cargo check", True),
        ("cargo +nightly build --release", True),
        ("cargo run -p xtask -- provider-check", True),
        ("cargo xtask check-boundaries", True),
        ("cargo nextest run", True),
        ("cargo llvm-cov --workspace", True),
        ("RUSTFLAGS=-Dwarnings cargo test", True),
        ("cd crates/a && cargo test", True),
        ("(cd crates/a; cargo check)", True),
        ("cargo fmt --all -- --check", False),
        ("cargo deny check", False),
        ("python3 -m pytest tests", False),
        ("uv run pytest", False),
        ("my-cargo test", False),
    ],
)
def test_is_heavy_command(command: str, heavy: bool) -> None:
    assert rtc.is_heavy_command(command) is heavy


def _fake_cargo(bin_dir: Path) -> None:
    bin_dir.mkdir(parents=True, exist_ok=True)
    script = bin_dir / "cargo"
    script.write_text(
        '#!/bin/sh\necho "held=${D3NEXUS_HEAVY_SLOT_HELD_DIR:-none} jobs=${CARGO_BUILD_JOBS:-unset}"\n',
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class TestTaskCheckHeavySlot:
    @pytest.fixture()
    def lock_env(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        lock_dir = tmp_path / "locks"
        monkeypatch.setenv("D3NEXUS_LOCK_DIR", str(lock_dir))
        monkeypatch.setenv("D3NEXUS_HEAVY_QUALITY_SLOTS", "1")
        bin_dir = tmp_path / "bin"
        _fake_cargo(bin_dir)
        monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
        return lock_dir

    def test_cargo_row_runs_inside_slot(self, tmp_path: Path, lock_env: Path) -> None:
        code, out = rtc.run_command("cargo test", tmp_path, 30)

        assert code == 0
        assert f"held={lock_env.resolve()}" in out.decode()
        assert "jobs=" in out.decode() and "jobs=unset" not in out.decode()

    def test_light_row_skips_slot(self, tmp_path: Path, lock_env: Path) -> None:
        code, out = rtc.run_command("cargo fmt --check", tmp_path, 30)

        assert code == 0
        assert "held=none" in out.decode()

    def test_cargo_row_waits_for_busy_slot(
        self, tmp_path: Path, lock_env: Path
    ) -> None:
        result: dict[str, object] = {}

        def run_row() -> None:
            result["out"] = rtc.run_command("cargo check", tmp_path, 30)
            result["done_at"] = time.monotonic()

        with sem.acquire_heavy_capability_slot(
            slot_count=1, lock_dir=lock_env, provider_id="test", capability="holder"
        ) as held:
            assert held == 1
            worker = threading.Thread(target=run_row)
            worker.start()
            time.sleep(0.6)
            assert "done_at" not in result
            released_at = time.monotonic()
        worker.join(timeout=10)

        assert result["done_at"] >= released_at  # type: ignore[operator]
        code, _ = result["out"]  # type: ignore[misc]
        assert code == 0

    def test_nested_row_reuses_parent_slot(
        self, tmp_path: Path, lock_env: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("D3NEXUS_HEAVY_SLOT_HELD_DIR", str(lock_env.resolve()))
        with sem.acquire_heavy_capability_slot(
            slot_count=1, lock_dir=lock_env, provider_id="test", capability="parent"
        ):
            code, _ = rtc.run_command("cargo test", tmp_path, 10)

        assert code == 0
