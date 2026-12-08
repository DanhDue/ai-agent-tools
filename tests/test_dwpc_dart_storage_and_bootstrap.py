"""Unit and Tier C1 integration tests for Dart worktree storage, relinking, mtimes, IDE restore, and DerivedData GC."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
STORAGE_PATH = REPO_ROOT / "scripts" / "_worktree_storage.py"
BOOKKEEPING_PATH = REPO_ROOT / "scripts" / "_bookkeeping_paths.py"

OLD_NS = 1_700_000_000 * 1_000_000_000
MID_NS = 1_700_000_500 * 1_000_000_000
NEWER_NS = 1_700_001_000 * 1_000_000_000


def _load_module(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ws: Any = _load_module("_dwpc_worktree_storage", STORAGE_PATH)
bk: Any = _load_module("_dwpc_bookkeeping_paths", BOOKKEEPING_PATH)

ALL_8_MANAGED_COLOR_KEYS: tuple[str, ...] = (
    "titleBar.activeBackground",
    "titleBar.inactiveBackground",
    "titleBar.activeForeground",
    "titleBar.inactiveForeground",
    "statusBar.background",
    "statusBar.inactiveBackground",
    "statusBar.foreground",
    "statusBar.inactiveForeground",
)


def _git_env(**extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_AUTHOR_NAME="DWPC Test",
        GIT_AUTHOR_EMAIL="dwpc@example.invalid",
        GIT_COMMITTER_NAME="DWPC Test",
        GIT_COMMITTER_EMAIL="dwpc@example.invalid",
    )
    env.update(extra)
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


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _init_dart_repo(
    root: Path,
    *,
    with_cargo: bool = False,
    codegen_cmd: list[str] | None = None,
) -> Path:
    _write(root / "pubspec.yaml", "name: app\nworkspace:\n  - packages/core\n")
    _write(root / "pubspec.lock", "packages:\n  core:\n    version: 1.0.0\n")
    _write(
        root / ".gitignore",
        ".dart_tool/\nbuild/\n*.g.dart\n*.freezed.dart\n*.config.dart\n**/generated/\n.worktrees/\n",
    )
    _write(root / "lib" / "app.dart", "part 'app.g.dart';\n")
    _write(
        root / "packages" / "core" / "pubspec.yaml",
        "name: core\nresolution: workspace\n",
    )
    _write(root / "packages" / "core" / "lib" / "model.dart", "class Model {}\n")
    if with_cargo:
        _write(root / "Cargo.toml", "[workspace]\n")
        _write(
            root / ".gitignore",
            (root / ".gitignore").read_text(encoding="utf-8") + "/target\n",
        )
    if codegen_cmd is not None:
        _write(
            root / ".agents" / "quality" / "flutter-quality.json",
            json.dumps(
                {
                    "schema_version": 1,
                    "capabilities": {
                        "analyze": ["fvm", "flutter", "analyze"],
                        "codegen": codegen_cmd,
                    },
                }
            ),
        )
    _git(root, "init", "-q", "-b", "develop")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")
    return root


def _parse_kv(stdout: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in stdout.splitlines():
        if "=" in line:
            k, _, v = line.partition("=")
            out[k.strip()] = v.strip()
    return out


# ---------------------------------------------------------------------------
# DWPC-HP-01: Dart bootstrap-seed relinks, scrubs flutter_build, mirrors, +1s
# ---------------------------------------------------------------------------


def test_dwpc_hp_01_dart_bootstrap_seed_relinks_scrubs_and_normalizes_pub_mtimes(
    tmp_path: Path,
) -> None:
    """[DWPC-HP-01] bootstrap-seed relinks .dart_tool paths, scrubs flutter_build, mirrors mtimes, and stamps +1s pub timestamps."""
    repo = _init_dart_repo(tmp_path / "dart_repo")
    repo_resolved = repo.resolve()

    # Seed primary .dart_tool artifacts with parent checkout paths and dead flutter_build snapshot.
    _write(
        repo / ".dart_tool" / "package_config.json",
        '{"configVersion": 2, "packages": []}\n',
    )
    _write(
        repo / ".dart_tool" / "native_assets.yaml",
        f"assets:\n  - file: {repo_resolved}/.dart_tool/lib/libsqlite3.dylib\n",
    )
    _write(
        repo / ".dart_tool" / "hooks_runner" / "sqlite3" / "hook.json",
        json.dumps({"uri": f"file://{repo_resolved}/.dart_tool/lib/libsqlite3.dylib"})
        + "\n",
    )
    _write_bytes(
        repo / ".dart_tool" / "flutter_build" / "dead_hash" / "app.dill",
        b"\x90\xab\xcd\xef\x00dill",
    )
    _write(
        repo / ".dart_tool" / "flutter_build" / "dead_hash" / "outputs.json",
        '{"outputs": ["app.dill"]}\n',
    )
    # Also test subpackage .dart_tool discovery and seeding.
    _write(
        repo / "packages" / "core" / ".dart_tool" / "package_config.json",
        '{"configVersion": 2, "packages": []}\n',
    )
    _write(
        repo / "packages" / "core" / ".dart_tool" / "native_assets.yaml",
        f"lib: {repo_resolved}/packages/core/.dart_tool/lib/libcore.dylib\n",
    )

    # Set primary timestamps so pubspec.lock & package_config.json are older than pubspec.yaml files.
    os.utime(repo / "lib" / "app.dart", ns=(OLD_NS, OLD_NS))
    os.utime(repo / "pubspec.lock", ns=(OLD_NS, OLD_NS))
    os.utime(repo / ".dart_tool" / "package_config.json", ns=(OLD_NS, OLD_NS))
    os.utime(
        repo / "packages" / "core" / ".dart_tool" / "package_config.json",
        ns=(OLD_NS, OLD_NS),
    )
    os.utime(repo / "pubspec.yaml", ns=(MID_NS, MID_NS))
    os.utime(repo / "packages" / "core" / "pubspec.yaml", ns=(NEWER_NS, NEWER_NS))

    wt = repo / ".worktrees" / "epic_alpha"
    _git(repo, "worktree", "add", "-q", "-b", "epic/alpha", str(wt), "HEAD")
    # Ensure worktree checkout pubspec.yaml mtimes are newer than repo/pubspec.lock.
    os.utime(wt / "pubspec.yaml", ns=(MID_NS, MID_NS))
    os.utime(wt / "packages" / "core" / "pubspec.yaml", ns=(NEWER_NS, NEWER_NS))

    env = _git_env(
        D3NEXUS_WARM_BASE="0",
        D3NEXUS_CACHE_ROOT=str(tmp_path / "cache"),
    )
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
    kv = _parse_kv(proc.stdout)
    assert kv.get("MTIME_MIRROR_STATUS") == "mirrored"
    assert kv.get("DART_TOOL_SEEDED") == "1"

    # flutter_build scrubbed in worktree, preserved in primary repo.
    assert not (wt / ".dart_tool" / "flutter_build").exists()
    assert (repo / ".dart_tool" / "flutter_build" / "dead_hash" / "app.dill").is_file()

    # Relinked paths in worktree .dart_tool (both root and subpackage).
    wt_resolved = wt.resolve()
    native_assets = (wt / ".dart_tool" / "native_assets.yaml").read_text(
        encoding="utf-8"
    )
    hook_json = (
        wt / ".dart_tool" / "hooks_runner" / "sqlite3" / "hook.json"
    ).read_text(encoding="utf-8")
    sub_assets = (
        wt / "packages" / "core" / ".dart_tool" / "native_assets.yaml"
    ).read_text(encoding="utf-8")
    assert f"{wt_resolved}/.dart_tool/lib/libsqlite3.dylib" in native_assets
    assert f"{repo_resolved}/.dart_tool" not in native_assets
    assert f"file://{wt_resolved}/.dart_tool/lib/libsqlite3.dylib" in hook_json
    assert f"{repo_resolved}/.dart_tool" not in hook_json
    assert f"{wt_resolved}/packages/core/.dart_tool/lib/libcore.dylib" in sub_assets
    assert f"{repo_resolved}/packages/core/.dart_tool" not in sub_assets

    # Primary metadata remained untouched.
    assert f"{repo_resolved}/.dart_tool/lib/libsqlite3.dylib" in (
        repo / ".dart_tool" / "native_assets.yaml"
    ).read_text(encoding="utf-8")

    # Source mtime mirrored and +1s pub.dart:332 normalization applied.
    assert os.lstat(wt / "lib" / "app.dart").st_mtime_ns == OLD_NS
    expected_floor = (
        max(
            os.lstat(wt / "pubspec.yaml").st_mtime_ns,
            os.lstat(wt / "packages" / "core" / "pubspec.yaml").st_mtime_ns,
        )
        + 1_000_000_000
    )
    assert os.lstat(wt / "pubspec.lock").st_mtime_ns >= expected_floor
    assert (
        os.lstat(wt / ".dart_tool" / "package_config.json").st_mtime_ns
        >= expected_floor
    )
    assert (
        os.lstat(
            wt / "packages" / "core" / ".dart_tool" / "package_config.json"
        ).st_mtime_ns
        >= expected_floor
    )


def test_bootstrap_seed_reports_dart_tool_seeded_zero_when_subpackage_unseeded(
    tmp_path: Path,
) -> None:
    """bootstrap-seed prints DART_TOOL_SEEDED=0 when a subpackage package_config.json cannot be seeded."""
    repo = _init_dart_repo(tmp_path / "partial_dart")
    # Restrict .gitignore so only root .dart_tool is ignored, not packages/core/.dart_tool.
    _write(repo / ".gitignore", "/.dart_tool/\n.worktrees/\n")
    _git(repo, "commit", "-q", "-am", "root-only gitignore")
    _write(repo / ".dart_tool" / "package_config.json", '{"configVersion": 2}\n')
    _write(
        repo / "packages" / "core" / ".dart_tool" / "package_config.json",
        '{"configVersion": 2}\n',
    )

    wt = repo / ".worktrees" / "epic_partial"
    _git(repo, "worktree", "add", "-q", "-b", "epic/partial", str(wt), "HEAD")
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
        env=_git_env(D3NEXUS_WARM_BASE="0", D3NEXUS_CACHE_ROOT=str(tmp_path / "cache")),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert _parse_kv(proc.stdout).get("DART_TOOL_SEEDED") == "0"


# ---------------------------------------------------------------------------
# DWPC-HP-02 & Tier C Integration Provenance Class (DWPC-HP-01, DWPC-HP-02)
# ---------------------------------------------------------------------------


class TestDwpcDartStorage_Integration:
    """Tier C1 subcutaneous git-worktree integration suite for DWPC-HP-01 and DWPC-HP-02."""

    def test_dwpc_hp_01_integration_dart_bootstrap_seed(self, tmp_path: Path) -> None:
        """[DWPC-HP-01] Subcutaneous CLI integration check for Dart bootstrap-seed relinking, scrubbing, and +1s pub mtime parity."""
        test_dwpc_hp_01_dart_bootstrap_seed_relinks_scrubs_and_normalizes_pub_mtimes(
            tmp_path
        )

    def test_dwpc_hp_02_polyglot_warm_base_spawns_lagging_dart_and_scrubs_artifacts(
        self, tmp_path: Path
    ) -> None:
        """[DWPC-HP-02] Polyglot maybe_trigger_warm_base spawns only lagging stacks and warm_base scrubs stale Dart artifacts."""
        repo = _init_dart_repo(
            tmp_path / "poly_repo",
            with_cargo=True,
            codegen_cmd=["./scripts/genCodegen.sh"],
        )
        head_sha = _git(repo, "rev-parse", "HEAD")

        # Fresh Rust warm stamp, lagging Dart warm stamp.
        _write(repo / "target" / ".d3nexus-warm.json", json.dumps({"sha": head_sha}))
        _write(
            repo / ".dart_tool" / ".d3nexus-codegen-warm.json",
            json.dumps({"sha": "0000stale"}),
        )

        # Stale root track.dill, active nested test_cache track.dill, and two flutter_build hash dirs.
        _write_bytes(repo / "build" / "old1.cache.dill.track.dill", b"old")
        _write_bytes(
            repo / "build" / "test_cache" / "build" / "active.cache.dill.track.dill",
            b"active",
        )
        older_dir = repo / ".dart_tool" / "flutter_build" / "older_hash"
        newest_dir = repo / ".dart_tool" / "flutter_build" / "newest_hash"
        _write(older_dir / "app.dill", "old")
        _write(newest_dir / "app.dill", "new")
        os.utime(older_dir, ns=(OLD_NS, OLD_NS))
        os.utime(newest_dir, ns=(NEWER_NS, NEWER_NS))

        env = {"D3NEXUS_CACHE_ROOT": str(tmp_path / "cache")}
        spawned: list[tuple[list[str], Path, Path]] = []

        status = ws.maybe_trigger_warm_base(
            repo,
            env=env,
            spawn=lambda argv, cwd, log: spawned.append((argv, cwd, log)),
        )
        assert status == "spawned"
        assert len(spawned) == 1
        argv, cwd, log_path = spawned[0]
        assert cwd == repo
        assert argv[argv.index("--stack") + 1] == "dart"
        assert argv[argv.index("--branch") + 1] == "develop"
        assert log_path.parent == tmp_path / "cache" / "dart" / "warm"

        # Run warm_base(stack="dart") and verify artifact scrubbing + stamp update.
        ran: list[tuple[str, ...]] = []

        def _record_step(cmd: tuple[str, ...], _cwd: Path) -> int:
            ran.append(cmd)
            return 0

        warm_res = ws.warm_base(
            repo,
            stack="dart",
            branch="develop",
            env=env,
            runner=_record_step,
        )
        assert warm_res.status == "warmed"
        assert ran == [("./scripts/genCodegen.sh",)]
        assert not (repo / "build" / "old1.cache.dill.track.dill").exists()
        assert (
            repo / "build" / "test_cache" / "build" / "active.cache.dill.track.dill"
        ).is_file()
        assert not older_dir.exists()
        assert newest_dir.is_dir()
        stamp = json.loads(
            (repo / ".dart_tool" / ".d3nexus-codegen-warm.json").read_text(
                encoding="utf-8"
            )
        )
        assert stamp["sha"] == head_sha

        # Now both Rust and Dart are fresh -> maybe_trigger_warm_base returns "fresh".
        assert ws.maybe_trigger_warm_base(repo, env=env, spawn=pytest.fail) == "fresh"

        # When both lag, both stacks spawn; when all spawns fail with OSError -> "spawn_failed".
        (repo / "target" / ".d3nexus-warm.json").unlink()
        (repo / ".dart_tool" / ".d3nexus-codegen-warm.json").unlink()
        both_spawned: list[str] = []
        assert (
            ws.maybe_trigger_warm_base(
                repo,
                env=env,
                spawn=lambda a, _c, _l: both_spawned.append(a[a.index("--stack") + 1]),
            )
            == "spawned"
        )
        assert both_spawned == ["rust", "dart"]

        def _fail_spawn(_a: list[str], _c: Path, _l: Path) -> None:
            raise OSError("spawn blocked")

        assert (
            ws.maybe_trigger_warm_base(repo, env=env, spawn=_fail_spawn)
            == "spawn_failed"
        )


# ---------------------------------------------------------------------------
# DWPC-EC-01: relink_dart_tool_paths binary skip, hardlink inode, nested & symlinked idempotence
# ---------------------------------------------------------------------------


def test_dwpc_ec_01_relink_dart_tool_paths_binary_hardlink_nested_and_symlinked_src(
    tmp_path: Path,
) -> None:
    """[DWPC-EC-01] relink_dart_tool_paths skips binaries, preserves source inodes under hardlinks, and is idempotent on nested and symlinked paths."""
    src_root = tmp_path / "app_repo"
    src_dt = src_root / ".dart_tool"
    src_resolved = src_root.resolve()

    dill_bytes = (
        b"\x90\xab\x00"
        + str(src_resolved).encode("utf-8")
        + b"/.dart_tool/lib/x\x00end"
    )
    dylib_bytes = (
        b"\xcf\xfa\xed\xfe\x00" + str(src_resolved).encode("utf-8") + b"\x00mach"
    )
    native_text = f"lib: {src_resolved}/.dart_tool/lib/libsqlite3.dylib\n"
    hook_text = (
        json.dumps({"uri": f"file://{src_resolved}/.dart_tool/lib/libsqlite3.dylib"})
        + "\n"
    )
    nul_hook_bytes = f"{src_resolved}/.dart_tool".encode() + b"\x00binary"
    non_utf8_bytes = b"\xff\xfe" + str(src_resolved).encode("utf-8")
    oversized_bytes = f"{src_resolved}/.dart_tool\n".encode() * 120_000
    assert len(oversized_bytes) >= 2 * 1024 * 1024

    _write_bytes(src_dt / "build" / "entrypoint" / "build.dart.dill", dill_bytes)
    _write_bytes(src_dt / "lib" / "libsqlite3.dylib", dylib_bytes)
    _write(src_dt / "native_assets.yaml", native_text)
    _write(src_dt / "hooks_runner" / "sqlite3" / "hook.json", hook_text)
    _write_bytes(src_dt / "hooks_runner" / "sqlite3" / "embedded.dylib", dylib_bytes)
    _write_bytes(src_dt / "hooks_runner" / "sqlite3" / "nul.json", nul_hook_bytes)
    _write_bytes(src_dt / "hooks_runner" / "sqlite3" / "bad_utf8.json", non_utf8_bytes)
    _write_bytes(src_dt / "hooks_runner" / "sqlite3" / "huge.json", oversized_bytes)

    # Create a hardlinked destination nested directly inside src_root/.worktrees/epic-slot-1.
    dst_root = src_root / ".worktrees" / "epic-slot-1"
    dst_dt = dst_root / ".dart_tool"
    for src_file in sorted(src_dt.rglob("*")):
        if not src_file.is_file():
            continue
        rel = src_file.relative_to(src_dt)
        target = dst_dt / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        os.link(src_file, target)

    src_inode = os.lstat(src_dt / "native_assets.yaml").st_ino
    assert os.lstat(dst_dt / "native_assets.yaml").st_ino == src_inode

    first = ws.relink_dart_tool_paths(dst_dt, src_root, dst_root)
    second = ws.relink_dart_tool_paths(dst_dt, src_root, dst_root)

    assert sorted(first) == ["hooks_runner/sqlite3/hook.json", "native_assets.yaml"]
    assert second == []

    dst_resolved = dst_root.resolve()
    assert os.lstat(dst_dt / "native_assets.yaml").st_ino != src_inode
    rewritten_native = (dst_dt / "native_assets.yaml").read_text(encoding="utf-8")
    rewritten_hook = (dst_dt / "hooks_runner" / "sqlite3" / "hook.json").read_text(
        encoding="utf-8"
    )
    assert rewritten_native == f"lib: {dst_resolved}/.dart_tool/lib/libsqlite3.dylib\n"
    assert ".worktrees/epic-slot-1/.worktrees/epic-slot-1" not in rewritten_native
    assert f"file://{dst_resolved}/.dart_tool/lib/libsqlite3.dylib" in rewritten_hook
    assert ".worktrees/epic-slot-1/.worktrees/epic-slot-1" not in rewritten_hook

    # Source file untouched under hardlink fallback.
    assert (src_dt / "native_assets.yaml").read_text(encoding="utf-8") == native_text
    # Binary, NUL, non-UTF-8, and oversized files remain byte-for-byte identical.
    assert (
        dst_dt / "build" / "entrypoint" / "build.dart.dill"
    ).read_bytes() == dill_bytes
    assert (dst_dt / "lib" / "libsqlite3.dylib").read_bytes() == dylib_bytes
    assert (
        dst_dt / "hooks_runner" / "sqlite3" / "embedded.dylib"
    ).read_bytes() == dylib_bytes
    assert (
        dst_dt / "hooks_runner" / "sqlite3" / "nul.json"
    ).read_bytes() == nul_hook_bytes
    assert (
        dst_dt / "hooks_runner" / "sqlite3" / "bad_utf8.json"
    ).read_bytes() == non_utf8_bytes
    assert (
        dst_dt / "hooks_runner" / "sqlite3" / "huge.json"
    ).read_bytes() == oversized_bytes

    # Symlinked src_root case: symlinked parent spelling + resolved spelling must both be idempotent.
    real_repo = tmp_path / "real_sym_repo"
    real_repo.mkdir()
    sym_repo = tmp_path / "sym_alias_repo"
    os.symlink(real_repo, sym_repo)
    sym_dst = sym_repo / ".worktrees" / "epic-slot-1"
    sym_dt = sym_dst / ".dart_tool"
    _write(
        sym_dt / "native_assets.yaml",
        f"a: {sym_repo}/.dart_tool/lib/a.dylib\n"
        f"b: file://{real_repo.resolve()}/.dart_tool/lib/b.dylib\n",
    )
    run1 = ws.relink_dart_tool_paths(sym_dt, sym_repo, sym_dst)
    run2 = ws.relink_dart_tool_paths(sym_dt, sym_repo, sym_dst)
    assert run1 == ["native_assets.yaml"]
    assert run2 == []
    final_sym = (sym_dt / "native_assets.yaml").read_text(encoding="utf-8")
    expected_sym_dst = sym_dst.resolve()
    assert final_sym == (
        f"a: {expected_sym_dst}/.dart_tool/lib/a.dylib\n"
        f"b: file://{expected_sym_dst}/.dart_tool/lib/b.dylib\n"
    )
    assert ".worktrees/epic-slot-1/.worktrees/epic-slot-1" not in final_sym

    # Symlinked dst_dart_tool itself returns [] safely.
    sym_dt_link = tmp_path / "dt_link"
    os.symlink(dst_dt, sym_dt_link)
    assert ws.relink_dart_tool_paths(sym_dt_link, src_root, dst_root) == []

    # In-process flutter_build dir & file scrubbing, symlink inside hooks_runner, and same-root no-op.
    fb_dt = tmp_path / "fb_root" / ".dart_tool"
    _write(fb_dt / "flutter_build" / "h1" / "app.dill", "x")
    outside_txt = tmp_path / "outside.json"
    _write(outside_txt, f"{src_root}/.dart_tool\n")
    (fb_dt / "hooks_runner").mkdir(parents=True)
    os.symlink(outside_txt, fb_dt / "hooks_runner" / "escape.json")
    assert ws.relink_dart_tool_paths(fb_dt, src_root, tmp_path / "fb_root") == [
        "flutter_build"
    ]
    assert not (fb_dt / "flutter_build").exists()
    assert outside_txt.read_text(encoding="utf-8") == f"{src_root}/.dart_tool\n"

    _write(fb_dt / "flutter_build", "stray file")
    assert ws.relink_dart_tool_paths(
        fb_dt, tmp_path / "fb_root", tmp_path / "fb_root"
    ) == ["flutter_build"]
    assert not (fb_dt / "flutter_build").exists()


# ---------------------------------------------------------------------------
# DWPC-EC-02: Path-scoped restore_ide_title_noise & 8 managed bar-color keys
# ---------------------------------------------------------------------------


def _make_vscode_repo(root: Path) -> Path:
    base_settings = {
        "editor.tabSize": 2,
        "workbench.colorCustomizations": {"editor.background": "#000000"},
    }
    _write(
        root / ".vscode" / "settings.json", json.dumps(base_settings, indent=2) + "\n"
    )
    _write(root / "README.md", "# orig\n")
    _git(root, "init", "-q", "-b", "develop")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")
    return root


def test_dwpc_ec_02_restore_ide_title_noise_restores_all_8_keys_despite_other_dirty_files(
    tmp_path: Path,
) -> None:
    """[DWPC-EC-02] Path-scoped restore_ide_title_noise restores window.title + all 8 managed bar colors despite untracked/dirty siblings."""
    wt = _make_vscode_repo(tmp_path / "vscode_wt")
    assert set(ws.MANAGED_VSCODE_COLOR_KEYS) == set(ALL_8_MANAGED_COLOR_KEYS)
    assert set(bk.MANAGED_VSCODE_COLOR_KEYS) == set(ALL_8_MANAGED_COLOR_KEYS)

    # Create untracked file and modified tracked sibling file.
    _write(wt / "scratch_debug.log", "debug trace\n")
    _write(wt / "README.md", "# locally edited\n")

    noisy = {
        "editor.tabSize": 2,
        "window.title": "Epic Slot 1",
        "workbench.colorCustomizations": {
            "editor.background": "#000000",
            **{key: "#123456" for key in ALL_8_MANAGED_COLOR_KEYS},
        },
    }
    _write(wt / ".vscode" / "settings.json", json.dumps(noisy, indent=2) + "\n")

    assert bk.is_title_only_settings_change(wt) is True
    assert ws.restore_ide_title_noise(wt) is True

    restored = json.loads(
        (wt / ".vscode" / "settings.json").read_text(encoding="utf-8")
    )
    assert restored == {
        "editor.tabSize": 2,
        "workbench.colorCustomizations": {"editor.background": "#000000"},
    }
    assert (wt / "scratch_debug.log").read_text(encoding="utf-8") == "debug trace\n"
    assert (wt / "README.md").read_text(encoding="utf-8") == "# locally edited\n"

    # CLI subcommand restore-ide-title prints RESTORED=1 on noisy edit, RESTORED=0 when clean.
    _write(wt / ".vscode" / "settings.json", json.dumps(noisy, indent=2) + "\n")
    p1 = subprocess.run(
        [sys.executable, str(STORAGE_PATH), "restore-ide-title", "--worktree", str(wt)],
        env=_git_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p1.returncode == 0, p1.stderr
    assert "RESTORED=1" in p1.stdout.splitlines()

    p2 = subprocess.run(
        [sys.executable, str(STORAGE_PATH), "restore-ide-title", "--worktree", str(wt)],
        env=_git_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p2.returncode == 0, p2.stderr
    assert "RESTORED=0" in p2.stdout.splitlines()

    # In-process restore-ide-title CLI and popping empty workbench.colorCustomizations in both modules.
    bare_wt = tmp_path / "bare_vscode_wt"
    _write(
        bare_wt / ".vscode" / "settings.json", json.dumps({"editor.tabSize": 2}) + "\n"
    )
    _git(bare_wt, "init", "-q", "-b", "develop")
    _git(bare_wt, "add", "-A")
    _git(bare_wt, "commit", "-q", "-m", "init")
    _write(
        bare_wt / ".vscode" / "settings.json",
        json.dumps(
            {
                "editor.tabSize": 2,
                "window.title": "Injected",
                "workbench.colorCustomizations": {"statusBar.background": "#222"},
            }
        )
        + "\n",
    )
    assert bk.is_title_only_settings_change(bare_wt) is True
    assert ws.main(["restore-ide-title", "--worktree", str(bare_wt)]) == 0
    assert (
        ws.main(["restore-ide-title", "--worktree", str(tmp_path / "missing_wt")]) == 2
    )


@pytest.mark.parametrize(
    ("mutated_settings", "stage_file", "expect_bk_title_only"),
    [
        (
            {
                "editor.tabSize": 4,
                "workbench.colorCustomizations": {"editor.background": "#000000"},
            },
            False,
            False,
        ),
        (
            {
                "editor.tabSize": 2,
                "workbench.colorCustomizations": {
                    "editor.background": "#000000",
                    "terminal.background": "#222222",
                },
            },
            False,
            False,
        ),
        (
            {
                "editor.tabSize": 2,
                "workbench.colorCustomizations": ["not-a-dict"],
            },
            False,
            False,
        ),
        (
            {
                "editor.tabSize": 2,
                "window.title": "Staged Only",
                "workbench.colorCustomizations": {
                    "editor.background": "#000000",
                    "titleBar.activeBackground": "#111111",
                },
            },
            True,
            True,
        ),
    ],
)
def test_dwpc_ec_02_restore_ide_title_noise_rejects_substantive_or_staged_edits(
    tmp_path: Path,
    mutated_settings: dict[str, Any],
    stage_file: bool,
    expect_bk_title_only: bool,
) -> None:
    """[DWPC-EC-02] Substantive settings edits, non-managed color keys, non-dict colors, and staged edits are never overwritten."""
    wt = _make_vscode_repo(tmp_path / "vscode_reject")
    payload = json.dumps(mutated_settings, indent=2) + "\n"
    _write(wt / ".vscode" / "settings.json", payload)
    if stage_file:
        _git(wt, "add", ".vscode/settings.json")

    assert bk.is_title_only_settings_change(wt) is expect_bk_title_only
    assert ws.restore_ide_title_noise(wt) is False
    assert (wt / ".vscode" / "settings.json").read_text(encoding="utf-8") == payload


# ---------------------------------------------------------------------------
# DWPC-AR-01: ensure_worktree_hub_bridges idempotency & non-clobbering
# ---------------------------------------------------------------------------


def test_dwpc_ar_01_ensure_worktree_hub_bridges_idempotent_and_safe(
    tmp_path: Path,
) -> None:
    """[DWPC-AR-01] ensure_worktree_hub_bridges creates relative ../../<hub> links once without clobbering existing paths."""
    ws_dir = tmp_path / "workspace"
    hub_dir = ws_dir / "HubRepo"
    (hub_dir / "shared-contracts" / "sat").mkdir(parents=True)
    _write(hub_dir / "shared-contracts" / "sat" / "api_contract.md", "# contract\n")

    existing_sibling = ws_dir / "existing_dir"
    existing_sibling.mkdir(parents=True)

    sat_repo = ws_dir / "sat_repo"
    _write(sat_repo / "docs" / "readme.md", "# docs\n")
    _write(sat_repo / ".gitignore", ".worktrees/\n")
    os.symlink("../HubRepo/shared-contracts/sat", sat_repo / "shared-contracts")
    os.symlink("docs/readme.md", sat_repo / "internal-link")
    os.symlink("../GhostHub/contracts", sat_repo / "missing-hub")
    os.symlink("../existing_dir/contracts", sat_repo / "existing-link")
    _git(sat_repo, "init", "-q", "-b", "develop")
    _git(sat_repo, "add", "-A")
    _git(sat_repo, "commit", "-q", "-m", "init symlinks")

    # Pre-create .worktrees/existing_dir as a real directory that must never be clobbered.
    existing_wt_dir = sat_repo / ".worktrees" / "existing_dir"
    _write(existing_wt_dir / "keep.txt", "keep\n")

    first = ws.ensure_worktree_hub_bridges(sat_repo)
    second = ws.ensure_worktree_hub_bridges(sat_repo)

    assert first == ["HubRepo"]
    assert second == []
    hub_bridge = sat_repo / ".worktrees" / "HubRepo"
    assert hub_bridge.is_symlink()
    assert os.readlink(hub_bridge) == "../../HubRepo"
    assert not os.path.lexists(sat_repo / ".worktrees" / "GhostHub")
    assert not os.path.lexists(sat_repo / ".worktrees" / "docs")
    assert existing_wt_dir.is_dir() and not existing_wt_dir.is_symlink()
    assert (existing_wt_dir / "keep.txt").read_text(encoding="utf-8") == "keep\n"

    # Non-git directory returns [], nested & absolute symlinks handled safely.
    plain_dir = tmp_path / "not_git"
    plain_dir.mkdir()
    assert ws.ensure_worktree_hub_bridges(plain_dir) == []

    nested_hub = ws_dir / "NestedHub"
    nested_hub.mkdir()
    (sat_repo / "docs").mkdir(exist_ok=True)
    os.symlink("../../NestedHub/contracts", sat_repo / "docs" / "nested-contracts")
    os.symlink("/abs/outside/path", sat_repo / "abs-link")
    os.symlink("../HubRepo/other", sat_repo / "dup-hub-link")
    _git(sat_repo, "add", "-A")
    _git(sat_repo, "commit", "-q", "-m", "nested and abs symlinks")
    assert ws.ensure_worktree_hub_bridges(sat_repo) == ["NestedHub"]
    assert os.readlink(sat_repo / ".worktrees" / "NestedHub") == "../../NestedHub"


# ---------------------------------------------------------------------------
# DWPC-FR-01: DerivedData fault resilience & dirty pubspec.lock mtime safety
# ---------------------------------------------------------------------------


def _write_plist(
    path: Path, payload: dict[str, Any], *, fmt: plistlib.PlistFormat
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as fh:
        plistlib.dump(payload, fh, fmt=fmt)


def test_dwpc_fr_01_derived_data_fault_resilience_and_dirty_pubspec_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[DWPC-FR-01] Corrupt info.plist, non-Darwin platforms, active checkouts, and dirty pubspec.lock degrade safely."""
    repo = _init_dart_repo(tmp_path / "ios_dart_repo")
    other_repo = _init_dart_repo(tmp_path / "other_repo")
    live_wt = repo / ".worktrees" / "live_epic"
    _git(repo, "worktree", "add", "-q", "-b", "epic/live", str(live_wt), "HEAD")

    dd_dir = tmp_path / "DerivedData"
    # 1. Corrupt non-plist and malformed XML plists (including malformed <date> triggering AttributeError).
    _write_bytes(dd_dir / "Runner-corrupt" / "info.plist", b"not-a-valid-plist\x00\xff")
    _write(dd_dir / "Runner-badxml" / "Info.plist", "<plist><unclosed>")
    _write(
        dd_dir / "Runner-baddate" / "info.plist",
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<plist version="1.0"><dict>'
        "<key>LastAccessedDate</key><date>not-a-valid-date</date>"
        f"<key>WorkspacePath</key><string>{repo.resolve()}/.worktrees/deleted_slot/ios/Runner.xcworkspace</string>"
        "</dict></plist>\n",
    )
    # 2. Orphaned target repo worktree entry (should be reaped).
    _write_plist(
        dd_dir / "Runner-dead" / "info.plist",
        {
            "WorkspacePath": f"{repo.resolve()}/.worktrees/deleted_slot/ios/Runner.xcworkspace"
        },
        fmt=plistlib.FMT_BINARY,
    )
    _write_bytes(dd_dir / "Runner-dead" / "Build" / "blob.bin", b"x" * 2048)
    # 3. Active worktree entry, root checkout entry, sibling repo entry, ModuleCache, and symlinked dir.
    _write_plist(
        dd_dir / "Runner-live" / "Info.plist",
        {"WorkspacePath": f"{live_wt.resolve()}/ios/Runner.xcworkspace"},
        fmt=plistlib.FMT_XML,
    )
    _write_plist(
        dd_dir / "Runner-root" / "info.plist",
        {"WorkspacePath": f"{repo.resolve()}/ios/Runner.xcworkspace"},
        fmt=plistlib.FMT_BINARY,
    )
    _write_plist(
        dd_dir / "Runner-other" / "info.plist",
        {
            "WorkspacePath": f"{other_repo.resolve()}/.worktrees/dead/ios/Runner.xcworkspace"
        },
        fmt=plistlib.FMT_BINARY,
    )
    (dd_dir / "ModuleCache.noindex").mkdir(parents=True)
    external_dir = tmp_path / "external_dd"
    _write_plist(
        external_dir / "info.plist",
        {
            "WorkspacePath": f"{repo.resolve()}/.worktrees/deleted_slot/ios/Runner.xcworkspace"
        },
        fmt=plistlib.FMT_BINARY,
    )
    os.symlink(external_dir, dd_dir / "SymlinkedRunner")

    # Linux with default derived_data_root=None and unset env override returns [].
    monkeypatch.delenv("D3NEXUS_XCODE_DERIVED_DATA_DIR", raising=False)
    monkeypatch.delenv("D3NEXUS_DERIVED_DATA_GC", raising=False)
    assert ws.reap_orphaned_xcode_derived_data(repo, platform="linux") == []

    # Opt-out via D3NEXUS_DERIVED_DATA_GC=0 returns [] even on darwin.
    monkeypatch.setenv("D3NEXUS_DERIVED_DATA_GC", "0")
    assert (
        ws.reap_orphaned_xcode_derived_data(
            repo, dry_run=False, derived_data_root=dd_dir, platform="darwin"
        )
        == []
    )
    monkeypatch.delenv("D3NEXUS_DERIVED_DATA_GC", raising=False)

    # Env override D3NEXUS_XCODE_DERIVED_DATA_DIR works with dry_run=True on both darwin and linux.
    monkeypatch.setenv("D3NEXUS_XCODE_DERIVED_DATA_DIR", str(dd_dir))
    dry_entries = ws.reap_orphaned_xcode_derived_data(
        repo, dry_run=True, derived_data_root=None, platform="darwin"
    )
    assert len(dry_entries) == 1
    assert dry_entries[0].name == "Runner-dead"
    assert dry_entries[0].action == "would_remove"
    assert dry_entries[0].removed is False
    assert dry_entries[0].logical_bytes >= 2048
    assert (dd_dir / "Runner-dead").is_dir()

    linux_env_entries = ws.reap_orphaned_xcode_derived_data(
        repo, dry_run=True, derived_data_root=None, platform="linux"
    )
    assert [entry.name for entry in linux_env_entries] == ["Runner-dead"]
    assert linux_env_entries[0].action == "would_remove"
    assert linux_env_entries[0].removed is False

    # Apply run reaps solely Runner-dead while skipping corrupt & protected entries.
    applied = ws.reap_orphaned_xcode_derived_data(
        repo, dry_run=False, derived_data_root=dd_dir, platform="darwin"
    )
    assert len(applied) == 1
    assert applied[0].name == "Runner-dead"
    assert applied[0].action == "removed"
    assert applied[0].removed is True
    assert not (dd_dir / "Runner-dead").exists()
    for preserved in (
        "Runner-corrupt",
        "Runner-badxml",
        "Runner-baddate",
        "Runner-live",
        "Runner-root",
        "Runner-other",
        "ModuleCache.noindex",
        "SymlinkedRunner",
    ):
        assert os.path.lexists(dd_dir / preserved), preserved
    assert (external_dir / "info.plist").is_file()

    # Dirty pubspec.lock mtime is preserved while package_config.json is still normalized.
    _write(live_wt / ".dart_tool" / "package_config.json", '{"configVersion": 2}\n')
    _write(live_wt / "pubspec.lock", "packages:\n  core:\n    version: 2.0.0-dirty\n")
    os.utime(live_wt / "pubspec.lock", ns=(OLD_NS, OLD_NS))
    os.utime(live_wt / ".dart_tool" / "package_config.json", ns=(OLD_NS, OLD_NS))
    os.utime(live_wt / "pubspec.yaml", ns=(NEWER_NS, NEWER_NS))

    restamped = ws.normalize_dart_pub_mtimes(live_wt)
    assert restamped == 1
    assert os.lstat(live_wt / "pubspec.lock").st_mtime_ns == OLD_NS
    assert (
        os.lstat(live_wt / ".dart_tool" / "package_config.json").st_mtime_ns
        >= NEWER_NS + 1_000_000_000
    )
    # Second call is a no-op; non-Dart dir returns 0; clean pubspec.lock gets restamped.
    assert ws.normalize_dart_pub_mtimes(live_wt) == 0
    assert ws.normalize_dart_pub_mtimes(tmp_path) == 0
    _git(live_wt, "checkout", "--", "pubspec.lock")
    os.utime(live_wt / "pubspec.lock", ns=(OLD_NS, OLD_NS))
    assert ws.normalize_dart_pub_mtimes(live_wt) == 1

    # Additional DerivedData safety guards: list plist, missing/relative/traversal WorkspacePath, missing root, symlink tree size.
    extra_dd = tmp_path / "DerivedDataExtra"
    (extra_dd / "Runner-list").mkdir(parents=True)
    with (extra_dd / "Runner-list" / "info.plist").open("wb") as fh:
        plistlib.dump(["not", "a", "dict"], fh, fmt=plistlib.FMT_XML)
    _write_plist(extra_dd / "Runner-nowsp" / "info.plist", {}, fmt=plistlib.FMT_XML)
    _write_plist(
        extra_dd / "Runner-rel" / "info.plist",
        {"WorkspacePath": "relative/path/.worktrees/dead"},
        fmt=plistlib.FMT_XML,
    )
    _write_plist(
        extra_dd / "Runner-trav" / "info.plist",
        {
            "WorkspacePath": f"{repo.resolve()}/.worktrees/dead/../../ios/Runner.xcworkspace"
        },
        fmt=plistlib.FMT_XML,
    )
    assert (
        ws.reap_orphaned_xcode_derived_data(
            repo, dry_run=False, derived_data_root=extra_dd, platform="darwin"
        )
        == []
    )
    assert (
        ws.reap_orphaned_xcode_derived_data(
            repo,
            dry_run=True,
            derived_data_root=tmp_path / "no_such_dd",
            platform="darwin",
        )
        == []
    )
    assert ws._tree_size_no_follow(dd_dir / "SymlinkedRunner") == 0


