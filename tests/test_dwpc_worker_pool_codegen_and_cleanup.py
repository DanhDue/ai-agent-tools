"""Tier C integration tests for Task 03: Worker pool Dart codegen seeding, merge sync, hub bridges, and DerivedData cleanup.

Covers BDD Scenarios:
- DWPC-HP-04: Worker pool init_slots and sync_slot seed gitignored Dart generated files after git clean -fd
- DWPC-ST-02: merge_slot propagates single-slot Dart codegen outputs to main_wt and purges obsolete generated files for Wave N+1
- DWPC-ST-03: merge_slot detects 3-way same-package Dart merge collisions, evicts stale package outputs, and runs manifest codegen
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
KIT_SCRIPTS_DIR = REPO_ROOT / "scripts"
POOL_SCRIPT = SCRIPTS_DIR / "manage_worker_pool.py"

for _p in (SCRIPTS_DIR, KIT_SCRIPTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import _worktree_storage as _ws  # noqa: E402
import manage_worker_pool  # noqa: E402

DART_GITIGNORE = (
    ".worktrees/\n"
    ".devtool/.memory.lock\n"
    ".devtool/state/\n"
    ".devtool/logs/\n"
    ".dart_tool/\n"
    "packages/*/.dart_tool/\n"
    "features/*/.dart_tool/\n"
    "bricks/*/hooks/.dart_tool/\n"
    "*.g.dart\n"
    "*.freezed.dart\n"
    "*.gr.dart\n"
    "*.config.dart\n"
    "*.mocks.dart\n"
    "*.gen.dart\n"
    "**/generated/**\n"
)


def _git_env(home: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["HOME"] = str(home)
    env["REAL_HOME"] = str(home)
    return env


def _git(cwd: Path, *args: str, home: Path) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=_git_env(home),
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout.strip()


def _write_text(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def _write_plist(path: Path, payload: dict[str, Any], *, binary: bool = True) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fmt = plistlib.FMT_BINARY if binary else plistlib.FMT_XML
    with path.open("wb") as fh:
        plistlib.dump(payload, fh, fmt=fmt)
    return path


def _init_dart_pool_repo(
    tmp_path: Path,
    *,
    epic_dir: str,
    epic_slug: str,
    extra_files: dict[str, str] | None = None,
) -> tuple[Path, Path, Path, Path]:
    """Create a hermetic Dart git repository with an epic worktree and isolated HOME/cache."""
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    cache_root = tmp_path / "cache"
    cache_root.mkdir(parents=True, exist_ok=True)
    dd_dir = tmp_path / "derived_data"
    dd_dir.mkdir(parents=True, exist_ok=True)

    repo = tmp_path / "repo"
    repo.mkdir(parents=True, exist_ok=True)

    _git(repo, "init", "-q", "-b", "main", home=home)
    _git(repo, "config", "user.name", "DWPC Test User", home=home)
    _git(repo, "config", "user.email", "dwpc@example.invalid", home=home)

    _write_text(repo / ".gitignore", DART_GITIGNORE)
    _write_text(repo / "pubspec.yaml", "name: root_app\nversion: 1.0.0\n")
    _write_text(repo / "pubspec.lock", "packages:\n  root_app:\n    version: 1.0.0\n")
    _write_text(repo / "lib" / "main.dart", "void main() {}\n")
    if extra_files:
        for rel, content in extra_files.items():
            _write_text(repo / rel, content)

    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Initial Dart workspace", home=home)

    main_wt = repo / ".worktrees" / epic_dir
    main_wt.parent.mkdir(parents=True, exist_ok=True)
    _git(
        repo,
        "worktree",
        "add",
        "-q",
        str(main_wt),
        "-b",
        f"epic/{epic_slug}",
        "main",
        home=home,
    )
    return repo, main_wt, home, dd_dir


def _run_pool_cli(
    cwd: Path,
    args: list[str],
    *,
    home: Path,
    dd_dir: Path,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = _git_env(home)
    env["WORKSPACE_ROOT"] = str(cwd)
    env["D3NEXUS_CACHE_ROOT"] = str(home.parent / "cache")
    env["D3NEXUS_XCODE_DERIVED_DATA_DIR"] = str(dd_dir)
    env["D3NEXUS_WARM_BASE"] = "0"
    for key in (
        "AGY_PROFILE",
        "ANTIGRAVITY_PROFILE",
        "AGY_PROGRAMMER_MODEL",
        "AGY_PROGRAMMER_EFFORT",
    ):
        env.pop(key, None)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, "-B", str(POOL_SCRIPT), *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_dwpc_hp_04_pool_init_and_sync_seed_gitignored_dart_codegen_and_relink_dart_tool(
    tmp_path: Path,
) -> None:
    """[DWPC-HP-04] Worker pool init_slots and sync_slot seed gitignored Dart generated files after git clean -fd."""
    epic_dir = "epic_pool"
    epic_slug = "epic-pool"
    repo, main_wt, home, dd_dir = _init_dart_pool_repo(
        tmp_path,
        epic_dir=epic_dir,
        epic_slug=epic_slug,
        extra_files={
            "lib/di/injection.dart": "// di entrypoint\n",
            "packages/core/pubspec.yaml": "name: core\nversion: 1.0.0\n",
            "packages/core/lib/user.dart": "class User {}\n",
            "features/auth/pubspec.yaml": "name: auth\nversion: 1.0.0\n",
            "features/auth/lib/auth.dart": "class Auth {}\n",
        },
    )

    main_resolved = str(main_wt.resolve())
    _write_json(
        main_wt / ".dart_tool" / "package_config.json",
        {"configVersion": 2, "packages": []},
    )
    _write_text(
        main_wt / ".dart_tool" / "native_assets.yaml",
        f"assets:\n  - path: {main_resolved}/.dart_tool/lib/libsqlite3.dylib\n",
    )
    _write_json(
        main_wt / ".dart_tool" / "hooks_runner" / "sqlite3" / "hook.json",
        {"lib": f"file://{main_resolved}/.dart_tool/lib/libsqlite3.dylib"},
    )
    _write_text(
        main_wt / ".dart_tool" / "flutter_build" / "dead_hash" / "app.dill",
        "stale-dill",
    )
    _write_json(
        main_wt / "packages" / "core" / ".dart_tool" / "package_config.json",
        {"configVersion": 2, "packages": []},
    )
    _write_text(
        main_wt / "packages" / "core" / ".dart_tool" / "native_assets.yaml",
        f"assets:\n  - path: {main_resolved}/packages/core/.dart_tool/lib/core.dylib\n",
    )

    expected_codegen: dict[str, str] = {
        "lib/di/injection.config.dart": "// GENERATED DI CONFIG v1\n",
        "packages/core/lib/user.freezed.dart": "// GENERATED FREEZED USER v1\n",
        "packages/core/lib/user.g.dart": "// GENERATED JSON USER v1\n",
        "features/auth/lib/generated/translations.g.dart": "// GENERATED SLANG v1\n",
    }
    for rel, content in expected_codegen.items():
        _write_text(main_wt / rel, content)

    # Deliberately invert pubspec.lock vs pubspec.yaml mtimes in main_wt
    older_ns = 1_700_000_000_000_000_000
    newer_ns = older_ns + 5_000_000_000
    os.utime(main_wt / "pubspec.lock", ns=(older_ns, older_ns))
    os.utime(main_wt / ".dart_tool" / "package_config.json", ns=(older_ns, older_ns))
    os.utime(main_wt / "pubspec.yaml", ns=(newer_ns, newer_ns))
    os.utime(main_wt / "packages" / "core" / "pubspec.yaml", ns=(newer_ns, newer_ns))
    os.utime(main_wt / "features" / "auth" / "pubspec.yaml", ns=(newer_ns, newer_ns))

    init_res = _run_pool_cli(
        main_wt,
        ["init", "--epic-dir", epic_dir, "--epic-slug", epic_slug, "--pool-size", "2"],
        home=home,
        dd_dir=dd_dir,
    )
    assert init_res.returncode == 0, init_res.stderr

    slot1 = manage_worker_pool.get_slot_path(repo, epic_dir, 1)
    slot2 = manage_worker_pool.get_slot_path(repo, epic_dir, 2)
    slot1_resolved = str(slot1.resolve())

    # After init: both slots have byte-identical generated files, relinked .dart_tool, and scrubbed flutter_build
    for slot in (slot1, slot2):
        assert (slot / ".dart_tool").is_dir()
        assert not (slot / ".dart_tool").is_symlink()
        assert not (slot / ".dart_tool" / "flutter_build").exists()
        for rel, expected in expected_codegen.items():
            assert (slot / rel).is_file(), f"missing {rel} in {slot}"
            assert (slot / rel).read_bytes() == expected.encode("utf-8")

    assert (
        main_wt / ".dart_tool" / "flutter_build" / "dead_hash" / "app.dill"
    ).is_file()

    # Introduce untracked scratch file, deleted generated file, stale generated file, and inverted lock mtime in slot-1
    _write_text(slot1 / "scratch_untracked.tmp", "scratch\n")
    (slot1 / "lib" / "di" / "injection.config.dart").unlink()
    _write_text(slot1 / "packages" / "core" / "lib" / "user.g.dart", "// STALE\n")
    _write_text(
        slot1 / "packages" / "core" / "lib" / "stale_leftover.g.dart",
        "// SHOULD BE PURGED\n",
    )
    os.utime(slot1 / "pubspec.lock", ns=(older_ns, older_ns))

    sync_res = _run_pool_cli(
        main_wt,
        [
            "sync",
            "--epic-dir",
            epic_dir,
            "--epic-slug",
            epic_slug,
            "--slot",
            "1",
            "--status",
            "working",
        ],
        home=home,
        dd_dir=dd_dir,
    )
    assert sync_res.returncode == 0, sync_res.stderr

    assert not (slot1 / "scratch_untracked.tmp").exists()
    assert not (slot1 / "packages" / "core" / "lib" / "stale_leftover.g.dart").exists()

    for slot in (slot1, slot2):
        for rel, expected in expected_codegen.items():
            assert (slot / rel).is_file(), f"missing {rel} in {slot} after sync"
            assert (slot / rel).read_bytes() == expected.encode("utf-8")

    native_assets = (slot1 / ".dart_tool" / "native_assets.yaml").read_text(
        encoding="utf-8"
    )
    assert f"{slot1_resolved}/.dart_tool/lib/libsqlite3.dylib" in native_assets
    assert f"{main_resolved}/.dart_tool" not in native_assets

    hook_text = (
        slot1 / ".dart_tool" / "hooks_runner" / "sqlite3" / "hook.json"
    ).read_text(encoding="utf-8")
    assert f"file://{slot1_resolved}/.dart_tool/lib/libsqlite3.dylib" in hook_text
    assert f"{main_resolved}/.dart_tool" not in hook_text

    pkg_native_assets = (
        slot1 / "packages" / "core" / ".dart_tool" / "native_assets.yaml"
    ).read_text(encoding="utf-8")
    assert (
        f"{slot1_resolved}/packages/core/.dart_tool/lib/core.dylib" in pkg_native_assets
    )
    assert f"{main_resolved}/packages/core/.dart_tool" not in pkg_native_assets

    pubspec_mtimes = [
        os.lstat(slot1 / p).st_mtime_ns
        for p in (
            "pubspec.yaml",
            "packages/core/pubspec.yaml",
            "features/auth/pubspec.yaml",
        )
    ]
    max_yaml_ns = max(pubspec_mtimes)
    lock_ns = os.lstat(slot1 / "pubspec.lock").st_mtime_ns
    pkg_cfg_ns = os.lstat(slot1 / ".dart_tool" / "package_config.json").st_mtime_ns
    assert lock_ns >= max_yaml_ns + 1_000_000_000
    assert pkg_cfg_ns >= max_yaml_ns + 1_000_000_000


def test_link_shared_caches_skips_relink_on_preexisting_dart_tool_and_honors_env_opt_outs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """link_shared_caches relinks only freshly materialized .dart_tool mounts and honors env opt-outs."""
    epic_dir = "epic_relink_opt"
    epic_slug = "epic-relink-opt"
    repo, main_wt, home, _dd_dir = _init_dart_pool_repo(
        tmp_path,
        epic_dir=epic_dir,
        epic_slug=epic_slug,
        extra_files={
            "packages/core/pubspec.yaml": "name: core\nversion: 1.0.0\n",
            "packages/core/lib/core.dart": "class Core {}\n",
        },
    )
    slot1 = manage_worker_pool.get_slot_path(repo, epic_dir, 1)
    _git(
        repo,
        "worktree",
        "add",
        "-q",
        str(slot1),
        "-b",
        f"epic/{epic_slug}-slot-1",
        f"epic/{epic_slug}",
        home=home,
    )

    main_resolved = str(main_wt.resolve())
    _write_text(
        main_wt / ".dart_tool" / "native_assets.yaml",
        f"path: {main_resolved}/.dart_tool/lib/a.dylib\n",
    )
    _write_text(
        main_wt / "packages" / "core" / ".dart_tool" / "native_assets.yaml",
        f"path: {main_resolved}/packages/core/.dart_tool/lib/b.dylib\n",
    )
    _write_text(main_wt / "lib" / "app.g.dart", "// generated\n")

    relink_calls: list[Path] = []
    orig_relink = _ws.relink_dart_tool_paths

    def _spy_relink(dst_dart_tool: Path, src_root: Path, dst_root: Path) -> list[str]:
        relink_calls.append(dst_dart_tool)
        return orig_relink(dst_dart_tool, src_root, dst_root)

    monkeypatch.setattr(_ws, "relink_dart_tool_paths", _spy_relink)

    # First call: both .dart_tool trees are freshly cloned and relinked
    manage_worker_pool.link_shared_caches(main_wt, slot1)
    assert set(relink_calls) == {
        slot1 / ".dart_tool",
        slot1 / "packages" / "core" / ".dart_tool",
    }

    # Second call: both already exist -> neither is relinked again
    relink_calls.clear()
    manage_worker_pool.link_shared_caches(main_wt, slot1)
    assert relink_calls == []

    # Remove only packages/core/.dart_tool -> only that freshly cloned mount is relinked
    shutil.rmtree(slot1 / "packages" / "core" / ".dart_tool")
    manage_worker_pool.link_shared_caches(main_wt, slot1)
    assert relink_calls == [slot1 / "packages" / "core" / ".dart_tool"]

    # Opt-out env vars disable codegen seeding and mtime normalization
    (slot1 / "lib" / "app.g.dart").unlink()
    older_ns = 1_700_000_000_000_000_000
    newer_ns = older_ns + 5_000_000_000
    os.utime(slot1 / "pubspec.yaml", ns=(newer_ns, newer_ns))
    os.utime(slot1 / "pubspec.lock", ns=(older_ns, older_ns))

    monkeypatch.setenv("D3NEXUS_CODEGEN_SEED", "0")
    monkeypatch.setenv("D3NEXUS_MTIME_MIRROR", "0")
    manage_worker_pool.link_shared_caches(main_wt, slot1)
    assert not (slot1 / "lib" / "app.g.dart").exists()
    assert os.lstat(slot1 / "pubspec.lock").st_mtime_ns == older_ns


def test_init_slots_creates_worktree_hub_bridges_for_tracked_parent_symlinks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """init_slots calls ensure_worktree_hub_bridges so tracked ../<hub>/... symlinks resolve in slots."""
    ws_dir = tmp_path / "workspace"
    hub_dir = ws_dir / "HubRepo" / "shared-contracts" / "sat"
    _write_text(hub_dir / "api_contract.md", "# Shared API Contract\n")

    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    dd_dir = tmp_path / "derived_data"
    dd_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("D3NEXUS_XCODE_DERIVED_DATA_DIR", str(dd_dir))
    monkeypatch.setenv("D3NEXUS_WARM_BASE", "0")

    repo = ws_dir / "sat_repo"
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main", home=home)
    _git(repo, "config", "user.name", "DWPC Test User", home=home)
    _git(repo, "config", "user.email", "dwpc@example.invalid", home=home)
    _write_text(repo / ".gitignore", DART_GITIGNORE)
    _write_text(repo / "README.md", "# Sat Repo\n")
    os.symlink("../HubRepo/shared-contracts/sat", repo / "shared-contracts")
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Add tracked hub symlink", home=home)

    epic_dir = "epic_hub"
    epic_slug = "epic-hub"
    main_wt = repo / ".worktrees" / epic_dir
    main_wt.parent.mkdir(parents=True, exist_ok=True)
    _git(
        repo,
        "worktree",
        "add",
        "-q",
        str(main_wt),
        "-b",
        f"epic/{epic_slug}",
        "main",
        home=home,
    )

    bridge = repo / ".worktrees" / "HubRepo"
    assert not os.path.lexists(bridge)

    created = manage_worker_pool.init_slots(repo, epic_dir, epic_slug, pool_size=1)
    assert len(created) == 1
    assert bridge.is_symlink()
    assert os.readlink(bridge) == "../../HubRepo"
    assert (created[0] / "shared-contracts" / "api_contract.md").read_text(
        encoding="utf-8"
    ) == "# Shared API Contract\n"


def _seed_di_codegen_manifest(repo_dir: Path, *, script_body: str) -> None:
    _write_text(repo_dir / "scripts" / "gen_di.py", script_body)
    _write_json(
        repo_dir / ".agents" / "quality" / "flutter-quality.json",
        {
            "schema_version": 1,
            "stack": "flutter",
            "capabilities": {
                "codegen": {
                    "command": [sys.executable, "scripts/gen_di.py"],
                }
            },
        },
    )


class TestDwpcWorkerPool_Integration:
    """Tier C1 subcutaneous git-worktree integration suite for DWPC-HP-04, DWPC-ST-02, and DWPC-ST-03."""

    def test_dwpc_hp_04_integration_pool_init_and_sync(self, tmp_path: Path) -> None:
        """[DWPC-HP-04] Subcutaneous CLI integration check for worker pool Dart codegen seeding and .dart_tool relinking."""
        test_dwpc_hp_04_pool_init_and_sync_seed_gitignored_dart_codegen_and_relink_dart_tool(
            tmp_path
        )

    def test_dwpc_st_02_merge_slot_propagates_single_slot_dart_codegen_and_purges_obsolete_for_wave_next(
        self, tmp_path: Path
    ) -> None:
        """[DWPC-ST-02] merge_slot propagates single-slot Dart codegen outputs to main_wt and purges obsolete generated files for Wave N+1."""
        epic_dir = "epic_wave_sync"
        epic_slug = "epic-wave-sync"
        repo, main_wt, home, dd_dir = _init_dart_pool_repo(
            tmp_path,
            epic_dir=epic_dir,
            epic_slug=epic_slug,
            extra_files={
                "packages/net/pubspec.yaml": "name: net\nversion: 1.0.0\n",
                "packages/net/lib/api.dart": "class ApiV1 {}\n",
                "packages/other/pubspec.yaml": "name: other\nversion: 1.0.0\n",
                "packages/other/lib/other.dart": "class Other {}\n",
            },
        )

        _write_text(main_wt / "packages" / "net" / "lib" / "api.g.dart", "// v1\n")
        _write_text(
            main_wt / "packages" / "net" / "lib" / "obsolete.g.dart", "// old\n"
        )
        _write_text(
            main_wt / "packages" / "other" / "lib" / "keep.g.dart", "// untouched\n"
        )

        init_res = _run_pool_cli(
            main_wt,
            [
                "init",
                "--epic-dir",
                epic_dir,
                "--epic-slug",
                epic_slug,
                "--pool-size",
                "2",
            ],
            home=home,
            dd_dir=dd_dir,
        )
        assert init_res.returncode == 0, init_res.stderr

        slot1 = manage_worker_pool.get_slot_path(repo, epic_dir, 1)
        slot2 = manage_worker_pool.get_slot_path(repo, epic_dir, 2)

        # Confirm Wave 1 slots received initial v1 + obsolete generated files
        assert (slot2 / "packages" / "net" / "lib" / "api.g.dart").read_text(
            encoding="utf-8"
        ) == "// v1\n"
        assert (slot2 / "packages" / "net" / "lib" / "obsolete.g.dart").is_file()

        # Worker in slot-1 updates api.dart, deletes obsolete.g.dart, writes updated api.g.dart ("// v2"), and commits tracked change
        _write_text(slot1 / "packages" / "net" / "lib" / "api.dart", "class ApiV2 {}\n")
        (slot1 / "packages" / "net" / "lib" / "obsolete.g.dart").unlink()
        _write_text(slot1 / "packages" / "net" / "lib" / "api.g.dart", "// v2\n")
        _git(slot1, "add", "packages/net/lib/api.dart", home=home)
        _git(slot1, "commit", "-q", "-m", "[EPIC_WAVE_SYNC] Update net API", home=home)

        merge_res = _run_pool_cli(
            main_wt,
            ["merge", "--epic-dir", epic_dir, "--epic-slug", epic_slug, "--slot", "1"],
            home=home,
            dd_dir=dd_dir,
        )
        assert merge_res.returncode == 0, merge_res.stderr

        sync_res = _run_pool_cli(
            main_wt,
            [
                "sync",
                "--epic-dir",
                epic_dir,
                "--epic-slug",
                epic_slug,
                "--slot",
                "2",
                "--status",
                "working",
            ],
            home=home,
            dd_dir=dd_dir,
        )
        assert sync_res.returncode == 0, sync_res.stderr

        assert (main_wt / "packages" / "net" / "lib" / "api.g.dart").read_text(
            encoding="utf-8"
        ) == "// v2\n"
        assert (slot2 / "packages" / "net" / "lib" / "api.g.dart").read_text(
            encoding="utf-8"
        ) == "// v2\n"
        assert not (main_wt / "packages" / "net" / "lib" / "obsolete.g.dart").exists()
        assert not (slot2 / "packages" / "net" / "lib" / "obsolete.g.dart").exists()
        assert (main_wt / "packages" / "other" / "lib" / "keep.g.dart").read_text(
            encoding="utf-8"
        ) == "// untouched\n"
        assert (slot2 / "packages" / "other" / "lib" / "keep.g.dart").read_text(
            encoding="utf-8"
        ) == "// untouched\n"

    def test_dwpc_st_03_merge_slot_detects_3way_collision_evicts_and_runs_manifest_codegen(
        self, tmp_path: Path
    ) -> None:
        """[DWPC-ST-03] merge_slot detects 3-way same-package Dart merge collisions, evicts stale package outputs, and runs manifest codegen."""
        epic_dir = "epic_collision"
        epic_slug = "epic-collision"
        gen_script = (
            "from pathlib import Path\n"
            "di_dir = Path('lib/di')\n"
            "services = sorted(\n"
            "    p.stem for p in di_dir.glob('*.dart') if not p.name.endswith('.config.dart')\n"
            ")\n"
            "out = di_dir / 'injection.config.dart'\n"
            "out.write_text('// services: ' + ','.join(services) + '\\n', encoding='utf-8')\n"
        )
        repo, main_wt, home, dd_dir = _init_dart_pool_repo(
            tmp_path,
            epic_dir=epic_dir,
            epic_slug=epic_slug,
            extra_files={"lib/di/.gitkeep": ""},
        )
        _seed_di_codegen_manifest(main_wt, script_body=gen_script)
        _git(main_wt, "add", "-A", home=home)
        _git(main_wt, "commit", "-q", "-m", "Add manifest codegen script", home=home)

        init_res = _run_pool_cli(
            main_wt,
            [
                "init",
                "--epic-dir",
                epic_dir,
                "--epic-slug",
                epic_slug,
                "--pool-size",
                "2",
            ],
            home=home,
            dd_dir=dd_dir,
        )
        assert init_res.returncode == 0, init_res.stderr

        slot1 = manage_worker_pool.get_slot_path(repo, epic_dir, 1)
        slot2 = manage_worker_pool.get_slot_path(repo, epic_dir, 2)

        # Slot 1 adds service_a.dart and generates partial injection.config.dart with service_a
        _write_text(slot1 / "lib" / "di" / "service_a.dart", "class ServiceA {}\n")
        _write_text(
            slot1 / "lib" / "di" / "injection.config.dart",
            "// services: service_a\n",
        )
        _git(slot1, "add", "lib/di/service_a.dart", home=home)
        _git(slot1, "commit", "-q", "-m", "[EPIC_COLLISION] Add service_a", home=home)

        # Parallel slot 2 (branched from pre-Wave-1 base) adds service_b.dart in the same root package
        _write_text(slot2 / "lib" / "di" / "service_b.dart", "class ServiceB {}\n")
        _write_text(
            slot2 / "lib" / "di" / "injection.config.dart",
            "// services: service_b\n",
        )
        _git(slot2, "add", "lib/di/service_b.dart", home=home)
        _git(slot2, "commit", "-q", "-m", "[EPIC_COLLISION] Add service_b", home=home)

        # Merge slot 1 first (fast-forward)
        m1 = _run_pool_cli(
            main_wt,
            ["merge", "--epic-dir", epic_dir, "--epic-slug", epic_slug, "--slot", "1"],
            home=home,
            dd_dir=dd_dir,
        )
        assert m1.returncode == 0, m1.stderr
        assert (main_wt / "lib" / "di" / "injection.config.dart").read_text(
            encoding="utf-8"
        ) == "// services: service_a\n"

        # Merge slot 2 (3-way --no-ff merge in same root package "")
        m2 = _run_pool_cli(
            main_wt,
            ["merge", "--epic-dir", epic_dir, "--epic-slug", epic_slug, "--slot", "2"],
            home=home,
            dd_dir=dd_dir,
        )
        assert m2.returncode == 0, m2.stderr
        assert "CODEGEN_MERGE_SYNC=" not in m2.stderr

        merged_config = (main_wt / "lib" / "di" / "injection.config.dart").read_text(
            encoding="utf-8"
        )
        assert "service_a" in merged_config
        assert "service_b" in merged_config
        assert merged_config == "// services: service_a,service_b\n"

        hb_path = repo / ".devtool" / "state" / f"{epic_slug}.heartbeat.json"
        hb = json.loads(hb_path.read_text(encoding="utf-8"))
        assert "[codegen_rc=" not in hb["last_event"]


def test_merge_slot_collision_codegen_failure_emits_stderr_and_heartbeat_warning(
    tmp_path: Path,
) -> None:
    """3-way collision codegen failure prints CODEGEN_MERGE_SYNC=<status>:<rc> to stderr and appends [codegen_rc=<rc>] to heartbeat."""
    epic_dir = "epic_collision_fail"
    epic_slug = "epic-collision-fail"
    # Verify stale injection.config.dart was evicted before running, then exit 17
    failing_script = (
        "from pathlib import Path\n"
        "import sys\n"
        "assert not Path('lib/di/injection.config.dart').exists(), 'stale output not evicted'\n"
        "sys.exit(17)\n"
    )
    repo, main_wt, home, dd_dir = _init_dart_pool_repo(
        tmp_path,
        epic_dir=epic_dir,
        epic_slug=epic_slug,
        extra_files={"lib/di/.gitkeep": ""},
    )
    _seed_di_codegen_manifest(main_wt, script_body=failing_script)
    _git(main_wt, "add", "-A", home=home)
    _git(main_wt, "commit", "-q", "-m", "Add failing codegen script", home=home)

    init_res = _run_pool_cli(
        main_wt,
        ["init", "--epic-dir", epic_dir, "--epic-slug", epic_slug, "--pool-size", "2"],
        home=home,
        dd_dir=dd_dir,
    )
    assert init_res.returncode == 0, init_res.stderr

    slot1 = manage_worker_pool.get_slot_path(repo, epic_dir, 1)
    slot2 = manage_worker_pool.get_slot_path(repo, epic_dir, 2)

    _write_text(slot1 / "lib" / "di" / "service_a.dart", "class ServiceA {}\n")
    _write_text(
        slot1 / "lib" / "di" / "injection.config.dart",
        "// services: service_a\n",
    )
    _git(slot1, "add", "lib/di/service_a.dart", home=home)
    _git(slot1, "commit", "-q", "-m", "[EPIC_COLLISION_FAIL] Add service_a", home=home)

    _write_text(slot2 / "lib" / "di" / "service_b.dart", "class ServiceB {}\n")
    _write_text(
        slot2 / "lib" / "di" / "injection.config.dart",
        "// services: service_b\n",
    )
    _git(slot2, "add", "lib/di/service_b.dart", home=home)
    _git(slot2, "commit", "-q", "-m", "[EPIC_COLLISION_FAIL] Add service_b", home=home)

    m1 = _run_pool_cli(
        main_wt,
        ["merge", "--epic-dir", epic_dir, "--epic-slug", epic_slug, "--slot", "1"],
        home=home,
        dd_dir=dd_dir,
    )
    assert m1.returncode == 0, m1.stderr
    assert (main_wt / "lib" / "di" / "injection.config.dart").is_file()

    m2 = _run_pool_cli(
        main_wt,
        [
            "merge",
            "--epic-dir",
            epic_dir,
            "--epic-slug",
            epic_slug,
            "--slot",
            "2",
            "--task",
            "task_02_b",
        ],
        home=home,
        dd_dir=dd_dir,
    )
    assert m2.returncode == 0, m2.stderr
    assert "CODEGEN_MERGE_SYNC=codegen_failed:17" in m2.stderr
    assert not (main_wt / "lib" / "di" / "injection.config.dart").exists()

    hb_path = repo / ".devtool" / "state" / f"{epic_slug}.heartbeat.json"
    hb = json.loads(hb_path.read_text(encoding="utf-8"))
    assert hb["last_event"] == "Merged slot-2 (task_02_b) [codegen_rc=17]"


def _configure_hermetic_derived_data_env(
    monkeypatch: pytest.MonkeyPatch, dd_dir: Path
) -> None:
    monkeypatch.setenv("D3NEXUS_XCODE_DERIVED_DATA_DIR", str(dd_dir))
    monkeypatch.delenv("D3NEXUS_DERIVED_DATA_GC", raising=False)
    if sys.platform != "darwin":
        orig_reap = _ws.reap_orphaned_xcode_derived_data

        def _darwin_reap(
            repo_root: Path,
            *,
            dry_run: bool = True,
            derived_data_root: Path | None = None,
            platform: str = "darwin",
        ) -> list[_ws.DerivedDataReclaimEntry]:
            return orig_reap(
                repo_root,
                dry_run=dry_run,
                derived_data_root=derived_data_root,
                platform="darwin",
            )

        monkeypatch.setattr(_ws, "reap_orphaned_xcode_derived_data", _darwin_reap)


def test_cleanup_slots_report_path_scoped_ide_restore_and_reaps_orphaned_derived_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """cleanup_slots_report applies path-scoped IDE title restore and reaps orphaned Darwin DerivedData."""
    epic_dir = "epic_cleanup"
    epic_slug = "epic-cleanup"
    initial_settings = {
        "editor.tabSize": 2,
        "workbench.colorCustomizations": {"editor.background": "#000000"},
    }
    repo, main_wt, home, dd_dir = _init_dart_pool_repo(
        tmp_path,
        epic_dir=epic_dir,
        epic_slug=epic_slug,
        extra_files={
            ".vscode/settings.json": json.dumps(initial_settings, indent=2) + "\n",
        },
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("D3NEXUS_WARM_BASE", "0")
    _configure_hermetic_derived_data_env(monkeypatch, dd_dir)

    manage_worker_pool.init_slots(repo, epic_dir, epic_slug, pool_size=2)
    slot1 = manage_worker_pool.get_slot_path(repo, epic_dir, 1)
    slot2 = manage_worker_pool.get_slot_path(repo, epic_dir, 2)

    noisy_settings = {
        "editor.tabSize": 2,
        "window.title": "Slot IDE Window",
        "workbench.colorCustomizations": {
            "editor.background": "#000000",
            "titleBar.activeBackground": "#112233",
            "statusBar.background": "#112233",
        },
    }
    # slot-1: ONLY IDE title/bar-color noise -> restored and removed cleanly
    _write_json(slot1 / ".vscode" / "settings.json", noisy_settings)
    # slot-2: IDE title/bar-color noise PLUS real untracked file -> title noise restored, slot preserved dirty
    _write_json(slot2 / ".vscode" / "settings.json", noisy_settings)
    _write_text(slot2 / "wip_notes.txt", "keep me\n")

    repo_resolved = repo.resolve()
    _write_plist(
        dd_dir / "Runner-slot1" / "info.plist",
        {
            "WorkspacePath": str(
                repo_resolved
                / ".worktrees"
                / f"{epic_dir}-slot-1"
                / "ios"
                / "Runner.xcworkspace"
            )
        },
        binary=True,
    )
    _write_plist(
        dd_dir / "Runner-slot2" / "info.plist",
        {
            "WorkspacePath": str(
                repo_resolved
                / ".worktrees"
                / f"{epic_dir}-slot-2"
                / "ios"
                / "Runner.xcworkspace"
            )
        },
        binary=False,
    )
    _write_plist(
        dd_dir / "Runner-dead-prior" / "info.plist",
        {
            "WorkspacePath": str(
                repo_resolved
                / ".worktrees"
                / "deleted_epic-slot-1"
                / "ios"
                / "Runner.xcworkspace"
            )
        },
        binary=True,
    )
    _write_plist(
        dd_dir / "Runner-epic-main" / "info.plist",
        {
            "WorkspacePath": str(
                repo_resolved / ".worktrees" / epic_dir / "ios" / "Runner.xcworkspace"
            )
        },
        binary=True,
    )
    (dd_dir / "ModuleCache.noindex").mkdir(parents=True, exist_ok=True)
    _write_text(dd_dir / "ModuleCache.noindex" / "cache.pcm", "shared")

    report = manage_worker_pool.cleanup_slots_report(
        repo, epic_dir, epic_slug, pool_size=2
    )

    assert set(report.keys()) == {
        "ok",
        "removed",
        "preserved_dirty",
        "preserved_unmerged",
        "preserved_in_use",
        "ghosts_removed",
        "derived_data_removed",
    }
    assert report["ok"] is False
    assert report["removed"] == [f"epic/{epic_slug}-slot-1"]
    assert report["preserved_dirty"] == [f"epic/{epic_slug}-slot-2"]
    assert report["preserved_unmerged"] == []
    assert sorted(report["derived_data_removed"]) == [
        "Runner-dead-prior",
        "Runner-slot1",
    ]

    assert not slot1.exists()
    assert slot2.is_dir()
    # Path-scoped restore cleaned slot-2's .vscode/settings.json without touching wip_notes.txt
    assert (
        json.loads((slot2 / ".vscode" / "settings.json").read_text(encoding="utf-8"))
        == initial_settings
    )
    assert (slot2 / "wip_notes.txt").read_text(encoding="utf-8") == "keep me\n"

    assert not (dd_dir / "Runner-dead-prior").exists()
    assert not (dd_dir / "Runner-slot1").exists()
    assert (dd_dir / "Runner-slot2").is_dir()
    assert (dd_dir / "Runner-epic-main").is_dir()
    assert (dd_dir / "ModuleCache.noindex").is_dir()

    # Once wip_notes.txt is removed, second cleanup removes slot-2 and reaps Runner-slot2
    (slot2 / "wip_notes.txt").unlink()
    report2 = manage_worker_pool.cleanup_slots_report(
        repo, epic_dir, epic_slug, pool_size=2
    )
    assert report2["ok"] is True
    assert report2["removed"] == [f"epic/{epic_slug}-slot-2"]
    assert report2["derived_data_removed"] == ["Runner-slot2"]
    assert not slot2.exists()
    assert not (dd_dir / "Runner-slot2").exists()
    assert (dd_dir / "Runner-epic-main").is_dir()
    assert (dd_dir / "ModuleCache.noindex").is_dir()


def test_cleanup_slots_report_preserves_substantive_vscode_edit_and_honors_derived_data_opt_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """cleanup_slots_report preserves substantive .vscode/settings.json edits and honors D3NEXUS_DERIVED_DATA_GC=0."""
    epic_dir = "epic_cleanup_guard"
    epic_slug = "epic-cleanup-guard"
    repo, _main_wt, home, dd_dir = _init_dart_pool_repo(
        tmp_path,
        epic_dir=epic_dir,
        epic_slug=epic_slug,
        extra_files={
            ".vscode/settings.json": json.dumps({"editor.tabSize": 2}, indent=2) + "\n",
        },
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("D3NEXUS_WARM_BASE", "0")
    _configure_hermetic_derived_data_env(monkeypatch, dd_dir)
    monkeypatch.setenv("D3NEXUS_DERIVED_DATA_GC", "0")

    manage_worker_pool.init_slots(repo, epic_dir, epic_slug, pool_size=1)
    slot1 = manage_worker_pool.get_slot_path(repo, epic_dir, 1)

    _write_json(
        slot1 / ".vscode" / "settings.json",
        {"editor.tabSize": 4, "window.title": "Edited"},
    )
    _write_plist(
        dd_dir / "Runner-dead" / "info.plist",
        {
            "WorkspacePath": str(
                repo.resolve()
                / ".worktrees"
                / "dead_slot"
                / "ios"
                / "Runner.xcworkspace"
            )
        },
        binary=True,
    )

    report = manage_worker_pool.cleanup_slots_report(
        repo, epic_dir, epic_slug, pool_size=1
    )
    assert report["ok"] is False
    assert report["preserved_dirty"] == [f"epic/{epic_slug}-slot-1"]
    assert report["derived_data_removed"] == []
    assert (dd_dir / "Runner-dead").is_dir()
    assert (
        json.loads((slot1 / ".vscode" / "settings.json").read_text(encoding="utf-8"))[
            "editor.tabSize"
        ]
        == 4
    )


def test_cleanup_slots_report_skips_ide_restore_on_tracked_dirty_slot_and_tolerates_derived_data_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """cleanup_slots_report leaves .vscode/settings.json untouched on tracked-dirty slots and tolerates DerivedData reaper errors."""
    epic_dir = "epic_tracked_dirty"
    epic_slug = "epic-tracked-dirty"
    initial_settings = {
        "editor.tabSize": 2,
        "workbench.colorCustomizations": {"editor.background": "#000000"},
    }
    repo, _main_wt, home, dd_dir = _init_dart_pool_repo(
        tmp_path,
        epic_dir=epic_dir,
        epic_slug=epic_slug,
        extra_files={
            ".vscode/settings.json": json.dumps(initial_settings, indent=2) + "\n",
        },
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("D3NEXUS_WARM_BASE", "0")
    _configure_hermetic_derived_data_env(monkeypatch, dd_dir)

    manage_worker_pool.init_slots(repo, epic_dir, epic_slug, pool_size=2)
    slot1 = manage_worker_pool.get_slot_path(repo, epic_dir, 1)
    slot2 = manage_worker_pool.get_slot_path(repo, epic_dir, 2)

    noisy_settings = {
        "editor.tabSize": 2,
        "window.title": "Tracked Dirty Slot",
        "workbench.colorCustomizations": {
            "editor.background": "#000000",
            "titleBar.activeBackground": "#112233",
        },
    }
    # slot-1 has BOTH .vscode/settings.json title noise AND a modified tracked source file
    _write_json(slot1 / ".vscode" / "settings.json", noisy_settings)
    _write_text(slot1 / "lib" / "main.dart", "void main() { print('wip'); }\n")

    def _boom_reap(*_args: Any, **_kwargs: Any) -> list[Any]:
        raise PermissionError("simulated host DerivedData fs error")

    monkeypatch.setattr(_ws, "reap_orphaned_xcode_derived_data", _boom_reap)

    report = manage_worker_pool.cleanup_slots_report(
        repo, epic_dir, epic_slug, pool_size=2
    )
    assert report["ok"] is False
    assert report["removed"] == [f"epic/{epic_slug}-slot-2"]
    assert report["preserved_dirty"] == [f"epic/{epic_slug}-slot-1"]
    assert report["derived_data_removed"] == []
    assert slot1.is_dir()
    assert not slot2.exists()
    assert (
        json.loads((slot1 / ".vscode" / "settings.json").read_text(encoding="utf-8"))
        == noisy_settings
    )
    assert (slot1 / "lib" / "main.dart").read_text(
        encoding="utf-8"
    ) == "void main() { print('wip'); }\n"
    hb = json.loads(
        (repo / ".devtool" / "state" / f"{epic_slug}.heartbeat.json").read_text(
            encoding="utf-8"
        )
    )
    assert "slot-2" not in hb.get("slots", {})
