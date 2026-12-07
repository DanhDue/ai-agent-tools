"""TDD regression suite for v1.4.2 worker-pool mtime mirroring (#2312) and sccache gating (#2314)."""

from __future__ import annotations

import importlib
import os
from pathlib import Path
import stat
import subprocess
import sys
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"

BASE_SRC_NS = 1_100_000_000 * 1_000_000_000
FINGERPRINT_NS = 1_200_000_000 * 1_000_000_000
OLDER_BIN_NS = 1_150_000_000 * 1_000_000_000
MID_BIN_NS = 1_175_000_000 * 1_000_000_000
NEWEST_BIN_NS = 1_200_000_000 * 1_000_000_000

CACHE_ENV_KEYS = (
    "CARGO_HOME",
    "RUSTUP_HOME",
    "RUSTC_WRAPPER",
    "SCCACHE_DIR",
    "SCCACHE_CACHE_SIZE",
    "SCCACHE_BASEDIRS",
    "D3NEXUS_SCCACHE",
    "D3NEXUS_CACHE_ROOT",
    "D3NEXUS_MTIME_MIRROR",
    "REAL_HOME",
    "CARGO_INCREMENTAL",
)


def _import_from(directory: Path, name: str) -> ModuleType:
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
    return importlib.import_module(name)


ws = _import_from(SCRIPTS_DIR, "_worktree_storage")
pool = _import_from(DEV_IMPL_SCRIPTS, "manage_worker_pool")


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in CACHE_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


def _git_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_AUTHOR_NAME="Pool Test",
        GIT_AUTHOR_EMAIL="pool@example.invalid",
        GIT_COMMITTER_NAME="Pool Test",
        GIT_COMMITTER_EMAIL="pool@example.invalid",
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


def _mtime_ns(path: Path) -> int:
    return os.lstat(path).st_mtime_ns


def _make_rust_epic_fixture(tmp_path: Path) -> tuple[Path, Path, str, str]:
    """Create a primary Rust git repo and an epic worktree with a warmed `target/`."""
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / ".gitignore").write_text(
        "/target\n/.worktrees/\n/.devtool/state/\n",
        encoding="utf-8",
    )
    (repo / "Cargo.toml").write_text(
        '[package]\nname = "demo"\nversion = "0.1.0"\nedition = "2021"\n',
        encoding="utf-8",
    )
    (repo / "src" / "lib.rs").write_text(
        "pub fn alpha() -> i32 { 1 }\n", encoding="utf-8"
    )
    (repo / "src" / "other.rs").write_text(
        "pub fn beta() -> i32 { 2 }\n", encoding="utf-8"
    )

    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "Pool Test")
    _git(repo, "config", "user.email", "pool@example.invalid")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[DEMO] Initial Rust crate")

    epic_dir = "rust_pool_epic"
    epic_slug = "rust-pool-epic"
    main_wt = repo / ".worktrees" / epic_dir
    main_wt.parent.mkdir(parents=True, exist_ok=True)
    _git(repo, "worktree", "add", "-q", str(main_wt), "-b", f"epic/{epic_slug}", "main")

    # Age tracked files in main_wt to represent pre-build source mtimes (as after bootstrap-seed).
    for rel in _git(main_wt, "ls-files").splitlines():
        os.utime(main_wt / rel, ns=(BASE_SRC_NS, BASE_SRC_NS))

    # Populate gitignored `target/` in main_wt with a newer fingerprint timestamp.
    fp_file = (
        main_wt
        / "target"
        / "debug"
        / ".fingerprint"
        / "demo-0123456789abcdef"
        / "invoked.timestamp"
    )
    fp_file.parent.mkdir(parents=True, exist_ok=True)
    fp_file.write_text("started\n", encoding="utf-8")
    os.utime(fp_file, ns=(FINGERPRINT_NS, FINGERPRINT_NS))

    return repo, main_wt, epic_dir, epic_slug


