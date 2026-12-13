"""TDD suite for the warm-base stale Cargo unit sweep on the base `target/` (#2390)."""

from __future__ import annotations

from collections.abc import Callable
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
STORAGE_PATH = REPO_ROOT / "scripts" / "_worktree_storage.py"

LIVE = "aaaaaaaaaaaaaaaa"
DEAD = "dddddddddddddddd"
OLD_NS = 1_100_000_000 * 1_000_000_000
NEW_NS = 1_700_000_000 * 1_000_000_000
JSON_FLAG = "--message-format=json-render-diagnostics"


def _load_storage() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "_rwc_sweep_worktree_storage", STORAGE_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["_rwc_sweep_worktree_storage"] = module
    spec.loader.exec_module(module)
    return module


ws = _load_storage()


def _git_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_AUTHOR_NAME="Sweep Test",
        GIT_AUTHOR_EMAIL="sweep@example.invalid",
        GIT_COMMITTER_NAME="Sweep Test",
        GIT_COMMITTER_EMAIL="sweep@example.invalid",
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


def _write(path: Path, content: str = "x", *, mtime_ns: int = NEW_NS) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    os.utime(path, ns=(mtime_ns, mtime_ns))
    return path


def _make_debug(root: Path) -> Path:
    """Create an empty `target/debug` that already carries Cargo's build lock file."""
    debug = root / "target" / "debug"
    for sub in ("deps", "examples", "build", ".fingerprint", "incremental"):
        (debug / sub).mkdir(parents=True)
    (debug / ".cargo-lock").write_text("", encoding="utf-8")
    return debug


def _lib_unit(
    debug: Path,
    crate: str,
    hash_hex: str,
    *,
    mtime_ns: int = NEW_NS,
    incremental_id: str | None = None,
) -> dict[str, Path]:
    """Create one compiled lib unit: deps files, a fingerprint dir, and optionally an
    incremental dir whose object file is a hard link to the unit's `deps` object."""
    deps = debug / "deps"
    paths = {
        "rlib": _write(
            deps / f"lib{crate}-{hash_hex}.rlib", f"rlib {hash_hex}", mtime_ns=mtime_ns
        ),
        "rmeta": _write(
            deps / f"lib{crate}-{hash_hex}.rmeta",
            f"rmeta {hash_hex}",
            mtime_ns=mtime_ns,
        ),
        "dep_info": _write(deps / f"{crate}-{hash_hex}.d", "d", mtime_ns=mtime_ns),
        "object": _write(
            deps / f"{crate}-{hash_hex}.cgu0.tmp1.rcgu.o",
            f"object {hash_hex}" * 512,
            mtime_ns=mtime_ns,
        ),
    }
    fp_dir = debug / ".fingerprint" / f"{crate}-{hash_hex}"
    _write(fp_dir / "invoked.timestamp", "t", mtime_ns=mtime_ns)
    _write(fp_dir / f"lib-{crate}", "0123456789abcdef", mtime_ns=mtime_ns)
    _write(fp_dir / f"lib-{crate}.json", "{}", mtime_ns=mtime_ns)
    paths["fingerprint"] = fp_dir
    if incremental_id is not None:
        session = debug / "incremental" / f"{crate}-{incremental_id}" / "s-abc-def"
        session.mkdir(parents=True)
        _write(session / "dep-graph.bin", "graph" * 256, mtime_ns=mtime_ns)
        os.link(paths["object"], session / "cgu0.o")
        paths["incremental"] = session.parent
    return paths


def _artifact(*filenames: Path, executable: Path | None = None) -> str:
    return json.dumps(
        {
            "reason": "compiler-artifact",
            "fresh": True,
            "filenames": [str(p) for p in filenames],
            "executable": str(executable) if executable else None,
        }
    )


def _log(*lines: str, success: bool = True) -> str:
    finished = json.dumps({"reason": "build-finished", "success": success})
    return "\n".join((*lines, finished)) + "\n"


def _sweep(debug: Path, *logs: str, **kwargs: object):
    kwargs.setdefault("list_processes", list)
    return ws.sweep_stale_rust_units(debug.parent, list(logs), **kwargs)


