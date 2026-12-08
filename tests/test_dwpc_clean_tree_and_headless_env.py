"""Integration tests for Task 02: clean-tree worktree bootstrap, headless pager env, and Gate 4 restore.

Covers BDD Scenarios:
- DWPC-HP-03: bootstrap_worktree.sh skips redundant pub bootstrap on seeded .dart_tool,
  creates .worktrees/<hub> bridge symlink, and exits with clean git status
- DWPC-EC-03: Headless dispatch and toolchain environments pin non-interactive pagers
  and FLUTTER_SUPPRESS_ANALYTICS while honoring caller overrides
- DWPC-ST-01: verify_polyglot_registry restores IDE title noise before provider
  capabilities and Gate 4 receipt certification
- DWPC-AR-02: agy_dispatch headless launch environment passes non-interactive pager
  vars through subprocess execution
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "dev-implementation"
    / "resources"
    / "scripts"
    / "bootstrap_worktree.sh"
)
WORKTREE_STORAGE_SCRIPT = REPO_ROOT / "scripts" / "_worktree_storage.py"
AGY_DISPATCH_SCRIPT = REPO_ROOT / "scripts" / "agy_dispatch.py"
PERSONA_CONFIG_SCRIPT = REPO_ROOT / "scripts" / "persona_config.py"
VERIFY_POLYGLOT_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "quality_check"
    / "resources"
    / "scripts"
    / "verify_polyglot_registry.py"
)
WORKER_RULES_DOC = (
    REPO_ROOT
    / "skills"
    / "dev-implementation"
    / "references"
    / "worker-execution-rules.md"
)

PAGER_KEYS: tuple[str, ...] = (
    "PAGER",
    "GIT_PAGER",
    "NEXTEST_PAGER",
    "MANPAGER",
    "SYSTEMD_PAGER",
)


def _load_module(
    name: str, path: Path, *, extra_sys_path: Path | None = None
) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Failed to load module spec: {path}")
    mod = importlib.util.module_from_spec(spec)
    inserted = False
    if extra_sys_path is not None and str(extra_sys_path) not in sys.path:
        sys.path.insert(0, str(extra_sys_path))
        inserted = True
    try:
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    except Exception:
        sys.modules.pop(name, None)
        raise
    finally:
        if inserted and str(extra_sys_path) in sys.path:
            sys.path.remove(str(extra_sys_path))
    return mod


def _ws_mod() -> ModuleType:
    return _load_module("_worktree_storage", WORKTREE_STORAGE_SCRIPT)


def _dispatch_mod() -> ModuleType:
    return _load_module("agy_dispatch", AGY_DISPATCH_SCRIPT)


def _persona_mod() -> ModuleType:
    return _load_module("persona_config", PERSONA_CONFIG_SCRIPT)


def _vpr_mod() -> ModuleType:
    qc_scripts = str(VERIFY_POLYGLOT_SCRIPT.parent)
    if qc_scripts not in sys.path:
        sys.path.insert(0, qc_scripts)
    return _load_module("verify_polyglot_registry", VERIFY_POLYGLOT_SCRIPT)


def _git_env(base_home: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["HOME"] = str(base_home)
    env["REAL_HOME"] = str(base_home)
    env["D3NEXUS_WARM_BASE"] = "0"
    env["D3NEXUS_CACHE_ROOT"] = str(base_home / "cache")
    return env


def _git(repo: Path, *args: str, env: dict[str, str]) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout


def _init_git_repo(repo: Path, env: dict[str, str], *, branch: str = "develop") -> None:
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "init", "-q", "-b", branch, str(repo)],
        env=env,
        check=True,
    )
    _git(repo, "config", "user.email", "dwpc-test@example.invalid", env=env)
    _git(repo, "config", "user.name", "DWPC Test", env=env)


def _commit_all(repo: Path, message: str, env: dict[str, str]) -> str:
    _git(repo, "add", "-A", env=env)
    _git(repo, "commit", "-q", "-m", message, env=env)
    return _git(repo, "rev-parse", "HEAD", env=env).strip()


def _write_executable(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _setup_satellite_flutter_repo(
    tmp_path: Path,
    *,
    melos_yaml: str | None = None,
    dirty_parent_settings: bool = True,
) -> tuple[Path, Path, Path, dict[str, str]]:
    """Build a hermetic satellite Flutter repo + hub sibling + linked epic worktree."""
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    env = _git_env(home)

    workspace = tmp_path / "workspace"
    hub_contracts = workspace / "D3Nexus" / "shared-contracts" / "nexus"
    hub_contracts.mkdir(parents=True, exist_ok=True)
    (hub_contracts / "api_contract.md").write_text("# API Contract\n", encoding="utf-8")

    repo = workspace / "nexus"
    _init_git_repo(repo, env, branch="develop")
    (repo / ".gitignore").write_text(
        ".dart_tool/\nsecureFiles/\n.worktrees/\n",
        encoding="utf-8",
    )
    (repo / "pubspec.yaml").write_text("name: nexus\n", encoding="utf-8")
    (repo / "pubspec.lock").write_text("# lock v1\n", encoding="utf-8")
    (repo / ".fvmrc").write_text('{"flutter": "3.24.0"}\n', encoding="utf-8")
    if melos_yaml is not None:
        (repo / "melos.yaml").write_text(melos_yaml, encoding="utf-8")
    (repo / ".vscode").mkdir(parents=True, exist_ok=True)
    (repo / ".vscode" / "settings.json").write_text(
        json.dumps({"editor.tabSize": 2}, indent=2) + "\n",
        encoding="utf-8",
    )
    os.symlink("../D3Nexus/shared-contracts/nexus", repo / "shared-contracts")
    _write_executable(
        repo
        / ".agents"
        / "skills"
        / "copy_secure_configurations"
        / "resources"
        / "scripts"
        / "copy_secure_files.sh",
        "#!/usr/bin/env sh\n"
        'if [ ! -f "secureFiles/env.json" ]; then\n'
        '  echo "⚠️ Missing secureFiles/env.json"\n'
        "  exit 0\n"
        "fi\n"
        'echo "Copied secureFiles cleanly"\n',
    )
    _commit_all(repo, "Initial Flutter satellite repo", env)

    # Untracked gitignored warm caches & secureFiles in primary checkout
    (repo / "secureFiles").mkdir(parents=True, exist_ok=True)
    (repo / "secureFiles" / "env.json").write_text('{"env": "dev"}\n', encoding="utf-8")
    (repo / ".dart_tool").mkdir(parents=True, exist_ok=True)
    (repo / ".dart_tool" / "package_config.json").write_text(
        json.dumps({"configVersion": 2, "packages": []}) + "\n",
        encoding="utf-8",
    )
    (repo / ".dart_tool" / "native_assets.yaml").write_text(
        f"path: {repo.resolve()}/.dart_tool/lib/libsqlite3.dylib\n",
        encoding="utf-8",
    )

    if dirty_parent_settings:
        (repo / ".vscode" / "settings.json").write_text(
            json.dumps(
                {"editor.tabSize": 2, "window.title": "DIRTY_PARENT_TITLE"},
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    wt = repo / ".worktrees" / "epic_dart"
    _git(repo, "worktree", "add", "-q", "-b", "epic/dart", str(wt), env=env)
    return workspace, repo, wt, env


def _install_spy_fvm(tmp_path: Path, *, exit_code: int = 99) -> tuple[Path, Path]:
    spy_bin = tmp_path / "spy_bin"
    spy_log = tmp_path / "spy_fvm.log"
    _write_executable(
        spy_bin / "fvm",
        "#!/usr/bin/env bash\n"
        f'printf "%s\\n" "$*" >> "{spy_log}"\n'
        'echo "SPY_FVM_INVOKED: $*" >&2\n'
        f"exit {exit_code}\n",
    )
    return spy_bin, spy_log


class TestDwpcCleanTreeAndHeadlessEnv_Integration:
    """Tier C integration suite covering DWPC-HP-03, DWPC-EC-03, DWPC-ST-01, and DWPC-AR-02."""

    def test_dwpc_hp_03_bootstrap_worktree_skips_seeded_pub_creates_hub_bridge_and_exits_clean(
        self,
        tmp_path: Path,
    ) -> None:
        """[DWPC-HP-03] bootstrap_worktree.sh skips pub bootstrap on seeded .dart_tool, creates hub bridge, and exits clean."""
        _workspace, repo, wt, base_env = _setup_satellite_flutter_repo(tmp_path)
        spy_bin, spy_log = _install_spy_fvm(tmp_path, exit_code=99)

        # Also introduce benign IDE window.title noise in worktree before bootstrap to prove exit restoration
        (wt / ".vscode" / "settings.json").write_text(
            json.dumps(
                {
                    "editor.tabSize": 2,
                    "window.title": "PRE_EXISTING_IDE_NOISE",
                    "workbench.colorCustomizations": {
                        "titleBar.activeBackground": "#123456"
                    },
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

        env = dict(base_env)
        env["PATH"] = f"{spy_bin}:{env.get('PATH', '')}"
        assert not (repo / ".worktrees" / "D3Nexus").exists()

        proc = subprocess.run(
            ["bash", str(BOOTSTRAP_SCRIPT), str(wt)],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

        assert proc.returncode == 0, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
        assert (
            "Verified CoW-seeded .dart_tool (skipped pub/melos bootstrap)."
            in proc.stdout
        )
        assert not spy_log.exists(), (
            f"Spy fvm should not have been called: {spy_log.read_text()}"
        )

        bridge = repo / ".worktrees" / "D3Nexus"
        assert bridge.is_symlink()
        assert os.readlink(bridge) == "../../D3Nexus"
        contract = wt / "shared-contracts" / "api_contract.md"
        assert contract.is_file()
        assert contract.read_text(encoding="utf-8") == "# API Contract\n"

        status = _git(wt, "status", "--porcelain", env=base_env)
        assert status == "", f"Expected clean git status, got:\n{status}"
        restored_settings = json.loads(
            (wt / ".vscode" / "settings.json").read_text(encoding="utf-8")
        )
        assert restored_settings == {"editor.tabSize": 2}

    @pytest.mark.parametrize(
        ("melos_yaml", "should_skip"),
        [
            (
                "name: nexus\npackages:\n  - packages/**\ncommand:\n  bootstrap:\n    usePubspecOverrides: true\n  clean:\n    hooks:\n      post: echo clean\n",
                True,
            ),
            (
                "name: nexus\npackages:\n  - packages/**\ncommand:\n  bootstrap:\n    # hooks:\n    usePubspecOverrides: true\n",
                True,
            ),
            (
                "name: nexus\npackages:\n  - packages/**\ncommand:\n  bootstrap:\n    hooks:\n      post: melos run codegen\n",
                False,
            ),
            (
                "name: nexus\npackages:\n  - packages/**\nscripts:\n  postbootstrap: dart run build_runner build\n",
                False,
            ),
        ],
    )
    def test_dwpc_hp_03_melos_bootstrap_hooks_control_skip(
        self, tmp_path: Path, melos_yaml: str, should_skip: bool
    ) -> None:
        """[DWPC-HP-03] melos.yaml bootstrap hooks keep melos bootstrap active while hookless configs skip."""
        _workspace, _repo, wt, base_env = _setup_satellite_flutter_repo(
            tmp_path, melos_yaml=melos_yaml
        )
        spy_bin, spy_log = _install_spy_fvm(
            tmp_path, exit_code=0 if not should_skip else 99
        )
        env = dict(base_env)
        env["PATH"] = f"{spy_bin}:{env.get('PATH', '')}"

        proc = subprocess.run(
            ["bash", str(BOOTSTRAP_SCRIPT), str(wt)],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

        assert proc.returncode == 0, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
        if should_skip:
            assert (
                "Verified CoW-seeded .dart_tool (skipped pub/melos bootstrap)."
                in proc.stdout
            )
            assert not spy_log.exists()
        else:
            assert (
                "Verified CoW-seeded .dart_tool (skipped pub/melos bootstrap)."
                not in proc.stdout
            )
            assert spy_log.is_file()
            assert "dart run melos bootstrap" in spy_log.read_text(encoding="utf-8")

    def test_dwpc_hp_03_bootstrap_shell_fallback_creates_hub_bridge_without_storage_engine(
        self,
        tmp_path: Path,
    ) -> None:
        """[DWPC-HP-03] Shell fallback creates .worktrees/<hub> -> ../../<hub> when _worktree_storage.py is absent."""
        isolated_kit = tmp_path / "isolated_kit"
        copied_bootstrap = (
            isolated_kit
            / "skills"
            / "dev-implementation"
            / "resources"
            / "scripts"
            / "bootstrap_worktree.sh"
        )
        copied_bootstrap.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(BOOTSTRAP_SCRIPT, copied_bootstrap)
        copied_bootstrap.chmod(copied_bootstrap.stat().st_mode | stat.S_IXUSR)
        assert not (isolated_kit / "scripts" / "_worktree_storage.py").exists()

        home = tmp_path / "home"
        home.mkdir(parents=True, exist_ok=True)
        env = _git_env(home)

        workspace = tmp_path / "workspace"
        hub_dir = workspace / "D3Nexus" / "shared-contracts" / "pyapp"
        hub_dir.mkdir(parents=True, exist_ok=True)
        (hub_dir / "api_contract.md").write_text("# Contract\n", encoding="utf-8")

        repo = workspace / "pyapp"
        _init_git_repo(repo, env, branch="develop")
        (repo / ".gitignore").write_text(".worktrees/\n", encoding="utf-8")
        (repo / "pyproject.toml").write_text(
            '[project]\nname = "pyapp"\n', encoding="utf-8"
        )
        (repo / ".agents" / "quality").mkdir(parents=True, exist_ok=True)
        (repo / ".agents" / "quality" / "python-quality.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "bootstrap": [[sys.executable, "-c", "print('PY_OK')"]],
                    "capabilities": {},
                    "profiles": {"pr": [], "epic": []},
                }
            )
            + "\n",
            encoding="utf-8",
        )
        (repo / ".vscode").mkdir(parents=True, exist_ok=True)
        (repo / ".vscode" / "settings.json").write_text(
            '{"editor.tabSize": 4}\n', encoding="utf-8"
        )
        os.symlink("../D3Nexus/shared-contracts/pyapp", repo / "shared-contracts")
        os.symlink("../GhostHub/contracts", repo / "missing-hub")
        _commit_all(repo, "Initial python satellite repo", env)

        wt = repo / ".worktrees" / "epic_py"
        _git(repo, "worktree", "add", "-q", "-b", "epic/py", str(wt), env=env)

        proc = subprocess.run(
            ["bash", str(copied_bootstrap), str(wt)],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

        assert proc.returncode == 0, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
        bridge = repo / ".worktrees" / "D3Nexus"
        assert bridge.is_symlink()
        assert os.readlink(bridge) == "../../D3Nexus"
        assert not (repo / ".worktrees" / "GhostHub").exists()
        assert (wt / "shared-contracts" / "api_contract.md").read_text(
            encoding="utf-8"
        ) == "# Contract\n"
        assert _git(wt, "status", "--porcelain", env=env) == ""

    def test_dwpc_hp_03_bootstrap_non_mobile_exit_restores_ide_title_noise(
        self,
        tmp_path: Path,
    ) -> None:
        """[DWPC-HP-03] Non-mobile bootstrap exit path restores benign IDE title noise before exiting."""
        home = tmp_path / "home"
        home.mkdir(parents=True, exist_ok=True)
        env = _git_env(home)

        repo = tmp_path / "pyrepo"
        _init_git_repo(repo, env, branch="develop")
        (repo / ".gitignore").write_text(".worktrees/\n", encoding="utf-8")
        (repo / "pyproject.toml").write_text(
            '[project]\nname = "pyrepo"\n', encoding="utf-8"
        )
        (repo / ".agents" / "quality").mkdir(parents=True, exist_ok=True)
        (repo / ".agents" / "quality" / "python-quality.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "bootstrap": [[sys.executable, "-c", "print('PY_OK')"]],
                    "capabilities": {},
                    "profiles": {"pr": [], "epic": []},
                }
            )
            + "\n",
            encoding="utf-8",
        )
        (repo / ".vscode").mkdir(parents=True, exist_ok=True)
        (repo / ".vscode" / "settings.json").write_text(
            json.dumps({"editor.tabSize": 4}, indent=2) + "\n",
            encoding="utf-8",
        )
        _commit_all(repo, "Initial python repo", env)

        wt = repo / ".worktrees" / "epic_py_clean"
        _git(repo, "worktree", "add", "-q", "-b", "epic/py_clean", str(wt), env=env)
        (wt / ".vscode" / "settings.json").write_text(
            json.dumps({"editor.tabSize": 4, "window.title": "DIRTY_PY_WT"}, indent=2)
            + "\n",
            encoding="utf-8",
        )

        proc = subprocess.run(
            ["bash", str(BOOTSTRAP_SCRIPT), str(wt)],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

        assert proc.returncode == 0, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
        assert _git(wt, "status", "--porcelain", env=env) == ""
        assert json.loads(
            (wt / ".vscode" / "settings.json").read_text(encoding="utf-8")
        ) == {"editor.tabSize": 4}

    def test_dwpc_ec_03_headless_env_pins_pagers_and_flutter_analytics_with_overrides(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[DWPC-EC-03] Toolchain and dispatch envs pin non-interactive pagers and Flutter analytics while honoring overrides."""
        ws = _ws_mod()
        dispatch = _dispatch_mod()

        fake_home = tmp_path / "home"
        fake_home.mkdir(parents=True, exist_ok=True)
        clean_base = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": str(fake_home),
            "REAL_HOME": str(fake_home),
        }

        # 1. Default behavior across all three builders (plus fallback when _worktree_storage is unavailable)
        flutter_env = ws.build_flutter_cache_env(clean_base)
        toolchain_env = ws.build_toolchain_env(clean_base, cwd=tmp_path)
        dispatch_env = dispatch._isolate_launch_env(tmp_path, dict(clean_base))

        for label, built in (
            ("build_flutter_cache_env", flutter_env),
            ("build_toolchain_env", toolchain_env),
            ("agy_dispatch._isolate_launch_env", dispatch_env),
        ):
            for key in PAGER_KEYS:
                assert built.get(key) == "cat", f"{label} missing default {key}=cat"
            assert built.get("FLUTTER_SUPPRESS_ANALYTICS") == "true", (
                f"{label} missing FLUTTER_SUPPRESS_ANALYTICS=true"
            )

        # Blank values are treated as unset and populated
        blank_base = {**clean_base, "PAGER": "   ", "FLUTTER_SUPPRESS_ANALYTICS": ""}
        blank_built = dispatch._isolate_launch_env(tmp_path, blank_base)
        assert blank_built["PAGER"] == "cat"
        assert blank_built["FLUTTER_SUPPRESS_ANALYTICS"] == "true"

        # Explicit caller overrides are preserved verbatim
        override_base = {
            **clean_base,
            "PAGER": "less -R",
            "FLUTTER_SUPPRESS_ANALYTICS": "false",
        }
        for label, built in (
            ("build_flutter_cache_env", ws.build_flutter_cache_env(override_base)),
            (
                "build_toolchain_env",
                ws.build_toolchain_env(override_base, cwd=tmp_path),
            ),
            (
                "agy_dispatch._isolate_launch_env",
                dispatch._isolate_launch_env(tmp_path, dict(override_base)),
            ),
        ):
            assert built["PAGER"] == "less -R", f"{label} overwrote PAGER"
            assert built["FLUTTER_SUPPRESS_ANALYTICS"] == "false", (
                f"{label} overwrote FLUTTER_SUPPRESS_ANALYTICS"
            )
            assert built["NEXTEST_PAGER"] == "cat", f"{label} missed NEXTEST_PAGER"

        # Fallback when _worktree_storage cannot be imported still enforces _HEADLESS_CLI_ENV_DEFAULTS
        monkeypatch.setattr(dispatch, "_load_worktree_storage", lambda: None)
        fallback_env = dispatch._isolate_launch_env(tmp_path, dict(clean_base))
        for key in PAGER_KEYS:
            assert fallback_env.get(key) == "cat"
        assert fallback_env.get("FLUTTER_SUPPRESS_ANALYTICS") == "true"

        # Opt-out via D3NEXUS_PAGER_GUARD=0 suppresses pager defaults without breaking overrides
        opt_out = dispatch._isolate_launch_env(
            tmp_path, {**clean_base, "D3NEXUS_PAGER_GUARD": "0"}
        )
        for key in PAGER_KEYS:
            assert key not in opt_out

        # worker-execution-rules.md documents headless cargo nextest --no-pager / PAGER=cat
        rules_text = WORKER_RULES_DOC.read_text(encoding="utf-8")
        assert "--no-pager" in rules_text
        assert "PAGER=cat" in rules_text
        assert "cargo nextest list" in rules_text
        assert "show-config" in rules_text

    def test_dwpc_st_01_verify_polyglot_registry_restores_ide_title_before_providers_and_receipts(
        self,
        tmp_path: Path,
    ) -> None:
        """[DWPC-ST-01] verify_polyglot_registry restores IDE title noise before provider execution and Gate 4 receipts."""
        vpr = _vpr_mod()

        home = tmp_path / "home"
        home.mkdir(parents=True, exist_ok=True)
        env = _git_env(home)
        repo = tmp_path / "repo"
        _init_git_repo(repo, env, branch="develop")

        # Gitignore build/quality/ and .devtool/logs/ only so build/logs/run.log stays untracked during provider execution
        (repo / ".gitignore").write_text(
            "build/quality/\n.devtool/logs/\n", encoding="utf-8"
        )
        (repo / ".vscode").mkdir(parents=True, exist_ok=True)
        (repo / ".vscode" / "settings.json").write_text(
            json.dumps({"editor.tabSize": 2}, indent=2) + "\n",
            encoding="utf-8",
        )
        (repo / "scripts").mkdir(parents=True, exist_ok=True)
        (repo / "scripts" / "check_contract_diff.py").write_text(
            "import subprocess, sys\n"
            "proc = subprocess.run(\n"
            "    ['git', 'status', '--porcelain', '--', '.vscode/settings.json'],\n"
            "    capture_output=True, text=True, check=True,\n"
            ")\n"
            "if proc.stdout.strip():\n"
            "    sys.stderr.write(f'DIRTY_SETTINGS: {proc.stdout}')\n"
            "    sys.exit(2)\n"
            "print('CLEAN_SETTINGS_OK')\n",
            encoding="utf-8",
        )
        registry_data: dict[str, Any] = {
            "schema_version": 1,
            "providers": [
                {
                    "id": "python-quality",
                    "skill": "d3nexus:python-quality-check",
                    "required": True,
                    "profiles": ["pr", "epic", "release", "scheduled"],
                }
            ],
        }
        quality_dir = repo / ".agents" / "quality"
        quality_dir.mkdir(parents=True, exist_ok=True)
        (quality_dir / "check_quality.json").write_text(
            json.dumps(registry_data, indent=2) + "\n",
            encoding="utf-8",
        )
        (quality_dir / "python-quality.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "capabilities": {
                        "lint": [sys.executable, "scripts/check_contract_diff.py"],
                        "test": [sys.executable, "scripts/check_contract_diff.py"],
                        "architecture": [
                            sys.executable,
                            "scripts/check_contract_diff.py",
                        ],
                        "contract_diff": [
                            sys.executable,
                            "scripts/check_contract_diff.py",
                        ],
                    },
                    "profiles": {
                        "pr": ["lint", "test", "contract_diff"],
                        "epic": ["lint", "test", "architecture", "contract_diff"],
                        "release": ["lint", "test", "architecture", "contract_diff"],
                        "scheduled": ["lint", "test", "architecture", "contract_diff"],
                    },
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        _commit_all(repo, "Baseline with provider and tracked settings.json", env)
        _git(repo, "checkout", "-q", "-b", "epic/st01", env=env)
        (repo / "src").mkdir(parents=True, exist_ok=True)
        (repo / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
        head_sha = _commit_all(repo, "Feature change on epic branch", env)

        # Dirty .vscode/settings.json with unstaged window.title AND create untracked build/logs/run.log
        def _dirty_window_title(title: str) -> None:
            (repo / ".vscode" / "settings.json").write_text(
                json.dumps(
                    {
                        "editor.tabSize": 2,
                        "window.title": title,
                        "workbench.colorCustomizations": {
                            "titleBar.activeBackground": "#1a2b3c",
                            "statusBar.foreground": "#ffffff",
                        },
                    },
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )

        _dirty_window_title("GATE4_EXEC_NOISE")
        untracked_log = repo / "build" / "logs" / "run.log"
        untracked_log.parent.mkdir(parents=True, exist_ok=True)
        untracked_log.write_text("log line\n", encoding="utf-8")

        # 1. verify_polyglot_execution restores .vscode/settings.json before running contract_diff
        exec_res = vpr.verify_polyglot_execution(
            registry_data=registry_data,
            requested_profile="epic",
            repository_sha=head_sha,
            repo_root=repo,
            base_ref="develop",
            execute=True,
        )
        assert exec_res["status"] == "PASS", exec_res
        assert exec_res["aggregated"]["status"] == "PASS", exec_res
        assert (
            _git(repo, "status", "--porcelain", "--", ".vscode/settings.json", env=env)
            == ""
        )
        assert untracked_log.is_file()

        # Clean non-exempt untracked log and place an exempt .devtool/state/run.log alongside second IDE mutation
        untracked_log.unlink()
        exempt_state_log = repo / ".devtool" / "state" / "run.log"
        exempt_state_log.parent.mkdir(parents=True, exist_ok=True)
        exempt_state_log.write_text("state\n", encoding="utf-8")
        _dirty_window_title("GATE4_MARK_NOISE")

        # 2. mark_gate4_complete_on_receipt restores .vscode/settings.json and certifies PASS
        marked = vpr.mark_gate4_complete_on_receipt(repo, base_ref="develop")
        assert marked["status"] == "PASS", marked
        assert marked["gate4_complete"] is True
        assert (
            _git(repo, "status", "--porcelain", "--", ".vscode/settings.json", env=env)
            == ""
        )

        # 3. Metadata-only commit + second window.title mutation -> rebind restores and certifies PASS
        ledger = repo / ".devtool" / "GATE_LEDGER.md"
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_text("# Gate Ledger\n- Gate 4 PASS\n", encoding="utf-8")
        _git(repo, "add", ".devtool/GATE_LEDGER.md", env=env)
        _git(repo, "commit", "-q", "-m", "Metadata-only ledger update", env=env)
        _dirty_window_title("GATE4_REBIND_NOISE")

        rebound = vpr.rebind_gate4_receipt_if_code_unchanged(
            repo, profile="epic", base_ref="develop"
        )
        assert rebound["status"] == "PASS", rebound
        assert rebound["rebound"] is True
        assert rebound["gate4_complete"] is True
        assert (
            _git(repo, "status", "--porcelain", "--", ".vscode/settings.json", env=env)
            == ""
        )

        # 4. Substantive edit to .vscode/settings.json is NOT restored and fails closed
        (repo / ".vscode" / "settings.json").write_text(
            json.dumps({"editor.tabSize": 4}, indent=2) + "\n",
            encoding="utf-8",
        )
        bad_mark = vpr.mark_gate4_complete_on_receipt(repo, base_ref="develop")
        assert bad_mark["status"] == "FAIL"
        assert "dirty_working_tree" in bad_mark["reason"]

    def test_dwpc_ar_02_agy_dispatch_single_attempt_passes_headless_pager_env_to_subprocess(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[DWPC-AR-02] agy_dispatch single-attempt and direct subprocess launches propagate headless pager env vars."""
        dispatch = _dispatch_mod()
        persona = _persona_mod()

        real_home = tmp_path / "real_home"
        (real_home / "antigravity_homes" / "p1").mkdir(parents=True, exist_ok=True)
        env = _git_env(real_home)

        repo = tmp_path / "repo"
        _init_git_repo(repo, env, branch="develop")
        (repo / "README.md").write_text("hello\n", encoding="utf-8")
        _commit_all(repo, "Initial commit", env)
        wt = repo / ".worktrees" / "epic_dispatch"
        _git(repo, "worktree", "add", "-q", "-b", "epic/dispatch", str(wt), env=env)

        # Mock executable `agy` dumping its live process environment to a JSON artifact
        mock_bin = tmp_path / "mock_bin"
        env_dump_pooled = tmp_path / "captured_env_pooled.json"
        env_dump_direct = tmp_path / "captured_env_direct.json"
        _write_executable(
            mock_bin / "agy",
            f"#!{sys.executable}\n"
            "import json, os, sys\n"
            "out_path = os.environ['DWPC_ENV_DUMP_PATH']\n"
            "with open(out_path, 'w', encoding='utf-8') as fh:\n"
            "    json.dump(dict(os.environ), fh)\n"
            "print('MOCK_AGY_OK')\n",
        )

        for key in (
            "D3NEXUS_HEADLESS",
            "D3NEXUS_PAGER_GUARD",
            "FLUTTER_SUPPRESS_ANALYTICS",
            *PAGER_KEYS,
        ):
            monkeypatch.delenv(key, raising=False)
        monkeypatch.setenv("PATH", f"{mock_bin}:{os.environ.get('PATH', '')}")
        monkeypatch.setenv("HOME", str(real_home))
        monkeypatch.setenv("REAL_HOME", str(real_home))
        monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")

        # 1. Pooled single-attempt dispatch (_run_single_attempt with real subprocess Popen)
        outcome, rc, _pf_ok = dispatch._run_single_attempt(
            profile="p1",
            via_ag_run=False,
            owner_id="dwpc-ar-02-owner",
            attempt_num=1,
            agy_args=["--mode", "auto"],
            prompt_text="run task\n",
            cwd_path=wt,
            log_path=tmp_path / "pooled.log",
            resolved_real_home=real_home,
            extra_env={"DWPC_ENV_DUMP_PATH": str(env_dump_pooled)},
            heartbeat_seconds=60.0,
            preflight_passed=True,
            preflight=None,
            launcher=None,
            now=None,
        )
        assert rc == 0
        assert outcome is not None and outcome.status == "ok"
        captured_pooled = json.loads(env_dump_pooled.read_text(encoding="utf-8"))
        assert captured_pooled.get("D3NEXUS_HEADLESS") == "1"
        for key in PAGER_KEYS:
            assert captured_pooled.get(key) == "cat", f"pooled missing {key}=cat"
        assert captured_pooled.get("FLUTTER_SUPPRESS_ANALYTICS") == "true"

        # 2. Direct non-pool dispatch (_dispatch_direct_non_pool with real subprocess Popen)
        prompt_file = tmp_path / "prompt.txt"
        prompt_file.write_text("run direct\n", encoding="utf-8")
        binding = persona.resolve_persona("programmer", wt, real_home=real_home)
        direct_res = dispatch.run_on_pool(
            binding,
            "write",
            prompt_file=prompt_file,
            cwd=wt,
            log=tmp_path / "direct.log",
            owner="dwpc-ar-02-direct",
            real_home=real_home,
            extra_env={"DWPC_ENV_DUMP_PATH": str(env_dump_direct)},
            host_profile=None,
            launcher=None,
        )
        assert direct_res.status == "ok", direct_res
        captured_direct = json.loads(env_dump_direct.read_text(encoding="utf-8"))
        assert captured_direct.get("D3NEXUS_HEADLESS") == "1"
        for key in PAGER_KEYS:
            assert captured_direct.get(key) == "cat", f"direct missing {key}=cat"
        assert captured_direct.get("FLUTTER_SUPPRESS_ANALYTICS") == "true"


def test_dwpc_hp_03_bootstrap_worktree_skips_seeded_pub_creates_hub_bridge_and_exits_clean(
    tmp_path: Path,
) -> None:
    """[DWPC-HP-03] V1 entrypoint delegating to TestDwpcCleanTreeAndHeadlessEnv_Integration."""
    TestDwpcCleanTreeAndHeadlessEnv_Integration().test_dwpc_hp_03_bootstrap_worktree_skips_seeded_pub_creates_hub_bridge_and_exits_clean(
        tmp_path
    )
