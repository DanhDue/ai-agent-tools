"""Tier C1 integration and unit tests for Task 01: Worktree Storage Engine and Isolation Shim."""

from __future__ import annotations

import ast
from collections.abc import Iterator, Mapping
import contextlib
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import textwrap
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
ENGINE_PATH = REPO_ROOT / "scripts" / "_worktree_storage.py"
SHIM_PATH = REPO_ROOT / "scripts" / "_isolation_site" / "sitecustomize.py"


def _load_module(path: Path, name: str) -> ModuleType:
    if not path.is_file():
        pytest.fail(f"expected module missing: {path}")
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _load_engine() -> ModuleType:
    return _load_module(ENGINE_PATH, "_awso_test_worktree_storage")


def _load_shim() -> ModuleType:
    return _load_module(SHIM_PATH, "_awso_test_sitecustomize")


def _clean_git_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("D3NEXUS_PYISO_", "D3NEXUS_EDITABLE_REMAP", "GIT_"))
        and k
        not in ("UV_NO_SYNC", "UV_PROJECT_ENVIRONMENT", "VIRTUAL_ENV", "PYTHONPATH")
    }
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_AUTHOR_NAME"] = "AWSO Test"
    env["GIT_AUTHOR_EMAIL"] = "awso@example.com"
    env["GIT_COMMITTER_NAME"] = "AWSO Test"
    env["GIT_COMMITTER_EMAIL"] = "awso@example.com"
    if extra:
        env.update(extra)
    return env


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        env=_clean_git_env(),
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert proc.returncode == 0, f"git {' '.join(args)} failed: {proc.stderr}"
    return proc


def _init_repo(repo: Path) -> Path:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    return repo


def _commit_all(repo: Path, message: str = "init") -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)


def _add_worktree(repo: Path, wt_path: Path, branch: str) -> Path:
    wt_path.parent.mkdir(parents=True, exist_ok=True)
    _git(repo, "worktree", "add", "-q", "-b", branch, str(wt_path))
    return wt_path