def _allocated_by_inode(root: Path) -> dict[tuple[int, int], int]:
    out: dict[tuple[int, int], int] = {}
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            st = os.lstat(os.path.join(dirpath, name))
            out[(st.st_dev, st.st_ino)] = st.st_blocks * 512
    return out


def _tree(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*")}


class TestObservation2390StaleUnitSweep:
    def test_removes_unit_hashes_the_warm_steps_did_not_report(
        self, tmp_path: Path
    ) -> None:
        debug = _make_debug(tmp_path)
        live = _lib_unit(debug, "demo", LIVE)
        dead = _lib_unit(debug, "demo", DEAD)
        live_script = _write(debug / "build" / f"demo-{LIVE}" / "build-script-build")
        dead_out = _write(debug / "build" / f"demo-{DEAD}" / "out" / "gen.rs")
        live_example = _write(debug / "examples" / f"libex-{LIVE}.rmeta")
        dead_example = _write(debug / "examples" / f"ex-{DEAD}.cgu0.tmp1.rcgu.o")
        unhashed = _write(debug / "deps" / "libplain.dylib")

        result = _sweep(
            debug, _log(_artifact(live["rmeta"]), _artifact(live_script, live_example))
        )

        assert result.status == "swept", result.detail
        for path in (*live.values(), live_script, live_example, unhashed):
            assert path.exists(), f"live entry removed: {path}"
        for path in (*dead.values(), dead_out.parent.parent, dead_example):
            assert not path.exists(), f"stale entry kept: {path}"
        # 4 deps files + 1 fingerprint dir + 1 build dir + 1 examples file
        assert result.entries == 7
        assert result.bytes_freed > 0

    def test_fresh_artifact_with_an_old_mtime_is_kept(self, tmp_path: Path) -> None:
        """Cargo never rewrites a fresh unit, so age must not decide what is stale."""
        debug = _make_debug(tmp_path)
        live = _lib_unit(debug, "demo", LIVE, mtime_ns=OLD_NS, incremental_id="1live")
        dead = _lib_unit(debug, "demo", DEAD, mtime_ns=NEW_NS, incremental_id="2dead")

        result = _sweep(debug, _log(_artifact(live["rlib"], live["rmeta"])))

        assert result.status == "swept", result.detail
        assert all(path.exists() for path in live.values())
        assert not any(path.exists() for path in dead.values())

    def test_hard_linked_objects_are_counted_once_and_only_when_freed(
        self, tmp_path: Path
    ) -> None:
        debug = _make_debug(tmp_path)
        live = _lib_unit(debug, "demo", LIVE, incremental_id="1live")
        dead = _lib_unit(debug, "demo", DEAD, incremental_id="2dead")
        # A stale object that a kept incremental dir still links to is not freed.
        shared = _write(debug / "deps" / f"other-{DEAD}.cgu9.tmp1.rcgu.o", "s" * 9000)
        os.link(shared, live["incremental"] / "s-abc-def" / "cgu9.o")
        assert os.lstat(dead["object"]).st_nlink == 2
        before = _allocated_by_inode(debug)

        result = _sweep(debug, _log(_artifact(live["rmeta"])))

        after = _allocated_by_inode(debug)
        assert result.status == "swept", result.detail
        assert not dead["incremental"].exists()
        assert live["incremental"].is_dir()
        assert not shared.exists()
        assert (live["incremental"] / "s-abc-def" / "cgu9.o").is_file()
        assert result.bytes_freed == sum(
            size for inode, size in before.items() if inode not in after
        )

    @pytest.mark.parametrize(
        ("name", "deps_twin"),
        [
            pytest.param("server", f"server-{LIVE}", id="binary"),
            pytest.param(
                "d3n-speech-worker", f"d3n_speech_worker-{LIVE}", id="hyphenated-binary"
            ),
            pytest.param("libpm.dylib", f"libpm-{LIVE}.dylib", id="proc-macro"),
            pytest.param("libcd.dylib", "libcd.dylib", id="cdylib-without-hash"),
            pytest.param("deps/libmix.rlib", "libmix.rlib", id="reported-in-deps"),
        ],
    )
    def test_uplifted_copy_is_matched_to_its_deps_twin_by_content(
        self, tmp_path: Path, name: str, deps_twin: str
    ) -> None:
        """Cargo reports root bins and dylibs by their uplifted path only, and on macOS
        the uplifted file is a copy, not a hard link."""
        debug = _make_debug(tmp_path)
        lib = _lib_unit(debug, "demo", "bbbbbbbbbbbbbbbb")
        uplifted = _write(debug / name, "live payload")
        twin = _write(debug / "deps" / deps_twin, "live payload", mtime_ns=OLD_NS)
        stale = debug / "deps" / deps_twin.replace(LIVE, DEAD)
        if stale != twin:
            _write(stale, "dead payload")
        # No hashed artifact carries this hash, so nothing proves the unit is stale.
        unproven = debug / ".fingerprint" / "cd-1111111111111111"
        _write(unproven / "lib-cd", "0123456789abcdef")
        assert uplifted == twin or os.lstat(uplifted).st_ino != os.lstat(twin).st_ino

        result = _sweep(
            debug,
            _log(_artifact(lib["rmeta"]), _artifact(uplifted, executable=uplifted)),
        )

        assert result.status == "swept", result.detail
        assert twin.is_file()
        assert unproven.is_dir()
        assert stale.exists() == (stale == twin)

    def test_unlinked_incremental_dir_follows_its_fingerprint_window(
        self, tmp_path: Path
    ) -> None:
        """Check-mode bin and test units leave no hard link; the directory mtime falls
        between `invoked.timestamp` and the fingerprint file of the unit that wrote it."""
        debug = _make_debug(tmp_path)
        live = _lib_unit(debug, "demo", LIVE)
        _lib_unit(debug, "demo", DEAD)
        # A stale unit compiled alongside the live one must not condemn the live dir.
        overlapping = "eeeeeeeeeeeeeeee"
        _lib_unit(debug, "demo", overlapping)
        second = 1_000_000_000
        windows = {
            LIVE: 1_000 * second,
            overlapping: 1_000 * second,
            DEAD: 2_000 * second,
        }
        for hash_hex, start_ns in windows.items():
            fp_dir = debug / ".fingerprint" / f"demo-{hash_hex}"
            os.utime(fp_dir / "invoked.timestamp", ns=(start_ns, start_ns))
            end_ns = start_ns + 10 * second
            os.utime(fp_dir / "lib-demo", ns=(end_ns, end_ns))
        dirs = {}
        for label, at_ns in (
            ("live", windows[LIVE] + 5 * second),
            ("dead", windows[DEAD] + 5 * second),
            ("unknown", 3_000 * second),
        ):
            inc = debug / "incremental" / f"demo-{label}"
            _write(inc / "s-abc-def" / "query-cache.bin", "cache")
            os.utime(inc, ns=(at_ns, at_ns))
            dirs[label] = inc

        result = _sweep(debug, _log(_artifact(live["rmeta"])))

        assert result.status == "swept", result.detail
        assert dirs["live"].is_dir()
        assert dirs["unknown"].is_dir()
        assert not dirs["dead"].exists()

    def test_dry_run_reports_without_deleting(self, tmp_path: Path) -> None:
        debug = _make_debug(tmp_path)
        live = _lib_unit(debug, "demo", LIVE)
        _lib_unit(debug, "demo", DEAD, incremental_id="2dead")
        before = _tree(debug)

        result = _sweep(debug, _log(_artifact(live["rmeta"])), dry_run=True)

        assert result.status == "dry_run"
        assert (result.entries, result.bytes_freed > 0) == (6, True)
        assert _tree(debug) == before

    @pytest.mark.parametrize(
        "case",
        [
            "step_did_not_finish",
            "no_artifact_under_target",
            "unmatched_uplifted_artifact",
            "cargo_holds_build_lock",
            "no_cargo_build_lock",
            "rustc_running_in_target",
            "process_scan_failed",
        ],
    )
    def test_refuses_to_sweep_when_safety_cannot_be_shown(
        self, tmp_path: Path, case: str
    ) -> None:
        debug = _make_debug(tmp_path)
        live = _lib_unit(debug, "demo", LIVE)
        _lib_unit(debug, "demo", DEAD, incremental_id="2dead")
        logs = [_log(_artifact(live["rmeta"]))]
        processes: Callable[[], list[str] | None] = list
        held = None
        if case == "step_did_not_finish":
            logs.append(_log(_artifact(live["rmeta"]), success=False))
        elif case == "no_artifact_under_target":
            logs = [_log(_artifact(tmp_path / "elsewhere" / f"libdemo-{LIVE}.rmeta"))]
        elif case == "unmatched_uplifted_artifact":
            logs.append(_log(_artifact(_write(debug / "server", "no twin in deps"))))
        elif case == "cargo_holds_build_lock":
            held = (debug / ".cargo-lock").open("a")
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        elif case == "no_cargo_build_lock":
            (debug / ".cargo-lock").unlink()
        elif case == "rustc_running_in_target":
            processes = lambda: [
                f"/toolchain/bin/rustc --crate-name demo --out-dir {debug}/deps"
            ]
        elif case == "process_scan_failed":
            processes = lambda: None
        before = _tree(debug)

        try:
            result = _sweep(debug, *logs, list_processes=processes)
        finally:
            if held is not None:
                held.close()

        assert result.status == "skipped"
        assert result.detail
        assert (result.entries, result.bytes_freed) == (0, 0)
        assert _tree(debug) == before


def _make_repo(root: Path) -> Path:
    repo = root / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "Cargo.toml").write_text("[workspace]\n", encoding="utf-8")
    (repo / ".gitignore").write_text("/target\n", encoding="utf-8")
    (repo / "src" / "a.rs").write_text("// a\n", encoding="utf-8")
    _git(repo, "init", "-q", "-b", "develop")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    return repo


