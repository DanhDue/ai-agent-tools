"""Tier C1 integration and contract tests for Task 03: Subprocess Python Environment Isolation."""

from __future__ import annotations

import importlib
import importlib.machinery
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
VERIFY_POLYGLOT_SCRIPT = QC_SCRIPTS / "verify_polyglot_registry.py"

_ISOLATION_ENV_KEYS: tuple[str, ...] = (
    "UV_PROJECT_ENVIRONMENT",
    "VIRTUAL_ENV",
    "UV_NO_SYNC",
    "PYTHONPATH",
    "D3NEXUS_EDITABLE_REMAP",
    "D3NEXUS_PYISO_PYTHONPATH",
    "D3NEXUS_PYISO_PATH",
    "D3NEXUS_PYISO_VENV",
)


@pytest.fixture(autouse=True)
def _clean_isolation_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove Python isolation variables from the test process environment."""
    for key in _ISOLATION_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


def _import_runner(directory: Path, module_name: str) -> ModuleType:
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
    return importlib.import_module(module_name)


def _rtc_mod() -> ModuleType:
    return _import_runner(DEV_IMPL_SCRIPTS, "run_task_checks")


def _vpr_mod() -> ModuleType:
    return _import_runner(QC_SCRIPTS, "verify_polyglot_registry")


def _agy_mod() -> ModuleType:
    return _import_runner(SCRIPTS_DIR, "agy_dispatch")


def _persona_mod() -> ModuleType:
    return _import_runner(SCRIPTS_DIR, "persona_config")


def _ws_mod() -> ModuleType:
    return _import_runner(SCRIPTS_DIR, "_worktree_storage")


def _clean_git_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in _ISOLATION_ENV_KEYS and not k.startswith("GIT_")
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


def _make_fake_venv(venv_dir: Path) -> Path:
    """Create a minimal venv holding executable bin/python and bin/python3 symlinks."""
    bin_dir = venv_dir / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    for name in ("python", "python3"):
        link = bin_dir / name
        if not link.exists() and not link.is_symlink():
            os.symlink(sys.executable, link)
    return venv_dir


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _make_root_python_slot(
    tmp_path: Path,
    *,
    name: str = "root_py",
    extra_files: dict[str, str] | None = None,
) -> tuple[Path, Path, Path]:
    """Create main repo, epic worktree with real .venv, and pool slot with symlinked .venv."""
    repo = _init_repo(tmp_path / name)
    (repo / ".gitignore").write_text(".venv/\nbuild/\n", encoding="utf-8")
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "demo-app"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )
    (repo / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "__init__.py").write_text("", encoding="utf-8")
    if extra_files:
        for rel, content in extra_files.items():
            dest = repo / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
    _commit_all(repo)

    epic_wt = _add_worktree(repo, repo / ".worktrees" / "epic", "epic/demo")
    epic_venv = _make_fake_venv(epic_wt / ".venv")

    slot = _add_worktree(repo, repo / ".worktrees" / "epic-slot-1", "epic/demo-slot-1")
    os.symlink(str(epic_venv), slot / ".venv")
    return repo, epic_venv, slot


def _make_d3nexus_monorepo_slot(tmp_path: Path) -> tuple[Path, Path]:
    """Create a D3Nexus-shaped slot (root Cargo.toml, single apps/align-worker Python subproject)."""
    repo = _init_repo(tmp_path / "d3nexus_like")
    (repo / ".gitignore").write_text(".venv/\napps/*/.venv/\n", encoding="utf-8")
    (repo / "Cargo.toml").write_text(
        "[workspace]\nmembers = []\n",
        encoding="utf-8",
    )
    sub = repo / "apps" / "align-worker"
    (sub / "src").mkdir(parents=True, exist_ok=True)
    (sub / "src" / "__init__.py").write_text("", encoding="utf-8")
    (sub / "pyproject.toml").write_text(
        '[project]\nname = "align-worker"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )
    (sub / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    _write_json(
        repo / ".agents" / "quality" / "python-quality.json",
        {
            "schema_version": 1,
            "bootstrap": [["uv", "--directory", "apps/align-worker", "sync"]],
            "capabilities": {
                "test": ["uv", "--directory", "apps/align-worker", "run", "pytest"],
            },
            "profiles": {"pr": ["test"]},
        },
    )
    _commit_all(repo)

    epic_wt = _add_worktree(repo, repo / ".worktrees" / "epic", "epic/mono")
    epic_venv = _make_fake_venv(epic_wt / "apps" / "align-worker" / ".venv")

    slot = _add_worktree(repo, repo / ".worktrees" / "epic-slot-1", "epic/mono-slot-1")
    os.symlink(str(epic_venv), slot / "apps" / "align-worker" / ".venv")
    return epic_venv, slot


def _make_two_subproject_slot(tmp_path: Path) -> tuple[Path, Path, Path]:
    """Create a slot with no root pyproject.toml and two Python subprojects apps/a and apps/b."""
    repo = _init_repo(tmp_path / "multi_py")
    (repo / ".gitignore").write_text("apps/*/.venv/\n", encoding="utf-8")
    for sub_name in ("a", "b"):
        sub = repo / "apps" / sub_name
        (sub / "src").mkdir(parents=True, exist_ok=True)
        (sub / "src" / "__init__.py").write_text("", encoding="utf-8")
        (sub / "pyproject.toml").write_text(
            f'[project]\nname = "app-{sub_name}"\nversion = "0.1.0"\n',
            encoding="utf-8",
        )
        (sub / "uv.lock").write_text(f'name = "{sub_name}"\n', encoding="utf-8")
    _write_json(
        repo / ".agents" / "quality" / "python-quality.json",
        {
            "schema_version": 1,
            "bootstrap": [
                ["uv", "--directory", "apps/a", "sync"],
                ["uv", "--directory", "apps/b", "sync"],
            ],
            "capabilities": {
                "test_a": ["uv", "--directory", "apps/a", "run", "pytest"],
                "test_b": ["uv", "--directory", "apps/b", "run", "pytest"],
            },
            "profiles": {"pr": ["test_a", "test_b"]},
        },
    )
    _commit_all(repo)

    epic_wt = _add_worktree(repo, repo / ".worktrees" / "epic", "epic/multi")
    epic_venv_a = _make_fake_venv(epic_wt / "apps" / "a" / ".venv")
    epic_venv_b = _make_fake_venv(epic_wt / "apps" / "b" / ".venv")

    slot = _add_worktree(repo, repo / ".worktrees" / "epic-slot-1", "epic/multi-slot-1")
    os.symlink(str(epic_venv_a), slot / "apps" / "a" / ".venv")
    os.symlink(str(epic_venv_b), slot / "apps" / "b" / ".venv")
    return epic_venv_a, epic_venv_b, slot


def _healthy_fetcher(_profile: str) -> dict[str, Any]:
    return {
        "status": "ACTIVE",
        "gemini5h": {"fraction": 0.90, "resetTime": "2026-11-30T14:00:00Z"},
        "geminiWeekly": {"fraction": 0.80, "resetTime": "2026-12-05T00:00:00Z"},
        "argonWeekly": {"fraction": 0.80, "resetTime": "2026-12-05T00:00:00Z"},
    }


class TestAwsoSubprocessEnvIsolation_Integration:
    """Tier C1 integration scenarios for Task 03 subprocess Python environment isolation."""

    def test_awso_hp_06_run_task_checks_slot_first_isolation(
        self, tmp_path: Path
    ) -> None:
        """[AWSO-HP-06] [Tier C - Integration] run_task_checks runs verification rows with slot-first Python isolation and the kit bin first on PATH."""
        rtc = _rtc_mod()
        _, epic_venv, slot = _make_root_python_slot(tmp_path)

        code, raw = rtc.run_command(
            'printf \'%s|%s|%s\' "$UV_NO_SYNC" "$PYTHONPATH" "$PATH"',
            slot,
            30,
        )
        assert code == 0, raw.decode("utf-8", "replace")
        parts = raw.decode("utf-8").split("|", 2)
        assert len(parts) == 3, parts
        uv_no_sync, pythonpath, path_val = parts

        assert uv_no_sync == "1"
        pp_entries = [p for p in pythonpath.split(os.pathsep) if p]
        assert pp_entries, "expected non-empty PYTHONPATH"
        assert Path(pp_entries[0]).resolve() == (slot / "src").resolve()

        path_entries = [p for p in path_val.split(os.pathsep) if p]
        assert len(path_entries) >= 2, path_entries
        assert Path(path_entries[0]).resolve() == (rtc.KIT_ROOT / "bin").resolve()
        assert Path(path_entries[1]).resolve() == (epic_venv / "bin").resolve()

    def test_awso_hp_07_verify_polyglot_registry_isolates_python_wrappers(
        self, tmp_path: Path
    ) -> None:
        """[AWSO-HP-07] [Tier C - Integration] verify_polyglot_registry isolates python3 wrapper capabilities of a Python provider, not only uv run."""
        print_env_py = (
            "import json, os\n"
            "from pathlib import Path\n"
            "pp = [p for p in os.environ.get('PYTHONPATH', '').split(os.pathsep) if p]\n"
            "out = Path('build/env.json')\n"
            "out.parent.mkdir(parents=True, exist_ok=True)\n"
            "out.write_text(json.dumps({\n"
            "    'uv_no_sync': os.environ.get('UV_NO_SYNC'),\n"
            "    'pythonpath_first': pp[0] if pp else '',\n"
            "}), encoding='utf-8')\n"
        )
        registry = {
            "schema_version": 1,
            "providers": [
                {
                    "id": "python-core",
                    "skill": "d3nexus:python-quality-check",
                    "required": True,
                    "profiles": ["pr"],
                }
            ],
        }
        py_manifest = {
            "schema_version": 1,
            "capabilities": {
                "lint": ["python3", "scripts/print_env.py"],
            },
            "profiles": {
                "pr": ["lint"],
            },
        }
        _, _, slot = _make_root_python_slot(
            tmp_path,
            name="hp07_repo",
            extra_files={
                "scripts/print_env.py": print_env_py,
                ".agents/quality/check_quality.json": json.dumps(registry, indent=2)
                + "\n",
                ".agents/quality/python-quality.json": json.dumps(py_manifest, indent=2)
                + "\n",
            },
        )

        proc = subprocess.run(
            [
                sys.executable,
                str(VERIFY_POLYGLOT_SCRIPT),
                ".agents/quality/check_quality.json",
                "--profile",
                "pr",
                "--execute",
            ],
            cwd=slot,
            env=dict(os.environ),
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
        payload = json.loads(proc.stdout)
        assert payload["status"] == "PASS"
        providers = payload["aggregated"]["providers"]
        assert len(providers) == 1
        assert providers[0]["status"] == "PASS"

        env_json = slot / "build" / "env.json"
        assert env_json.is_file()
        recorded = json.loads(env_json.read_text(encoding="utf-8"))
        assert recorded["uv_no_sync"] == "1"
        assert recorded["pythonpath_first"]
        assert Path(recorded["pythonpath_first"]).resolve() == (slot / "src").resolve()

    def test_awso_hp_13_runners_isolate_uv_directory_and_single_python_subproject(
        self, tmp_path: Path
    ) -> None:
        """[AWSO-HP-13] [Tier C - Integration] Runners isolate uv --directory subprojects and default to the single Python subproject of a polyglot monorepo."""
        vpr = _vpr_mod()
        rtc = _rtc_mod()
        epic_venv, slot = _make_d3nexus_monorepo_slot(tmp_path)

        env_with_root = vpr._build_capability_env(
            ["uv", "--directory", "apps/align-worker", "run", "pytest"],
            {"A": "1"},
            root=slot,
            python_provider=True,
        )
        assert env_with_root is not None
        assert env_with_root["A"] == "1"
        assert env_with_root["UV_NO_SYNC"] == "1"
        assert (
            Path(env_with_root["UV_PROJECT_ENVIRONMENT"]).resolve()
            == epic_venv.resolve()
        )
        first_pp = env_with_root["PYTHONPATH"].split(os.pathsep)[0]
        assert (
            Path(first_pp).resolve()
            == (slot / "apps" / "align-worker" / "src").resolve()
        )

        env_no_root = vpr._build_capability_env(
            ["uv", "--directory", "apps/align-worker", "run", "pytest"],
            {"A": "1"},
        )
        assert env_no_root == {"A": "1", "UV_NO_SYNC": "1"}

        code, raw = rtc.run_command("printf '%s' \"$PYTHONPATH\"", slot, 30)
        assert code == 0, raw.decode("utf-8", "replace")
        out_pp = raw.decode("utf-8")
        assert out_pp
        assert (
            Path(out_pp.split(os.pathsep)[0]).resolve()
            == (slot / "apps" / "align-worker" / "src").resolve()
        )

    def test_awso_ec_06_backward_compatible_and_ambiguous_monorepo_conservative(
        self, tmp_path: Path
    ) -> None:
        """[AWSO-EC-06] [Tier C - Integration] Environment injection stays backward compatible for legacy callers and non-Python providers and stays conservative for ambiguous monorepos."""
        vpr = _vpr_mod()
        rtc = _rtc_mod()
        _, _, slot = _make_root_python_slot(tmp_path, name="ec06_single")
        base_env = {"A": "1"}

        assert vpr._build_capability_env(["python3", "-m", "pytest"], base_env) is None
        assert vpr._build_capability_env(["uv", "run", "pytest"], base_env) == {
            "A": "1",
            "UV_NO_SYNC": "1",
        }
        assert vpr._build_capability_env(
            ["uv", "--directory", "apps/x", "run", "pytest"], base_env
        ) == {"A": "1", "UV_NO_SYNC": "1"}
        assert (
            vpr._build_capability_env(
                ["npx", "--no-install", "eslint", "."],
                base_env,
                root=slot,
                python_provider=False,
            )
            is None
        )

        legacy_kit = rtc.kit_env()
        assert legacy_kit["D3NEXUS_KIT"] == str(rtc.KIT_ROOT)
        assert legacy_kit["PATH"].startswith(f"{rtc.KIT_ROOT / 'bin'}{os.pathsep}")
        assert "UV_PROJECT_ENVIRONMENT" not in legacy_kit

        forced = vpr._build_capability_env(
            ["uv", "run", "pytest"],
            {"A": "1", "UV_NO_SYNC": "0"},
            root=slot,
            python_provider=True,
        )
        assert forced is not None
        assert forced["UV_NO_SYNC"] == "1"
        assert (
            Path(forced["PYTHONPATH"].split(os.pathsep)[0]).resolve()
            == (slot / "src").resolve()
        )

        _, _, multi_slot = _make_two_subproject_slot(tmp_path)
        ambiguous = vpr._build_capability_env(
            ["python3", "scripts/x.py"],
            {"A": "1"},
            root=multi_slot,
            python_provider=True,
        )
        # Ambiguous project: no venv isolation; only shared Python cache homes and
        # quality thread/offline defaults may be added on top of the caller's env.
        ws = _ws_mod()
        allowed_extra = {key for key, _ in ws.PYTHON_SHARED_HOMES} | {
            key for key, _ in ws.PYTHON_QUALITY_ENV_DEFAULTS
        }
        assert ambiguous is not None
        assert ambiguous["A"] == "1" and ambiguous["UV_NO_SYNC"] == "1"
        assert set(ambiguous) - {"A", "UV_NO_SYNC"} <= allowed_extra

    def test_awso_ec_12_run_task_checks_per_row_uv_project_and_strips_ambiguous(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """[AWSO-EC-12] [Tier C - Integration] run_task_checks takes the project from each row's uv command in a multi-subproject monorepo, including operators without spaces and a literal cd, and strips inherited isolation when the project is ambiguous."""
        ws = _ws_mod()
        rtc = _rtc_mod()
        agy = _agy_mod()
        persona = _persona_mod()

        _, epic_venv_b, slot = _make_two_subproject_slot(tmp_path)
        inherited = ws.build_isolated_python_env(
            slot,
            {"PATH": os.environ.get("PATH", "")},
            project_subdir="apps/a",
        )
        for key, value in inherited.items():
            monkeypatch.setenv(key, value)

        prefix = (
            'printf \'%s|%s|%s\' "$UV_NO_SYNC" "$UV_PROJECT_ENVIRONMENT" "$PYTHONPATH"'
        )
        explicit_cases = (
            prefix + "; true || uv --directory apps/b run pytest",
            prefix + "; cd apps/b&&true||uv run pytest",
        )
        for cmd in explicit_cases:
            capsys.readouterr()
            code, raw = rtc.run_command(cmd, slot, 30)
            err_out = capsys.readouterr().err
            assert code == 0, raw.decode("utf-8", "replace")
            uv_no_sync, uv_proj_env, pythonpath = raw.decode("utf-8").split("|", 2)
            assert uv_no_sync == "1"
            assert Path(uv_proj_env).resolve() == epic_venv_b.resolve()
            assert (
                Path(pythonpath.split(os.pathsep)[0]).resolve()
                == (slot / "apps" / "b" / "src").resolve()
            )
            assert err_out == ""

        ambiguous_cases = (
            prefix
            + "; true || uv --directory apps/a run pytest; true || uv --directory apps/b run pytest",
            prefix
            + ";false&&uv --directory apps/a run pytest;true||uv --directory apps/b run pytest",
        )
        for cmd in ambiguous_cases:
            capsys.readouterr()
            code, raw = rtc.run_command(cmd, slot, 30)
            err_out = capsys.readouterr().err
            assert code == 0, raw.decode("utf-8", "replace")
            uv_no_sync, uv_proj_env, pythonpath = raw.decode("utf-8").split("|", 2)
            assert uv_no_sync == "1"
            assert uv_proj_env == ""
            pp_resolved = [Path(p).resolve() for p in pythonpath.split(os.pathsep) if p]
            assert (slot / "apps" / "a" / "src").resolve() not in pp_resolved
            assert ws.SHIM_DIR.resolve() not in pp_resolved
            err_lines = [ln for ln in err_out.splitlines() if ln.strip()]
            assert len(err_lines) == 1
            assert "python isolation not applied" in err_lines[0]

        real_home = tmp_path / "real_home_ec12"
        _write_json(
            real_home / ".d3nexus" / "agy_profiles.json",
            {
                "schema_version": 1,
                "pool": [],
                "lease_ttl_seconds": 180,
                "heartbeat_seconds": 30,
                "exhausted_recheck_seconds": 600,
                "agy_extra_args": [],
            },
        )
        prompt_file = tmp_path / "prompt_ec12.txt"
        prompt_file.write_text("check isolation\n", encoding="utf-8")
        binding = persona.resolve_persona("programmer", slot, real_home=real_home)
        captured_envs: list[dict[str, str]] = []

        def fake_launcher(
            argv: list[str],
            *,
            cwd: Path,
            env: dict[str, str],
            stdin_text: str,
            profile: str | None,
            via_ag_run: bool,
        ) -> tuple[int, str, str]:
            _ = (argv, cwd, stdin_text, profile, via_ag_run)
            captured_envs.append(dict(env))
            return (0, "ok\n", "")

        res = agy.run_on_pool(
            binding,
            "write",
            prompt_file=prompt_file,
            cwd=slot,
            log=tmp_path / "ec12_agy.log",
            owner="ec12-direct",
            real_home=real_home,
            host_profile="p1",
            launcher=fake_launcher,
        )
        assert res.status == "ok"
        assert len(captured_envs) == 1
        assert captured_envs[0]["UV_NO_SYNC"] == "1"
        assert "UV_PROJECT_ENVIRONMENT" not in captured_envs[0]
        assert "D3NEXUS_EDITABLE_REMAP" not in captured_envs[0]

    def test_awso_ar_03_agy_dispatch_isolates_both_launch_paths_without_mutating_environ(
        self, tmp_path: Path
    ) -> None:
        """[AWSO-AR-03] [Tier C - Integration] agy_dispatch injects isolation on both launch paths without mutating os.environ."""
        agy = _agy_mod()
        persona = _persona_mod()
        _, _, slot = _make_root_python_slot(tmp_path, name="ar03_repo")

        prompt_file = tmp_path / "prompt_ar03.txt"
        prompt_file.write_text("run task\n", encoding="utf-8")

        real_home_direct = tmp_path / "real_home_direct"
        _write_json(
            real_home_direct / ".d3nexus" / "agy_profiles.json",
            {
                "schema_version": 1,
                "pool": [],
                "lease_ttl_seconds": 180,
                "heartbeat_seconds": 30,
                "exhausted_recheck_seconds": 600,
                "agy_extra_args": [],
            },
        )

        real_home_pool = tmp_path / "real_home_pool"
        (real_home_pool / "antigravity_homes" / "p1").mkdir(parents=True)
        _write_json(
            real_home_pool / ".d3nexus" / "agy_profiles.json",
            {
                "schema_version": 1,
                "pool": [{"profile": "p1", "priority": 1}],
                "lease_ttl_seconds": 180,
                "heartbeat_seconds": 30,
                "exhausted_recheck_seconds": 600,
                "agy_extra_args": [],
            },
        )

        binding = persona.resolve_persona("programmer", slot, real_home=real_home_pool)
        captured: list[tuple[bool, dict[str, str]]] = []

        def capture_launcher(
            argv: list[str],
            *,
            cwd: Path,
            env: dict[str, str],
            stdin_text: str,
            profile: str | None,
            via_ag_run: bool,
        ) -> tuple[int, str, str]:
            _ = (argv, cwd, stdin_text, profile)
            captured.append((via_ag_run, dict(env)))
            return (0, "ok\n", "")

        before_env = dict(os.environ)

        res_direct = agy.run_on_pool(
            binding,
            "write",
            prompt_file=prompt_file,
            cwd=slot,
            log=tmp_path / "ar03_direct.log",
            owner="ar03-direct",
            real_home=real_home_direct,
            host_profile="p1",
            launcher=capture_launcher,
        )
        assert res_direct.status == "ok"

        res_pool = agy.run_on_pool(
            binding,
            "write",
            prompt_file=prompt_file,
            cwd=slot,
            log=tmp_path / "ar03_pool.log",
            owner={"repo": "ar03", "epic": "awso", "task": "t3", "slot": 2},
            real_home=real_home_pool,
            host_profile="p1",
            launcher=capture_launcher,
            fetcher=_healthy_fetcher,
            resident_probe=lambda _p: False,
            preflight=lambda: 0,
        )
        assert res_pool.status == "ok"
        assert dict(os.environ) == before_env
        assert len(captured) == 2

        for via_ag_run, env_map in captured:
            assert via_ag_run is False
            assert env_map["UV_NO_SYNC"] == "1"
            first_pp = env_map["PYTHONPATH"].split(os.pathsep)[0]
            assert Path(first_pp).resolve() == (slot / "src").resolve()

    def test_awso_fr_03_runners_fallback_when_storage_engine_unavailable(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """[AWSO-FR-03] [Tier C - Integration] Runners fall back to legacy environments when the storage engine cannot be loaded."""
        rtc = _rtc_mod()
        vpr = _vpr_mod()
        agy = _agy_mod()
        persona = _persona_mod()
        _, _, slot = _make_root_python_slot(tmp_path, name="fr03_repo")

        monkeypatch.setattr(rtc, "_load_worktree_storage", lambda: None)
        monkeypatch.setattr(vpr, "_load_worktree_storage", lambda: None)
        monkeypatch.setattr(agy, "_load_worktree_storage", lambda: None)

        env_rtc = rtc.kit_env(slot)
        assert env_rtc["D3NEXUS_KIT"] == str(rtc.KIT_ROOT)
        assert env_rtc["PATH"].startswith(f"{rtc.KIT_ROOT / 'bin'}{os.pathsep}")
        assert env_rtc.get("PYTHONPATH") == os.environ.get("PYTHONPATH")

        env_vpr = vpr._build_capability_env(
            ["uv", "run", "pytest"],
            {"A": "1"},
            root=slot,
            python_provider=True,
        )
        assert env_vpr == {"A": "1", "UV_NO_SYNC": "1"}

        real_home = tmp_path / "real_home_fr03"
        _write_json(
            real_home / ".d3nexus" / "agy_profiles.json",
            {
                "schema_version": 1,
                "pool": [],
                "lease_ttl_seconds": 180,
                "heartbeat_seconds": 30,
                "exhausted_recheck_seconds": 600,
                "agy_extra_args": [],
            },
        )
        prompt_file = tmp_path / "prompt_fr03.txt"
        prompt_file.write_text("fallback\n", encoding="utf-8")
        binding = persona.resolve_persona("programmer", slot, real_home=real_home)
        captured: list[dict[str, str]] = []

        def capture_launcher(
            argv: list[str],
            *,
            cwd: Path,
            env: dict[str, str],
            stdin_text: str,
            profile: str | None,
            via_ag_run: bool,
        ) -> tuple[int, str, str]:
            _ = (argv, cwd, stdin_text, profile, via_ag_run)
            captured.append(dict(env))
            return (0, "ok\n", "")

        res = agy.run_on_pool(
            binding,
            "write",
            prompt_file=prompt_file,
            cwd=slot,
            log=tmp_path / "fr03_agy.log",
            owner="fr03-direct",
            real_home=real_home,
            host_profile="p1",
            launcher=capture_launcher,
        )
        assert res.status == "ok"
        assert len(captured) == 1
        assert "UV_PROJECT_ENVIRONMENT" not in captured[0]


def test_awso_hp_06_run_task_checks_slot_first_isolation(tmp_path: Path) -> None:
    """[AWSO-HP-06] Module-level alias matching V1 RED node ID."""
    TestAwsoSubprocessEnvIsolation_Integration().test_awso_hp_06_run_task_checks_slot_first_isolation(
        tmp_path
    )


@pytest.mark.parametrize("runner_kind", ["rtc", "vpr", "agy"])
def test_worktree_storage_loader_paths(
    runner_kind: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise cached, cold-load, missing-file, and SyntaxError loader branches across all three runners."""
    mod = {"rtc": _rtc_mod, "vpr": _vpr_mod, "agy": _agy_mod}[runner_kind]()
    saved_ws = sys.modules.get("_worktree_storage")
    try:
        # 1. Cold load from real kit path
        sys.modules.pop("_worktree_storage", None)
        loaded = mod._load_worktree_storage()
        assert loaded is not None
        assert sys.modules.get("_worktree_storage") is loaded

        # 2. Fast path returning cached sys.modules["_worktree_storage"]
        assert mod._load_worktree_storage() is loaded

        # 3. Missing file -> returns None
        sys.modules.pop("_worktree_storage", None)
        empty_root = tmp_path / f"missing_{runner_kind}"
        empty_root.mkdir()
        if runner_kind in ("rtc", "vpr"):
            monkeypatch.setattr(mod, "KIT_ROOT", empty_root)
        else:
            monkeypatch.setattr(mod, "_SCRIPTS_DIR", empty_root)
        assert mod._load_worktree_storage() is None

        # 4. SyntaxError in engine file -> cleans sys.modules and returns None
        sys.modules.pop("_worktree_storage", None)
        broken_root = tmp_path / f"broken_{runner_kind}"
        target_dir = (
            broken_root / "scripts" if runner_kind in ("rtc", "vpr") else broken_root
        )
        target_dir.mkdir(parents=True)
        (target_dir / "_worktree_storage.py").write_text(
            "def broken(:\n", encoding="utf-8"
        )
        if runner_kind in ("rtc", "vpr"):
            monkeypatch.setattr(mod, "KIT_ROOT", broken_root)
        else:
            monkeypatch.setattr(mod, "_SCRIPTS_DIR", broken_root)
        assert mod._load_worktree_storage() is None
        assert "_worktree_storage" not in sys.modules
    finally:
        if saved_ws is not None:
            sys.modules["_worktree_storage"] = saved_ws
        else:
            sys.modules.pop("_worktree_storage", None)


@pytest.mark.parametrize("runner_kind", ["rtc", "vpr", "agy"])
def test_worktree_storage_loader_concurrent_cold_load_thread_safe(
    runner_kind: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Concurrent cold-loads of each runner's _load_worktree_storage never expose a half-initialized module."""
    mod = {"rtc": _rtc_mod, "vpr": _vpr_mod, "agy": _agy_mod}[runner_kind]()
    saved_ws = sys.modules.get("_worktree_storage")
    thread_count = 4

    def _run_cold_load_round() -> list[tuple[Any, bool]]:
        sys.modules.pop("_worktree_storage", None)
        barrier = threading.Barrier(thread_count)
        results: list[tuple[Any, bool] | None] = [None] * thread_count
        errors: list[BaseException] = []

        def _worker(idx: int) -> None:
            try:
                barrier.wait(timeout=5.0)
                loaded = mod._load_worktree_storage()
                has_api = callable(getattr(loaded, "build_command_python_env", None))
                results[idx] = (loaded, has_api)
            except BaseException as exc:
                errors.append(exc)

        threads = [
            threading.Thread(target=_worker, args=(i,)) for i in range(thread_count)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10.0)
            assert not t.is_alive(), "worker thread timed out during cold-load"

        assert not errors, f"unexpected worker exceptions: {errors!r}"
        resolved: list[tuple[Any, bool]] = []
        for item in results:
            assert item is not None
            resolved.append(item)
        return resolved

    try:
        # 1. Real unpatched concurrent cold-load rounds.
        for _ in range(5):
            round_results = _run_cold_load_round()
            for loaded, has_api in round_results:
                assert loaded is not None
                assert has_api, (
                    f"{runner_kind}._load_worktree_storage returned an uninitialized module"
                )
            assert len({id(loaded) for loaded, _ in round_results}) == 1

        # 2. Deterministic race-window probe: widen exec_module() so unlocked
        #    sibling threads reliably observe sys.modules["_worktree_storage"]
        #    before exec_module() populates it.
        orig_exec = importlib.machinery.SourceFileLoader.exec_module
        exec_calls = 0

        def _slow_exec(
            self: importlib.machinery.SourceFileLoader, module: ModuleType
        ) -> None:
            nonlocal exec_calls
            if module.__name__ == "_worktree_storage":
                exec_calls += 1
                time.sleep(0.02)
            orig_exec(self, module)

        monkeypatch.setattr(
            importlib.machinery.SourceFileLoader, "exec_module", _slow_exec
        )
        probe_results = _run_cold_load_round()
        for loaded, has_api in probe_results:
            assert loaded is not None
            assert has_api, (
                f"{runner_kind}._load_worktree_storage exposed module while still executing"
            )
        assert len({id(loaded) for loaded, _ in probe_results}) == 1
        assert exec_calls == 1
    finally:
        if saved_ws is not None:
            sys.modules["_worktree_storage"] = saved_ws
        else:
            sys.modules.pop("_worktree_storage", None)


@pytest.mark.parametrize(
    ("cmd", "engine_available", "expected"),
    [
        ([], True, False),
        (["uv", "run", "pytest"], True, True),
        (["uv", "--directory", "apps/x", "run", "pytest"], True, True),
        (["uv", "sync"], True, False),
        (["python3", "-m", "pytest"], True, False),
        ([], False, False),
        (["uv", "run", "pytest"], False, True),
        (["/usr/local/bin/uv", "run", "mypy"], False, True),
        (["uv", "--directory", "apps/x", "run", "pytest"], False, False),
        (["uv"], False, False),
    ],
)
def test_is_uv_run_matrix(
    cmd: list[str],
    engine_available: bool,
    expected: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify verify_polyglot_registry._is_uv_run with and without the storage engine."""
    vpr = _vpr_mod()
    if not engine_available:
        monkeypatch.setattr(vpr, "_load_worktree_storage", lambda: None)
    assert vpr._is_uv_run(cmd) is expected


def test_absolute_uv_targets_and_shell_operators_in_runners(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """verify_polyglot_registry and run_task_checks resolve in-worktree absolute uv paths, reject outside/unsafe values, and honour shell operators."""
    vpr = _vpr_mod()
    rtc = _rtc_mod()
    ws = _ws_mod()

    repo = _init_repo(tmp_path / "root_and_sub_runners")
    (repo / ".gitignore").write_text(".venv/\napps/*/.venv/\n", encoding="utf-8")
    (repo / "src").mkdir()
    (repo / "src" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "pyproject.toml").write_text('[project]\nname = "root"\n', encoding="utf-8")
    (repo / "uv.lock").write_text("v = 1\n", encoding="utf-8")
    for sub_name in ("a", "b"):
        sub = repo / "apps" / sub_name
        (sub / "src").mkdir(parents=True)
        (sub / "src" / "__init__.py").write_text("", encoding="utf-8")
        (sub / "pyproject.toml").write_text(
            f'[project]\nname = "app-{sub_name}"\n', encoding="utf-8"
        )
        (sub / "uv.lock").write_text("v = 1\n", encoding="utf-8")
    _write_json(
        repo / ".agents" / "quality" / "python-quality.json",
        {
            "schema_version": 1,
            "bootstrap": [
                ["uv", "sync"],
                ["uv", "--directory", "apps/a", "sync"],
                ["uv", "--directory", "apps/b", "sync"],
            ],
            "capabilities": {
                "test_a": ["uv", "--directory", "apps/a", "run", "pytest"],
                "test_b": ["uv", "--directory", "apps/b", "run", "pytest"],
            },
            "profiles": {"pr": ["test_a", "test_b"]},
        },
    )
    _commit_all(repo)

    epic_wt = _add_worktree(repo, repo / ".worktrees" / "epic", "epic/abs_runners")
    venv_root = _make_fake_venv(epic_wt / ".venv")
    venv_a = _make_fake_venv(epic_wt / "apps" / "a" / ".venv")
    venv_b = _make_fake_venv(epic_wt / "apps" / "b" / ".venv")

    slot = _add_worktree(
        repo, repo / ".worktrees" / "epic-slot-1", "epic/abs_runners-slot-1"
    )
    os.symlink(str(venv_root), slot / ".venv")
    os.symlink(str(venv_a), slot / "apps" / "a" / ".venv")
    os.symlink(str(venv_b), slot / "apps" / "b" / ".venv")

    outside = tmp_path / "outside_other"
    outside.mkdir()
    abs_b = str(slot / "apps" / "b")

    # 1. verify_polyglot_registry._build_capability_env: absolute inside selects apps/b, outside/unsafe -> ambiguous (not root)
    cap_in = vpr._build_capability_env(
        ["uv", "--directory", abs_b, "run", "pytest"],
        {"A": "1"},
        root=slot,
        python_provider=True,
    )
    assert cap_in is not None
    assert Path(cap_in["UV_PROJECT_ENVIRONMENT"]).resolve() == venv_b.resolve()
    assert (
        Path(cap_in["PYTHONPATH"].split(os.pathsep)[0]).resolve()
        == (slot / "apps" / "b" / "src").resolve()
    )

    inherited_root = ws.build_isolated_python_env(
        slot, {"PATH": os.environ.get("PATH", "")}, project_subdir="."
    )
    for bad_cmd in (
        ["uv", "--project", str(outside), "run", "pytest"],
        ["uv", "--directory", "../escape", "run", "pytest"],
    ):
        cap_bad = vpr._build_capability_env(
            bad_cmd,
            inherited_root,
            root=slot,
            python_provider=True,
        )
        assert cap_bad is not None
        assert cap_bad["UV_NO_SYNC"] == "1"
        assert "UV_PROJECT_ENVIRONMENT" not in cap_bad
        assert "D3NEXUS_EDITABLE_REMAP" not in cap_bad

    # 2. run_task_checks.kit_env: absolute inside selects apps/b, outside/unsafe -> ambiguous (not root)
    for key, val in inherited_root.items():
        monkeypatch.setenv(key, val)

    capsys.readouterr()
    kit_in = rtc.kit_env(slot, f"uv --directory {abs_b} run pytest")
    assert capsys.readouterr().err == ""
    assert Path(kit_in["UV_PROJECT_ENVIRONMENT"]).resolve() == venv_b.resolve()
    assert (
        Path(kit_in["PYTHONPATH"].split(os.pathsep)[0]).resolve()
        == (slot / "apps" / "b" / "src").resolve()
    )

    for bad_shell in (
        f"uv --directory {outside} run pytest",
        "uv --directory ../escape run pytest",
    ):
        capsys.readouterr()
        kit_bad = rtc.kit_env(slot, bad_shell)
        assert "python isolation not applied" in capsys.readouterr().err
        assert kit_bad["UV_NO_SYNC"] == "1"
        assert "UV_PROJECT_ENVIRONMENT" not in kit_bad
        assert "D3NEXUS_EDITABLE_REMAP" not in kit_bad

    # 3. run_task_checks.kit_env: background &, pipe |, and subshell ( ... ) cd do not select apps/a
    for op_shell in (
        "cd apps/a & uv run pytest",
        "cd apps/a | uv run pytest",
        "(cd apps/a); uv run pytest",
    ):
        capsys.readouterr()
        kit_op = rtc.kit_env(slot, op_shell)
        assert capsys.readouterr().err == ""
        assert Path(kit_op["UV_PROJECT_ENVIRONMENT"]).resolve() == venv_root.resolve()
        assert (
            Path(kit_op["PYTHONPATH"].split(os.pathsep)[0]).resolve()
            == (slot / "src").resolve()
        )
