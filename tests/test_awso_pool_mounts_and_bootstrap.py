"""Tier C1 integration tests for Task 02: Pool mount split, pool_mounts parity, and subproject-aware bootstrap."""

from __future__ import annotations

from collections.abc import Iterator
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
QC_SCRIPTS_DIR = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
REGISTRY_PATH = SCRIPTS_DIR / "_stack_lifecycle_registry.py"
POOL_SCRIPT = SCRIPTS_DIR / "manage_worker_pool.py"
BOOTSTRAP_SCRIPT = SCRIPTS_DIR / "bootstrap_worktree.sh"
PROVIDER_COMMON_PATH = QC_SCRIPTS_DIR / "_provider_manifest_common.py"
VALIDATE_CONTRACT_SCRIPT = QC_SCRIPTS_DIR / "validate_quality_contract.py"
CHECK_QUALITY_SCHEMA_PATH = (
    REPO_ROOT
    / "skills"
    / "quality_check"
    / "resources"
    / "schemas"
    / "check-quality.schema.json"
)


def _load_module(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _load_registry() -> ModuleType:
    return _load_module(REGISTRY_PATH, "_awso_t2_stack_lifecycle_registry")


def _load_provider_common() -> ModuleType:
    return _load_module(PROVIDER_COMMON_PATH, "_awso_t2_provider_manifest_common")


def _clean_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("D3NEXUS_PYISO_", "D3NEXUS_EDITABLE_REMAP", "GIT_"))
        and k
        not in (
            "UV_NO_SYNC",
            "UV_PROJECT_ENVIRONMENT",
            "VIRTUAL_ENV",
            "PYTHONPATH",
            "AGY_PROFILE",
            "ANTIGRAVITY_PROFILE",
            "AGY_PROGRAMMER_MODEL",
            "AGY_PROGRAMMER_EFFORT",
        )
    }
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_AUTHOR_NAME"] = "AWSO Test"
    env["GIT_AUTHOR_EMAIL"] = "awso@example.invalid"
    env["GIT_COMMITTER_NAME"] = "AWSO Test"
    env["GIT_COMMITTER_EMAIL"] = "awso@example.invalid"
    if extra:
        env.update(extra)
    return env


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        env=_clean_env(),
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert proc.returncode == 0, f"git {' '.join(args)} failed: {proc.stderr}"
    return proc


def _init_repo(repo: Path, *, gitignore: str = "") -> Path:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    if gitignore:
        (repo / ".gitignore").write_text(gitignore, encoding="utf-8")
    (repo / "README.md").write_text("# AWSO Test Repo\n", encoding="utf-8")
    return repo


def _commit_all(repo: Path, message: str = "init") -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)


def _add_worktree(repo: Path, wt_path: Path, branch: str, base: str = "main") -> Path:
    wt_path.parent.mkdir(parents=True, exist_ok=True)
    _git(repo, "worktree", "add", "-q", "-b", branch, str(wt_path), base)
    return wt_path


def _write(base: Path, rel: str, content: str | bytes) -> Path:
    target = base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        target.write_bytes(content)
    else:
        target.write_text(content, encoding="utf-8")
    return target