class TestObservation2390WarmBaseWiring:
    STEPS = (
        (("cargo", "fetch", "--locked"), True),
        (("cargo", "build", "--workspace"), True),
        (("cargo", "clippy", "--workspace", "--", "-D", "warnings"), False),
    )

    @staticmethod
    def _env(tmp_path: Path, **extra: str) -> dict[str, str]:
        return {"D3NEXUS_CACHE_ROOT": str(tmp_path / "cache"), **extra}

    def test_sweeps_inside_the_warm_run_and_reports_counts(
        self, tmp_path: Path
    ) -> None:
        repo = _make_repo(tmp_path)
        debug = _make_debug(repo)
        live = _lib_unit(debug, "demo", LIVE)
        dead = _lib_unit(debug, "demo", DEAD, incremental_id="2dead")
        plain: list[tuple[str, ...]] = []
        captured: list[tuple[str, ...]] = []
        lock_path = ws.warm_lock_path(repo, "rust", self._env(tmp_path))

        def capture(argv: tuple[str, ...], cwd: Path) -> tuple[int, str]:
            captured.append(argv)
            with lock_path.open("a") as probe, pytest.raises(OSError):
                fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return 0, _log(_artifact(live["rmeta"]))

        result = ws.warm_base(
            repo,
            steps=self.STEPS,
            env=self._env(tmp_path),
            runner=lambda argv, cwd: plain.append(argv) or 0,
            capture=capture,
        )

        assert result.status == "warmed"
        assert plain == [("cargo", "fetch", "--locked")]
        assert captured == [
            ("cargo", "build", JSON_FLAG, "--workspace"),
            ("cargo", "clippy", JSON_FLAG, "--workspace", "--", "-D", "warnings"),
        ]
        assert result.sweep is not None
        assert result.sweep.status == "swept", result.sweep.detail
        assert result.sweep.entries == 6
        assert result.sweep.bytes_freed > 0
        assert not dead["rlib"].exists()
        assert live["rlib"].is_file()
        assert (repo / ws.WARM_STAMP_REL).is_file()

    @pytest.mark.parametrize(
        ("stack", "switch"),
        [
            pytest.param("rust", "0", id="rust-opted-out"),
            pytest.param("dart", "", id="dart-never-swept"),
        ],
    )
    def test_leaves_target_alone_when_disabled_or_not_rust(
        self, tmp_path: Path, stack: str, switch: str
    ) -> None:
        repo = _make_repo(tmp_path)
        debug = _make_debug(repo)
        _lib_unit(debug, "demo", DEAD, incremental_id="2dead")
        before = _tree(debug)
        seen: list[tuple[str, ...]] = []

        result = ws.warm_base(
            repo,
            stack=stack,
            steps=self.STEPS,
            env=self._env(tmp_path, D3NEXUS_WARM_SWEEP=switch),
            runner=lambda argv, cwd: seen.append(argv) or 0,
            capture=lambda argv, cwd: pytest.fail(f"captured {argv}"),
        )

        assert result.status == "warmed"
        assert seen == [argv for argv, _required in self.STEPS]
        assert _tree(debug) == before
        assert result.sweep == (
            ws.SweepResult("disabled", "D3NEXUS_WARM_SWEEP=0")
            if stack == "rust"
            else None
        )

    @pytest.mark.parametrize("switch", ["dry-run", "dry_run", " Dry-Run "])
    def test_dry_run_switch_keeps_every_entry(
        self, tmp_path: Path, switch: str
    ) -> None:
        repo = _make_repo(tmp_path)
        debug = _make_debug(repo)
        live = _lib_unit(debug, "demo", LIVE)
        _lib_unit(debug, "demo", DEAD)
        before = _tree(debug)

        result = ws.warm_base(
            repo,
            steps=self.STEPS,
            env=self._env(tmp_path, D3NEXUS_WARM_SWEEP=switch),
            runner=lambda argv, cwd: 0,
            capture=lambda argv, cwd: (0, _log(_artifact(live["rmeta"]))),
        )

        assert result.sweep is not None
        assert (result.sweep.status, result.sweep.entries) == ("dry_run", 5)
        assert _tree(debug) == before

    def test_injected_runner_without_capture_never_sweeps(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        debug = _make_debug(repo)
        _lib_unit(debug, "demo", DEAD)
        before = _tree(debug)

        result = ws.warm_base(
            repo, steps=self.STEPS, env=self._env(tmp_path), runner=lambda a, c: 0
        )

        assert result.status == "warmed"
        assert result.sweep is not None and result.sweep.status == "skipped"
        assert _tree(debug) == before

    def test_cli_prints_sweep_counts_next_to_warm_status(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setattr(
            ws,
            "warm_base",
            lambda *a, **k: ws.WarmResult(
                "warmed", "abc123", ws.SweepResult("swept", "", 3, 4096)
            ),
        )

        assert ws.main(["warm-base", "--repo-root", str(tmp_path)]) == 0

        lines = capsys.readouterr().out.splitlines()
        assert "WARM_STATUS=warmed" in lines
        assert "WARM_SWEEP_STATUS=swept" in lines
        assert "WARM_SWEEP_ENTRIES=3" in lines
        assert "WARM_SWEEP_BYTES=4096" in lines


CARGO_FILES = {
    "Cargo.toml": '[workspace]\nresolver = "2"\nmembers = ["common", "a", "b", "cd"]\n',
    "common/Cargo.toml": (
        '[package]\nname = "common-lib"\nversion = "0.1.0"\nedition = "2021"\n'
        "[features]\nx = []\n"
    ),
    "common/src/lib.rs": (
        "pub fn base() -> i32 { 1 }\n"
        '#[cfg(feature = "x")]\npub fn extra() -> i32 { 2 }\n'
    ),
    "a/Cargo.toml": (
        '[package]\nname = "a"\nversion = "0.1.0"\nedition = "2021"\n'
        '[dependencies]\ncommon-lib = { path = "../common", features = ["x"] }\n'
    ),
    "a/build.rs": 'fn main() { println!("cargo:rerun-if-changed=build.rs"); }\n',
    "a/src/lib.rs": "pub fn a() -> i32 { common_lib::base() + common_lib::extra() }\n",
    "a/src/main.rs": 'fn main() { println!("{}", a::a()); }\n',
    "a/src/bin/side-tool.rs": 'fn main() { println!("{}", a::a()); }\n',
    "a/tests/integ.rs": "#[test]\nfn it() { assert_eq!(a::a(), 3); }\n",
    "b/Cargo.toml": (
        '[package]\nname = "b"\nversion = "0.1.0"\nedition = "2021"\n'
        '[dependencies]\ncommon-lib = { path = "../common" }\n'
    ),
    "b/src/lib.rs": "pub fn b() -> i32 { common_lib::base() }\n",
    "b/examples/ex.rs": 'fn main() { println!("{}", b::b()); }\n',
    "b/examples/dash-ex.rs": 'fn main() { println!("{}", b::b()); }\n',
    "cd/Cargo.toml": (
        '[package]\nname = "cd"\nversion = "0.1.0"\nedition = "2021"\n'
        '[lib]\ncrate-type = ["cdylib"]\n'
    ),
    "cd/src/lib.rs": '#[no_mangle]\npub extern "C" fn cd_f() -> i32 { 5 }\n',
    ".gitignore": "/target\n",
}
SWEPT_DIRS = ("deps", "examples", "build", ".fingerprint", "incremental")


def _entries(debug: Path) -> set[str]:
    return {f"{sub}/{name}" for sub in SWEPT_DIRS for name in os.listdir(debug / sub)}


@pytest.mark.skipif(shutil.which("cargo") is None, reason="cargo is not installed")
def test_real_cargo_rewarm_removes_exactly_the_generations_other_commands_added(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Against the installed Cargo: a clean warm removes nothing, a later warm removes
    precisely what narrower commands added, and every warm unit is still fresh."""
    for key in ("CARGO_TARGET_DIR", "CARGO_BUILD_TARGET", "RUSTFLAGS", "RUSTC_WRAPPER"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv("D3NEXUS_WARM_SWEEP", raising=False)
    monkeypatch.setenv("CARGO_INCREMENTAL", "1")
    repo = (tmp_path / "repo").resolve()
    for rel, content in CARGO_FILES.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(content, encoding="utf-8")
    subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=repo, check=True)
    _git(repo, "init", "-q", "-b", "develop")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    env = {**os.environ, "D3NEXUS_CACHE_ROOT": str(tmp_path / "cache")}
    debug = repo / "target" / "debug"

    first = ws.warm_base(repo, env=env)

    assert first.status == "warmed", first.detail
    assert first.sweep is not None
    assert (first.sweep.status, first.sweep.entries) == ("swept", 0), first.sweep
    clean = _entries(debug)

    time.sleep(1.5)  # keep the next generation outside the first warm's time windows
    for argv in (
        ("cargo", "build", "-p", "b", "--all-targets"),
        ("cargo", "test", "-p", "b", "--no-run"),
        ("cargo", "clippy", "-p", "b", "--all-targets"),
    ):
        subprocess.run(argv, cwd=repo, check=True, capture_output=True)
    added = _entries(debug) - clean
    assert any(name.startswith("incremental/") for name in added)
    assert any(name.startswith("deps/") for name in added)

    second = ws.warm_base(repo, env=env)

    assert second.status == "warmed", second.detail
    assert second.sweep is not None
    assert second.sweep.status == "swept", second.sweep
    assert _entries(debug) == clean
    assert second.sweep.entries == len(added)
    assert second.sweep.bytes_freed > 0
    for argv, _required in ws.WARM_STEPS["rust"][1:]:
        proc = subprocess.run(
            (*argv[:2], "--message-format=json", *argv[2:]),
            cwd=repo,
            check=True,
            capture_output=True,
            text=True,
        )
        rebuilt = [
            msg["target"]["name"]
            for msg in map(json.loads, proc.stdout.splitlines())
            if msg["reason"] == "compiler-artifact" and not msg["fresh"]
        ]
        assert rebuilt == [], f"{' '.join(argv)} rebuilt {rebuilt}"