def _write_file_with_mtime(
    path: Path,
    content: str = "bin",
    *,
    mtime_ns: int,
    executable: bool = False,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    mode = 0o755 if executable else 0o644
    path.chmod(mode)
    os.utime(path, ns=(mtime_ns, mtime_ns))
    return path


class TestObservation2312PoolMtimeMirrorAndDepsPrune:
    def test_init_slots_mirrors_source_mtimes_after_cow_cloning_target(
        self, tmp_path: Path
    ) -> None:
        repo, _main_wt, epic_dir, epic_slug = _make_rust_epic_fixture(tmp_path)

        slots = pool.init_slots(repo, epic_dir, epic_slug, pool_size=2)

        assert len(slots) == 2
        for slot_wt in slots:
            assert (slot_wt / "target").is_dir()
            assert not (slot_wt / "target").is_symlink()
            fp = (
                slot_wt
                / "target"
                / "debug"
                / ".fingerprint"
                / "demo-0123456789abcdef"
                / "invoked.timestamp"
            )
            assert fp.is_file()
            assert _mtime_ns(slot_wt / "src" / "lib.rs") == BASE_SRC_NS
            assert _mtime_ns(slot_wt / "src" / "other.rs") == BASE_SRC_NS
            assert _mtime_ns(slot_wt / "Cargo.toml") == BASE_SRC_NS
            assert _mtime_ns(slot_wt / "src" / "lib.rs") < _mtime_ns(fp)

    def test_sync_slot_reset_mirrors_clean_mtimes_and_skips_dirty_files(
        self, tmp_path: Path
    ) -> None:
        repo, main_wt, epic_dir, epic_slug = _make_rust_epic_fixture(tmp_path)
        slot1, slot2 = pool.init_slots(repo, epic_dir, epic_slug, pool_size=2)

        # Simulate Wave 1 commit in slot-1 and merge into main_wt.
        (slot1 / "src" / "lib.rs").write_text(
            "pub fn alpha() -> i32 { 42 }\n", encoding="utf-8"
        )
        _git(slot1, "add", "src/lib.rs")
        _git(slot1, "commit", "-q", "-m", "[RUST-POOL-EPIC] Update alpha")
        assert pool.merge_slot(repo, epic_dir, epic_slug, slot=1)

        merged_lib_ns = _mtime_ns(main_wt / "src" / "lib.rs")
        assert merged_lib_ns > FINGERPRINT_NS
        assert _mtime_ns(main_wt / "src" / "other.rs") == BASE_SRC_NS

        # Simulate a dirty edit in main_wt on Cargo.toml with an artificial old mtime;
        # mirror_source_mtimes must NOT copy dirty base mtimes onto slot-2.
        (main_wt / "Cargo.toml").write_text(
            '[package]\nname = "demo"\nversion = "0.1.1"\nedition = "2021"\n',
            encoding="utf-8",
        )
        os.utime(main_wt / "Cargo.toml", ns=(1_000_000_000, 1_000_000_000))
        # Stamp slot2/src/other.rs to a newer timestamp before sync_slot reset to prove re-mirroring.
        os.utime(slot2 / "src" / "other.rs", ns=(merged_lib_ns, merged_lib_ns))

        assert pool.sync_slot(
            repo,
            epic_dir,
            epic_slug,
            slot=2,
            task_id="task_02_wave2",
            active_wave=2,
            status="working",
            reset_worktree=True,
        )

        # Untouched tracked file is re-mirrored back to BASE_SRC_NS (< FINGERPRINT_NS).
        assert _mtime_ns(slot2 / "src" / "other.rs") == BASE_SRC_NS
        # Updated Wave 1 file inherits main_wt's merged mtime (> FINGERPRINT_NS) so Cargo rebuilds it.
        assert _mtime_ns(slot2 / "src" / "lib.rs") == merged_lib_ns
        # Dirty file in main_wt was excluded from mirroring.
        assert _mtime_ns(slot2 / "Cargo.toml") != 1_000_000_000

    def test_link_shared_caches_respects_mtime_mirror_opt_out(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repo, _main_wt, epic_dir, epic_slug = _make_rust_epic_fixture(tmp_path)
        monkeypatch.setenv("D3NEXUS_MTIME_MIRROR", "0")

        slots = pool.init_slots(repo, epic_dir, epic_slug, pool_size=1)

        assert _mtime_ns(slots[0] / "src" / "lib.rs") > FINGERPRINT_NS

    def test_prune_duplicate_rust_test_binaries_keeps_newest_libs_and_distinct_units(
        self, tmp_path: Path
    ) -> None:
        debug_dir = tmp_path / "target" / "debug"
        deps_dir = debug_dir / "deps"
        fp_dir = debug_dir / ".fingerprint"

        # 1. Fingerprint-less test binaries: 3 hashes for `wallet_tests`, keep only newest.
        _write_file_with_mtime(
            deps_dir / "wallet_tests-1111111111111111",
            mtime_ns=OLDER_BIN_NS,
            executable=True,
        )
        _write_file_with_mtime(
            deps_dir / "wallet_tests-1111111111111111.d", mtime_ns=OLDER_BIN_NS
        )
        _write_file_with_mtime(
            deps_dir / "wallet_tests-2222222222222222",
            mtime_ns=MID_BIN_NS,
            executable=True,
        )
        _write_file_with_mtime(
            deps_dir / "wallet_tests-2222222222222222.d", mtime_ns=MID_BIN_NS
        )
        _write_file_with_mtime(
            deps_dir / "wallet_tests-3333333333333333",
            mtime_ns=NEWEST_BIN_NS,
            executable=True,
        )
        _write_file_with_mtime(
            deps_dir / "wallet_tests-3333333333333333.d", mtime_ns=NEWEST_BIN_NS
        )

        # 2. Multi-version .rlib / .rmeta / proc-macro .dylib / .so MUST NEVER be pruned.
        keep_artifacts = [
            _write_file_with_mtime(
                deps_dir / "libsyn-aaaaaaaaaaaaaaaa.rlib", mtime_ns=OLDER_BIN_NS
            ),
            _write_file_with_mtime(
                deps_dir / "libsyn-bbbbbbbbbbbbbbbb.rlib", mtime_ns=NEWEST_BIN_NS
            ),
            _write_file_with_mtime(
                deps_dir / "libsyn-aaaaaaaaaaaaaaaa.rmeta", mtime_ns=OLDER_BIN_NS
            ),
            _write_file_with_mtime(
                deps_dir / "libmacro-cccccccccccccccc.dylib",
                mtime_ns=OLDER_BIN_NS,
                executable=True,
            ),
            _write_file_with_mtime(
                deps_dir / "libmacro-dddddddddddddddd.dylib",
                mtime_ns=NEWEST_BIN_NS,
                executable=True,
            ),
            _write_file_with_mtime(
                deps_dir / "libmacro_linux-eeeeeeeeeeeeeeee.so",
                mtime_ns=OLDER_BIN_NS,
                executable=True,
            ),
            _write_file_with_mtime(
                deps_dir / "libmacro_linux-ffffffffffffffff.so",
                mtime_ns=NEWEST_BIN_NS,
                executable=True,
            ),
        ]

        # 3. Distinct Cargo units sharing stem `demo` (lib-test, bin, bin-test) + 1 superseded lib-test.
        for hash_hex, unit_json, ts in (
            ("00000000000000a0", "test-lib-demo.json", OLDER_BIN_NS),
            ("00000000000000a1", "test-lib-demo.json", NEWEST_BIN_NS),
            ("00000000000000b1", "bin-demo.json", MID_BIN_NS),
            ("00000000000000c1", "test-bin-demo.json", MID_BIN_NS + 100),
        ):
            _write_file_with_mtime(
                deps_dir / f"demo-{hash_hex}", mtime_ns=ts, executable=True
            )
            _write_file_with_mtime(deps_dir / f"demo-{hash_hex}.d", mtime_ns=ts)
            unit_file = fp_dir / f"demo-{hash_hex}" / unit_json
            unit_file.parent.mkdir(parents=True, exist_ok=True)
            unit_file.write_text("{}", encoding="utf-8")

        pruned = ws.prune_duplicate_rust_test_binaries(deps_dir)

        assert pruned == [
            "demo-00000000000000a0",
            "wallet_tests-1111111111111111",
            "wallet_tests-2222222222222222",
        ]
        assert not (deps_dir / "wallet_tests-1111111111111111").exists()
        assert not (deps_dir / "wallet_tests-1111111111111111.d").exists()
        assert not (deps_dir / "wallet_tests-2222222222222222").exists()
        assert not (deps_dir / "wallet_tests-2222222222222222.d").exists()
        assert (deps_dir / "wallet_tests-3333333333333333").is_file()
        assert (deps_dir / "wallet_tests-3333333333333333.d").is_file()

        # Superseded test-lib-demo hash is removed, while all 3 live distinct units remain.
        assert not (deps_dir / "demo-00000000000000a0").exists()
        assert not (deps_dir / "demo-00000000000000a0.d").exists()
        assert (deps_dir / "demo-00000000000000a1").is_file()
        assert (deps_dir / "demo-00000000000000b1").is_file()
        assert (deps_dir / "demo-00000000000000c1").is_file()

        for artifact in keep_artifacts:
            assert artifact.is_file(), (
                f"expected library artifact preserved: {artifact}"
            )

    def test_sync_slot_prunes_superseded_rust_test_binaries_across_waves(
        self, tmp_path: Path
    ) -> None:
        repo, _main_wt, epic_dir, epic_slug = _make_rust_epic_fixture(tmp_path)
        (slot1,) = pool.init_slots(repo, epic_dir, epic_slug, pool_size=1)
        deps_dir = slot1 / "target" / "debug" / "deps"
        _write_file_with_mtime(
            deps_dir / "integ-aaaa1111aaaa1111", mtime_ns=OLDER_BIN_NS, executable=True
        )
        _write_file_with_mtime(
            deps_dir / "integ-aaaa1111aaaa1111.d", mtime_ns=OLDER_BIN_NS
        )
        _write_file_with_mtime(
            deps_dir / "integ-bbbb2222bbbb2222", mtime_ns=NEWEST_BIN_NS, executable=True
        )
        _write_file_with_mtime(
            deps_dir / "integ-bbbb2222bbbb2222.d", mtime_ns=NEWEST_BIN_NS
        )

        assert pool.sync_slot(
            repo,
            epic_dir,
            epic_slug,
            slot=1,
            task_id="task_wave_2",
            active_wave=2,
            status="working",
            reset_worktree=True,
        )

        assert not (deps_dir / "integ-aaaa1111aaaa1111").exists()
        assert not (deps_dir / "integ-aaaa1111aaaa1111.d").exists()
        assert (deps_dir / "integ-bbbb2222bbbb2222").is_file()


class TestObservation2314SccacheIncrementalGating:
    @pytest.fixture()
    def rust_homes(self, tmp_path: Path) -> dict[str, Path]:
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
        sccache.chmod(
            sccache.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
        )
        repo = tmp_path / "workspace_repo"
        (repo / ".git").mkdir(parents=True)
        (repo / "Cargo.toml").write_text("[workspace]\n", encoding="utf-8")
        slot_wt = repo / ".worktrees" / "epic-slot-1"
        (slot_wt / "crates" / "api").mkdir(parents=True)
        return {
            "real": real,
            "profile": profile,
            "bin": bin_dir,
            "sccache": sccache,
            "repo": repo,
            "slot_wt": slot_wt,
        }

    def _env(self, rust_homes: dict[str, Path], **extra: str) -> dict[str, str]:
        base = {
            "HOME": str(rust_homes["profile"]),
            "PATH": f"{rust_homes['bin']}:/usr/bin:/bin",
        }
        base.update(extra)
        return base

    def test_default_incremental_does_not_inject_sccache(
        self, rust_homes: dict[str, Path]
    ) -> None:
        out = ws.build_rust_cache_env(self._env(rust_homes), cwd=rust_homes["slot_wt"])

        assert out["CARGO_HOME"] == str(rust_homes["real"] / ".cargo")
        assert out["RUSTUP_HOME"] == str(rust_homes["real"] / ".rustup")
        assert "CARGO_BUILD_JOBS" in out
        assert "RUSTC_WRAPPER" not in out
        assert "SCCACHE_DIR" not in out
        assert "SCCACHE_CACHE_SIZE" not in out
        assert "SCCACHE_BASEDIRS" not in out
        assert "CARGO_INCREMENTAL" not in out

    def test_explicit_incremental_one_does_not_inject_sccache(
        self, rust_homes: dict[str, Path]
    ) -> None:
        out = ws.build_rust_cache_env(
            self._env(rust_homes, CARGO_INCREMENTAL="1"), cwd=rust_homes["repo"]
        )

        assert "RUSTC_WRAPPER" not in out
        assert out["CARGO_INCREMENTAL"] == "1"

    def test_explicit_d3nexus_sccache_opt_in_sets_non_incremental_and_shared_basedirs(
        self, rust_homes: dict[str, Path]
    ) -> None:
        from_repo = ws.build_rust_cache_env(
            self._env(rust_homes, D3NEXUS_SCCACHE="1"),
            cwd=rust_homes["repo"],
        )
        from_slot = ws.build_rust_cache_env(
            self._env(rust_homes, D3NEXUS_SCCACHE="1"),
            cwd=rust_homes["slot_wt"] / "crates" / "api",
        )
        from_pwd = ws.build_rust_cache_env(
            self._env(
                rust_homes,
                D3NEXUS_SCCACHE="1",
                PWD=str(rust_homes["slot_wt"]),
            )
        )

        expected_repo = str(rust_homes["repo"].resolve())
        for out in (from_repo, from_slot, from_pwd):
            assert out["RUSTC_WRAPPER"] == str(rust_homes["sccache"])
            assert out["CARGO_INCREMENTAL"] == "0"
            assert out["SCCACHE_DIR"] == str(
                rust_homes["real"] / ".cache" / "d3nexus" / "rust" / "sccache"
            )
            assert out["SCCACHE_CACHE_SIZE"] == "40G"
            assert out["SCCACHE_BASEDIRS"] == expected_repo

    def test_cold_non_incremental_auto_injects_sccache_and_respects_opt_out(
        self, rust_homes: dict[str, Path]
    ) -> None:
        cold = ws.build_rust_cache_env(
            self._env(rust_homes, CARGO_INCREMENTAL="0"),
            cwd=rust_homes["slot_wt"],
        )
        assert cold["RUSTC_WRAPPER"] == str(rust_homes["sccache"])
        assert cold["CARGO_INCREMENTAL"] == "0"
        assert cold["SCCACHE_BASEDIRS"] == str(rust_homes["repo"].resolve())

        opted_out = ws.build_rust_cache_env(
            self._env(rust_homes, CARGO_INCREMENTAL="0", D3NEXUS_SCCACHE="0"),
            cwd=rust_homes["slot_wt"],
        )
        assert "RUSTC_WRAPPER" not in opted_out
        assert "SCCACHE_DIR" not in opted_out
        assert "SCCACHE_BASEDIRS" not in opted_out

    def test_explicit_sccache_wrapper_and_explicit_basedirs_preserved(
        self, rust_homes: dict[str, Path]
    ) -> None:
        out = ws.build_rust_cache_env(
            self._env(
                rust_homes,
                RUSTC_WRAPPER=str(rust_homes["sccache"]),
                SCCACHE_BASEDIRS="/custom/basedirs",
            ),
            cwd=rust_homes["slot_wt"],
        )

        assert out["RUSTC_WRAPPER"] == str(rust_homes["sccache"])
        assert out["SCCACHE_DIR"] == str(
            rust_homes["real"] / ".cache" / "d3nexus" / "rust" / "sccache"
        )
        assert out["SCCACHE_CACHE_SIZE"] == "40G"
        assert out["SCCACHE_BASEDIRS"] == "/custom/basedirs"
        assert "CARGO_INCREMENTAL" not in out
