"""Session-scoped pytest fixtures for hermetic test environment isolation."""

from __future__ import annotations

from collections.abc import Iterator
import os
from pathlib import Path
import sys
import uuid

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent

_AGY_QUOTA_SIBLING_MODULES: tuple[str, ...] = (
    "agy_profile_pool",
    "_process_safety",
    "d3nexus_refresh_session",
)

FULL_SUITE_SPAWNING_TESTS: tuple[str, ...] = (
    "tests/test_ohk_docs_and_acceptance.py",
    "tests/test_token_throttling_acceptance.py",
)

_FULL_SUITE_SPAWNING_ITEMS: dict[str, frozenset[str]] = {
    "tests/test_ohk_docs_and_acceptance.py": frozenset(
        {
            "test_ohk_ar_03_verify_sh_passes",
            "test_ohk_ar_03_integration",
        }
    ),
    "tests/test_token_throttling_acceptance.py": frozenset(
        {
            "test_tto_ec_06_verify_suite_registration",
            "test_tto_ec_06_integration",
            "test_full_verify_sh_passes",
        }
    ),
}

_AMBIENT_GIT_VARS: tuple[str, ...] = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
    "GIT_PREFIX",
)


def pytest_configure(config: pytest.Config) -> None:
    """Register project-wide custom pytest markers."""
    config.addinivalue_line(
        "markers",
        "spawns_full_suite: acceptance test that spawns a full scripts/verify.sh run when VERIFY_SH_ACTIVE != 1",
    )


def _item_repo_rel_path(item: pytest.Item) -> str | None:
    """Return a collected item's POSIX path relative to repository root."""
    raw_path = getattr(item, "path", None)
    if raw_path is None:
        return None
    try:
        return Path(raw_path).resolve().relative_to(_REPO_ROOT).as_posix()
    except ValueError:
        return None


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    """Auto-tag full-suite-spawning acceptance tests so -m 'not spawns_full_suite' skips them."""
    del config
    marker = pytest.mark.spawns_full_suite
    for item in items:
        rel_path = _item_repo_rel_path(item)
        if rel_path not in FULL_SUITE_SPAWNING_TESTS:
            continue
        base_name = item.name.split("[", 1)[0]
        target_names = _FULL_SUITE_SPAWNING_ITEMS.get(rel_path, frozenset())
        if (
            base_name in target_names
            or "verify_sh" in base_name
            or "verify_suite" in base_name
        ):
            if item.get_closest_marker("spawns_full_suite") is None:
                item.add_marker(marker)


@pytest.fixture(scope="session", autouse=True)
def _strip_ambient_git_env() -> Iterator[None]:
    """Strip ambient Git repo-pointer variables for the pytest session and restore on teardown."""
    saved = {k: os.environ[k] for k in _AMBIENT_GIT_VARS if k in os.environ}
    for key in _AMBIENT_GIT_VARS:
        os.environ.pop(key, None)
    try:
        yield
    finally:
        for key in _AMBIENT_GIT_VARS:
            os.environ.pop(key, None)
        os.environ.update(saved)


@pytest.fixture(autouse=True)
def _aeh_host_state_isolation(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Give every test a fixture keychain password and host address, and its own quota state, lock and worker folders, so none touches the state of the host."""
    monkeypatch.setenv("AGY_KEYCHAIN_PASS", "fixture-keychain-secret")
    monkeypatch.setenv("AGY_HOST_EMAIL", "owner@example.com")
    state_dir = tmp_path_factory.getbasetemp() / "quota_state" / uuid.uuid4().hex
    monkeypatch.setenv("D3NEXUS_QUOTA_STATE_DIR", str(state_dir))
    host_state = tmp_path_factory.getbasetemp() / "host_state" / uuid.uuid4().hex
    monkeypatch.setenv("D3NEXUS_LOCK_DIR", str(host_state / "locks"))
    monkeypatch.setenv("D3NEXUS_WORKER_DIR", str(host_state / "workers"))
    monkeypatch.setenv("D3NEXUS_AGY_POOL_HOME", str(host_state / "pool_home"))


@pytest.fixture(autouse=True)
def _host_keychain_guard(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[None]:
    """Put the stand-in for `security` first on `PATH` and fail the test that called it.

    The log is opened before the test and read through that descriptor, because some tests replace
    the file functions of Python and a path-based read would see their stand-ins.
    """
    log = tmp_path_factory.getbasetemp() / f"host_guard_{uuid.uuid4().hex}.log"
    descriptor = os.open(log, os.O_CREAT | os.O_RDONLY, 0o600)
    monkeypatch.setenv("D3NEXUS_HOST_GUARD_LOG", str(log))
    guard_dir = Path(__file__).resolve().parent / "host_guard"
    monkeypatch.setenv(
        "PATH", os.pathsep.join([str(guard_dir), os.environ.get("PATH", "")])
    )
    try:
        yield
        lines = os.pread(descriptor, 200, 0).decode("utf-8", "replace").splitlines()
        if lines:
            pytest.fail(f"the test called the keychain tool of the host: {lines[0]}")
    finally:
        os.close(descriptor)


@pytest.fixture(autouse=True)
def _restore_agy_quota_sibling_modules() -> Iterator[None]:
    """Put back the helper modules `agy_quota._load_sibling_module` registers over the ones already in `sys.modules`.

    A test that reaches it leaves a fresh `agy_profile_pool` behind, so a later test that imported
    the module at collection time and patches it no longer patches the module production code calls.
    """
    saved = {n: sys.modules[n] for n in _AGY_QUOTA_SIBLING_MODULES if n in sys.modules}
    yield
    sys.modules.update(saved)