def test_reap_orphaned_xcode_derived_data_malformed_date_permission_error_and_linux_env_override(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Malformed XML <date> AttributeError and entry PermissionError degrade safely while explicit D3NEXUS_XCODE_DERIVED_DATA_DIR works on Linux."""
    repo = _init_dart_repo(tmp_path / "dd_resilience_repo")
    dd_dir = tmp_path / "DerivedDataResilience"

    bad_date_plist = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<plist version="1.0"><dict>'
        "<key>LastAccessedDate</key><date>invalid-date</date>"
        f"<key>WorkspacePath</key><string>{repo.resolve()}/.worktrees/gone/ios/Runner.xcworkspace</string>"
        "</dict></plist>\n"
    )
    with pytest.raises(AttributeError):
        plistlib.loads(bad_date_plist.encode("utf-8"))

    _write(dd_dir / "Runner-a-baddate" / "info.plist", bad_date_plist)
    _write_plist(
        dd_dir / "Runner-b-unreadable" / "info.plist",
        {"WorkspacePath": f"{repo.resolve()}/.worktrees/gone/ios/Runner.xcworkspace"},
        fmt=plistlib.FMT_XML,
    )
    _write_plist(
        dd_dir / "Runner-c-dead" / "info.plist",
        {"WorkspacePath": f"{repo.resolve()}/.worktrees/gone/ios/Runner.xcworkspace"},
        fmt=plistlib.FMT_BINARY,
    )

    orig_is_file = Path.is_file

    def _guarded_is_file(self: Path, *args: Any, **kwargs: Any) -> bool:
        if self.parent.name == "Runner-b-unreadable":
            raise PermissionError("simulated permission denied")
        return orig_is_file(self, *args, **kwargs)

    monkeypatch.setattr(Path, "is_file", _guarded_is_file)
    monkeypatch.delenv("D3NEXUS_DERIVED_DATA_GC", raising=False)
    monkeypatch.setenv("D3NEXUS_XCODE_DERIVED_DATA_DIR", str(dd_dir))

    reaped = ws.reap_orphaned_xcode_derived_data(
        repo, dry_run=False, derived_data_root=None, platform="linux"
    )
    assert [entry.name for entry in reaped] == ["Runner-c-dead"]
    assert reaped[0].action == "removed"
    assert reaped[0].removed is True
    assert not (dd_dir / "Runner-c-dead").exists()
    assert (dd_dir / "Runner-a-baddate").is_dir()
    assert (dd_dir / "Runner-b-unreadable").is_dir()


# ---------------------------------------------------------------------------
# Codegen replace_existing, merge propagation / 3-way collision, pager env, disk budget
# ---------------------------------------------------------------------------


def test_seed_codegen_outputs_replace_existing_and_sync_merged_slot_codegen(
    tmp_path: Path,
) -> None:
    """seed_codegen_outputs(replace_existing=True) purges obsolete outputs; sync_merged_slot_codegen handles single-slot and 3-way collision merges."""
    codegen_script = (
        "import pathlib, sys\n"
        "root = pathlib.Path.cwd()\n"
        "services = sorted(p.stem for p in (root / 'lib' / 'di').glob('*.dart') if not p.name.endswith('.config.dart'))\n"
        "(root / 'lib' / 'di' / 'injection.config.dart').write_text('// ' + ','.join(services) + '\\n', encoding='utf-8')\n"
    )
    repo = _init_dart_repo(
        tmp_path / "codegen_repo",
        codegen_cmd=[sys.executable, "-c", codegen_script],
    )
    _write(repo / "lib" / "di" / "base.dart", "class Base {}\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "add di base")

    # 1. seed_codegen_outputs(replace_existing=True) purges stale & obsolete outputs in non-stale packages.
    _write(repo / "lib" / "app.g.dart", "// fresh\n")
    wt = repo / ".worktrees" / "wt_replace"
    _git(repo, "worktree", "add", "-q", "-b", "epic/replace", str(wt), "HEAD")
    _write(wt / "lib" / "app.g.dart", "// old\n")
    _write(wt / "lib" / "obsolete.g.dart", "// remove-me\n")

    res_keep = ws.seed_codegen_outputs(repo, wt)
    assert (wt / "lib" / "app.g.dart").read_text(encoding="utf-8") == "// old\n"
    assert (wt / "lib" / "obsolete.g.dart").exists()
    assert res_keep.seeded == 0

    res_replace = ws.seed_codegen_outputs(repo, wt, replace_existing=True)
    assert res_replace.status == "seeded"
    assert res_replace.seeded == 1
    assert (wt / "lib" / "app.g.dart").read_text(encoding="utf-8") == "// fresh\n"
    assert not (wt / "lib" / "obsolete.g.dart").exists()

    # 2. Single-slot merge propagation (packages/core) purges obsolete output and copies fresh output.
    _write(repo / "packages" / "core" / "lib" / "model.g.dart", "// v1\n")
    _write(repo / "packages" / "core" / "lib" / "obsolete.g.dart", "// old\n")
    slot1 = repo / ".worktrees" / "slot-1"
    slot2 = repo / ".worktrees" / "slot-2"
    base_sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "worktree", "add", "-q", "-b", "epic/slot-1", str(slot1), base_sha)
    _git(repo, "worktree", "add", "-q", "-b", "epic/slot-2", str(slot2), base_sha)

    _write(slot1 / "packages" / "core" / "lib" / "model.dart", "class ModelV2 {}\n")
    _write(slot1 / "packages" / "core" / "lib" / "model.g.dart", "// v2\n")
    _write(slot1 / "lib" / "di" / "service_a.dart", "class ServiceA {}\n")
    _write(slot1 / "lib" / "di" / "injection.config.dart", "// base,service_a\n")
    _git(slot1, "add", "-A")
    _git(slot1, "commit", "-q", "-m", "slot 1 changes")

    pre_head_1 = _git(repo, "rev-parse", "HEAD")
    merge_base_1 = _git(repo, "merge-base", "HEAD", "epic/slot-1")
    _git(repo, "merge", "--ff-only", "epic/slot-1")
    post_head_1 = _git(repo, "rev-parse", "HEAD")

    sync1 = ws.sync_merged_slot_codegen(
        slot1,
        repo,
        pre_merge_head=pre_head_1,
        merge_base_sha=merge_base_1,
        post_merge_head=post_head_1,
    )
    assert sync1.status == "propagated"
    assert set(sync1.propagated_packages) == {"", "packages/core"}
    assert sync1.collided_packages == ()
    assert sync1.removed_files >= 2
    assert sync1.copied_files >= 2
    assert (repo / "packages" / "core" / "lib" / "model.g.dart").read_text(
        encoding="utf-8"
    ) == "// v2\n"
    assert not (repo / "packages" / "core" / "lib" / "obsolete.g.dart").exists()
    assert (repo / "lib" / "di" / "injection.config.dart").read_text(
        encoding="utf-8"
    ) == "// base,service_a\n"

    # 3. 3-way same-package collision (slot-2 adds service_b in root package "") triggers eviction + codegen.
    _write(slot2 / "lib" / "di" / "service_b.dart", "class ServiceB {}\n")
    _write(slot2 / "lib" / "di" / "injection.config.dart", "// base,service_b\n")
    _git(slot2, "add", "-A")
    _git(slot2, "commit", "-q", "-m", "slot 2 service_b")

    pre_head_2 = _git(repo, "rev-parse", "HEAD")
    merge_base_2 = _git(repo, "merge-base", "HEAD", "epic/slot-2")
    _git(repo, "merge", "--no-ff", "-m", "merge slot 2", "epic/slot-2")
    post_head_2 = _git(repo, "rev-parse", "HEAD")

    sync2 = ws.sync_merged_slot_codegen(
        slot2,
        repo,
        pre_merge_head=pre_head_2,
        merge_base_sha=merge_base_2,
        post_merge_head=post_head_2,
        run_codegen_on_collision=True,
    )
    assert sync2.status == "regenerated"
    assert sync2.collided_packages == ("",)
    assert sync2.codegen_ran is True
    assert sync2.codegen_rc == 0
    assert (repo / "lib" / "di" / "injection.config.dart").read_text(
        encoding="utf-8"
    ) == "// base,service_a,service_b\n"

    # 4. Collision with run_codegen_on_collision=False, failing runner, unchanged commit, and non-Dart repo.
    evicted = ws.sync_merged_slot_codegen(
        slot2,
        repo,
        pre_merge_head=pre_head_2,
        merge_base_sha=merge_base_2,
        post_merge_head=post_head_2,
        run_codegen_on_collision=False,
    )
    assert evicted.status == "collided_evicted"
    assert evicted.codegen_ran is False
    assert not (repo / "lib" / "di" / "injection.config.dart").exists()

    failed = ws.sync_merged_slot_codegen(
        slot2,
        repo,
        pre_merge_head=pre_head_2,
        merge_base_sha=merge_base_2,
        post_merge_head=post_head_2,
        runner=lambda _argv, _cwd: 9,
    )
    assert failed.status == "codegen_failed"
    assert failed.codegen_ran is True
    assert failed.codegen_rc == 9

    _write(repo / "README.md", "# docs only\n")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-q", "-m", "docs only")
    docs_head = _git(repo, "rev-parse", "HEAD")
    unchanged = ws.sync_merged_slot_codegen(
        slot2,
        repo,
        pre_merge_head=post_head_2,
        merge_base_sha=post_head_2,
        post_merge_head=docs_head,
    )
    assert unchanged.status == "unchanged"
    assert (
        ws.sync_merged_slot_codegen(
            tmp_path,
            tmp_path,
            pre_merge_head="a",
            merge_base_sha=None,
            post_merge_head="b",
        ).status
        == "not_dart"
    )


def test_inprocess_bootstrap_seed_cli_for_dart_workspace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """In-process bootstrap-seed exercises seed_build_caches relinking, hub bridges, mtime parity, and DART_TOOL_SEEDED=1/0."""
    repo = _init_dart_repo(tmp_path / "inproc_dart")
    _write(repo / ".dart_tool" / "package_config.json", '{"configVersion": 2}\n')
    _write(
        repo / "packages" / "core" / ".dart_tool" / "package_config.json",
        '{"configVersion": 2}\n',
    )
    _write(
        repo / ".dart_tool" / "native_assets.yaml",
        f"lib: {repo.resolve()}/.dart_tool/lib/a.dylib\n",
    )
    wt = repo / ".worktrees" / "epic_inproc"
    _git(repo, "worktree", "add", "-q", "-b", "epic/inproc", str(wt), "HEAD")
    monkeypatch.setenv("D3NEXUS_WARM_BASE", "0")
    monkeypatch.setenv("D3NEXUS_CACHE_ROOT", str(tmp_path / "cache"))
    monkeypatch.setenv("D3NEXUS_DISK_MIN_GB", "0")
    monkeypatch.setenv("D3NEXUS_DISK_WARN_GB", "0")

    rc = ws.main(["bootstrap-seed", "--repo-root", str(repo), "--worktree", str(wt)])
    out = capsys.readouterr().out
    assert rc == 0
    kv = _parse_kv(out)
    assert kv["DART_TOOL_SEEDED"] == "1"
    assert kv["MTIME_MIRROR_STATUS"] == "mirrored"
    assert ws._all_dart_tool_packages_seeded(repo, wt, []) is False


def test_non_interactive_pager_defaults_flutter_analytics_and_disk_budget_note(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pager defaults & FLUTTER_SUPPRESS_ANALYTICS apply without overriding caller values; check_disk_budget preserves substrings + CoW note."""
    monkeypatch.setattr(ws, "_system_java_home", lambda: None)
    clean_env = {"HOME": str(tmp_path), "PATH": "/usr/bin"}

    default_flutter = ws.build_flutter_cache_env(clean_env)
    default_toolchain = ws.build_toolchain_env(clean_env)
    for out in (default_flutter, default_toolchain):
        for key, expected in ws.NON_INTERACTIVE_PAGER_DEFAULTS:
            assert out[key] == expected
        assert out["FLUTTER_SUPPRESS_ANALYTICS"] == "true"

    # Caller explicit overrides survive; blank strings are filled.
    override_env = {
        **clean_env,
        "PAGER": "less -R",
        "GIT_PAGER": "   ",
        "FLUTTER_SUPPRESS_ANALYTICS": "false",
    }
    overridden = ws.build_flutter_cache_env(override_env)
    assert overridden["PAGER"] == "less -R"
    assert overridden["GIT_PAGER"] == "cat"
    assert overridden["FLUTTER_SUPPRESS_ANALYTICS"] == "false"

    # Opt-out via D3NEXUS_PAGER_GUARD=0 skips pager injection.
    opt_out = ws.apply_non_interactive_cli_defaults(
        {**clean_env, "D3NEXUS_PAGER_GUARD": "0"}
    )
    assert "PAGER" not in opt_out
    assert "NEXTEST_PAGER" not in opt_out

    # check_disk_budget preserves existing substrings [SE-02] and appends multi-clone CoW note.
    gib = 1024**3
    (tmp_path / ".worktrees" / "epic_a" / "target").mkdir(parents=True)
    warn = ws.check_disk_budget(
        tmp_path, env={}, disk_usage=lambda _p: SimpleNamespace(free=int(10 * gib))
    )
    block = ws.check_disk_budget(
        tmp_path, env={}, disk_usage=lambda _p: SimpleNamespace(free=int(2 * gib))
    )
    assert "d3nexus worktree-gc --all-repos --prune-caches" in warn.message
    assert "reclaimable caches:" in warn.message
    assert "--prune-cache-dir" in warn.message
    assert "d3nexus worktree-gc --all-repos --apply --prune-caches" in block.message
    assert "d3nexus clean-cache" in block.message
    assert "--prune-cache-dir" in block.message