def _write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def _create_venv(venv_dir: Path) -> Path:
    subprocess.run(
        [sys.executable, "-m", "venv", "--without-pip", str(venv_dir)],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return venv_dir


def _make_recording_bin(
    bin_dir: Path,
    name: str,
    record_file: Path,
    *,
    check_exit: int = 0,
    record_env_keys: tuple[str, ...] = (),
    check_target_file: str | None = None,
) -> Path:
    """Create a fake executable appending JSON-line records on each invocation."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    exe = bin_dir / name
    script = (
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        "from pathlib import Path\n"
        f"record_file = Path({str(record_file)!r})\n"
        f"env_keys = {list(record_env_keys)!r}\n"
        f"target_rel = {check_target_file!r}\n"
        "entry = {'argv': sys.argv[1:]}\n"
        "if env_keys:\n"
        "    entry['env'] = {k: os.environ.get(k) for k in env_keys}\n"
        "    entry['present'] = {k: (k in os.environ) for k in env_keys}\n"
        "if target_rel is not None:\n"
        "    entry['target_seeded'] = (Path.cwd() / target_rel).is_file()\n"
        "record_file.parent.mkdir(parents=True, exist_ok=True)\n"
        "with record_file.open('a', encoding='utf-8') as f:\n"
        "    f.write(json.dumps(entry) + '\\n')\n"
        f"if '--check' in sys.argv[1:]:\n"
        f"    sys.exit({check_exit})\n"
        "sys.exit(0)\n"
    )
    exe.write_text(script, encoding="utf-8")
    exe.chmod(0o755)
    return exe


def _read_records(record_file: Path) -> list[dict[str, Any]]:
    if not record_file.is_file():
        return []
    return [
        json.loads(line)
        for line in record_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _run_pool_cli(
    cwd: Path,
    args: list[str],
    *,
    home: Path,
) -> subprocess.CompletedProcess[str]:
    env = _clean_env(
        {
            "HOME": str(home),
            "REAL_HOME": str(home),
            "WORKSPACE_ROOT": str(cwd),
            "D3NEXUS_DISK_MIN_GB": "0",
            "D3NEXUS_DISK_WARN_GB": "0",
        }
    )
    return subprocess.run(
        [sys.executable, "-B", str(POOL_SCRIPT), *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


@pytest.fixture
def short_tmp(tmp_path: Path) -> Iterator[Path]:
    """Use tmp_path when short enough for 127-byte shebang limits, else an isolated /tmp dir."""
    if len(str(tmp_path.resolve())) <= 55:
        yield tmp_path
    else:
        with tempfile.TemporaryDirectory(prefix="aw2_", dir="/tmp") as td:
            yield Path(td)


class TestAwsoPoolMountsAndBootstrap_Integration:
    """Tier C1 integration scenarios for Task 02 (pool mount split, schema parity, and bootstrap seed)."""

    def test_awso_hp_04_slots_cow_clone_mutable_build_trees(
        self, tmp_path: Path
    ) -> None:
        """[AWSO-HP-04] Pool slots CoW-clone mutable build and codegen trees and keep symlinks only for package stores."""
        home = tmp_path / "home"
        home.mkdir()
        gitignore = "\n".join(
            [
                ".worktrees/",
                ".devtool/.memory.lock",
                ".devtool/state/",
                ".devtool/logs/",
                "target/",
                ".gradle/",
                "android/.gradle/",
                ".build/",
                ".astro/",
                "apps/*/.astro/",
                ".pytest_cache/",
                ".mypy_cache/",
                ".ruff_cache/",
                "packages/*/android/local.properties",
                "node_modules",
                "apps/*/node_modules",
                ".venv",
                "apps/*/.venv",
                "",
            ]
        )
        repo = _init_repo(tmp_path / "repo", gitignore=gitignore)
        _commit_all(repo, "init")

        epic_dir = "awso_demo"
        epic_slug = "awso-demo"
        epic_wt = _add_worktree(
            repo, repo / ".worktrees" / epic_dir, f"epic/{epic_slug}"
        )

        cow_files: dict[str, tuple[str, bytes]] = {
            "target": ("target/debug/app.bin", b"rust-bin-v1"),
            ".gradle": (".gradle/8.5/fileHashes/fileHashes.bin", b"gradle-hash-v1"),
            "android/.gradle": ("android/.gradle/8.5/x.bin", b"android-gradle-v1"),
            ".build": (".build/debug/out.o", b"swift-obj-v1"),
            ".astro": (".astro/types.d.ts", b"export type Root = 1;\n"),
            "apps/web/.astro": ("apps/web/.astro/data-store.json", b'{"store":1}\n'),
            ".pytest_cache": (".pytest_cache/v/cache/lastfailed", b"{}\n"),
            ".mypy_cache": (".mypy_cache/3.12/x.json", b'{"mypy":1}\n'),
            ".ruff_cache": (".ruff_cache/0.6/y", b"ruff-v1"),
            "packages/plugin/android/local.properties": (
                "packages/plugin/android/local.properties",
                b"sdk.dir=/sdk\n",
            ),
        }
        venv_files: dict[str, tuple[str, bytes]] = {
            ".venv": (".venv/bin/python", b"#!/bin/sh\n"),
            "apps/worker/.venv": ("apps/worker/.venv/bin/python", b"#!/bin/sh\n"),
        }
        symlink_files: dict[str, tuple[str, bytes]] = {
            "node_modules": ("node_modules/pkg/index.js", b"module.exports = 1;\n"),
            "apps/web/node_modules": (
                "apps/web/node_modules/pkg/index.js",
                b"module.exports = 2;\n",
            ),
        }

        for rel_file, content in cow_files.values():
            _write(epic_wt, rel_file, content)
        for rel_file, content in venv_files.values():
            _write(epic_wt, rel_file, content)
        for rel_file, content in symlink_files.values():
            _write(epic_wt, rel_file, content)

        init_res = _run_pool_cli(
            epic_wt, ["init", epic_dir, "--pool-size", "1"], home=home
        )
        assert init_res.returncode == 0, init_res.stdout + init_res.stderr

        sync_res = _run_pool_cli(
            epic_wt,
            [
                "sync",
                epic_dir,
                "--slot",
                "1",
                "--task",
                "task_02",
                "--status",
                "working",
            ],
            home=home,
        )
        assert sync_res.returncode == 0, sync_res.stdout + sync_res.stderr

        slot1 = repo / ".worktrees" / f"{epic_dir}-slot-1"

        for mount_root, (rel_file, expected_bytes) in cow_files.items():
            dst = slot1 / mount_root
            assert dst.exists(), f"missing cow mount {mount_root}"
            assert not dst.is_symlink(), (
                f"{mount_root} must be a real non-symlink entry"
            )
            assert (slot1 / rel_file).read_bytes() == expected_bytes

        # A slot .venv is a CoW clone, never a symlink; it is skipped (main venv is
        # then used read-only) when the slot path is too long for a portable #! line.
        ws = _load_registry()._load_worktree_storage()
        for mount_root, (rel_file, expected_bytes) in venv_files.items():
            dst = slot1 / mount_root
            assert not dst.is_symlink(), f"{mount_root} must never be a symlink"
            assert dst.is_dir() == ws.venv_path_relocatable(dst.parent), mount_root
            if dst.is_dir():
                assert (slot1 / rel_file).read_bytes() == expected_bytes

        for mount_root in symlink_files:
            dst = slot1 / mount_root
            assert dst.is_symlink(), f"{mount_root} must be a symlink"
            assert dst.resolve() == (epic_wt / mount_root).resolve()

        # Mutating CoW clone in slot leaves epic worktree untouched
        (slot1 / "target" / "debug" / "app.bin").write_text("slot", encoding="utf-8")
        assert (epic_wt / "target" / "debug" / "app.bin").read_bytes() == b"rust-bin-v1"

        # Second sync preserves CoW clone contents and keeps git status clean
        sync2 = _run_pool_cli(
            epic_wt,
            [
                "sync",
                epic_dir,
                "--slot",
                "1",
                "--task",
                "task_02",
                "--status",
                "working",
            ],
            home=home,
        )
        assert sync2.returncode == 0, sync2.stdout + sync2.stderr
        assert (slot1 / "target" / "debug" / "app.bin").read_text(
            encoding="utf-8"
        ) == "slot"
        assert _git(slot1, "status", "--porcelain").stdout == ""

    def test_awso_hp_05_bootstrap_strips_isolation_and_checks_seeded_venv(
        self,
        short_tmp: Path,
    ) -> None:
        """[AWSO-HP-05] bootstrap_worktree.sh strips inherited isolation and replaces redundant uv sync with a verified check after a CoW seed while still running custom bootstrap commands."""
        repo = _init_repo(short_tmp / "r", gitignore=".worktrees/\n.venv/\n")
        _write(
            repo,
            "pyproject.toml",
            '[project]\nname = "demo"\nversion = "0.1.0"\n'
            '[project.optional-dependencies]\ndev = ["pytest"]\n',
        )
        _write(repo, "uv.lock", "version = 1\n")
        _write_json(
            repo / ".agents" / "quality" / "python-quality.json",
            {
                "schema_version": 1,
                "bootstrap": [
                    ["uv", "sync", "--all-extras"],
                    ["python3", "-c", "open('custom.marker','w').write('ok')"],
                ],
                "capabilities": {},
                "profiles": {"pr": [], "epic": []},
            },
        )
        _commit_all(repo, "init")
        _create_venv(repo / ".venv")

        wt = _add_worktree(repo, repo / ".worktrees" / "wt", "epic/hp05")

        fake_bin = short_tmp / "bin"
        uv_record = short_tmp / "uv_records.jsonl"
        _make_recording_bin(
            fake_bin,
            "uv",
            uv_record,
            check_exit=0,
            record_env_keys=(
                "UV_PROJECT_ENVIRONMENT",
                "VIRTUAL_ENV",
                "UV_NO_SYNC",
                "D3NEXUS_EDITABLE_REMAP",
                "PYTHONPATH",
                "PATH",
                "D3NEXUS_PYISO_PYTHONPATH",
                "D3NEXUS_PYISO_PATH",
                "D3NEXUS_PYISO_VENV",
            ),
        )

        shim_dir = short_tmp / "shim"
        other_root = short_tmp / "other"
        injected_path_entry = str(short_tmp / "injected_venv_bin")
        env = _clean_env(
            {
                "PATH": f"{injected_path_entry}{os.pathsep}{fake_bin}{os.pathsep}{os.environ.get('PATH', '')}",
                "D3NEXUS_DISK_MIN_GB": "0",
                "D3NEXUS_DISK_WARN_GB": "0",
                "UV_PROJECT_ENVIRONMENT": str(repo / ".venv"),
                "VIRTUAL_ENV": str(repo / ".venv"),
                "D3NEXUS_PYISO_VENV": str(repo / ".venv"),
                "UV_NO_SYNC": "1",
                "D3NEXUS_EDITABLE_REMAP": f"{repo}={other_root}",
                "PYTHONPATH": f"{repo / 'src'}{os.pathsep}{shim_dir}{os.pathsep}/extra",
                "D3NEXUS_PYISO_PYTHONPATH": f"{repo / 'src'}{os.pathsep}{shim_dir}",
                "D3NEXUS_PYISO_PATH": injected_path_entry,
            }
        )

        res = subprocess.run(
            ["bash", str(BOOTSTRAP_SCRIPT), str(wt)],
            cwd=wt,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert res.returncode == 0, res.stdout + res.stderr
        assert (wt / ".venv" / "bin" / "python").exists()
        assert (wt / "custom.marker").read_text(encoding="utf-8") == "ok"

        records = _read_records(uv_record)
        assert len(records) == 1, records
        assert records[0]["argv"] == ["sync", "--all-extras", "--check"]

        present = records[0]["present"]
        recorded_env = records[0]["env"]
        for stripped_key in (
            "UV_PROJECT_ENVIRONMENT",
            "VIRTUAL_ENV",
            "UV_NO_SYNC",
            "D3NEXUS_EDITABLE_REMAP",
            "D3NEXUS_PYISO_PYTHONPATH",
            "D3NEXUS_PYISO_PATH",
            "D3NEXUS_PYISO_VENV",
        ):
            assert present[stripped_key] is False, (
                f"{stripped_key} should be unset, got {recorded_env[stripped_key]!r}"
            )
        assert recorded_env["PYTHONPATH"] == "/extra"
        assert injected_path_entry not in (recorded_env["PATH"] or "").split(os.pathsep)

    def test_awso_hp_12_flutter_fvm_pub_workspace_and_dart_tool_seed(
        self,
        tmp_path: Path,
    ) -> None:
        """[AWSO-HP-12] Flutter worktrees honour .fvmrc and Dart Pub Workspaces and seed .dart_tool from a matching pubspec.lock."""
        repo = _init_repo(
            tmp_path / "nexus",
            gitignore=".worktrees/\nsecureFiles/\n.dart_tool/\n",
        )
        _write(repo, ".fvmrc", '{"flutter": "3.47.0"}\n')
        _write(
            repo,
            "pubspec.yaml",
            "name: nexus_workspace\n"
            "environment:\n  sdk: ^3.6.0\n"
            "workspace:\n  - packages/core\n  - packages/plugin\n",
        )
        _write(
            repo, "packages/core/pubspec.yaml", "name: core\nresolution: workspace\n"
        )
        _write(
            repo,
            "packages/plugin/pubspec.yaml",
            "name: plugin\nresolution: workspace\n",
        )
        _write(repo, "pubspec.lock", "# Generated by pub\npackages: {}\n")
        copy_stub = _write(
            repo,
            ".agents/skills/copy_secure_configurations/resources/scripts/copy_secure_files.sh",
            "#!/bin/sh\necho 'Copied secure configs cleanly'\nexit 0\n",
        )
        copy_stub.chmod(0o755)
        _commit_all(repo, "init nexus workspace")

        # Gitignored runtime caches in main checkout
        _write(repo, "secureFiles/dev.json", '{"env": "dev"}\n')
        _write(
            repo,
            ".dart_tool/package_config.json",
            '{"configVersion": 2, "packages": []}\n',
        )

        # Worktree 1: Dart Pub Workspace, matching pubspec.lock, no melos.yaml (CoW-seeded skip)
        wt1 = _add_worktree(repo, repo / ".worktrees" / "wt1", "epic/pub-ws")

        # Worktree 2: commits hookless melos.yaml with identical pubspec.lock (CoW-seeded skip)
        wt2 = _add_worktree(repo, repo / ".worktrees" / "wt2", "epic/melos-ws")
        _write(wt2, "melos.yaml", "name: nexus_melos\npackages:\n  - packages/*\n")
        _commit_all(wt2, "add melos.yaml")

        # Worktree 3: unseeded Dart Pub Workspace (differing pubspec.lock) -> routes fvm flutter pub get
        wt3 = _add_worktree(repo, repo / ".worktrees" / "wt3", "epic/pub-ws-unseeded")
        _write(
            wt3,
            "pubspec.lock",
            "# Generated by pub\npackages:\n  meta:\n    version: '1.15.0'\n",
        )
        _commit_all(wt3, "bump pubspec.lock")

        # Worktree 4: matching pubspec.lock with melos.yaml bootstrap hooks -> routes fvm dart run melos bootstrap
        wt4 = _add_worktree(repo, repo / ".worktrees" / "wt4", "epic/melos-hooks")
        _write(
            wt4,
            "melos.yaml",
            "name: nexus_melos\n"
            "packages:\n"
            "  - packages/*\n"
            "command:\n"
            "  bootstrap:\n"
            "    hooks:\n"
            "      post: echo ok\n",
        )
        _commit_all(wt4, "add melos.yaml with bootstrap hooks")

        fake_bin = tmp_path / "bin"
        fvm_rec = tmp_path / "fvm.jsonl"
        flutter_rec = tmp_path / "flutter.jsonl"
        melos_rec = tmp_path / "melos.jsonl"
        _make_recording_bin(fake_bin, "fvm", fvm_rec)
        _make_recording_bin(fake_bin, "flutter", flutter_rec)
        _make_recording_bin(fake_bin, "melos", melos_rec)

        env = _clean_env(
            {
                "PATH": f"{fake_bin}{os.pathsep}{os.environ.get('PATH', '')}",
                "D3NEXUS_DISK_MIN_GB": "0",
                "D3NEXUS_DISK_WARN_GB": "0",
            }
        )

        res1 = subprocess.run(
            ["bash", str(BOOTSTRAP_SCRIPT), str(wt1)],
            cwd=wt1,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert res1.returncode == 0, res1.stdout + res1.stderr
        assert (wt1 / ".dart_tool" / "package_config.json").read_bytes() == (
            repo / ".dart_tool" / "package_config.json"
        ).read_bytes()
        assert (
            "Verified CoW-seeded .dart_tool (skipped pub/melos bootstrap)."
            in res1.stdout
        )
        assert _read_records(fvm_rec) == []
        assert _read_records(flutter_rec) == []
        assert _read_records(melos_rec) == []

        res2 = subprocess.run(
            ["bash", str(BOOTSTRAP_SCRIPT), str(wt2)],
            cwd=wt2,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert res2.returncode == 0, res2.stdout + res2.stderr
        assert (wt2 / ".dart_tool" / "package_config.json").read_bytes() == (
            repo / ".dart_tool" / "package_config.json"
        ).read_bytes()
        assert (
            "Verified CoW-seeded .dart_tool (skipped pub/melos bootstrap)."
            in res2.stdout
        )
        assert _read_records(fvm_rec) == []
        assert _read_records(flutter_rec) == []
        assert _read_records(melos_rec) == []

        res3 = subprocess.run(
            ["bash", str(BOOTSTRAP_SCRIPT), str(wt3)],
            cwd=wt3,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert res3.returncode == 0, res3.stdout + res3.stderr
        assert not (wt3 / ".dart_tool" / "package_config.json").exists()
        assert [r["argv"] for r in _read_records(fvm_rec)] == [
            ["flutter", "pub", "get"]
        ]
        assert _read_records(flutter_rec) == []
        assert _read_records(melos_rec) == []

        # Clear record file before hooked melos run
        fvm_rec.unlink(missing_ok=True)
        res4 = subprocess.run(
            ["bash", str(BOOTSTRAP_SCRIPT), str(wt4)],
            cwd=wt4,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert res4.returncode == 0, res4.stdout + res4.stderr
        assert (wt4 / ".dart_tool" / "package_config.json").read_bytes() == (
            repo / ".dart_tool" / "package_config.json"
        ).read_bytes()
        assert [r["argv"] for r in _read_records(fvm_rec)] == [
            ["dart", "run", "melos", "bootstrap"]
        ]
        assert _read_records(flutter_rec) == []
        assert _read_records(melos_rec) == []

    def test_awso_ec_05_materialize_mounts_replaces_legacy_symlinks_and_skips_tracked(
        self,
        tmp_path: Path,
    ) -> None:
        """[AWSO-EC-05] materialize_mounts replaces legacy target and .astro symlinks, skips absent caches, and never mounts tracked paths."""
        reg = _load_registry()
        repo = _init_repo(
            tmp_path / "repo",
            gitignore=".worktrees/\ntarget/\n.astro/\n.pytest_cache/\n",
        )
        _write(repo, ".build/manifest.json", '{"tracked": true}\n')
        _commit_all(repo, "track .build/manifest.json")

        epic_wt = _add_worktree(repo, repo / ".worktrees" / "epic_ec05", "epic/ec05")
        slot = _add_worktree(
            repo,
            repo / ".worktrees" / "epic_ec05-slot-1",
            "epic/ec05-slot-1",
            "epic/ec05",
        )

        _write(epic_wt, "target/debug/app.bin", b"app-bin-data")
        _write(epic_wt, ".astro/types.d.ts", "export type T = string;\n")
        # Legacy symlinks in slot from previous defaults
        (slot / "target").symlink_to(epic_wt / "target")
        (slot / ".astro").symlink_to(epic_wt / ".astro")
        assert (slot / "target").is_symlink()
        assert (slot / ".astro").is_symlink()

        materialized = reg.PoolWorkspaceStrategy.materialize_mounts(epic_wt, slot)

        for rel in ("target", ".astro"):
            dst = slot / rel
            assert dst.is_dir() and not dst.is_symlink(), (
                f"{rel} must be real directory"
            )
            assert rel in materialized["cow_copy"]

        assert (slot / "target" / "debug" / "app.bin").read_bytes() == b"app-bin-data"
        assert (slot / ".astro" / "types.d.ts").read_text(
            encoding="utf-8"
        ) == "export type T = string;\n"
        assert ".pytest_cache" not in materialized["cow_copy"]
        assert ".build" not in materialized["cow_copy"]
        assert not (slot / ".build").is_symlink()
        assert not (slot / ".build" / "manifest.json").is_symlink()
        assert (slot / ".build" / "manifest.json").read_text(
            encoding="utf-8"
        ) == '{"tracked": true}\n'

    def test_awso_ec_11_bootstrap_polyglot_monorepo_without_root_manifests(
        self,
        short_tmp: Path,
    ) -> None:
        """[AWSO-EC-11] bootstrap_worktree.sh bootstraps a polyglot monorepo without root Python or Web manifests."""
        repo = _init_repo(
            short_tmp / "d3",
            gitignore=(
                ".worktrees/\n"
                "apps/align-worker/.venv/\n"
                "apps/learning-web/node_modules/\n"
                "target/\n"
            ),
        )
        _write(repo, "Cargo.toml", "[workspace]\nmembers = []\n")
        _write(
            repo,
            "apps/align-worker/pyproject.toml",
            '[project]\nname = "align-worker"\nversion = "0.1.0"\n',
        )
        _write(repo, "apps/align-worker/uv.lock", "version = 1\n")
        _write(
            repo,
            "apps/learning-web/package.json",
            '{"name": "learning-web", "version": "1.0.0"}\n',
        )
        _write(
            repo,
            "apps/learning-web/package-lock.json",
            '{"name": "learning-web", "lockfileVersion": 3}\n',
        )
        _write_json(
            repo / ".agents" / "quality" / "python-quality.json",
            {
                "schema_version": 1,
                "bootstrap": [["uv", "--directory", "apps/align-worker", "sync"]],
                "capabilities": {},
                "profiles": {"pr": [], "epic": []},
            },
        )
        _write_json(
            repo / ".agents" / "quality" / "web-quality.json",
            {
                "schema_version": 1,
                "capabilities": {
                    "audit": ["npm", "--prefix", "apps/learning-web", "audit"],
                },
                "profiles": {"pr": ["audit"], "epic": ["audit"]},
            },
        )
        _commit_all(repo, "init D3Nexus-shaped monorepo")

        _create_venv(repo / "apps" / "align-worker" / ".venv")
        _write(
            repo,
            "apps/learning-web/node_modules/pkg/index.js",
            "module.exports = 42;\n",
        )

        wt = _add_worktree(repo, repo / ".worktrees" / "wt", "epic/ec11")

        fake_bin = short_tmp / "bin"
        uv_rec = short_tmp / "uv.jsonl"
        npm_rec = short_tmp / "npm.jsonl"
        cargo_rec = short_tmp / "cargo.jsonl"
        _make_recording_bin(fake_bin, "uv", uv_rec, check_exit=0)
        _make_recording_bin(fake_bin, "npm", npm_rec)
        _make_recording_bin(fake_bin, "cargo", cargo_rec)

        env = _clean_env(
            {
                "PATH": f"{fake_bin}{os.pathsep}{os.environ.get('PATH', '')}",
                "D3NEXUS_DISK_MIN_GB": "0",
                "D3NEXUS_DISK_WARN_GB": "0",
            }
        )

        res = subprocess.run(
            ["bash", str(BOOTSTRAP_SCRIPT), str(wt)],
            cwd=wt,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert res.returncode == 0, res.stdout + res.stderr
        assert [r["argv"] for r in _read_records(uv_rec)] == [
            ["--directory", "apps/align-worker", "sync", "--check"]
        ]
        assert [r["argv"] for r in _read_records(npm_rec)] == [
            ["--prefix", "apps/learning-web", "install"]
        ]
        assert [r["argv"] for r in _read_records(cargo_rec)] == [
            ["check", "--workspace"]
        ]
        assert (wt / "apps" / "align-worker" / ".venv" / "bin" / "python").exists()
        assert (
            wt / "apps" / "learning-web" / "node_modules" / "pkg" / "index.js"
        ).is_file()

    def test_awso_st_02_changed_lockfile_failed_check_and_rust_target_seed(
        self,
        short_tmp: Path,
    ) -> None:
        """[AWSO-ST-02] Changed lockfiles fall back to a normal uv sync, a failed check triggers the real sync, and Rust target is seeded before cargo check."""
        repo = _init_repo(
            short_tmp / "r",
            gitignore=".worktrees/\n.venv/\ntarget/\n",
        )
        _write(
            repo,
            "pyproject.toml",
            '[project]\nname = "demo"\nversion = "0.1.0"\n'
            '[project.optional-dependencies]\nextra = ["httpx>=0.27"]\n'
            '[dependency-groups]\ndev = ["pytest>=8.0"]\n',
        )
        _write(repo, "uv.lock", "version = 1\n# main\n")
        _write(repo, "Cargo.toml", "[workspace]\nmembers = []\n")
        _commit_all(repo, "init")

        _create_venv(repo / ".venv")
        _write(repo, "target/debug/app.bin", b"rust-seed")

        # Worktree 1: uv.lock differs from main
        wt1 = _add_worktree(repo, repo / ".worktrees" / "wt1", "epic/diff-lock")
        _write(wt1, "uv.lock", "version = 1\n# changed\n")
        _commit_all(wt1, "change uv.lock")

        fake_bin1 = short_tmp / "bin1"
        uv_rec1 = short_tmp / "uv1.jsonl"
        cargo_rec1 = short_tmp / "cargo1.jsonl"
        _make_recording_bin(fake_bin1, "uv", uv_rec1, check_exit=0)
        _make_recording_bin(
            fake_bin1, "cargo", cargo_rec1, check_target_file="target/debug/app.bin"
        )

        env1 = _clean_env(
            {
                "PATH": f"{fake_bin1}{os.pathsep}{os.environ.get('PATH', '')}",
                "D3NEXUS_DISK_MIN_GB": "0",
                "D3NEXUS_DISK_WARN_GB": "0",
            }
        )
        res1 = subprocess.run(
            ["bash", str(BOOTSTRAP_SCRIPT), str(wt1)],
            cwd=wt1,
            env=env1,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert res1.returncode == 0, res1.stdout + res1.stderr
        assert [r["argv"] for r in _read_records(uv_rec1)] == [
            ["sync", "--all-extras", "--group", "dev"]
        ]
        assert not (wt1 / ".venv").exists()
        cargo_entries = _read_records(cargo_rec1)
        assert len(cargo_entries) == 1
        assert cargo_entries[0]["argv"] == ["check", "--workspace"]
        assert cargo_entries[0]["target_seeded"] is True

        # Worktree 2: identical uv.lock, fake uv exits 1 on --check -> fallback to real sync
        wt2 = _add_worktree(repo, repo / ".worktrees" / "wt2", "epic/same-lock")
        fake_bin2 = short_tmp / "bin2"
        uv_rec2 = short_tmp / "uv2.jsonl"
        cargo_rec2 = short_tmp / "cargo2.jsonl"
        _make_recording_bin(fake_bin2, "uv", uv_rec2, check_exit=1)
        _make_recording_bin(
            fake_bin2, "cargo", cargo_rec2, check_target_file="target/debug/app.bin"
        )

        env2 = _clean_env(
            {
                "PATH": f"{fake_bin2}{os.pathsep}{os.environ.get('PATH', '')}",
                "D3NEXUS_DISK_MIN_GB": "0",
                "D3NEXUS_DISK_WARN_GB": "0",
            }
        )
        res2 = subprocess.run(
            ["bash", str(BOOTSTRAP_SCRIPT), str(wt2)],
            cwd=wt2,
            env=env2,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert res2.returncode == 0, res2.stdout + res2.stderr
        assert [r["argv"] for r in _read_records(uv_rec2)] == [
            ["sync", "--all-extras", "--group", "dev", "--check"],
            ["sync", "--all-extras", "--group", "dev"],
        ]

    def test_awso_ar_02_pool_strategy_delegates_clone_and_refuses_heavy_symlink(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """[AWSO-AR-02] PoolWorkspaceStrategy delegates cloning to the engine and never symlinks a heavy cow_copy mount it could not clone."""
        reg = _load_registry()
        source_text = REGISTRY_PATH.read_text(encoding="utf-8")

        assert reg.DEFAULT_SYMLINK_MOUNTS == (
            "node_modules",
            "apps/*/node_modules",
            "Pods",
        )
        expected_cow_tail = (
            ".astro",
            "apps/*/.astro",
            "target",
            ".gradle",
            "android/.gradle",
            "packages/*/android/.gradle",
            "packages/*/android/local.properties",
            ".build",
            ".pytest_cache",
            ".mypy_cache",
            ".ruff_cache",
            ".venv",
            "apps/*/.venv",
        )
        assert (
            reg.DEFAULT_COW_COPY_MOUNTS[-len(expected_cow_tail) :] == expected_cow_tail
        )
        assert '"-R"' not in source_text
        assert "symlinks=False" not in source_text
        assert not hasattr(reg, "_remove_path")

        repo = _init_repo(tmp_path / "repo", gitignore=".worktrees/\ntarget/\n")
        _commit_all(repo, "init")
        epic_wt = _add_worktree(repo, repo / ".worktrees" / "epic_ar02", "epic/ar02")
        slot = _add_worktree(
            repo,
            repo / ".worktrees" / "epic_ar02-slot-1",
            "epic/ar02-slot-1",
            "epic/ar02",
        )

        big_file = epic_wt / "target" / "debug" / "huge.bin"
        big_file.parent.mkdir(parents=True, exist_ok=True)
        with big_file.open("wb") as handle:
            os.truncate(handle.fileno(), 65 * 1024 * 1024)

        fake_bin = tmp_path / "fail_cp_bin"
        fake_bin.mkdir(parents=True, exist_ok=True)
        fake_cp = fake_bin / "cp"
        fake_cp.write_text(
            f"#!{sys.executable}\nimport sys\nsys.stderr.write('cp clone disabled\\n')\nsys.exit(1)\n",
            encoding="utf-8",
        )
        fake_cp.chmod(0o755)
        monkeypatch.setenv(
            "PATH", f"{fake_bin}{os.pathsep}{os.environ.get('PATH', '')}"
        )

        materialized = reg.PoolWorkspaceStrategy.materialize_mounts(epic_wt, slot)

        assert not (slot / "target").exists()
        assert not (slot / "target").is_symlink()
        assert "target" not in materialized["symlink"]
        assert "target" not in materialized["cow_copy"]

        # Also verify graceful skip when _worktree_storage engine is unavailable
        monkeypatch.setattr(reg, "_load_worktree_storage", lambda: None)
        capsys.readouterr()
        reg._copy_cow_tree(epic_wt / "target", slot / "target")
        err_out = capsys.readouterr().err
        assert "_worktree_storage.py unavailable; skipped cow_copy" in err_out
        assert not (slot / "target").exists()

    def test_awso_ar_06_pool_mounts_optional_boolean_schema_parity(
        self,
        tmp_path: Path,
    ) -> None:
        """[AWSO-AR-06] pool_mounts accepts an optional boolean consistently across the registry validator, the JSON Schema, and PoolWorkspaceStrategy."""
        reg = _load_registry()
        common = _load_provider_common()

        schema = json.loads(CHECK_QUALITY_SCHEMA_PATH.read_text(encoding="utf-8"))
        item_schema = schema["properties"]["pool_mounts"]["items"]
        schema_keys = set(item_schema["properties"].keys())

        expected_keys = frozenset({"path", "mode", "optional"})
        assert common.POOL_MOUNT_ENTRY_KEYS == expected_keys
        assert reg.POOL_MOUNT_ENTRY_KEYS == expected_keys
        assert schema_keys == set(expected_keys)
        assert item_schema["properties"]["optional"] == {"type": "boolean"}
        assert item_schema["additionalProperties"] is False
        assert item_schema["required"] == ["path", "mode"]

        lyrics_sync_mounts = [
            {"path": ".venv", "mode": "symlink", "optional": True},
            {"path": ".pytest_cache", "mode": "cow_copy", "optional": True},
            {"path": ".mypy_cache", "mode": "cow_copy", "optional": True},
            {"path": ".ruff_cache", "mode": "cow_copy", "optional": True},
        ]
        valid_repo = tmp_path / "lyrics_sync"
        valid_reg = _write_json(
            valid_repo / ".agents" / "quality" / "check_quality.json",
            {
                "schema_version": 1,
                "providers": [
                    {
                        "id": "python-core",
                        "skill": "d3nexus:python-quality-check",
                        "required": True,
                        "profiles": ["pr", "epic"],
                    }
                ],
                "pool_mounts": lyrics_sync_mounts,
            },
        )

        val_ok = subprocess.run(
            [sys.executable, str(VALIDATE_CONTRACT_SCRIPT), "registry", str(valid_reg)],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        assert val_ok.returncode == 0, val_ok.stdout + val_ok.stderr
        parsed_ok = json.loads(val_ok.stdout)
        assert parsed_ok["status"] == "PASS"
        assert parsed_ok["findings"] == []

        strategy = reg.PoolWorkspaceStrategy.from_repo(valid_repo)
        assert strategy.validation_errors == ()
        resolved_paths = {rule.path for rule in strategy.rules}
        assert "work" not in resolved_paths
        assert "out" not in resolved_paths

        # Non-boolean optional -> invalid_pool_mount_optional + registry validation error (skipped)
        bad_opt_repo = tmp_path / "bad_opt"
        bad_opt_reg = _write_json(
            bad_opt_repo / ".agents" / "quality" / "check_quality.json",
            {
                "schema_version": 1,
                "providers": [
                    {
                        "id": "python-core",
                        "skill": "d3nexus:python-quality-check",
                        "required": True,
                        "profiles": ["pr"],
                    }
                ],
                "pool_mounts": [{"path": "x", "mode": "symlink", "optional": "yes"}],
            },
        )
        val_bad_opt = subprocess.run(
            [
                sys.executable,
                str(VALIDATE_CONTRACT_SCRIPT),
                "registry",
                str(bad_opt_reg),
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        assert val_bad_opt.returncode == 1
        parsed_bad_opt = json.loads(val_bad_opt.stdout)
        assert any(
            f["code"] == "invalid_pool_mount_optional"
            and f.get("field") == "pool_mounts[0].optional"
            for f in parsed_bad_opt["findings"]
        ), parsed_bad_opt["findings"]

        bad_opt_strategy = reg.PoolWorkspaceStrategy.from_repo(bad_opt_repo)
        assert any(
            "optional must be a boolean" in err
            for err in bad_opt_strategy.validation_errors
        )
        assert "x" not in {rule.path for rule in bad_opt_strategy.rules}

        # Unknown extra field -> unknown_field in validator + validation error (still applied in registry)
        extra_repo = tmp_path / "extra_field"
        extra_reg = _write_json(
            extra_repo / ".agents" / "quality" / "check_quality.json",
            {
                "schema_version": 1,
                "providers": [
                    {
                        "id": "python-core",
                        "skill": "d3nexus:python-quality-check",
                        "required": True,
                        "profiles": ["pr"],
                    }
                ],
                "pool_mounts": [{"path": "y", "mode": "symlink", "extra": 1}],
            },
        )
        val_extra = subprocess.run(
            [sys.executable, str(VALIDATE_CONTRACT_SCRIPT), "registry", str(extra_reg)],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        assert val_extra.returncode == 1
        parsed_extra = json.loads(val_extra.stdout)
        assert any(f["code"] == "unknown_field" for f in parsed_extra["findings"]), (
            parsed_extra["findings"]
        )

        extra_strategy = reg.PoolWorkspaceStrategy.from_repo(extra_repo)
        assert any(
            "unknown field 'extra'" in err for err in extra_strategy.validation_errors
        )
        assert "y" in {rule.path for rule in extra_strategy.rules}

    def test_awso_fr_02_bootstrap_halts_on_disk_block_and_falls_back_without_engine(
        self,
        short_tmp: Path,
    ) -> None:
        """[AWSO-FR-02] bootstrap_worktree.sh halts on a disk BLOCK and falls back to legacy sync when the engine is absent."""
        repo = _init_repo(short_tmp / "r", gitignore=".worktrees/\n.venv/\n")
        _write(repo, "pyproject.toml", '[project]\nname = "demo"\nversion = "0.1.0"\n')
        _write(repo, "uv.lock", "version = 1\n")
        _commit_all(repo, "init")
        _create_venv(repo / ".venv")

        wt_a = _add_worktree(repo, repo / ".worktrees" / "wta", "epic/fr02a")
        wt_b = _add_worktree(repo, repo / ".worktrees" / "wtb", "epic/fr02b")

        fake_bin = short_tmp / "bin"
        uv_rec_a = short_tmp / "uv_a.jsonl"
        _make_recording_bin(fake_bin, "uv", uv_rec_a, check_exit=0)

        # (a) Disk BLOCK -> exit 3, 0 uv invocations, stderr names d3nexus worktree-gc
        env_a = _clean_env(
            {
                "PATH": f"{fake_bin}{os.pathsep}{os.environ.get('PATH', '')}",
                "D3NEXUS_DISK_MIN_GB": "1000000",
                "D3NEXUS_DISK_WARN_GB": "1000000",
            }
        )
        res_a = subprocess.run(
            ["bash", str(BOOTSTRAP_SCRIPT), str(wt_a)],
            cwd=wt_a,
            env=env_a,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert res_a.returncode == 3, res_a.stdout + res_a.stderr
        assert _read_records(uv_rec_a) == []
        assert "d3nexus worktree-gc" in res_a.stderr

        # (b) Copied kit layout without scripts/_worktree_storage.py -> legacy sync
        copied_bootstrap = (
            short_tmp
            / "kit"
            / "skills"
            / "dev-implementation"
            / "resources"
            / "scripts"
            / "bootstrap_worktree.sh"
        )
        copied_bootstrap.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(BOOTSTRAP_SCRIPT, copied_bootstrap)
        assert not (short_tmp / "kit" / "scripts" / "_worktree_storage.py").exists()

        fake_bin_b = short_tmp / "bin_b"
        uv_rec_b = short_tmp / "uv_b.jsonl"
        _make_recording_bin(fake_bin_b, "uv", uv_rec_b, check_exit=0)

        env_b = _clean_env(
            {
                "PATH": f"{fake_bin_b}{os.pathsep}{os.environ.get('PATH', '')}",
                "D3NEXUS_DISK_MIN_GB": "0",
                "D3NEXUS_DISK_WARN_GB": "0",
            }
        )
        res_b = subprocess.run(
            ["bash", str(copied_bootstrap), str(wt_b)],
            cwd=wt_b,
            env=env_b,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert res_b.returncode == 0, res_b.stdout + res_b.stderr
        records_b = _read_records(uv_rec_b)
        assert len(records_b) == 1, records_b
        assert records_b[0]["argv"][0] == "sync"


def test_awso_hp_04_slots_cow_clone_mutable_build_trees(tmp_path: Path) -> None:
    """[AWSO-HP-04] Module-level alias matching V1 RED node ID."""
    TestAwsoPoolMountsAndBootstrap_Integration().test_awso_hp_04_slots_cow_clone_mutable_build_trees(
        tmp_path
    )


@pytest.mark.parametrize("mode", ["missing_file", "syntax_error", "fresh_load"])
def test_load_worktree_storage_edge_paths(
    mode: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exercise _load_worktree_storage fresh-load, missing-file, and SyntaxError fallbacks."""
    reg = _load_registry()
    monkeypatch.delitem(sys.modules, "_worktree_storage", raising=False)
    if mode == "fresh_load":
        loaded = reg._load_worktree_storage()
        assert loaded is not None
        assert hasattr(loaded, "clone_apfs_tree_safe")
        assert reg._load_worktree_storage() is loaded
        return

    fake_script = (
        tmp_path
        / "skills"
        / "dev-implementation"
        / "resources"
        / "scripts"
        / "_stack_lifecycle_registry.py"
    )
    fake_script.parent.mkdir(parents=True, exist_ok=True)
    fake_script.write_text("# stub\n", encoding="utf-8")
    if mode == "syntax_error":
        broken_engine = tmp_path / "scripts" / "_worktree_storage.py"
        broken_engine.parent.mkdir(parents=True, exist_ok=True)
        broken_engine.write_text("def broken(:\n", encoding="utf-8")

    monkeypatch.setattr(reg, "__file__", str(fake_script))
    assert reg._load_worktree_storage() is None
    assert "_worktree_storage" not in sys.modules
