"""Integration tests for the single keychain password source and the nine unlock call sites.

Covers BDD scenarios:
- AEH-HP-01
- AEH-EC-01
- AEH-ST-01
- AEH-AR-01
- AEH-FR-01
"""

from __future__ import annotations

from collections.abc import Callable
import importlib
import importlib.util
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
AUDIT_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "audit-account-block"
    / "resources"
    / "scripts"
    / "audit_account_block.py"
)
SECRET = "fixture-pass"
PASS_FILE_REL = Path(".d3nexus") / "keychain_pass"
PROFILE = "prof_a"


@pytest.fixture(autouse=True)
def aeh_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point REAL_HOME and HOME at a temporary folder, leave the password unset, clear warnings."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("AGY_KEYCHAIN_PASS", raising=False)
    monkeypatch.syspath_prepend(str(SCRIPTS_DIR))
    try:
        keychain_secret = importlib.import_module("keychain_secret")
    except ModuleNotFoundError:
        # The test body reports the missing module as a failure of that test.
        return home
    keychain_secret._reset_warnings()
    return home


def _write_pass_file(home: Path, text: str, mode: int) -> Path:
    path = home / PASS_FILE_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path


def _record_commands(
    monkeypatch: pytest.MonkeyPatch,
    failing: tuple[str, str] | None = None,
) -> list[list[str]]:
    """Replace subprocess.run by a recorder; the command whose first two words are `failing` exits 1."""
    recorded: list[list[str]] = []

    def fake_run(
        cmd: list[str], *args: Any, **kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        del args, kwargs
        recorded.append(list(cmd))
        code = 1 if failing is not None and tuple(cmd[:2]) == failing else 0
        return subprocess.CompletedProcess(cmd, code, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    return recorded


def _load_audit_module(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    spec = importlib.util.spec_from_file_location("audit_account_block", AUDIT_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "audit_account_block", module)
    spec.loader.exec_module(module)
    return module


def test_aeh_hp_01_password_file_feeds_one_unlock_call(
    aeh_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[AEH-HP-01] the password is read from the private file and passed to one unlock call."""
    import keychain_secret

    _write_pass_file(aeh_home, SECRET + "\n", 0o600)
    keychain = aeh_home / "p.keychain-db"
    recorded = _record_commands(monkeypatch)

    assert keychain_secret.read_keychain_pass() == SECRET
    assert keychain_secret.unlock_profile_keychain(keychain) is True

    assert recorded == [["security", "unlock-keychain", "-p", SECRET, str(keychain)]]
    assert keychain_secret.keychain_pass_path().is_relative_to(aeh_home)


def test_aeh_ec_01_open_link_or_foreign_password_file_is_ignored(
    aeh_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[AEH-EC-01] a password file that is too open, a link or owned by another user is ignored once."""
    import keychain_secret

    pass_file = aeh_home / PASS_FILE_REL
    real_target = aeh_home / "real_file"
    real_target.write_text(SECRET + "\n", encoding="utf-8")
    real_target.chmod(0o600)
    other_uid = os.getuid() + 1

    def make_open_file(scoped: pytest.MonkeyPatch) -> None:
        del scoped
        _write_pass_file(aeh_home, SECRET + "\n", 0o640)

    def make_link(scoped: pytest.MonkeyPatch) -> None:
        del scoped
        pass_file.parent.mkdir(parents=True, exist_ok=True)
        pass_file.symlink_to(real_target)

    def make_foreign_file(scoped: pytest.MonkeyPatch) -> None:
        _write_pass_file(aeh_home, SECRET + "\n", 0o600)
        scoped.setattr(os, "getuid", lambda: other_uid)

    states: list[tuple[Callable[[pytest.MonkeyPatch], None], str]] = [
        (make_open_file, "readable by group or others"),
        (make_link, "not a regular file"),
        (make_foreign_file, "not owned by the current user"),
    ]
    for make_state, reason in states:
        keychain_secret._reset_warnings()
        pass_file.unlink(missing_ok=True)
        capsys.readouterr()
        with monkeypatch.context() as scoped:
            make_state(scoped)
            assert keychain_secret.read_keychain_pass() == ""
            assert keychain_secret.read_keychain_pass() == ""
        lines = capsys.readouterr().err.splitlines()
        assert len(lines) == 1, lines
        assert lines[0].startswith("warning: ignoring ")
        assert lines[0].endswith(reason)


def test_aeh_st_01_variable_wins_empty_variable_falls_back_to_file(
    aeh_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[AEH-ST-01] the variable wins over the file, an empty variable falls back, no source gives ''."""
    import keychain_secret

    pass_file = _write_pass_file(aeh_home, "file-pass\n", 0o600)

    monkeypatch.setenv("AGY_KEYCHAIN_PASS", "env-pass")
    first = keychain_secret.read_keychain_pass()
    monkeypatch.setenv("AGY_KEYCHAIN_PASS", "")
    second = keychain_secret.read_keychain_pass()
    pass_file.unlink()
    third = keychain_secret.read_keychain_pass()

    monkeypatch.delenv("REAL_HOME")
    monkeypatch.setenv("HOME", str(aeh_home))
    path = keychain_secret.keychain_pass_path()

    assert (first, second, third) == ("env-pass", "file-pass", "")
    assert capsys.readouterr().err == ""
    assert path == aeh_home / ".d3nexus" / "keychain_pass"


def test_aeh_ar_01_no_script_holds_the_constant_and_unlocks_go_through_helper() -> None:
    """[AEH-AR-01] no script holds the password constant and every unlock goes through the helper."""
    scripts = [
        REPO_ROOT / "scripts" / "agy_quota.py",
        REPO_ROOT
        / "skills"
        / "refresh-session"
        / "resources"
        / "scripts"
        / "refresh_session.py",
        AUDIT_SCRIPT,
        REPO_ROOT / "scripts" / "remediate_profiles.py",
    ]
    document = (
        REPO_ROOT
        / "skills"
        / "audit-account-block"
        / "references"
        / "profile-isolation-and-remediation.md"
    )
    constant = "KC" + "_PASS"
    for script in scripts:
        text = script.read_text(encoding="utf-8")
        assert constant not in text, script
        assert "unlock_profile_keychain(" in text, script
        assert '"unlock-keychain"' not in text, script
        assert "'unlock-keychain'" not in text, script
    doc_text = document.read_text(encoding="utf-8")
    assert constant not in doc_text
    assert "AGY_KEYCHAIN_PASS" in doc_text
    assert ".d3nexus/keychain_pass" in doc_text


@pytest.mark.parametrize(
    ("configured", "failing", "expected_error"),
    [
        pytest.param(False, None, "keychain password not configured", id="unset"),
        pytest.param(
            True,
            ("security", "unlock-keychain"),
            "keychain unlock failed",
            id="refused",
        ),
    ],
)
def test_aeh_fr_01_locked_keychain_is_not_read_and_not_handed_to_agy(
    configured: bool,
    failing: tuple[str, str] | None,
    expected_error: str,
    aeh_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[AEH-FR-01] a keychain that stays locked is not read and its profile is not handed to the agy CLI."""
    import agy_quota
    import keychain_secret
    import model_discovery

    profile_dir = aeh_home / "antigravity_homes" / PROFILE
    keychain = profile_dir / "Library" / "Keychains" / f"{PROFILE}.keychain-db"
    keychain.parent.mkdir(parents=True)
    keychain.write_bytes(b"fixture keychain")
    monkeypatch.setattr(agy_quota, "REAL_HOME", str(aeh_home))
    monkeypatch.setattr(agy_quota, "wait_for_launch_lock", lambda *a, **k: None)
    monkeypatch.setattr(agy_quota, "check_profile_appeal_status", lambda *a, **k: None)
    if configured:
        monkeypatch.setenv("AGY_KEYCHAIN_PASS", SECRET)
    keychain_secret._reset_warnings()
    recorded = _record_commands(monkeypatch, failing=failing)
    auditor = _load_audit_module(monkeypatch)

    record = agy_quota.read_antigravity_oauth_record(PROFILE)
    quota = agy_quota.fetch_quota_for_profile(PROFILE)
    email = auditor._resolve_profile_primary_email(str(profile_dir), PROFILE)
    with pytest.raises(RuntimeError) as scan_error:
        model_discovery._default_agy_scanner(PROFILE, real_home=aeh_home)

    assert record == {}
    assert email is None
    assert quota["success"] is False
    assert quota["status"] == "AUTH NEEDED"
    assert quota["error"] == expected_error
    assert expected_error in str(scan_error.value)
    for cmd in recorded:
        assert not ("find-generic-password" in cmd and ("-w" in cmd or "-g" in cmd)), (
            cmd
        )
        assert cmd[0] != agy_quota.AGY_BIN, cmd
    warnings = [
        line
        for line in capsys.readouterr().err.splitlines()
        if line.startswith("warning: keychain password not configured")
    ]
    if configured:
        assert warnings == []
    else:
        assert len(warnings) == 1
        assert not any("unlock-keychain" in cmd for cmd in recorded)


def test_password_fifo_is_refused_without_blocking(aeh_home: Path) -> None:
    """A FIFO at the password path is refused as not a regular file and the read does not wait for a writer."""
    pass_file = aeh_home / PASS_FILE_REL
    pass_file.parent.mkdir(parents=True, exist_ok=True)
    os.mkfifo(pass_file, 0o600)
    code = (
        "import keychain_secret, sys; "
        "sys.exit(0 if keychain_secret.read_keychain_pass() == '' else 3)"
    )

    try:
        result = subprocess.run(
            [sys.executable, "-c", code],
            env=dict(os.environ, PYTHONPATH=str(SCRIPTS_DIR)),
            capture_output=True,
            text=True,
            timeout=10,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("read_keychain_pass blocked on a FIFO")

    assert result.returncode == 0, result.stderr
    assert result.stderr.splitlines() == [
        f"warning: ignoring {pass_file}: not a regular file"
    ]


def test_quota_server_reload_watches_the_keychain_helper() -> None:
    """The quota server fingerprint covers the keychain helper, so a change to it reloads a running server."""
    import agy_quota

    watched = {path.resolve() for path in agy_quota._WATCHED_SIBLING_PATHS}

    assert (SCRIPTS_DIR / "keychain_secret.py").resolve() in watched


REFRESH_SCRIPTS_DIR = REPO_ROOT / "skills" / "refresh-session" / "resources" / "scripts"
LOCKED_KEYCHAIN_CASES = [
    pytest.param(False, None, "keychain password not configured", id="unset"),
    pytest.param(
        True, ("security", "unlock-keychain"), "keychain unlock failed", id="refused"
    ),
]


def _make_profile_keychain(home: Path) -> Path:
    """Create the profile folder with a regular keychain file; return the profile folder."""
    profile_dir = home / "antigravity_homes" / PROFILE
    keychain = profile_dir / "Library" / "Keychains" / f"{PROFILE}.keychain-db"
    keychain.parent.mkdir(parents=True)
    keychain.write_bytes(b"fixture keychain")
    return profile_dir


def _configure_locked_case(
    monkeypatch: pytest.MonkeyPatch,
    configured: bool,
    failing: tuple[str, str] | None,
) -> list[list[str]]:
    """Set the password variable as the case needs and record every command."""
    import keychain_secret

    if configured:
        monkeypatch.setenv("AGY_KEYCHAIN_PASS", SECRET)
    keychain_secret._reset_warnings()
    return _record_commands(monkeypatch, failing=failing)


def _assert_no_unlock_when_unset(configured: bool, recorded: list[list[str]]) -> None:
    if not configured:
        assert not any("unlock-keychain" in cmd for cmd in recorded)


@pytest.mark.parametrize(
    ("configured", "failing", "expected_error"), LOCKED_KEYCHAIN_CASES
)
def test_locked_keychain_stops_probe_blocked_profile_before_agy(
    configured: bool,
    failing: tuple[str, str] | None,
    expected_error: str,
    aeh_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A locked keychain ends the blocked-profile probe before the agy CLI is started."""
    import agy_quota

    _make_profile_keychain(aeh_home)
    monkeypatch.setattr(agy_quota, "REAL_HOME", str(aeh_home))
    monkeypatch.setattr(agy_quota, "LAST_BLOCKED_PROBE", {})
    monkeypatch.setattr(agy_quota, "wait_for_launch_lock", lambda *a, **k: None)
    monkeypatch.setattr(agy_quota.time, "sleep", lambda *a, **k: None)
    recorded = _configure_locked_case(monkeypatch, configured, failing)

    result = agy_quota.probe_blocked_profile(PROFILE)

    assert result["status"] == "AUTH NEEDED"
    assert result["is_auth_needed"] is True
    assert result["error"] == expected_error
    assert not any(cmd[0] == agy_quota.AGY_BIN for cmd in recorded)
    _assert_no_unlock_when_unset(configured, recorded)


@pytest.mark.parametrize(
    ("configured", "failing", "expected_error"), LOCKED_KEYCHAIN_CASES
)
def test_locked_keychain_stops_execute_ping_profile_before_agy(
    configured: bool,
    failing: tuple[str, str] | None,
    expected_error: str,
    aeh_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A locked keychain ends the ping before model discovery or any agy prompt."""
    import agy_quota

    _make_profile_keychain(aeh_home)
    reset = (
        agy_quota.datetime.datetime.now(agy_quota.datetime.timezone.utc)
        + agy_quota.datetime.timedelta(hours=5)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    bucket = {"window": "5h", "remaining_fraction": 1.0, "reset_time": reset}
    live_quota = {
        "success": True,
        "tier": "PRO",
        "groups": [
            {"name": "Gemini Models", "buckets": [dict(bucket)]},
            {"name": "Claude and GPT models", "buckets": [dict(bucket)]},
        ],
    }
    monkeypatch.setattr(agy_quota, "REAL_HOME", str(aeh_home))
    monkeypatch.setattr(agy_quota, "check_profile_appeal_status", lambda *a, **k: None)
    monkeypatch.setattr(agy_quota, "wait_for_launch_lock", lambda *a, **k: None)
    monkeypatch.setattr(agy_quota, "_peek_cached_profile", lambda *a, **k: None)
    monkeypatch.setattr(
        agy_quota, "fetch_quota_for_profile", lambda *a, **k: live_quota
    )
    recorded = _configure_locked_case(monkeypatch, configured, failing)

    result = agy_quota.execute_ping_profile(PROFILE)

    assert result["status"] == "AUTH NEEDED"
    assert result["error"] == expected_error
    assert not any(cmd[0] == agy_quota.AGY_BIN for cmd in recorded)
    _assert_no_unlock_when_unset(configured, recorded)


@pytest.mark.parametrize(
    ("configured", "failing", "expected_error"), LOCKED_KEYCHAIN_CASES
)
def test_locked_keychain_skips_refresh_session_ping(
    configured: bool,
    failing: tuple[str, str] | None,
    expected_error: str,
    aeh_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A locked keychain makes the refresh-session ping skip the profile before it looks for agy."""
    monkeypatch.syspath_prepend(str(REFRESH_SCRIPTS_DIR))
    refresh_session = importlib.import_module("refresh_session")
    _make_profile_keychain(aeh_home)
    monkeypatch.setattr(refresh_session, "REAL_HOME", str(aeh_home))
    recorded = _configure_locked_case(monkeypatch, configured, failing)

    result = refresh_session.ping_profile(PROFILE)

    assert result["status"] == "SKIPPED"
    assert result["error"] == expected_error
    assert not any(os.path.basename(cmd[0]) == "agy" for cmd in recorded)
    _assert_no_unlock_when_unset(configured, recorded)


@pytest.mark.parametrize(
    ("configured", "failing", "expected_error"), LOCKED_KEYCHAIN_CASES
)
def test_locked_keychain_skips_remediate_secret_read(
    configured: bool,
    failing: tuple[str, str] | None,
    expected_error: str,
    aeh_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A locked keychain makes the remediation skip the secret lookup of its identity check."""
    del expected_error
    remediate_profiles = importlib.import_module("remediate_profiles")
    profile_dir = _make_profile_keychain(aeh_home)
    vscdb = profile_dir / "data" / "User" / "globalStorage" / "state.vscdb"
    vscdb.parent.mkdir(parents=True)
    connection = sqlite3.connect(vscdb)
    connection.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value TEXT)")
    connection.commit()
    connection.close()
    monkeypatch.setattr(
        remediate_profiles, "HOMES_DIR", str(aeh_home / "antigravity_homes")
    )
    monkeypatch.setattr(
        remediate_profiles, "terminate_profile_processes", lambda *a, **k: ([], False)
    )
    recorded = _configure_locked_case(monkeypatch, configured, failing)

    remediate_profiles.remediate()

    assert not any(
        "find-generic-password" in cmd and "-g" in cmd for cmd in recorded
    ), recorded
    _assert_no_unlock_when_unset(configured, recorded)
