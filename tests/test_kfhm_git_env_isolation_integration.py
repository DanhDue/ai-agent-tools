"""Integration tests for global test Git-env isolation and checkout window-title invariance.

Covers BDD scenarios:
- KFHM-HP-06: Pytest session conftest strips ambient GIT_* variables without disabling direct sync_window_title unit tests
- KFHM-EC-06: Token-throttling compact acceptance check passes --no-sync-title and preserves .vscode/settings.json SHA-256 invariance
- KFHM-AR-03: Subprocess pytest and test_lifecycle_runner._init_git_repo under hostile GIT_DIR and GIT_WORK_TREE never mutate sentinel .git/config
- KFHM-FR-03: Session-scoped conftest Git-env cleanup allows explicit in-test monkeypatch.setenv(GIT_DIR) overrides and restores original environment on teardown
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
EXPECTED_AMBIENT_GIT_VARS: tuple[str, ...] = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
    "GIT_PREFIX",
)


def _isolated_git_env(fake_home: Path) -> dict[str, str]:
    """Return a clean environment for setting up isolated temporary git repositories."""
    env = {k: v for k, v in os.environ.items() if k not in EXPECTED_AMBIENT_GIT_VARS}
    env["HOME"] = str(fake_home)
    env["REAL_HOME"] = str(fake_home)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env.pop("D3NEXUS_NO_SYNC_TITLE", None)
    return env


def _run_clean_git(
    repo_dir: Path, fake_home: Path, *args: str
) -> subprocess.CompletedProcess[str]:
    """Run git against repo_dir with ambient GIT_* pointers stripped."""
    proc = subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        env=_isolated_git_env(fake_home),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, (
        f"git {' '.join(args)} failed in {repo_dir}: {proc.stderr or proc.stdout}"
    )
    return proc


def test_kfhm_hp_06_conftest_strips_ambient_git_vars_and_preserves_sync_window_title(
    tmp_path: Path,
) -> None:
    """[KFHM-HP-06] Pytest session conftest strips ambient GIT_* variables without disabling direct sync_window_title unit tests."""
    if os.environ.get("_KFHM_HP_06_CHILD") == "1":
        for var in EXPECTED_AMBIENT_GIT_VARS:
            assert var not in os.environ, (
                f"Expected tests/conftest.py to strip {var!r}, still present: {os.environ.get(var)!r}"
            )
        assert "D3NEXUS_NO_SYNC_TITLE" not in os.environ, (
            "tests/conftest.py must not set D3NEXUS_NO_SYNC_TITLE globally"
        )
        if str(SCRIPTS_DIR) not in sys.path:
            sys.path.insert(0, str(SCRIPTS_DIR))
        import resume_context  # noqa: PLC0415

        probe_repo = Path(os.environ["_KFHM_HP_06_REPO"])
        resume_context.sync_window_title(probe_repo, epic_slug="title_probe")
        settings_file = probe_repo / ".vscode" / "settings.json"
        assert settings_file.is_file(), (
            f"Expected sync_window_title to create {settings_file}"
        )
        payload = json.loads(settings_file.read_text(encoding="utf-8"))
        assert isinstance(payload.get("window.title"), str) and payload["window.title"]
        return

    fake_home = tmp_path / "home"
    fake_home.mkdir(parents=True, exist_ok=True)
    temp_repo = tmp_path / "title_probe_repo"
    temp_repo.mkdir(parents=True, exist_ok=True)
    _run_clean_git(temp_repo, fake_home, "init", "-q", "-b", "main")
    assert not (temp_repo / ".vscode" / "settings.json").exists()

    child_env = _isolated_git_env(fake_home)
    for idx, var in enumerate(EXPECTED_AMBIENT_GIT_VARS):
        child_env[var] = str(tmp_path / f"hostile_{idx}_{var.lower()}")
    child_env["_KFHM_HP_06_CHILD"] = "1"
    child_env["_KFHM_HP_06_REPO"] = str(temp_repo)

    rel_test = Path(__file__).resolve().relative_to(REPO_ROOT).as_posix()
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "--tb=short",
            f"{rel_test}::test_kfhm_hp_06_conftest_strips_ambient_git_vars_and_preserves_sync_window_title",
        ],
        cwd=REPO_ROOT,
        env=child_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, (
        f"Child pytest session failed (exit {proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
    )

    settings_file = temp_repo / ".vscode" / "settings.json"
    assert settings_file.is_file(), (
        f"Expected {settings_file} to be written by sync_window_title"
    )
    payload = json.loads(settings_file.read_text(encoding="utf-8"))
    assert isinstance(payload.get("window.title"), str) and payload["window.title"]


def test_kfhm_ec_06_token_throttling_compact_preserves_vscode_settings_sha256() -> None:
    """[KFHM-EC-06] Token-throttling compact acceptance check passes --no-sync-title and preserves .vscode/settings.json SHA-256 invariance."""
    acceptance_path = REPO_ROOT / "tests" / "test_token_throttling_acceptance.py"
    acceptance_text = acceptance_path.read_text(encoding="utf-8")
    assert "--no-sync-title" in acceptance_text, (
        "Expected --no-sync-title in tests/test_token_throttling_acceptance.py"
    )
    assert "D3NEXUS_NO_SYNC_TITLE" in acceptance_text, (
        "Expected D3NEXUS_NO_SYNC_TITLE in tests/test_token_throttling_acceptance.py"
    )

    settings_path = REPO_ROOT / ".vscode" / "settings.json"
    assert settings_path.is_file(), (
        f"Expected checkout settings file at {settings_path}"
    )
    before_digest = hashlib.sha256(settings_path.read_bytes()).hexdigest()

    child_env = os.environ.copy()
    child_env.pop("D3NEXUS_NO_SYNC_TITLE", None)
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "tests/test_token_throttling_acceptance.py::test_tto_fr_04_quantitative_byte_caps_and_fail_loud",
        ],
        cwd=REPO_ROOT,
        env=child_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, (
        f"Expected acceptance test exit 0, got {proc.returncode}:\n{proc.stdout}\n{proc.stderr}"
    )

    after_digest = hashlib.sha256(settings_path.read_bytes()).hexdigest()
    assert after_digest == before_digest, (
        f".vscode/settings.json SHA-256 changed: before={before_digest}, after={after_digest}"
    )


def test_kfhm_ar_03_hostile_git_env_never_mutates_sentinel_git_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[KFHM-AR-03] Subprocess pytest and test_lifecycle_runner._init_git_repo under hostile GIT_DIR and GIT_WORK_TREE never mutate sentinel .git/config."""
    if os.environ.get("_KFHM_AR_03_CHILD") == "1":
        pytest_child_repo = Path(os.environ["_KFHM_AR_03_REPO"])
        pytest_child_repo.mkdir(parents=True, exist_ok=True)
        for cmd in (
            ["git", "init", "-q", "-b", "main"],
            ["git", "config", "user.name", "Pytest Child Override"],
            ["git", "config", "user.email", "child@example.com"],
        ):
            res = subprocess.run(
                cmd,
                cwd=pytest_child_repo,
                capture_output=True,
                text=True,
                check=False,
            )
            assert res.returncode == 0, f"{cmd} failed: {res.stderr or res.stdout}"
        child_cfg = (pytest_child_repo / ".git" / "config").read_text(encoding="utf-8")
        assert "Pytest Child Override" in child_cfg
        return

    fake_home = tmp_path / "home"
    fake_home.mkdir(parents=True, exist_ok=True)
    sentinel_repo = tmp_path / "sentinel_repo"
    sentinel_repo.mkdir(parents=True, exist_ok=True)
    _run_clean_git(sentinel_repo, fake_home, "init", "-q", "-b", "main")
    _run_clean_git(sentinel_repo, fake_home, "config", "user.name", "Sentinel Owner")
    _run_clean_git(
        sentinel_repo, fake_home, "config", "user.email", "sentinel@example.com"
    )

    sentinel_config = sentinel_repo / ".git" / "config"
    b0 = sentinel_config.read_bytes()
    assert (
        _run_clean_git(
            sentinel_repo, fake_home, "config", "--get", "user.name"
        ).stdout.strip()
        == "Sentinel Owner"
    )

    hostile_env = _isolated_git_env(fake_home)
    hostile_env["GIT_DIR"] = str(sentinel_repo / ".git")
    hostile_env["GIT_WORK_TREE"] = str(sentinel_repo)

    # 1. Child pytest subprocess relying on tests/conftest.py auto-discovery
    pytest_child_dir = tmp_path / "pytest_child"
    pytest_env = {
        **hostile_env,
        "_KFHM_AR_03_CHILD": "1",
        "_KFHM_AR_03_REPO": str(pytest_child_dir),
    }
    rel_test = Path(__file__).resolve().relative_to(REPO_ROOT).as_posix()
    pytest_proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "--tb=short",
            f"{rel_test}::test_kfhm_ar_03_hostile_git_env_never_mutates_sentinel_git_config",
        ],
        cwd=REPO_ROOT,
        env=pytest_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert pytest_proc.returncode == 0, (
        f"Child pytest failed (exit {pytest_proc.returncode}):\n"
        f"{pytest_proc.stdout}\n{pytest_proc.stderr}"
    )
    assert sentinel_config.read_bytes() == b0, (
        "Child pytest process mutated sentinel .git/config under hostile GIT_DIR/GIT_WORK_TREE"
    )

    # 2. Direct Python helper subprocess invoking tests.test_lifecycle_runner._init_git_repo
    direct_child_dir = tmp_path / "child"
    direct_code = (
        "from pathlib import Path; "
        "import tests.test_lifecycle_runner as m; "
        f"d = Path({str(direct_child_dir)!r}); "
        "d.mkdir(parents=True, exist_ok=True); "
        "m._init_git_repo(d)"
    )
    direct_proc = subprocess.run(
        [sys.executable, "-c", direct_code],
        cwd=REPO_ROOT,
        env=hostile_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert direct_proc.returncode == 0, (
        f"Direct _init_git_repo subprocess failed (exit {direct_proc.returncode}):\n"
        f"{direct_proc.stdout}\n{direct_proc.stderr}"
    )
    assert sentinel_config.read_bytes() == b0, (
        "Direct _init_git_repo mutated sentinel .git/config under hostile GIT_DIR/GIT_WORK_TREE"
    )
    assert (
        _run_clean_git(
            sentinel_repo, fake_home, "config", "--get", "user.name"
        ).stdout.strip()
        == "Sentinel Owner"
    )
    assert (
        _run_clean_git(
            direct_child_dir, fake_home, "config", "--get", "user.name"
        ).stdout.strip()
        == "Test Architect"
    )

    # 3. Direct in-process verification of _clean_git_env() helper contract
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    lifecycle_test_mod = importlib.import_module("tests.test_lifecycle_runner")

    for idx, var in enumerate(EXPECTED_AMBIENT_GIT_VARS):
        monkeypatch.setenv(var, str(tmp_path / f"inproc_{idx}"))
    cleaned = lifecycle_test_mod._clean_git_env()
    for var in EXPECTED_AMBIENT_GIT_VARS:
        assert var not in cleaned
    assert cleaned["GIT_CONFIG_GLOBAL"] == "/dev/null"


def test_kfhm_fr_03_conftest_allows_monkeypatch_override_and_restores_env_on_teardown(
    tmp_path: Path,
) -> None:
    """[KFHM-FR-03] Session-scoped conftest Git-env cleanup allows explicit in-test monkeypatch.setenv(GIT_DIR) overrides and restores original environment on teardown."""
    custom_git_dir = str(tmp_path / "custom_git_dir")
    probe_file = tmp_path / "test_kfhm_fr03_probe.py"
    probe_file.write_text(
        "import os\n"
        "import pytest\n\n"
        f"CUSTOM_GIT_DIR = {custom_git_dir!r}\n\n"
        "def test_one_allows_explicit_monkeypatch_git_dir(monkeypatch: pytest.MonkeyPatch) -> None:\n"
        '    assert "GIT_NAMESPACE" not in os.environ\n'
        '    assert "GIT_DIR" not in os.environ\n'
        '    monkeypatch.setenv("GIT_DIR", CUSTOM_GIT_DIR)\n'
        '    assert os.environ["GIT_DIR"] == CUSTOM_GIT_DIR\n\n'
        "def test_two_observes_clean_git_dir_after_test_one() -> None:\n"
        '    assert "GIT_DIR" not in os.environ\n'
        '    assert "GIT_NAMESPACE" not in os.environ\n'
        '    os.environ["GIT_PREFIX"] = "unrestored_session_leak"\n',
        encoding="utf-8",
    )

    runner_script = (
        "import os, sys, pytest\n"
        f"sys.path.insert(0, {str(REPO_ROOT)!r})\n"
        'assert os.environ.get("GIT_NAMESPACE") == "outer_ns"\n'
        'assert "GIT_DIR" not in os.environ\n'
        'assert "GIT_PREFIX" not in os.environ\n'
        f'rc = pytest.main(["-q", "--tb=short", "-p", "tests.conftest", {str(probe_file)!r}])\n'
        'assert rc == 0, f"Child pytest.main exited {rc}"\n'
        'assert os.environ.get("GIT_NAMESPACE") == "outer_ns", (\n'
        "    f\"Expected teardown to restore GIT_NAMESPACE=outer_ns, got {os.environ.get('GIT_NAMESPACE')!r}\"\n"
        ")\n"
        'assert "GIT_DIR" not in os.environ, "Expected GIT_DIR absent after teardown"\n'
        'assert "GIT_PREFIX" not in os.environ, "Expected stray GIT_PREFIX removed on teardown"\n'
    )

    fake_home = tmp_path / "home"
    fake_home.mkdir(parents=True, exist_ok=True)
    child_env = _isolated_git_env(fake_home)
    child_env["GIT_NAMESPACE"] = "outer_ns"

    proc = subprocess.run(
        [sys.executable, "-c", runner_script],
        cwd=REPO_ROOT,
        env=child_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, (
        f"Child pytest teardown probe failed (exit {proc.returncode}):\n"
        f"{proc.stdout}\n{proc.stderr}"
    )