def _create_venv(venv_dir: Path) -> Path:
    subprocess.run(
        [sys.executable, "-m", "venv", "--without-pip", str(venv_dir)],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return venv_dir


def _venv_site_packages(venv_dir: Path) -> Path:
    matches = sorted(venv_dir.glob("lib/python*/site-packages"))
    assert matches, f"no site-packages under {venv_dir}"
    return matches[0]


def _make_fake_cp(bin_dir: Path, script_body: str) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    cp_path = bin_dir / "cp"
    cp_path.write_text(f"#!{sys.executable}\n{script_body}", encoding="utf-8")
    cp_path.chmod(0o755)
    return cp_path


@contextlib.contextmanager
def _hold_flock_in_child(lock_path: Path) -> Iterator[None]:
    """Spawn a child process holding LOCK_EX on lock_path until context exit."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    helper = (
        "import fcntl, pathlib, sys\n"
        "p = pathlib.Path(sys.argv[1])\n"
        "f = p.open('a+b')\n"
        "fcntl.flock(f.fileno(), fcntl.LOCK_EX)\n"
        "sys.stdout.write('LOCKED\\n')\n"
        "sys.stdout.flush()\n"
        "sys.stdin.readline()\n"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", helper, str(lock_path)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert proc.stdout is not None
        line = proc.stdout.readline().strip()
        assert line == "LOCKED", (
            f"child failed to lock: {proc.stderr.read() if proc.stderr else ''}"
        )
        yield
    finally:
        if proc.stdin is not None:
            with contextlib.suppress(OSError):
                proc.stdin.write("release\n")
                proc.stdin.flush()
                proc.stdin.close()
        proc.wait(timeout=10)


def _bind_unix_socket(sock_path: Path) -> socket.socket:
    """Bind a Unix domain socket even when the absolute path exceeds 104 bytes on macOS."""
    sock_path.parent.mkdir(parents=True, exist_ok=True)
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    prev_cwd = os.getcwd()
    try:
        os.chdir(sock_path.parent)
        sock.bind(sock_path.name)
        sock.listen(1)
    finally:
        os.chdir(prev_cwd)
    return sock


def _run_bootstrap_seed(
    repo_root: Path,
    worktree: Path,
    *,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = _clean_git_env(
        {
            "D3NEXUS_DISK_MIN_GB": "0",
            "D3NEXUS_DISK_WARN_GB": "0",
        }
    )
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [
            sys.executable,
            str(ENGINE_PATH),
            "bootstrap-seed",
            "--repo-root",
            str(repo_root),
            "--worktree",
            str(worktree),
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def _parse_kv_stdout(stdout: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in stdout.splitlines():
        if "=" in line:
            key, val = line.split("=", 1)
            result[key.strip()] = val.strip()
    return result


@pytest.fixture
def short_tmp(tmp_path: Path) -> Iterator[Path]:
    """Use tmp_path when short enough for 127-byte shebang limits, else an isolated /tmp dir."""
    if len(str(tmp_path.resolve())) <= 55:
        yield tmp_path
    else:
        with tempfile.TemporaryDirectory(prefix="aw_", dir="/tmp") as td:
            yield Path(td)


# ---------------------------------------------------------------------------
# Covered BDD Scenarios (14)
# ---------------------------------------------------------------------------


class TestAwsoStorageEngine_Integration:
    """Tier C1 integration scenarios for Task 01 (AWSO storage engine and isolation shim)."""

    def test_awso_hp_01_clone_preserves_mtime_and_relative_symlinks(
        self, tmp_path: Path
    ) -> None:
        """[AWSO-HP-01] clone_apfs_tree_safe CoW-clones a build tree preserving mtime and internal relative symlinks."""
        engine = _load_engine()
        src = tmp_path / "target"
        app_bin = src / "debug" / "app.bin"
        app_bin.parent.mkdir(parents=True)
        app_bin.write_text("v1", encoding="utf-8")
        os.utime(app_bin, (1700000000, 1700000000))
        os.symlink("debug/app.bin", src / "latest")

        dst = tmp_path / "cloned" / "target"
        res = engine.clone_apfs_tree_safe(src, dst)

        assert res.status == "cloned"
        assert res.method == "cp_clone"
        assert (dst / "debug" / "app.bin").stat().st_mtime == 1700000000.0
        assert (dst / "latest").is_symlink()
        assert os.readlink(dst / "latest") == "debug/app.bin"

        (dst / "debug" / "app.bin").write_text("v2", encoding="utf-8")
        assert app_bin.read_text(encoding="utf-8") == "v1"

    def test_awso_hp_02_build_isolated_python_env_all_three_venv_states(
        self,
        tmp_path: Path,
    ) -> None:
        """[AWSO-HP-02] build_isolated_python_env selects the right venv and source root for all three .venv states."""
        engine = _load_engine()
        main = _init_repo(tmp_path / "repo")
        (main / "pyproject.toml").write_text(
            '[project]\nname = "demo"\nversion = "0.1.0"\n', encoding="utf-8"
        )
        (main / "uv.lock").write_text("version = 1\n", encoding="utf-8")
        (main / "src" / "demo").mkdir(parents=True)
        (main / "src" / "demo" / "__init__.py").write_text("X = 1\n", encoding="utf-8")
        (main / ".gitignore").write_text(".venv/\n", encoding="utf-8")
        _commit_all(main)

        main_venv = _create_venv(main / ".venv")

        epic_wt = _add_worktree(main, main / ".worktrees" / "epic", "epic/demo")
        epic_venv = _create_venv(epic_wt / ".venv")

        slot = _add_worktree(
            main, main / ".worktrees" / "epic-slot-1", "epic/demo-slot-1"
        )
        os.symlink(str(epic_venv), slot / ".venv")

        linked_wt = _add_worktree(
            main, main / ".worktrees" / "subagent", "subagent/demo"
        )

        base = {"PATH": "/usr/bin", "PYTHONPATH": "/extra", "UV_NO_SYNC": "0"}

        # (a) Pool slot with symlinked .venv
        env_a = engine.build_isolated_python_env(slot, base_env=base)
        assert env_a["UV_NO_SYNC"] == "1"
        assert env_a["UV_PROJECT_ENVIRONMENT"] == str(epic_venv.resolve())
        assert env_a["VIRTUAL_ENV"] == str(epic_venv.resolve())
        assert env_a["PYTHONPATH"].split(os.pathsep) == [
            str((slot / "src").resolve()),
            str(engine.SHIM_DIR),
            "/extra",
        ]
        assert env_a["PATH"] == f"{epic_venv.resolve() / 'bin'}{os.pathsep}/usr/bin"
        assert str(epic_wt.resolve()) in env_a["D3NEXUS_EDITABLE_REMAP"]

        # (b) Linked git worktree with no .venv and matching fingerprint
        env_b = engine.build_isolated_python_env(linked_wt, base_env=base)
        assert env_b["UV_NO_SYNC"] == "1"
        assert env_b["UV_PROJECT_ENVIRONMENT"] == str(main_venv.resolve())
        assert env_b["VIRTUAL_ENV"] == str(main_venv.resolve())
        pp_b = env_b["PYTHONPATH"].split(os.pathsep)
        assert pp_b[:2] == [str((linked_wt / "src").resolve()), str(engine.SHIM_DIR)]
        assert env_b["PATH"] == f"{main_venv.resolve() / 'bin'}{os.pathsep}/usr/bin"

        # (c) Main epic worktree with real .venv
        env_c = engine.build_isolated_python_env(epic_wt, base_env=base)
        assert env_c["UV_NO_SYNC"] == "0"
        assert env_c["UV_PROJECT_ENVIRONMENT"] == str(epic_venv.resolve())
        assert env_c["VIRTUAL_ENV"] == str(epic_venv.resolve())
        assert env_c["PYTHONPATH"] == f"{(epic_wt / 'src').resolve()}{os.pathsep}/extra"
        assert str(engine.SHIM_DIR) not in env_c["PYTHONPATH"]
        assert env_c["PATH"] == f"{epic_venv.resolve() / 'bin'}{os.pathsep}/usr/bin"
        assert "D3NEXUS_EDITABLE_REMAP" not in env_c

    def test_awso_hp_03_bootstrap_seed_clones_and_relinks_venv_with_boundary_safety(
        self,
        short_tmp: Path,
    ) -> None:
        """[AWSO-HP-03] bootstrap-seed CoW-seeds a matching .venv and relinks editable pointers, direct URLs, shebangs, and trampolines with path-boundary safety."""
        _load_engine()
        repo = _init_repo(short_tmp / "repo")
        (repo / "pyproject.toml").write_text(
            '[project]\nname = "demo"\nversion = "0.1.0"\n', encoding="utf-8"
        )
        (repo / "uv.lock").write_text("version = 1\n", encoding="utf-8")
        (repo / ".gitignore").write_text(".venv/\n", encoding="utf-8")
        _commit_all(repo)

        repo_res = repo.resolve()
        venv = repo / ".venv"
        (venv / "bin").mkdir(parents=True)
        os.symlink(sys.executable, venv / "bin" / "python")

        sp = venv / "lib" / "python3.12" / "site-packages"
        sp.mkdir(parents=True)
        pth = sp / "_editable_impl_demo.pth"
        pth.write_text(f"{repo_res}/src\n{repo_res}-sibling/lib\n", encoding="utf-8")

        finder = sp / "__editable___demo_0_1_0_finder.py"
        finder.write_text(
            f"MAPPING = {{'demo': '{repo_res}/src/demo'}}\n", encoding="utf-8"
        )

        dist_info = sp / "demo-0.1.0.dist-info"
        dist_info.mkdir()
        direct_url = dist_info / "direct_url.json"
        direct_url.write_text(
            json.dumps({"url": f"file://{repo_res}"}), encoding="utf-8"
        )

        pytest_bin = venv / "bin" / "pytest"
        pytest_bin.write_text(
            f"#!{repo_res}/.venv/bin/python\nimport sys\nprint('{repo_res}')\n",
            encoding="utf-8",
        )
        pytest_bin.chmod(0o755)

        tool_bin = venv / "bin" / "tool"
        tool_bin.write_text(
            f"#!/bin/sh\n'''exec' '{repo_res}/.venv/bin/python' \"$0\" \"$@\"\n' '''\n",
            encoding="utf-8",
        )
        tool_bin.chmod(0o755)

        blob = sp / "blob.so"
        blob_bytes = b"\x7fELF\x00" + str(repo_res).encode("utf-8") + b"\xff\xfe"
        blob.write_bytes(blob_bytes)

        orig_snapshots = {
            p.relative_to(venv): p.read_bytes()
            for p in sorted(venv.rglob("*"))
            if p.is_file() and not p.is_symlink()
        }

        wt = _add_worktree(repo, repo / ".worktrees" / "epic", "epic/seed")
        wt_res = wt.resolve()

        proc = _run_bootstrap_seed(repo, wt)
        assert proc.returncode == 0, proc.stderr
        kv = _parse_kv_stdout(proc.stdout)
        assert kv["PYTHON_VENV_SEEDED"] == "1"
        assert kv["PYTHON_SEEDED_PROJECTS"] == "."

        wt_sp = wt / ".venv" / "lib" / "python3.12" / "site-packages"
        assert (wt_sp / "_editable_impl_demo.pth").read_text(encoding="utf-8") == (
            f"{wt_res}/src\n{repo_res}-sibling/lib\n"
        )
        assert f"'demo': '{wt_res}/src/demo'" in (
            wt_sp / "__editable___demo_0_1_0_finder.py"
        ).read_text(encoding="utf-8")
        wt_du = json.loads(
            (wt_sp / "demo-0.1.0.dist-info" / "direct_url.json").read_text(
                encoding="utf-8"
            )
        )
        assert wt_du["url"] == f"file://{wt_res}"

        pytest_lines = (
            (wt / ".venv" / "bin" / "pytest").read_text(encoding="utf-8").splitlines()
        )
        assert pytest_lines[0] == f"#!{wt_res}/.venv/bin/python"

        tool_lines = (
            (wt / ".venv" / "bin" / "tool").read_text(encoding="utf-8").splitlines()
        )
        assert f"{wt_res}/.venv/bin/python" in tool_lines[1]

        assert (wt_sp / "blob.so").read_bytes() == blob_bytes
        for rel, original in orig_snapshots.items():
            assert (venv / rel).read_bytes() == original

    def test_awso_hp_11_isolation_shim_remaps_shared_editable_paths_and_exec(
        self,
        tmp_path: Path,
    ) -> None:
        """[AWSO-HP-11] The isolation shim remaps shared editable paths so parent-only modules cannot leak into a slot nested under the main checkout, including nested dispatch and the exec launcher."""
        engine = _load_engine()
        shim = _load_shim()

        main = _init_repo(tmp_path / "main")
        (main / "pyproject.toml").write_text(
            '[project]\nname = "demo"\nversion = "0.1.0"\n', encoding="utf-8"
        )
        (main / "uv.lock").write_text("version = 1\n", encoding="utf-8")
        (main / "src" / "demo").mkdir(parents=True)
        (main / "src" / "demo" / "__init__.py").write_text(
            "VAL = 'main'\n", encoding="utf-8"
        )
        (main / "src" / "legacy_mod.py").write_text("LEGACY = True\n", encoding="utf-8")
        (main / "ext" / "extpkg").mkdir(parents=True)
        (main / "ext" / "extpkg" / "__init__.py").write_text(
            "EXT = 1\n", encoding="utf-8"
        )
        (main / ".gitignore").write_text(".venv/\n", encoding="utf-8")
        _commit_all(main)

        epic_wt = _add_worktree(main, main / ".worktrees" / "epic", "epic/iso")
        epic_res = epic_wt.resolve()
        epic_venv = _create_venv(epic_wt / ".venv")
        sp = _venv_site_packages(epic_venv)

        (sp / "_editable_impl_demo.pth").write_text(
            f"{epic_res}/src\n", encoding="utf-8"
        )
        finder_code = textwrap.dedent(
            f"""\
            import importlib.abc, importlib.machinery, importlib.util, os, sys

            MAPPING = {{'extpkg': {str(epic_res / "ext" / "extpkg")!r}}}

            class _EditableFinder(importlib.abc.MetaPathFinder):
                @classmethod
                def find_spec(cls, fullname, path=None, target=None):
                    pkg_dir = MAPPING.get(fullname)
                    if pkg_dir is None:
                        return None
                    init_py = os.path.join(pkg_dir, "__init__.py")
                    if not os.path.isfile(init_py):
                        return None
                    return importlib.util.spec_from_file_location(
                        fullname, init_py, submodule_search_locations=[pkg_dir]
                    )

            def install():
                if _EditableFinder not in sys.meta_path:
                    sys.meta_path.append(_EditableFinder)
            """
        )
        (sp / "__editable___extpkg_0_1_0_finder.py").write_text(
            finder_code, encoding="utf-8"
        )
        (sp / "__editable__.extpkg-0.1.0.pth").write_text(
            "import __editable___extpkg_0_1_0_finder; __editable___extpkg_0_1_0_finder.install()\n",
            encoding="utf-8",
        )

        slot = _add_worktree(
            main, main / ".worktrees" / "epic-slot-1", "epic/iso-slot-1"
        )
        slot_res = slot.resolve()
        os.symlink(str(epic_venv), slot / ".venv")
        (slot / "src" / "legacy_mod.py").unlink()

        probe_code = (
            "import json, os, sys, demo, extpkg\n"
            "legacy_file = None\n"
            "legacy_err = None\n"
            "try:\n"
            "    import legacy_mod\n"
            "    legacy_file = os.path.realpath(legacy_mod.__file__)\n"
            "except ModuleNotFoundError as exc:\n"
            "    legacy_err = type(exc).__name__\n"
            "print(json.dumps({\n"
            "    'sys_path': [os.path.realpath(p) for p in sys.path if p],\n"
            "    'demo': os.path.realpath(demo.__file__),\n"
            "    'extpkg': os.path.realpath(extpkg.__file__),\n"
            "    'legacy_file': legacy_file,\n"
            "    'legacy_err': legacy_err,\n"
            "}))\n"
        )

        slot_python = slot / ".venv" / "bin" / "python"
        plain_env = _clean_git_env()

        # (a) With build_isolated_python_env(slot)
        slot_env = engine.build_isolated_python_env(slot, base_env=plain_env)
        proc_a = subprocess.run(
            [str(slot_python), "-c", probe_code],
            cwd=slot,
            env=slot_env,
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        out_a = json.loads(proc_a.stdout)
        assert str(slot_res / "src") in out_a["sys_path"]
        assert out_a["demo"] == str(slot_res / "src" / "demo" / "__init__.py")
        assert out_a["extpkg"] == str(slot_res / "ext" / "extpkg" / "__init__.py")
        assert out_a["legacy_err"] == "ModuleNotFoundError"
        assert out_a["legacy_file"] is None

        # (b) With plain inherited environment (proves shim does the remapping)
        proc_b = subprocess.run(
            [str(slot_python), "-c", probe_code],
            cwd=slot,
            env=plain_env,
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        out_b = json.loads(proc_b.stdout)
        assert out_b["legacy_file"] == str(epic_res / "src" / "legacy_mod.py")
        assert out_b["extpkg"] == str(epic_res / "ext" / "extpkg" / "__init__.py")

        # (c) Nested dispatch: build_isolated_python_env(epic_wt, base_env=slot_env)
        nested_env = engine.build_isolated_python_env(epic_wt, base_env=slot_env)
        pp_c = nested_env.get("PYTHONPATH", "").split(os.pathsep)
        assert str(slot_res / "src") not in pp_c
        assert str(engine.SHIM_DIR) not in pp_c
        assert "D3NEXUS_EDITABLE_REMAP" not in nested_env
        assert nested_env["UV_PROJECT_ENVIRONMENT"] == str(epic_venv.resolve())

        # (d) Via CLI exec launcher
        proc_d = subprocess.run(
            [
                sys.executable,
                str(ENGINE_PATH),
                "exec",
                "--worktree",
                str(slot),
                "--",
                str(slot_python),
                "-c",
                probe_code,
            ],
            cwd=slot,
            env=plain_env,
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        out_d = json.loads(proc_d.stdout)
        assert str(slot_res / "src") in out_d["sys_path"]
        assert out_d["demo"] == str(slot_res / "src" / "demo" / "__init__.py")
        assert out_d["extpkg"] == str(slot_res / "ext" / "extpkg" / "__init__.py")
        assert out_d["legacy_err"] == "ModuleNotFoundError"

        # Destination-first remap_path check: destination=<main>, foreign=<main>/.worktrees/epic
        main_res = main.resolve()
        assert shim.remap_path(
            str(epic_res / "src"),
            str(main_res),
            [str(epic_res)],
            str(epic_venv.resolve()),
        ) == str(main_res / "src")
        assert shim.remap_path(
            str(main_res / "tools"),
            str(main_res),
            [str(epic_res)],
            str(epic_venv.resolve()),
        ) == str(main_res / "tools")

    def test_awso_ec_01_bounded_fallback_and_non_darwin_reflink(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[AWSO-EC-01] Bounded non-CoW fallback copies small trees, refuses large ones, and uses reflink=always off Darwin."""
        engine = _load_engine()
        argv_log = tmp_path / "cp_argv.jsonl"
        bin_dir = tmp_path / "fakebin"
        _make_fake_cp(
            bin_dir,
            f"import json, sys\n"
            f"with open({str(argv_log)!r}, 'a', encoding='utf-8') as f:\n"
            f"    f.write(json.dumps(sys.argv[1:]) + '\\n')\n"
            f"sys.exit(1)\n",
        )
        monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")

        # (a) 1 KiB secureFiles with relative symlink
        sec = tmp_path / "src_a" / "secureFiles"
        sec.mkdir(parents=True)
        (sec / "dev.json").write_bytes(b"x" * 1024)
        os.symlink("dev.json", sec / "current")
        dst_a = tmp_path / "dst_a" / "secureFiles"
        res_a = engine.clone_apfs_tree_safe(sec, dst_a)
        assert res_a.status == "copied_fallback"
        assert res_a.method == "copytree"
        assert (dst_a / "current").is_symlink()
        assert os.readlink(dst_a / "current") == "dev.json"

        # (b) 65 MiB sparse file in target
        big_src = tmp_path / "src_b" / "target"
        big_src.mkdir(parents=True)
        big_file = big_src / "big.bin"
        with big_file.open("wb") as handle:
            handle.truncate(65 * 1024 * 1024)
        dst_b = tmp_path / "dst_b" / "target"
        res_b = engine.clone_apfs_tree_safe(big_src, dst_b)
        assert res_b.status == "skipped_unsupported_fs"
        assert not dst_b.exists()

        # (c) 1 KiB .venv with max_fallback_bytes=0
        venv_src = tmp_path / "src_c" / ".venv"
        venv_src.mkdir(parents=True)
        (venv_src / "pyvenv.cfg").write_bytes(b"y" * 1024)
        dst_c = tmp_path / "dst_c" / ".venv"
        res_c = engine.clone_apfs_tree_safe(venv_src, dst_c, max_fallback_bytes=0)
        assert res_c.status == "skipped_unsupported_fs"
        assert not dst_c.exists()

        # (d) Non-Darwin uses --reflink=always
        monkeypatch.setattr(sys, "platform", "linux")
        dst_d = tmp_path / "dst_d" / "secureFiles"
        engine.clone_apfs_tree_safe(sec, dst_d)
        recorded = [
            json.loads(line)
            for line in argv_log.read_text(encoding="utf-8").splitlines()
        ]
        assert recorded[-1] == ["--reflink=always", "-a", str(sec), str(dst_d)]

    def test_awso_ec_02_check_disk_budget_thresholds_overrides_and_remediation(
        self,
        tmp_path: Path,
    ) -> None:
        """[AWSO-EC-02] check_disk_budget applies strict thresholds, env overrides, and remediation text."""
        engine = _load_engine()
        gib = 1024**3
        (tmp_path / ".worktrees" / "epic_a" / "target").mkdir(parents=True)

        def _usage_for(gb: float) -> Any:
            free_bytes = int(gb * gib)
            return lambda _p: SimpleNamespace(
                total=500 * gib, used=500 * gib - free_bytes, free=free_bytes
            )

        cases = [
            (20.0, "OK"),
            (15.0, "OK"),
            (14.99, "WARN"),
            (5.0, "WARN"),
            (4.99, "BLOCK"),
        ]
        budgets = {
            gb: engine.check_disk_budget(tmp_path, env={}, disk_usage=_usage_for(gb))
            for gb, _ in cases
        }
        for gb, expected_status in cases:
            assert budgets[gb].status == expected_status

        warn_msg = budgets[14.99].message
        assert "d3nexus worktree-gc --all-repos --prune-caches" in warn_msg
        assert "reclaimable caches:" in warn_msg
        assert str(tmp_path / ".worktrees" / "epic_a" / "target") in warn_msg

        block_msg = budgets[4.99].message
        assert "d3nexus worktree-gc --all-repos --apply --prune-caches" in block_msg
        assert "d3nexus clean-cache" in block_msg

        fallback_budget = engine.check_disk_budget(
            tmp_path,
            env={"D3NEXUS_DISK_MIN_GB": "abc", "D3NEXUS_DISK_WARN_GB": "-1"},
            disk_usage=_usage_for(20.0),
        )
        assert fallback_budget.min_gb == 5.0
        assert fallback_budget.warn_gb == 15.0

        disabled_budget = engine.check_disk_budget(
            tmp_path,
            env={"D3NEXUS_DISK_MIN_GB": "0", "D3NEXUS_DISK_WARN_GB": "0"},
            disk_usage=_usage_for(0.5),
        )
        assert disabled_budget.status == "OK"

    def test_awso_ec_03_bootstrap_seed_refusals_and_descriptive_only_edits(
        self,
        short_tmp: Path,
    ) -> None:
        """[AWSO-EC-03] bootstrap-seed refuses to seed when installation inputs differ, the target is the main checkout, a venv exists, uv.lock is missing, or the source venv is a symlink."""
        _load_engine()
        tmp_path = short_tmp
        repo = _init_repo(tmp_path / "repo")
        base_pyproject = (
            '[project]\nname = "demo"\nversion = "0.1.0"\ndescription = "v1"\n'
            'dependencies = ["click>=8"]\n'
        )
        (repo / "pyproject.toml").write_text(base_pyproject, encoding="utf-8")
        (repo / "uv.lock").write_text("version = 1\n", encoding="utf-8")
        (repo / ".gitignore").write_text(".venv/\n", encoding="utf-8")
        _commit_all(repo)
        _create_venv(repo / ".venv")

        # (a) project.dependencies adds requests>=2
        wt_a = _add_worktree(repo, repo / ".worktrees" / "wt_a", "epic/a")
        (wt_a / "pyproject.toml").write_text(
            base_pyproject.replace('["click>=8"]', '["click>=8", "requests>=2"]'),
            encoding="utf-8",
        )
        res_a = _run_bootstrap_seed(repo, wt_a)
        assert _parse_kv_stdout(res_a.stdout)["PYTHON_VENV_SEEDED"] == "0"
        assert not (wt_a / ".venv").exists()

        # (b) changes only project.description -> seeded!
        wt_b = _add_worktree(repo, repo / ".worktrees" / "wt_b", "epic/b")
        (wt_b / "pyproject.toml").write_text(
            base_pyproject.replace('description = "v1"', 'description = "v2"'),
            encoding="utf-8",
        )
        res_b = _run_bootstrap_seed(repo, wt_b)
        assert _parse_kv_stdout(res_b.stdout)["PYTHON_VENV_SEEDED"] == "1"
        assert (wt_b / ".venv").is_dir()

        # (c) --worktree equal to --repo-root
        bin_mtime_before = (repo / ".venv" / "bin").stat().st_mtime_ns
        res_c = _run_bootstrap_seed(repo, repo)
        assert _parse_kv_stdout(res_c.stdout)["PYTHON_VENV_SEEDED"] == "0"
        assert (repo / ".venv" / "bin").stat().st_mtime_ns == bin_mtime_before

        # (d) worktree already holds .venv/marker
        wt_d = _add_worktree(repo, repo / ".worktrees" / "wt_d", "epic/d")
        (wt_d / ".venv").mkdir()
        (wt_d / ".venv" / "marker").write_text("keep", encoding="utf-8")
        res_d = _run_bootstrap_seed(repo, wt_d)
        assert _parse_kv_stdout(res_d.stdout)["PYTHON_VENV_SEEDED"] == "0"
        assert (wt_d / ".venv" / "marker").read_text(encoding="utf-8") == "keep"

        # (e) main checkout without uv.lock
        repo_e = _init_repo(tmp_path / "repo_e")
        (repo_e / "pyproject.toml").write_text(base_pyproject, encoding="utf-8")
        (repo_e / ".gitignore").write_text(".venv/\n", encoding="utf-8")
        _commit_all(repo_e)
        _create_venv(repo_e / ".venv")
        wt_e = _add_worktree(repo_e, repo_e / ".worktrees" / "wt_e", "epic/e")
        res_e = _run_bootstrap_seed(repo_e, wt_e)
        assert _parse_kv_stdout(res_e.stdout)["PYTHON_VENV_SEEDED"] == "0"
        assert not (wt_e / ".venv").exists()

        # (f) worktree adds a project.scripts entry
        wt_f = _add_worktree(repo, repo / ".worktrees" / "wt_f", "epic/f")
        (wt_f / "pyproject.toml").write_text(
            base_pyproject + '\n[project.scripts]\ndemo = "demo:main"\n',
            encoding="utf-8",
        )
        res_f = _run_bootstrap_seed(repo, wt_f)
        assert _parse_kv_stdout(res_f.stdout)["PYTHON_VENV_SEEDED"] == "0"
        assert not (wt_f / ".venv").exists()

        # (g) main checkout whose .venv is a symlink to a shared directory
        shared_venv = _create_venv(tmp_path / "shared_venv")
        shared_before = {
            p.relative_to(shared_venv): p.read_bytes()
            for p in sorted(shared_venv.rglob("*"))
            if p.is_file() and not p.is_symlink()
        }
        repo_g = _init_repo(tmp_path / "repo_g")
        (repo_g / "pyproject.toml").write_text(base_pyproject, encoding="utf-8")
        (repo_g / "uv.lock").write_text("version = 1\n", encoding="utf-8")
        (repo_g / ".gitignore").write_text(".venv/\n", encoding="utf-8")
        _commit_all(repo_g)
        os.symlink(str(shared_venv), repo_g / ".venv")
        wt_g = _add_worktree(repo_g, repo_g / ".worktrees" / "wt_g", "epic/g")
        res_g = _run_bootstrap_seed(repo_g, wt_g)
        assert _parse_kv_stdout(res_g.stdout)["PYTHON_VENV_SEEDED"] == "0"
        assert not (wt_g / ".venv").exists()
        for rel, original in shared_before.items():
            assert (shared_venv / rel).read_bytes() == original

    def test_awso_ec_04_build_isolated_python_env_edge_cases(
        self, tmp_path: Path
    ) -> None:
        """[AWSO-EC-04] build_isolated_python_env handles a missing src, caller overrides, dangling links, non-git roots, and duplicate entries."""
        engine = _load_engine()
        env_before = dict(os.environ)

        main = _init_repo(tmp_path / "repo")
        (main / "pyproject.toml").write_text(
            '[project]\nname = "demo"\n', encoding="utf-8"
        )
        (main / "uv.lock").write_text("version = 1\n", encoding="utf-8")
        (main / ".gitignore").write_text(".venv/\n", encoding="utf-8")
        _commit_all(main)

        epic_wt = _add_worktree(main, main / ".worktrees" / "epic", "epic/ec04")
        epic_venv = _create_venv(epic_wt / ".venv")

        # (a) slot with root pyproject.toml, symlinked .venv, no src/
        slot_a = _add_worktree(main, main / ".worktrees" / "slot-a", "epic/ec04-a")
        os.symlink(str(epic_venv), slot_a / ".venv")
        out_a = engine.build_isolated_python_env(slot_a, base_env={"PATH": "/usr/bin"})
        assert out_a["PYTHONPATH"].split(os.pathsep)[0] == str(slot_a.resolve())

        # (b) real-directory epic worktree with base_env UV_NO_SYNC "0"
        out_b = engine.build_isolated_python_env(
            epic_wt, base_env={"PATH": "/usr/bin", "UV_NO_SYNC": "0"}
        )
        assert out_b["UV_NO_SYNC"] == "0"

        # (c) slot whose .venv symlink is dangling
        slot_c = _add_worktree(main, main / ".worktrees" / "slot-c", "epic/ec04-c")
        os.symlink(str(tmp_path / "does-not-exist"), slot_c / ".venv")
        base_c = {"PATH": "/usr/bin", "CUSTOM": "1"}
        assert engine.build_isolated_python_env(slot_c, base_env=base_c) == base_c

        # (d) directory outside any git repository without .venv
        non_git = tmp_path / "plain_dir"
        non_git.mkdir()
        (non_git / "pyproject.toml").write_text(
            '[project]\nname = "plain"\n', encoding="utf-8"
        )
        base_d = {"PATH": "/usr/bin"}
        assert engine.build_isolated_python_env(non_git, base_env=base_d) == base_d

        # (e) slot whose base_env PYTHONPATH already starts with <slot>/src
        slot_e = _add_worktree(main, main / ".worktrees" / "slot-e", "epic/ec04-e")
        (slot_e / "src").mkdir()
        os.symlink(str(epic_venv), slot_e / ".venv")
        slot_e_src = str((slot_e / "src").resolve())
        out_e = engine.build_isolated_python_env(
            slot_e,
            base_env={
                "PATH": "/usr/bin",
                "PYTHONPATH": f"{slot_e_src}{os.pathsep}/other",
            },
        )
        assert out_e["PYTHONPATH"].split(os.pathsep).count(slot_e_src) == 1

        assert dict(os.environ) == env_before

    def test_awso_ec_09_bootstrap_seed_monorepo_subprojects_and_lockfile_gating(
        self,
        short_tmp: Path,
    ) -> None:
        """[AWSO-EC-09] bootstrap-seed discovers monorepo subprojects from quality manifests and seeds their caches only when lockfiles match."""
        _load_engine()
        repo = _init_repo(short_tmp / "d3nexus_shape")
        (repo / "Cargo.toml").write_text(
            "[workspace]\nmembers = []\n", encoding="utf-8"
        )
        (repo / ".gitignore").write_text(".venv/\nnode_modules/\n", encoding="utf-8")

        worker = repo / "apps" / "align-worker"
        worker.mkdir(parents=True)
        (worker / "pyproject.toml").write_text(
            '[project]\nname = "align-worker"\n', encoding="utf-8"
        )
        (worker / "uv.lock").write_text("version = 1\n", encoding="utf-8")

        web = repo / "apps" / "learning-web"
        web.mkdir(parents=True)
        (web / "package.json").write_text(
            '{"name": "learning-web"}\n', encoding="utf-8"
        )
        (web / "package-lock.json").write_text(
            '{"lockfileVersion": 3}\n', encoding="utf-8"
        )

        qdir = repo / ".agents" / "quality"
        qdir.mkdir(parents=True)
        (qdir / "python-quality.json").write_text(
            json.dumps(
                {"bootstrap": [["uv", "--directory", "apps/align-worker", "sync"]]}
            ),
            encoding="utf-8",
        )
        (qdir / "web-quality.json").write_text(
            json.dumps(
                {
                    "capabilities": {
                        "audit": ["npm", "--prefix", "apps/learning-web", "audit"]
                    }
                }
            ),
            encoding="utf-8",
        )
        _commit_all(repo)

        # Real venv & gitignored node_modules in main checkout
        _create_venv(worker / ".venv")
        nm_pkg = web / "node_modules" / "pkg"
        nm_pkg.mkdir(parents=True)
        (nm_pkg / "index.js").write_text("module.exports = 1;\n", encoding="utf-8")

        wt_a = _add_worktree(repo, repo / ".worktrees" / "wt_a", "epic/a")
        wt_b = _add_worktree(repo, repo / ".worktrees" / "wt_b", "epic/b")
        (wt_b / "apps" / "learning-web" / "package-lock.json").write_text(
            '{"lockfileVersion": 3, "changed": true}\n', encoding="utf-8"
        )

        proc_a = _run_bootstrap_seed(repo, wt_a)
        assert proc_a.returncode == 0, proc_a.stderr
        kv_a = _parse_kv_stdout(proc_a.stdout)
        assert kv_a["PYTHON_SUBPROJECTS"] == "apps/align-worker"
        assert kv_a["NODE_SUBPROJECTS"] == "apps/learning-web"
        assert kv_a["PYTHON_SEEDED_PROJECTS"] == "apps/align-worker"
        seeded_a = kv_a["SEEDED_PATHS"].split(",")
        assert "apps/align-worker/.venv" in seeded_a
        assert "apps/learning-web/node_modules" in seeded_a
        assert (wt_a / "apps" / "align-worker" / ".venv").is_dir()
        assert (
            wt_a / "apps" / "learning-web" / "node_modules" / "pkg" / "index.js"
        ).is_file()

        proc_b = _run_bootstrap_seed(repo, wt_b)
        assert proc_b.returncode == 0, proc_b.stderr
        assert (wt_b / "apps" / "align-worker" / ".venv").is_dir()
        assert not (wt_b / "apps" / "learning-web" / "node_modules").exists()

    def test_awso_ec_10_non_relocatable_targets_and_symlinked_pointers(
        self,
        short_tmp: Path,
    ) -> None:
        """[AWSO-EC-10] Seeding refuses non-relocatable targets and replaces, never writes through, symlinked pointers inside the cloned venv."""
        _load_engine()
        tmp_path = short_tmp
        repo = _init_repo(tmp_path / "r")
        (repo / "pyproject.toml").write_text(
            '[project]\nname = "demo"\n', encoding="utf-8"
        )
        (repo / "uv.lock").write_text("version = 1\n", encoding="utf-8")
        (repo / ".gitignore").write_text(".venv/\n", encoding="utf-8")
        _commit_all(repo)

        repo_res = repo.resolve()
        venv = repo / ".venv"
        (venv / "bin").mkdir(parents=True)
        os.symlink(sys.executable, venv / "bin" / "python")
        sp = venv / "lib" / "python3.12" / "site-packages"
        sp.mkdir(parents=True)

        outside = tmp_path / "outside.pth"
        outside_bytes = f"{repo_res}/src\n".encode()
        outside.write_bytes(outside_bytes)
        os.symlink(str(outside), sp / "_link.pth")

        # (a) worktree path contains a space
        wt_space = _add_worktree(
            repo, repo / ".worktrees" / "wt with space", "epic/space"
        )
        res_a = _run_bootstrap_seed(repo, wt_space)
        assert _parse_kv_stdout(res_a.stdout)["PYTHON_VENV_SEEDED"] == "0"
        assert not (wt_space / ".venv").exists()

        # (b) worktree path makes #!<wt>/.venv/bin/python > 127 bytes
        long_dir = repo / ".worktrees" / ("a" * 50) / ("b" * 50) / ("c" * 30)
        wt_long = _add_worktree(repo, long_dir, "epic/long")
        assert len(f"#!{wt_long.resolve()}/.venv/bin/python".encode()) > 127
        res_b = _run_bootstrap_seed(repo, wt_long)
        assert _parse_kv_stdout(res_b.stdout)["PYTHON_VENV_SEEDED"] == "0"
        assert not (wt_long / ".venv").exists()

        # (c) symlinked _link.pth inside cloned venv is replaced by a regular file, outside untouched
        wt_ok = _add_worktree(repo, tmp_path / "ok", "epic/ok")
        res_c = _run_bootstrap_seed(repo, wt_ok)
        assert _parse_kv_stdout(res_c.stdout)["PYTHON_VENV_SEEDED"] == "1"
        assert outside.read_bytes() == outside_bytes
        wt_pth = wt_ok / ".venv" / "lib" / "python3.12" / "site-packages" / "_link.pth"
        assert not wt_pth.is_symlink()
        assert wt_pth.is_file()
        assert wt_pth.read_text(encoding="utf-8") == f"{wt_ok.resolve()}/src\n"

    def test_awso_st_01_active_writer_lock_defers_and_scrubs_ephemeral_artifacts(
        self,
        tmp_path: Path,
    ) -> None:
        """[AWSO-ST-01] Active writer locks defer cloning, and the clone starts unlocked once the writer releases."""
        engine = _load_engine()
        src = tmp_path / "target"
        debug = src / "debug"
        debug.mkdir(parents=True)
        (debug / "app.bin").write_text("ok", encoding="utf-8")
        cargo_lock = debug / ".cargo-lock"
        cargo_lock.write_text("", encoding="utf-8")
        fifo_path = debug / "build.fifo"
        os.mkfifo(fifo_path)
        sock_path = debug / "daemon.sock"
        sock = _bind_unix_socket(sock_path)
        dst = tmp_path / "dst" / "target"

        try:
            with _hold_flock_in_child(cargo_lock):
                assert engine.probe_active_writer_lock(src) is True
                res_locked = engine.clone_apfs_tree_safe(
                    src, dst, lock_wait_polls=4, lock_poll_interval=0.05
                )
                assert res_locked.status == "skipped_locked"
                assert not dst.exists()

            assert engine.probe_active_writer_lock(src) is False
            res_ok = engine.clone_apfs_tree_safe(
                src, dst, lock_wait_polls=4, lock_poll_interval=0.05
            )
            assert res_ok.status == "cloned"
            assert not (dst / "debug" / ".cargo-lock").exists()
            assert not (dst / "debug" / "build.fifo").exists()
            assert not (dst / "debug" / "daemon.sock").exists()
            assert cargo_lock.exists()
            assert fifo_path.exists()
            assert sock_path.exists()
        finally:
            sock.close()

    def test_awso_st_05_shared_marker_locks_mid_copy_writer_and_unreadable_marker(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[AWSO-ST-05] Shared marker locks block writers during the clone and its fallback copy, and a writer that appears mid-copy or an unreadable marker discards it."""
        engine = _load_engine()

        # Part 1: cp path holds LOCK_SH and detects new writer appearing mid-clone
        src1 = tmp_path / "case1" / "target"
        (src1 / "debug").mkdir(parents=True)
        lock1 = src1 / "debug" / ".cargo-lock"
        lock1.write_text("", encoding="utf-8")
        release_lock1 = src1 / "release" / ".cargo-lock"
        record1 = tmp_path / "case1_probe.json"
        pid_file1 = tmp_path / "case1_holder.pid"
        bin1 = tmp_path / "bin1"
        _make_fake_cp(
            bin1,
            textwrap.dedent(
                f"""\
                import fcntl, json, os, pathlib, subprocess, sys
                lock_file = pathlib.Path({str(lock1)!r})
                fd = os.open(lock_file, os.O_RDWR)
                refused = False
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    refused = True
                finally:
                    os.close(fd)
                pathlib.Path({str(record1)!r}).write_text(json.dumps({{"refused": refused}}), encoding="utf-8")
                rel_lock = pathlib.Path({str(release_lock1)!r})
                rel_lock.parent.mkdir(parents=True, exist_ok=True)
                holder = subprocess.Popen(
                    [sys.executable, "-c",
                     "import fcntl, pathlib, sys, time; f=pathlib.Path(sys.argv[1]).open('a+b'); "
                     "fcntl.flock(f.fileno(), fcntl.LOCK_EX); sys.stdout.write('OK\\\\n'); sys.stdout.flush(); time.sleep(30)",
                     str(rel_lock)],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                )
                assert holder.stdout.readline().strip() == "OK"
                holder.stdout.close()
                pathlib.Path({str(pid_file1)!r}).write_text(str(holder.pid), encoding="utf-8")
                rc = subprocess.run(["/bin/cp", *sys.argv[1:]], check=False).returncode
                sys.exit(rc)
                """
            ),
        )
        orig_path = os.environ.get("PATH", "")
        monkeypatch.setenv("PATH", f"{bin1}{os.pathsep}{orig_path}")
        dst1 = tmp_path / "case1" / "dst" / "target"
        try:
            res1 = engine.clone_apfs_tree_safe(src1, dst1)
        finally:
            if pid_file1.is_file():
                with contextlib.suppress(OSError, ValueError):
                    os.kill(int(pid_file1.read_text(encoding="utf-8")), 9)
        assert json.loads(record1.read_text(encoding="utf-8"))["refused"] is True
        assert res1.status == "skipped_locked"
        assert res1.detail == "writer_started_during_clone"
        assert not dst1.exists()

        # Part 2: copytree fallback also holds LOCK_SH and detects mid-copy writer
        src2 = tmp_path / "case2" / "target"
        (src2 / "debug").mkdir(parents=True)
        lock2 = src2 / "debug" / ".cargo-lock"
        lock2.write_text("", encoding="utf-8")
        release_lock2 = src2 / "release" / ".cargo-lock"
        pid_file2 = tmp_path / "case2_holder.pid"
        bin2 = tmp_path / "bin2"
        _make_fake_cp(
            bin2,
            textwrap.dedent(
                f"""\
                import pathlib, subprocess, sys
                rel_lock = pathlib.Path({str(release_lock2)!r})
                rel_lock.parent.mkdir(parents=True, exist_ok=True)
                holder = subprocess.Popen(
                    [sys.executable, "-c",
                     "import fcntl, pathlib, sys, time; f=pathlib.Path(sys.argv[1]).open('a+b'); "
                     "fcntl.flock(f.fileno(), fcntl.LOCK_EX); sys.stdout.write('OK\\\\n'); sys.stdout.flush(); time.sleep(30)",
                     str(rel_lock)],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                )
                assert holder.stdout.readline().strip() == "OK"
                holder.stdout.close()
                pathlib.Path({str(pid_file2)!r}).write_text(str(holder.pid), encoding="utf-8")
                sys.exit(1)
                """
            ),
        )
        monkeypatch.setenv("PATH", f"{bin2}{os.pathsep}{orig_path}")
        real_copytree = shutil.copytree
        fallback_probe: dict[str, bool] = {"called": False, "refused": False}

        def _spy_copytree(*args: Any, **kwargs: Any) -> Any:
            fallback_probe["called"] = True
            fd = os.open(lock2, os.O_RDWR)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                fallback_probe["refused"] = True
            finally:
                os.close(fd)
            return real_copytree(*args, **kwargs)

        monkeypatch.setattr(shutil, "copytree", _spy_copytree)
        dst2 = tmp_path / "case2" / "dst" / "target"
        try:
            res2 = engine.clone_apfs_tree_safe(src2, dst2)
        finally:
            if pid_file2.is_file():
                with contextlib.suppress(OSError, ValueError):
                    os.kill(int(pid_file2.read_text(encoding="utf-8")), 9)
        assert fallback_probe["called"] is True
        assert fallback_probe["refused"] is True
        assert res2.status == "skipped_locked"
        assert res2.detail == "writer_started_during_clone"
        assert not dst2.exists()

        # Part 3: mode 000 marker returns skipped_locked with lock_probe_error
        monkeypatch.setenv("PATH", orig_path)
        src3 = tmp_path / "case3" / "target"
        (src3 / "debug").mkdir(parents=True)
        lock3 = src3 / "debug" / ".cargo-lock"
        lock3.write_text("", encoding="utf-8")
        lock3.chmod(0o000)
        dst3 = tmp_path / "case3" / "dst" / "target"
        try:
            res3 = engine.clone_apfs_tree_safe(src3, dst3)
        finally:
            lock3.chmod(0o644)
        assert res3.status == "skipped_locked"
        assert res3.detail == "lock_probe_error"
        assert not dst3.exists()

    def test_awso_ar_01_stdlib_only_leaves_and_no_environ_mutation(
        self, tmp_path: Path
    ) -> None:
        """[AWSO-AR-01] The storage engine and isolation shim are stdlib-only leaves that never mutate the parent environment."""
        engine = _load_engine()
        _load_shim()

        for path in (ENGINE_PATH, SHIM_PATH):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            imported: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        imported.add(alias.name.split(".")[0])
                elif isinstance(node, ast.ImportFrom):
                    assert node.level == 0, f"relative import in {path}"
                    assert node.module is not None
                    imported.add(node.module.split(".")[0])
            non_stdlib = imported - sys.stdlib_module_names
            assert not non_stdlib, f"non-stdlib imports in {path}: {sorted(non_stdlib)}"

        with tempfile.TemporaryDirectory() as outside_dir:
            proc = subprocess.run(
                [sys.executable, "-I", str(ENGINE_PATH), "--help"],
                cwd=outside_dir,
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
        assert proc.returncode == 0
        assert "bootstrap-seed" in proc.stdout

        env_before = dict(os.environ)
        src = tmp_path / "src_ar01"
        src.mkdir()
        (src / "a.txt").write_text("hi", encoding="utf-8")
        engine.build_isolated_python_env(tmp_path)
        engine.check_disk_budget(
            tmp_path,
            env={"D3NEXUS_DISK_MIN_GB": "0", "D3NEXUS_DISK_WARN_GB": "0"},
        )
        engine.clone_apfs_tree_safe(src, tmp_path / "dst_ar01")
        assert dict(os.environ) == env_before

    def test_awso_fr_01_bootstrap_seed_no_venv_byte_copy_and_disk_block(
        self,
        short_tmp: Path,
    ) -> None:
        """[AWSO-FR-01] bootstrap-seed never byte-copies a venv and blocks on low disk before touching the worktree."""
        _load_engine()
        tmp_path = short_tmp
        repo = _init_repo(tmp_path / "repo")
        (repo / "pyproject.toml").write_text(
            '[project]\nname = "demo"\n', encoding="utf-8"
        )
        (repo / "uv.lock").write_text("version = 1\n", encoding="utf-8")
        (repo / ".gitignore").write_text(".venv/\n", encoding="utf-8")
        _commit_all(repo)
        _create_venv(repo / ".venv")

        wt_a = _add_worktree(repo, repo / ".worktrees" / "wt_a", "epic/fr01a")
        fake_bin = tmp_path / "fail_cp_bin"
        _make_fake_cp(fake_bin, "import sys\nsys.exit(1)\n")
        proc_a = _run_bootstrap_seed(
            repo,
            wt_a,
            extra_env={
                "PATH": f"{fake_bin}{os.pathsep}{os.environ.get('PATH', '')}",
                "D3NEXUS_DISK_MIN_GB": "0",
                "D3NEXUS_DISK_WARN_GB": "0",
            },
        )
        assert proc_a.returncode == 0
        assert _parse_kv_stdout(proc_a.stdout)["PYTHON_VENV_SEEDED"] == "0"
        assert "skipped_unsupported_fs" in proc_a.stderr
        assert not (wt_a / ".venv").exists()

        wt_b = _add_worktree(repo, repo / ".worktrees" / "wt_b", "epic/fr01b")
        proc_b = _run_bootstrap_seed(
            repo,
            wt_b,
            extra_env={
                "D3NEXUS_DISK_MIN_GB": "1000000",
                "D3NEXUS_DISK_WARN_GB": "2000000",
            },
        )
        assert proc_b.returncode == 3
        assert "BLOCK" in proc_b.stderr
        assert "d3nexus worktree-gc --all-repos --apply --prune-caches" in proc_b.stderr
        assert not (wt_b / ".venv").exists()


def test_awso_hp_01_clone_preserves_mtime_and_relative_symlinks(
    tmp_path: Path,
) -> None:
    """[AWSO-HP-01] Module-level alias matching V1 RED node ID."""
    TestAwsoStorageEngine_Integration().test_awso_hp_01_clone_preserves_mtime_and_relative_symlinks(
        tmp_path
    )


# ---------------------------------------------------------------------------
# Additional Engine & Shim Contract Tests (parametrized for >= 90% coverage)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("argv", "expected_subcmd", "expected_subdir"),
    [
        (["python3", "-m", "pytest"], None, "."),
        (["uv", "--directory", "apps/worker", "sync"], "sync", "apps/worker"),
        (
            ["uv", "--directory=apps/a", "run", "--project", "apps/b", "pytest"],
            "run",
            "apps/b",
        ),
        (
            ["uv", "run", "-p", "3.12", "--", "pytest", "--project", "apps/x"],
            "run",
            ".",
        ),
        (["uv", "--directory", "../escape", "sync"], "sync", "."),
        (["uv", "--project", "/abs/path", "run", "pytest"], "run", "."),
    ],
)
def test_parse_uv_command_matrix(
    argv: list[str], expected_subcmd: str | None, expected_subdir: str
) -> None:
    """parse_uv_command handles value options, --project precedence, -- stop, and unsafe paths."""
    engine = _load_engine()
    parsed = engine.parse_uv_command(argv)
    assert parsed.subcommand == expected_subcmd
    assert parsed.project_subdir == expected_subdir


@pytest.mark.parametrize(
    ("shell_cmd", "expected"),
    [
        ("echo hello", ()),
        (
            ";false&&uv --directory apps/a run pytest;true||uv --directory apps/b run pytest",
            ("apps/a", "apps/b"),
        ),
        ("; cd apps/b&&true||uv run pytest", ("apps/b",)),
        ("FOO=1 cd apps/a && uv run pytest", ("apps/a",)),
        ("(cd apps/a && uv run pytest)", None),
        ("cd $HOME && uv run pytest", None),
        ("pushd apps/a && uv run pytest", None),
        ("cd .. && uv run pytest", None),
        ("uv run 'unterminated", None),
    ],
)
def test_uv_projects_in_shell_matrix(
    shell_cmd: str, expected: tuple[str, ...] | None
) -> None:
    """uv_projects_in_shell handles tight operators, literal relative cd, subshells, and unsafe forms."""
    engine = _load_engine()
    assert engine.uv_projects_in_shell(shell_cmd) == expected


def test_build_command_python_env_outcomes(tmp_path: Path) -> None:
    """build_command_python_env handles explicit, auto, none, ambiguous, and nearest pyproject ancestor."""
    engine = _load_engine()
    repo = _init_repo(tmp_path / "mono")
    for name in ("a", "b"):
        sub = repo / "apps" / name
        (sub / "src").mkdir(parents=True)
        (sub / "tests").mkdir(parents=True)
        (sub / "pyproject.toml").write_text(
            f'[project]\nname = "{name}"\n', encoding="utf-8"
        )
        (sub / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    (repo / ".gitignore").write_text(".venv/\n", encoding="utf-8")
    qdir = repo / ".agents" / "quality"
    qdir.mkdir(parents=True)
    (qdir / "check_quality.json").write_text(
        json.dumps(
            {
                "pool_mounts": [
                    {"path": "apps/a/.venv", "mode": "symlink"},
                    {"path": "apps/b/.venv", "mode": "symlink"},
                ]
            }
        ),
        encoding="utf-8",
    )
    _commit_all(repo)
    venv_a = _create_venv(repo / "apps" / "a" / ".venv")
    venv_b = _create_venv(repo / "apps" / "b" / ".venv")

    slot = _add_worktree(repo, repo / ".worktrees" / "slot-1", "epic/mono-slot-1")
    os.symlink(str(venv_a), slot / "apps" / "a" / ".venv")
    os.symlink(str(venv_b), slot / "apps" / "b" / ".venv")

    # Explicit via nested subdir apps/b/tests -> nearest pyproject is apps/b
    env_exp, outcome_exp = engine.build_command_python_env(
        slot, {"PATH": "/usr/bin"}, command_projects=("apps/b/tests",)
    )
    assert outcome_exp == "explicit"
    assert env_exp["UV_PROJECT_ENVIRONMENT"] == str(venv_b.resolve())

    # Ambiguous when two projects named, strips inherited apps/b isolation
    env_amb, outcome_amb = engine.build_command_python_env(
        slot, env_exp, command_projects=("apps/a", "apps/b")
    )
    assert outcome_amb == "ambiguous"
    assert env_amb["UV_NO_SYNC"] == "1"
    assert "UV_PROJECT_ENVIRONMENT" not in env_amb
    assert "D3NEXUS_EDITABLE_REMAP" not in env_amb

    # Ambiguous when command_projects is None on multi-subproject repo
    _, outcome_none_proj = engine.build_command_python_env(
        slot, {"PATH": "/usr/bin"}, command_projects=None
    )
    assert outcome_none_proj == "ambiguous"

    # None when repo has zero Python subprojects
    empty_dir = tmp_path / "no_py"
    empty_dir.mkdir()
    base = {"PATH": "/usr/bin"}
    env_none, outcome_none = engine.build_command_python_env(
        empty_dir, base, command_projects=None
    )
    assert outcome_none == "none"
    assert env_none == base


def test_ghost_detection_sweep_spotlight_and_ide_noise(tmp_path: Path) -> None:
    """ghost_reason, sweep_ghost_worktrees, ensure_worktrees_spotlight_noindex, and restore_ide_title_noise."""
    engine = _load_engine()
    repo = _init_repo(tmp_path / "repo")
    (repo / ".vscode").mkdir()
    (repo / ".vscode" / "settings.json").write_text(
        json.dumps({"editor.tabSize": 4, "window.title": "orig"}) + "\n",
        encoding="utf-8",
    )
    (repo / "README.md").write_text("hello\n", encoding="utf-8")
    _commit_all(repo)

    wt_dir = repo / ".worktrees"
    assert engine.ensure_worktrees_spotlight_noindex(wt_dir) is True
    assert engine.ensure_worktrees_spotlight_noindex(wt_dir) is False
    assert (wt_dir / ".metadata_never_index").is_file()

    # Ghosts: metadata_only, regenerable_cache_only, bridge symlink, and user file
    g_meta = wt_dir / "g_meta"
    (g_meta / ".devtool" / "epic" / "x").mkdir(parents=True)
    (g_meta / ".devtool" / "epic" / "x" / "r.md").write_text("ok", encoding="utf-8")
    (g_meta / ".DS_Store").write_bytes(b"")
    assert engine.ghost_reason(g_meta) == "metadata_only"
    assert engine.is_ghost_worktree_dir(g_meta) is True

    g_cache = wt_dir / "g_cache"
    (g_cache / "apps" / "web" / ".astro").mkdir(parents=True)
    (g_cache / "apps" / "web" / ".astro" / "types.d.ts").write_text(
        "", encoding="utf-8"
    )
    assert engine.ghost_reason(g_cache) == "regenerable_cache_only"

    g_user = wt_dir / "g_user"
    g_user.mkdir()
    (g_user / "notes.txt").write_text("keep", encoding="utf-8")
    assert engine.ghost_reason(g_user) is None

    sibling = tmp_path / "Hub"
    sibling.mkdir()
    os.symlink(str(sibling), wt_dir / "Hub")
    assert engine.ghost_reason(wt_dir / "Hub") is None

    found = [p.name for p in engine.find_ghost_worktrees(repo)]
    assert found == ["g_cache", "g_meta"]
    swept = engine.sweep_ghost_worktrees(repo)
    assert swept == ["g_cache", "g_meta"]
    assert not g_meta.exists() and not g_cache.exists()
    assert (g_user / "notes.txt").is_file()
    assert (wt_dir / "Hub").is_symlink()

    # restore_ide_title_noise: restores title+color change, rejects tabSize or numeric type drift
    wt_slot = _add_worktree(repo, wt_dir / "slot-1", "epic/slot-1")
    settings = wt_slot / ".vscode" / "settings.json"
    settings.write_text(
        json.dumps(
            {
                "editor.tabSize": 4,
                "window.title": "new title",
                "workbench.colorCustomizations": {"titleBar.activeBackground": "#111"},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    assert engine.restore_ide_title_noise(wt_slot) is True
    assert json.loads(settings.read_text(encoding="utf-8"))["window.title"] == "orig"

    # Strict type mismatch (int 4 vs float 4.0) rejected
    settings.write_text(
        '{"editor.tabSize": 4.0, "window.title": "x"}\n', encoding="utf-8"
    )
    assert engine.restore_ide_title_noise(wt_slot) is False

    # Non-finite JSON rejected
    settings.write_text('{"editor.tabSize": NaN}\n', encoding="utf-8")
    assert engine.restore_ide_title_noise(wt_slot) is False


def test_seed_caches_dart_tool_and_sitecustomize_chaining(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """seed_build_caches gates .dart_tool on pubspec.lock, handles single-file copy2, and sitecustomize chains."""
    engine = _load_engine()
    repo = _init_repo(tmp_path / "flutter_repo")
    (repo / "pubspec.lock").write_text("packages: {}\n", encoding="utf-8")
    (repo / ".gitignore").write_text(".dart_tool/\n", encoding="utf-8")
    _commit_all(repo)
    (repo / ".dart_tool").mkdir()
    (repo / ".dart_tool" / "package_config.json").write_text("{}", encoding="utf-8")

    wt_match = _add_worktree(repo, repo / ".worktrees" / "wt_match", "epic/m")
    wt_diff = _add_worktree(repo, repo / ".worktrees" / "wt_diff", "epic/d")
    (wt_diff / "pubspec.lock").write_text("packages: {a: 1}\n", encoding="utf-8")

    res_match = engine.seed_build_caches(repo, wt_match)
    assert ".dart_tool" in res_match
    assert res_match[".dart_tool"].status == "cloned"
    assert (wt_match / ".dart_tool" / "package_config.json").is_file()

    res_diff = engine.seed_build_caches(repo, wt_diff)
    assert ".dart_tool" not in res_diff
    assert not (wt_diff / ".dart_tool").exists()

    # Single-file copy2 fallback when cp fails
    fake_bin = tmp_path / "fail_cp"
    _make_fake_cp(fake_bin, "import sys\nsys.exit(1)\n")
    monkeypatch.setenv("PATH", f"{fake_bin}{os.pathsep}{os.environ.get('PATH', '')}")
    src_file = tmp_path / "single.txt"
    src_file.write_text("hello", encoding="utf-8")
    dst_file = tmp_path / "single_dst.txt"
    res_single = engine.clone_apfs_tree_safe(src_file, dst_file)
    assert res_single.status == "copied_fallback"
    assert res_single.method == "copy2"
    assert dst_file.read_text(encoding="utf-8") == "hello"

    # sitecustomize chaining under _d3nexus_chained_sitecustomize
    chain_dir = tmp_path / "other_site"
    chain_dir.mkdir()
    (chain_dir / "sitecustomize.py").write_text(
        "CHAINED_MARKER = 'loaded_ok'\n", encoding="utf-8"
    )
    chain_env = _clean_git_env(
        {
            "PYTHONPATH": f"{engine.SHIM_DIR}{os.pathsep}{chain_dir}",
            "D3NEXUS_EDITABLE_REMAP": "malformed_no_equals",
        }
    )
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; m = sys.modules.get('_d3nexus_chained_sitecustomize'); "
            "print(getattr(m, 'CHAINED_MARKER', 'MISSING'))",
        ],
        env=chain_env,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert proc.stdout.strip() == "loaded_ok"


def test_cli_exec_error_paths_and_disk_budget_error(tmp_path: Path) -> None:
    """CLI exec returns 2 on missing CMD, 127 on missing executable, and DiskBudgetError stores budget."""
    engine = _load_engine()
    budget = engine.DiskBudget("BLOCK", 100, 0.0, 15.0, 5.0, "low disk")
    err = engine.DiskBudgetError(budget)
    assert err.budget == budget
    assert str(err) == "low disk"

    # Missing CMD -> exit 2
    proc_empty = subprocess.run(
        [sys.executable, str(ENGINE_PATH), "exec", "--worktree", str(tmp_path), "--"],
        env=_clean_git_env(),
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert proc_empty.returncode == 2

    # Non-existent binary -> exit 127
    proc_missing = subprocess.run(
        [
            sys.executable,
            str(ENGINE_PATH),
            "exec",
            "--worktree",
            str(tmp_path),
            "--",
            "/nonexistent_binary_awso_test_xyz",
        ],
        env=_clean_git_env(),
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert proc_missing.returncode == 127


def test_inprocess_seed_relink_subprojects_and_cli(
    short_tmp: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """In-process coverage of discover_subprojects, seed_python_venv, relink_venv_paths, seed_build_caches, and CLI main."""
    engine = _load_engine()
    repo = _init_repo(short_tmp / "m")
    (repo / ".gitignore").write_text(
        ".venv/\nnode_modules/\nsecureFiles/*\n", encoding="utf-8"
    )

    worker = repo / "apps" / "w"
    worker.mkdir(parents=True)
    (worker / "pyproject.toml").write_text('[project]\nname = "w"\n', encoding="utf-8")
    (worker / "uv.lock").write_text("version = 1\n", encoding="utf-8")

    for web_name in ("web1", "web2", "web3"):
        wdir = repo / "apps" / web_name
        wdir.mkdir(parents=True)
        (wdir / "package.json").write_text(
            f'{{"name": "{web_name}"}}\n', encoding="utf-8"
        )
        (wdir / "package-lock.json").write_text("{}\n", encoding="utf-8")

    qdir = repo / ".agents" / "quality"
    qdir.mkdir(parents=True)
    (qdir / "python-quality.json").write_text(
        json.dumps(
            {
                "bootstrap": [["uv", "--directory", "apps/w", "sync"]],
                "capabilities": {
                    "lint": {"command": ["uv", "--project=apps/w", "run", "ruff"]}
                },
            }
        ),
        encoding="utf-8",
    )
    (qdir / "web-quality.json").write_text(
        json.dumps(
            {
                "capabilities": {
                    "a": ["npm", "--prefix", "apps/web1", "test"],
                    "b": ["pnpm", "-C", "apps/web2", "test"],
                    "c": {"command": ["yarn", "--cwd=apps/web3", "test"]},
                    "d": ["echo", "--prefix", "ignored"],
                }
            }
        ),
        encoding="utf-8",
    )
    (qdir / "check_quality.json").write_text(
        json.dumps(
            {
                "pool_mounts": [
                    {"path": "apps/w/.venv", "mode": "symlink"},
                    {"path": "apps/*/node_modules", "mode": "symlink"},
                    {"path": "apps/web1/node_modules", "mode": "symlink"},
                ]
            }
        ),
        encoding="utf-8",
    )
    _commit_all(repo)

    subs = engine.discover_subprojects(repo)
    assert subs.python == ("apps/w",)
    assert subs.node == ("apps/web1", "apps/web2", "apps/web3")
    assert engine.default_python_project(repo) == "apps/w"

    # Populate source venv, node_modules, and secureFiles/* child-ignored dir
    src_venv = _create_venv(worker / ".venv")
    sp = _venv_site_packages(src_venv)
    repo_sub_res = worker.resolve()
    (sp / "_edit.pth").write_text(f"{repo_sub_res}/src\n", encoding="utf-8")
    (sp / "__editable___w_0_1_0_finder.py").write_text(
        f"MAPPING = {{'w': '{repo_sub_res}/src/w'}}\n", encoding="utf-8"
    )
    di = sp / "w-0.1.0.dist-info"
    di.mkdir()
    (di / "direct_url.json").write_text(
        json.dumps({"url": f"file://{repo_sub_res}/pkg"}), encoding="utf-8"
    )
    script = src_venv / "bin" / "cli"
    script.write_text(
        f"#!{repo_sub_res}/.venv/bin/python\nprint(1)\n", encoding="utf-8"
    )
    script.chmod(0o755)

    (repo / "apps" / "web1" / "node_modules" / "x").mkdir(parents=True)
    (repo / "apps" / "web1" / "node_modules" / "x" / "a.js").write_text(
        "1", encoding="utf-8"
    )
    (repo / "secureFiles").mkdir()
    (repo / "secureFiles" / "dev.json").write_text("{}", encoding="utf-8")

    # seed_python_venv guard branches
    assert engine.seed_python_venv(repo, repo, project_subdir="apps/w").detail == "self"

    wt = _add_worktree(repo, repo / ".worktrees" / "w1", "epic/w1")
    (wt / "apps" / "web2" / "package-lock.json").write_text(
        '{"diff": 1}\n', encoding="utf-8"
    )
    (wt / "apps" / "web3" / "yarn.lock").write_text("extra\n", encoding="utf-8")

    # main bootstrap-seed in-process: missing dir -> 2, WARN -> 0, BLOCK -> 3
    assert (
        engine.main(
            [
                "bootstrap-seed",
                "--repo-root",
                str(short_tmp / "nope"),
                "--worktree",
                str(wt),
            ]
        )
        == 2
    )
    assert (
        engine.main(
            [
                "bootstrap-seed",
                "--repo-root",
                str(repo),
                "--worktree",
                str(short_tmp / "nope"),
            ]
        )
        == 2
    )

    monkeypatch.setenv("D3NEXUS_DISK_MIN_GB", "1000000")
    monkeypatch.setenv("D3NEXUS_DISK_WARN_GB", "2000000")
    assert (
        engine.main(["bootstrap-seed", "--repo-root", str(repo), "--worktree", str(wt)])
        == 3
    )

    monkeypatch.setenv("D3NEXUS_DISK_MIN_GB", "0")
    monkeypatch.setenv("D3NEXUS_DISK_WARN_GB", "1000000")
    assert (
        engine.main(["bootstrap-seed", "--repo-root", str(repo), "--worktree", str(wt)])
        == 0
    )
    captured = capsys.readouterr()
    assert "PYTHON_VENV_SEEDED=1" in captured.out
    assert "WARN:" in captured.err
    assert (wt / "apps" / "w" / ".venv").is_dir()
    assert (wt / "apps" / "web1" / "node_modules" / "x" / "a.js").is_file()
    assert (wt / "secureFiles" / "dev.json").is_file()
    assert not (wt / "apps" / "web2" / "node_modules").exists()

    # Re-seeding existing dst returns skipped_exists
    assert (
        engine.seed_python_venv(repo, wt, project_subdir="apps/w").status
        == "skipped_exists"
    )

    # main exec in-process: missing worktree -> 2, missing cmd -> 2, uv --directory -> execvpe, OSError -> 127
    assert (
        engine.main(["exec", "--worktree", str(short_tmp / "nope"), "--", "echo"]) == 2
    )
    assert engine.main(["exec", "--worktree", str(wt), "--"]) == 2

    captured_exec: dict[str, Any] = {}

    def _fake_execvpe(file: str, args: list[str], env: Mapping[str, str]) -> None:
        captured_exec["file"] = file
        captured_exec["args"] = args
        captured_exec["env"] = dict(env)
        raise OSError("stub_exec")

    monkeypatch.setattr(os, "execvpe", _fake_execvpe)
    rc_exec = engine.main(
        [
            "exec",
            "--worktree",
            str(wt),
            "--",
            "uv",
            "--directory",
            "apps/w",
            "run",
            "pytest",
        ]
    )
    assert rc_exec == 127
    assert captured_exec["file"] == "uv"
    assert captured_exec["env"]["UV_PROJECT_ENVIRONMENT"] == str(
        (wt / "apps" / "w" / ".venv").resolve()
    )

    # Ambiguous exec prints stderr warning
    sub2 = wt / "apps" / "w2"
    sub2.mkdir(parents=True)
    (sub2 / "pyproject.toml").write_text('[project]\nname = "w2"\n', encoding="utf-8")
    (wt / ".agents" / "quality" / "check_quality.json").write_text(
        json.dumps(
            {
                "pool_mounts": [
                    {"path": "apps/w/.venv", "mode": "symlink"},
                    {"path": "apps/w2/.venv", "mode": "symlink"},
                ]
            }
        ),
        encoding="utf-8",
    )
    capsys.readouterr()
    assert engine.main(["exec", "--worktree", str(wt), "--", "python3", "-V"]) == 127
    assert "ambiguous project" in capsys.readouterr().err


def test_inprocess_shim_and_edge_guards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In-process coverage of sitecustomize remap internals, db-wal lock, clone edge states, and auto/strict JSON."""
    engine = _load_engine()
    shim = _load_shim()

    # Shim _parse_remap_env edge cases
    assert shim._parse_remap_env("") is None
    assert shim._parse_remap_env("no_equals") is None
    assert shim._parse_remap_env("=rhs") is None
    assert shim._parse_remap_env("a=r1" + os.pathsep + "b=r2") is None

    # Shim _apply_editable_remap in-process with MAPPING and NAMESPACES
    dest = tmp_path / "dest"
    foreign = tmp_path / "foreign"
    (dest / "src").mkdir(parents=True)
    (dest / "ns").mkdir(parents=True)
    (foreign / "src").mkdir(parents=True)
    (foreign / "only_foreign").mkdir(parents=True)
    (foreign / "ns").mkdir(parents=True)

    fake_mod = ModuleType("_fake_editable_finder_mod")
    fake_mod.MAPPING = {  # type: ignore[attr-defined]
        "ok": str(foreign / "src"),
        "drop_me": str(foreign / "only_foreign"),
    }
    fake_mod.NAMESPACES = {  # type: ignore[attr-defined]
        "ns_ok": [str(foreign / "ns"), str(foreign / "only_foreign")],
        "ns_drop": [str(foreign / "only_foreign")],
    }

    class _DummyFinder:
        __module__ = "_fake_editable_finder_mod"

    monkeypatch.setitem(sys.modules, "_fake_editable_finder_mod", fake_mod)
    fake_sys_path = [
        str(foreign / "src"),
        str(dest / "src"),
        str(foreign / "only_foreign"),
    ]
    monkeypatch.setattr(sys, "path", fake_sys_path)
    monkeypatch.setattr(sys, "meta_path", [_DummyFinder])
    monkeypatch.setenv(
        "D3NEXUS_EDITABLE_REMAP", f"{foreign.resolve()}={dest.resolve()}"
    )

    shim._apply_editable_remap()
    assert fake_sys_path == [str((dest / "src").resolve())]
    assert fake_mod.MAPPING == {"ok": str((dest / "src").resolve())}  # type: ignore[attr-defined]
    assert fake_mod.NAMESPACES == {"ns_ok": [str((dest / "ns").resolve())]}  # type: ignore[attr-defined]

    # clone_apfs_tree_safe edge cases: missing src, existing dst, .build/*.db-wal busy
    assert (
        engine.clone_apfs_tree_safe(tmp_path / "missing", tmp_path / "d1").status
        == "skipped_missing"
    )
    existing = tmp_path / "exists"
    existing.mkdir()
    assert engine.clone_apfs_tree_safe(existing, existing).status == "skipped_exists"
    assert engine.scrub_ephemeral_locks(tmp_path / "missing", "target") == []

    build_dir = tmp_path / ".build"
    build_dir.mkdir()
    (build_dir / "build.db-wal").write_text("wal", encoding="utf-8")
    assert engine.probe_active_writer_lock(build_dir) is True
    wal_res = engine.clone_apfs_tree_safe(
        build_dir, tmp_path / "dst_build", lock_wait_polls=1, lock_poll_interval=0.01
    )
    assert wal_res.status == "skipped_locked"
    assert wal_res.detail == "active_writer"

    # check_disk_budget walks up from nonexistent child path
    gib = 1024**3
    b_anc = engine.check_disk_budget(
        tmp_path / "nonexistent" / "deep" / "child",
        env={},
        disk_usage=lambda _p: SimpleNamespace(free=10 * gib),
    )
    assert b_anc.status == "WARN"
    assert "reclaimable caches:" not in b_anc.message

    # build_command_python_env "auto" outcome on single-project dir with real .venv
    single = tmp_path / "single_py"
    single.mkdir()
    (single / "pyproject.toml").write_text('[project]\nname = "s"\n', encoding="utf-8")
    _create_venv(single / ".venv")
    auto_env, auto_outcome = engine.build_command_python_env(
        single, {"PATH": "/usr/bin"}, command_projects=()
    )
    assert auto_outcome == "auto"
    assert auto_env["UV_PROJECT_ENVIRONMENT"] == str((single / ".venv").resolve())

    # _json_strict_equal list comparison
    assert engine._json_strict_equal({"a": [1, "x"]}, {"a": [1, "x"]}) is True
    assert engine._json_strict_equal({"a": [1, 2]}, {"a": [1]}) is False

    # seed_python_venv guard returns & relink_venv_paths non-UTF-8 / exact file:// / out-of-venv parent
    bad_repo = tmp_path / "bad_repo"
    bad_wt = tmp_path / "bad_wt"
    bad_repo.mkdir()
    bad_wt.mkdir()
    assert engine.seed_python_venv(bad_repo, bad_wt).detail == "source_not_real_dir"
    (bad_repo / ".venv").mkdir()
    assert engine.seed_python_venv(bad_repo, bad_wt).detail == "fingerprint"
    for d in (bad_repo, bad_wt):
        (d / "pyproject.toml").write_text('[project]\nname = "x"\n', encoding="utf-8")
        (d / "uv.lock").write_text("v=1\n", encoding="utf-8")
    assert engine.seed_python_venv(bad_repo, bad_wt).status == "skipped_missing"
    (bad_repo / ".venv" / "bin").mkdir()
    os.symlink(sys.executable, bad_repo / ".venv" / "bin" / "python")
    space_wt = tmp_path / "has space"
    space_wt.mkdir()
    (space_wt / "pyproject.toml").write_text(
        '[project]\nname = "x"\n', encoding="utf-8"
    )
    (space_wt / "uv.lock").write_text("v=1\n", encoding="utf-8")
    assert engine.seed_python_venv(bad_repo, space_wt).detail == "nonrelocatable_path"

    relink_venv = tmp_path / "rv"
    rv_sp = relink_venv / "lib" / "python3.12" / "site-packages"
    rv_sp.mkdir(parents=True)
    (rv_sp / "bad.pth").write_bytes(b"\xff\xfe")
    (rv_sp / "x.dist-info").mkdir()
    (rv_sp / "x.dist-info" / "direct_url.json").write_text(
        json.dumps({"url": f"file://{bad_repo.resolve()}"}), encoding="utf-8"
    )
    (rv_sp / "y.dist-info").mkdir()
    (rv_sp / "y.dist-info" / "direct_url.json").write_text("not-json", encoding="utf-8")
    (relink_venv / "bin").mkdir()
    (relink_venv / "bin" / "rawbin").write_bytes(b"\x7fELF\x00")
    (relink_venv / "bin" / "badutf").write_bytes(b"#!\xff\xfe\n")
    relinked = engine.relink_venv_paths(relink_venv, bad_repo, bad_wt)
    assert "lib/python3.12/site-packages/x.dist-info/direct_url.json" in relinked

    # build_isolated_python_env & ghost / restore / gitignore negative guards
    no_py_bin = tmp_path / "broken_venv_wt"
    (no_py_bin / ".venv").mkdir(parents=True)
    (no_py_bin / "pyproject.toml").write_text(
        '[project]\nname = "x"\n', encoding="utf-8"
    )
    base_e = {"PATH": "/usr/bin"}
    assert engine.build_isolated_python_env(no_py_bin, base_e) == base_e

    devtool_sym = tmp_path / "g_devtool_sym"
    (devtool_sym / ".devtool").mkdir(parents=True)
    os.symlink("/tmp", devtool_sym / ".devtool" / "escape")
    assert engine.ghost_reason(devtool_sym) is None
    assert engine.find_ghost_worktrees(tmp_path) == []
    assert engine.restore_ide_title_noise(tmp_path) is False
    assert engine._is_untracked_and_gitignored(tmp_path, "target") is False

    # Linked worktree with mismatched fingerprint returns base env unchanged
    git_r = _init_repo(tmp_path / "fp_repo")
    (git_r / "pyproject.toml").write_text('[project]\nname = "fp"\n', encoding="utf-8")
    (git_r / "uv.lock").write_text("v=1\n", encoding="utf-8")
    (git_r / ".gitignore").write_text(".venv/\n", encoding="utf-8")
    _commit_all(git_r)
    assert engine.build_isolated_python_env(git_r, base_e) == base_e
    assert engine.restore_ide_title_noise(git_r) is False
    assert engine._is_untracked_and_gitignored(git_r, "uv.lock") is False
    _create_venv(git_r / ".venv")
    wt_mm = _add_worktree(git_r, git_r / ".worktrees" / "mm", "epic/mm")
    (wt_mm / "uv.lock").write_text("v=2\n", encoding="utf-8")
    assert engine.build_isolated_python_env(wt_mm, base_e) == base_e

    # strip_isolation_env drops emptied PYTHONPATH; discover_subprojects tolerates invalid JSON & root package.json
    stripped = engine.strip_isolation_env(
        {
            "PYTHONPATH": "/a",
            "D3NEXUS_PYISO_PYTHONPATH": "/a",
            "PATH": "/b:/usr/bin",
            "D3NEXUS_PYISO_PATH": "/b",
            "UV_PROJECT_ENVIRONMENT": "/v",
            "VIRTUAL_ENV": "/v",
            "D3NEXUS_PYISO_VENV": "/v",
            "D3NEXUS_EDITABLE_REMAP": "x=y",
            "UV_NO_SYNC": "1",
        }
    )
    assert "PYTHONPATH" not in stripped
    assert stripped == {"PATH": "/usr/bin", "UV_NO_SYNC": "1"}

    bad_json_repo = tmp_path / "bad_json_repo"
    (bad_json_repo / ".agents" / "quality").mkdir(parents=True)
    (bad_json_repo / ".agents" / "quality" / "python-quality.json").write_text(
        "{invalid", encoding="utf-8"
    )
    (bad_json_repo / "package.json").write_text('{"name": "root"}\n', encoding="utf-8")
    assert engine.discover_subprojects(bad_json_repo).node == (".",)

    # relink_venv_paths skips targets whose parent resolves outside venv
    outside_sp = tmp_path / "outside_sp"
    outside_sp.mkdir()
    (outside_sp / "esc.pth").write_text(f"{bad_repo.resolve()}/src\n", encoding="utf-8")
    esc_venv = tmp_path / "esc_venv"
    (esc_venv / "lib" / "python3.12").mkdir(parents=True)
    os.symlink(str(outside_sp), esc_venv / "lib" / "python3.12" / "site-packages")
    assert engine.relink_venv_paths(esc_venv, bad_repo, bad_wt) == []
    assert (outside_sp / "esc.pth").read_text(
        encoding="utf-8"
    ) == f"{bad_repo.resolve()}/src\n"

    # clone_apfs_tree_safe cross-device triggers bounded fallback with detail 'cross_device'
    xsrc = tmp_path / "xsrc"
    xsrc.mkdir()
    (xsrc / "a.txt").write_text("hi", encoding="utf-8")
    xdst = tmp_path / "xdst"
    real_lstat = os.lstat

    def _fake_lstat(p: Any, *a: Any, **kw: Any) -> Any:
        st = real_lstat(p, *a, **kw)
        if Path(p) == xsrc:
            return SimpleNamespace(
                st_dev=st.st_dev + 999, st_mode=st.st_mode, st_size=st.st_size
            )
        return st

    monkeypatch.setattr(os, "lstat", _fake_lstat)
    xres = engine.clone_apfs_tree_safe(xsrc, xdst)
    assert xres.status == "copied_fallback"
    assert xres.detail == "cross_device"
    monkeypatch.setattr(os, "lstat", real_lstat)

    # Non-git symlinked venv derives foreign root from venv owner; dangling parse_uv option & relink edge
    ext_owner = tmp_path / "ext_owner"
    ext_venv = _create_venv(ext_owner / ".venv")
    ng_slot = tmp_path / "ng_slot"
    ng_slot.mkdir()
    (ng_slot / "pyproject.toml").write_text(
        '[project]\nname = "ng"\n', encoding="utf-8"
    )
    os.symlink(str(ext_venv), ng_slot / ".venv")
    ng_env = engine.build_isolated_python_env(ng_slot, {"PATH": "/usr/bin"})
    assert str(ext_owner.resolve()) in ng_env["D3NEXUS_EDITABLE_REMAP"]
    assert engine.parse_uv_command(["uv", "--directory"]).project_subdir == "."
    assert engine.parse_uv_command(["uv", "sync", "--frozen"]).subcommand == "sync"
    assert engine.uv_projects_in_shell("A=1; cd apps/a && cd ../.. && uv run x") == (
        ".",
    )
    assert (
        engine.uv_projects_in_shell("A=1; cd apps/a && cd ../../.. && uv run x") is None
    )


def test_clone_and_scrub_ignore_symlinked_marker_ancestors(tmp_path: Path) -> None:
    """Marker lock probing, re-checking, and lock scrubbing never traverse symlinked directory components."""
    engine = _load_engine()

    outside = tmp_path / "outside_debug"
    outside.mkdir()
    outside_lock = outside / ".cargo-lock"
    outside_lock.write_text("external-lock\n", encoding="utf-8")

    src = tmp_path / "target"
    src.mkdir()
    os.symlink(str(outside), src / "debug")
    real_release = src / "release"
    real_release.mkdir()
    (real_release / ".cargo-lock").write_text("real-lock\n", encoding="utf-8")

    # Even while outside/.cargo-lock is exclusively locked, symlinked target/debug is ignored.
    with _hold_flock_in_child(outside_lock):
        assert engine.probe_active_writer_lock(src) is False
        dst = tmp_path / "cloned" / "target"
        res = engine.clone_apfs_tree_safe(
            src, dst, lock_wait_polls=1, lock_poll_interval=0.01
        )

    assert res.status == "cloned"
    assert (dst / "debug").is_symlink()
    assert outside_lock.is_file()
    assert outside_lock.read_text(encoding="utf-8") == "external-lock\n"
    assert not (dst / "release" / ".cargo-lock").exists()
    assert (real_release / ".cargo-lock").is_file()

    # Direct scrub_ephemeral_locks also skips symlinked directory components (including nested .gradle links).
    outside_gradle = tmp_path / "outside_gradle"
    outside_gradle.mkdir()
    outside_glock = outside_gradle / "journal.lock"
    outside_glock.write_text("gradle-lock\n", encoding="utf-8")

    g_dst = tmp_path / ".gradle"
    (g_dst / "caches").mkdir(parents=True)
    os.symlink(str(outside_gradle), g_dst / "caches" / "modules-2")
    assert engine.scrub_ephemeral_locks(g_dst, ".gradle") == []
    assert outside_glock.is_file()
    assert outside_glock.read_text(encoding="utf-8") == "gradle-lock\n"


def test_sweep_ghost_worktrees_protects_live_heartbeat_slots_and_reclaims_explicit(
    tmp_path: Path,
) -> None:
    """sweep_ghost_worktrees skips unregistered directories claimed by live heartbeat slots unless reclaimable."""
    engine = _load_engine()
    repo = _init_repo(tmp_path / "repo")
    (repo / ".gitignore").write_text(".worktrees/\n.devtool/state/\n", encoding="utf-8")
    (repo / "README.md").write_text("hi\n", encoding="utf-8")
    _commit_all(repo)

    wt_dir = repo / ".worktrees"
    init_dir = wt_dir / "alpha-slot-1"
    work_dir = wt_dir / "alpha-slot-2"
    rev_dir = wt_dir / "alpha-slot-3"
    idle_dir = wt_dir / "alpha-slot-4"
    orphan_dir = wt_dir / "orphan_ghost"
    for d in (init_dir, work_dir, rev_dir, idle_dir, orphan_dir):
        (d / ".devtool").mkdir(parents=True)

    hb = repo / ".devtool" / "state" / "alpha.heartbeat.json"
    hb.parent.mkdir(parents=True, exist_ok=True)
    hb.write_text(
        json.dumps(
            {
                "epic_slug": "alpha",
                "slots": {
                    "slot-1": {
                        "status": "initializing",
                        "path": str(init_dir.resolve()),
                    },
                    "slot-2": {"status": "working", "path": str(work_dir.resolve())},
                    "slot-3": {"status": "review", "path": str(rev_dir.resolve())},
                    "slot-4": {"status": "idle", "path": str(idle_dir.resolve())},
                },
            }
        ),
        encoding="utf-8",
    )

    swept = engine.sweep_ghost_worktrees(repo)
    assert swept == ["alpha-slot-4", "orphan_ghost"]
    assert init_dir.is_dir()
    assert work_dir.is_dir()
    assert rev_dir.is_dir()
    assert not idle_dir.exists()
    assert not orphan_dir.exists()

    # Explicitly reclaiming one slot path removes only that path while preserving the others.
    reclaimed = engine.sweep_ghost_worktrees(repo, reclaimable_paths=[init_dir])
    assert reclaimed == ["alpha-slot-1"]
    assert not init_dir.exists()
    assert work_dir.is_dir()
    assert rev_dir.is_dir()


def test_absolute_and_unsafe_uv_targets_in_shell_and_exec(tmp_path: Path) -> None:
    """Absolute uv --directory/--project targets map inside the worktree; outside or unsafe targets become ambiguous."""
    engine = _load_engine()
    repo = _init_repo(tmp_path / "root_and_sub")
    (repo / ".gitignore").write_text(".venv/\napps/*/.venv/\n", encoding="utf-8")
    (repo / "src").mkdir()
    (repo / "src" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "pyproject.toml").write_text('[project]\nname = "root"\n', encoding="utf-8")
    (repo / "uv.lock").write_text("v = 1\n", encoding="utf-8")
    for sub_name in ("a", "b"):
        sub = repo / "apps" / sub_name
        (sub / "src").mkdir(parents=True)
        (sub / "src" / "__init__.py").write_text("", encoding="utf-8")
        (sub / "tests").mkdir(parents=True)
        (sub / "tests" / "__init__.py").write_text("", encoding="utf-8")
        (sub / "pyproject.toml").write_text(
            f'[project]\nname = "{sub_name}"\n', encoding="utf-8"
        )
        (sub / "uv.lock").write_text("v = 1\n", encoding="utf-8")
    qdir = repo / ".agents" / "quality"
    qdir.mkdir(parents=True)
    (qdir / "check_quality.json").write_text(
        json.dumps(
            {
                "pool_mounts": [
                    {"path": ".venv", "mode": "symlink"},
                    {"path": "apps/a/.venv", "mode": "symlink"},
                    {"path": "apps/b/.venv", "mode": "symlink"},
                ]
            }
        ),
        encoding="utf-8",
    )
    _commit_all(repo)

    venv_root = _create_venv(repo / ".venv")
    venv_a = _create_venv(repo / "apps" / "a" / ".venv")
    venv_b = _create_venv(repo / "apps" / "b" / ".venv")

    slot = _add_worktree(repo, repo / ".worktrees" / "slot-1", "epic/abs-slot-1")
    os.symlink(str(venv_root), slot / ".venv")
    os.symlink(str(venv_a), slot / "apps" / "a" / ".venv")
    os.symlink(str(venv_b), slot / "apps" / "b" / ".venv")

    outside = tmp_path / "outside_proj"
    outside.mkdir()
    (outside / "pyproject.toml").write_text(
        '[project]\nname = "outside"\n', encoding="utf-8"
    )

    abs_b = str(slot / "apps" / "b")
    abs_b_tests = str(slot / "apps" / "b" / "tests")

    assert engine.uv_projects_in_shell(
        f"uv --directory {abs_b} run pytest", worktree_root=slot
    ) == ("apps/b",)
    assert engine.uv_projects_in_shell(
        f"cd apps/a && uv --project {abs_b_tests} run pytest", worktree_root=slot
    ) == ("apps/b/tests",)
    assert (
        engine.uv_projects_in_shell(
            f"uv --directory {outside} run pytest", worktree_root=slot
        )
        is None
    )
    assert engine.uv_projects_in_shell("uv --directory ../escape run pytest") is None
    assert engine.uv_projects_in_shell("uv --directory $OTHER run pytest") is None
    assert engine.uv_projects_in_shell("uv --directory") is None

    # Without worktree_root, uv_projects_in_shell preserves the absolute path for build_command_python_env.
    projs_in = engine.uv_projects_in_shell(f"uv --directory {abs_b} run pytest")
    assert projs_in is not None and projs_in != (".",)
    env_b, outcome_b = engine.build_command_python_env(
        slot, {"PATH": "/usr/bin"}, command_projects=projs_in
    )
    assert outcome_b == "explicit"
    assert env_b["UV_PROJECT_ENVIRONMENT"] == str(venv_b.resolve())

    projs_out = engine.uv_projects_in_shell(f"uv --directory {outside} run pytest")
    env_out, outcome_out = engine.build_command_python_env(
        slot, env_b, command_projects=projs_out
    )
    assert outcome_out == "ambiguous"
    assert "UV_PROJECT_ENVIRONMENT" not in env_out
    assert env_out["UV_NO_SYNC"] == "1"

    # exec CLI: fake `uv` prints UV_PROJECT_ENVIRONMENT and UV_NO_SYNC.
    fake_bin = tmp_path / "fake_bin"
    fake_bin.mkdir()
    fake_uv = fake_bin / "uv"
    fake_uv.write_text(
        f"#!{sys.executable}\n"
        "import os, sys\n"
        "print(f\"{os.environ.get('UV_NO_SYNC', '')}|{os.environ.get('UV_PROJECT_ENVIRONMENT', '')}\")\n",
        encoding="utf-8",
    )
    fake_uv.chmod(0o755)

    base_cli_env = _clean_git_env(
        {"PATH": f"{fake_bin}{os.pathsep}{os.environ.get('PATH', '')}"}
    )

    proc_in = subprocess.run(
        [
            sys.executable,
            str(ENGINE_PATH),
            "exec",
            "--worktree",
            str(slot),
            "--",
            "uv",
            "--directory",
            abs_b,
            "run",
            "pytest",
        ],
        env=base_cli_env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert proc_in.returncode == 0, proc_in.stderr
    assert proc_in.stdout.strip() == f"1|{venv_b.resolve()}"
    assert "ambiguous" not in proc_in.stderr

    for bad_arg in (str(outside), "../escape"):
        proc_bad = subprocess.run(
            [
                sys.executable,
                str(ENGINE_PATH),
                "exec",
                "--worktree",
                str(slot),
                "--",
                "uv",
                "--directory",
                bad_arg,
                "run",
                "pytest",
            ],
            env=base_cli_env,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        assert proc_bad.returncode == 0, proc_bad.stderr
        assert proc_bad.stdout.strip() == "1|"
        assert "ambiguous project" in proc_bad.stderr


@pytest.mark.parametrize(
    ("shell_cmd", "expected"),
    [
        ("cd apps/a & uv run pytest", (".",)),
        ("cd apps/a&uv run pytest", (".",)),
        ("cd apps/a && echo ok & uv run pytest", (".",)),
        ("pushd apps/a & uv run pytest", (".",)),
        ("cd apps/b; cd apps/a & uv run pytest", ("apps/b",)),
        ("cd apps/a && uv run pytest &", None),
        ("cd apps/a &>/dev/null && uv run pytest", ("apps/a",)),
        ("cd apps/a | uv run pytest", (".",)),
        ("cd apps/a|uv run pytest", (".",)),
        ("cd apps/a |& uv run pytest", (".",)),
        ("echo hi | cd apps/a; uv run pytest", (".",)),
        ("pushd apps/a | uv run pytest", (".",)),
        ("cd apps/b && cd apps/a | uv run pytest", ("apps/b",)),
        ("(cd apps/a); uv run pytest", (".",)),
        ("(cd apps/a) && uv run pytest", (".",)),
        ("(cd apps/a)&uv run pytest", (".",)),
        ("(pushd apps/a) && uv run pytest", (".",)),
        ("(popd) && uv run pytest", (".",)),
        ("cd apps/b && (cd apps/a) && uv run pytest", ("apps/b",)),
        ("(cd apps/a && uv run pytest)", None),
        ("(cd apps/a && uv run pytest); uv run mypy", None),
        ("(cd apps/a", None),
        ("cd apps/a) && uv run pytest", None),
        ("echo $(cd apps/a; pwd) && uv run pytest", (".",)),
        ("cd $(echo apps/a) && uv run pytest", None),
        ("echo `cd apps/a; pwd` && uv run pytest", (".",)),
        ("cd `echo apps/a` && uv run pytest", None),
    ],
)
def test_uv_projects_in_shell_operator_semantics(
    shell_cmd: str, expected: tuple[str, ...] | None
) -> None:
    """uv_projects_in_shell preserves &, |, and ( ... ) subshell boundaries for cd/pushd/popd."""
    engine = _load_engine()
    assert engine.uv_projects_in_shell(shell_cmd) == expected
