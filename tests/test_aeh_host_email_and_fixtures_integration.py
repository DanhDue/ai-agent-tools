"""Integration tests for the host owner's address and the address fixtures in tracked files.

Covers BDD scenarios:
- AEH-HP-04
- AEH-EC-04
- AEH-ST-04
- AEH-AR-04
- AEH-FR-04
"""

from __future__ import annotations

import base64
import importlib
import importlib.util
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from types import ModuleType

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
HOST_FILE_REL = Path(".d3nexus") / "host_email"
PROFILE = "prof_a"
OWNER = "owner@example.com"
RESERVED_DOMAINS = frozenset({"example.com", "example.net", "example.org"})
RESERVED_SUFFIXES = (
    ".example",
    ".internal",
    ".invalid",
    ".local",
    ".localhost",
    ".test",
)
PUBLIC_TOKENS = frozenset(
    {"abc123@o1.ingest.sentry.io", "n@pytest.mark.skip", "n@router.post"}
)
TOKEN_RE = re.compile(
    r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})"
)


@pytest.fixture(autouse=True)
def aeh_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point REAL_HOME and HOME at a temporary folder, leave the host address unset, clear notices."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("AGY_HOST_EMAIL", raising=False)
    monkeypatch.syspath_prepend(str(SCRIPTS_DIR))
    keychain_secret = importlib.import_module("keychain_secret")
    keychain_secret._reset_warnings()
    return home


def _load_audit_module(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """Load the audit script and forget the host address messages of earlier tests."""
    spec = importlib.util.spec_from_file_location("audit_account_block", AUDIT_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "audit_account_block", module)
    spec.loader.exec_module(module)
    module._reset_host_email_notice()
    return module


def _write_host_file(home: Path, text: str) -> Path:
    path = home / HOST_FILE_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _token_row(text: str) -> str:
    """A token row value whose decoded text is `text`."""
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def _is_reserved(domain: str) -> bool:
    lowered = domain.lower()
    return lowered in RESERVED_DOMAINS or lowered.endswith(RESERVED_SUFFIXES)


def _tracked_files(*, vietnamese: bool) -> list[Path]:
    """Tracked regular text files; the Vietnamese mirrors when `vietnamese`, the others if not."""
    out = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=REPO_ROOT,
        capture_output=True,
        check=True,
    ).stdout.decode("utf-8", errors="replace")
    names = [name for name in out.split("\0") if name]
    return [
        REPO_ROOT / name
        for name in names
        if name.endswith(".vi.md") == vietnamese
        and (REPO_ROOT / name).is_file()
        and not (REPO_ROOT / name).is_symlink()
    ]


def _foreign_tokens(path: Path) -> list[tuple[int, str]]:
    """Line number and token of each address in `path` that is neither reserved nor public."""
    try:
        text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return []
    found: list[tuple[int, str]] = []
    for number, line in enumerate(text.split("\n"), 1):
        for match in TOKEN_RE.finditer(line):
            token = match.group(0)
            if token.lower() not in PUBLIC_TOKENS and not _is_reserved(match.group(1)):
                found.append((number, token))
    return found


def test_aeh_hp_04_host_address_from_variable_or_private_file(
    aeh_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[AEH-HP-04] the host owner's address comes from the variable or from the private file."""
    audit = _load_audit_module(monkeypatch)
    row = _token_row(f"session {OWNER} active")

    monkeypatch.setenv("AGY_HOST_EMAIL", "Owner@Example.com")
    assert audit.host_email() == OWNER
    assert audit._classify_oauth_token_row(row, PROFILE)["host_email_bleed"] is True

    monkeypatch.delenv("AGY_HOST_EMAIL")
    _write_host_file(aeh_home, f"{OWNER}\n")
    assert audit.host_email() == OWNER
    assert audit._classify_oauth_token_row(row, PROFILE)["host_email_bleed"] is True


def test_aeh_ec_04_no_account_domain_in_tracked_files() -> None:
    """[AEH-EC-04] every address in a tracked file is on a reserved domain; the fallback stays composed."""
    findings = [
        f"{path.relative_to(REPO_ROOT)}:{number}"
        for path in _tracked_files(vietnamese=False)
        for number, _token in _foreign_tokens(path)
    ]
    assert not findings, "address outside the reserved domains at: " + ", ".join(
        findings
    )

    quota_script = (SCRIPTS_DIR / "agy_quota.py").read_text(encoding="utf-8")
    assert quota_script.count("}" + "@gmail.com") == 2


def test_aeh_st_04_host_address_not_configured(
    aeh_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[AEH-ST-04] without a host address the bleed check is off and says so once."""
    audit = _load_audit_module(monkeypatch)
    row = _token_row(f"session {OWNER} active")

    assert audit.host_email() == ""
    info = audit._classify_oauth_token_row(row, PROFILE)
    assert info["host_email_bleed"] is False
    user = "user@example.com"
    assert audit._evaluate_identity_state(user, user, False, info) == (True, False)

    first = audit.host_email_notice()
    assert first.startswith("host_email_bleed: not configured")
    assert str(aeh_home / HOST_FILE_REL) in first
    assert audit.host_email_notice() == ""


def test_aeh_ar_04_no_account_domain_in_vietnamese_documents() -> None:
    """[AEH-AR-04] the documents in Vietnamese hold no address on an account domain, counted only."""
    count = sum(len(_foreign_tokens(path)) for path in _tracked_files(vietnamese=True))
    assert count == 0, f"{count} addresses outside the reserved domains"


def test_aeh_fr_04_host_address_without_at_sign_is_ignored(
    aeh_home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """[AEH-FR-04] a host address without an at sign is ignored with one warning."""
    audit = _load_audit_module(monkeypatch)

    monkeypatch.setenv("AGY_HOST_EMAIL", "owner-at-example")
    capsys.readouterr()
    assert [audit.host_email(), audit.host_email()] == ["", ""]
    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 1
    assert lines[0].startswith("warning: ignoring host address")
    assert lines[0].endswith("not an address")

    monkeypatch.delenv("AGY_HOST_EMAIL")
    audit._reset_host_email_notice()
    _write_host_file(aeh_home, "not an address\n")
    assert [audit.host_email(), audit.host_email()] == ["", ""]
    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 1
    assert lines[0].startswith("warning: ignoring host address")
    assert lines[0].endswith("not an address")


def _make_state_db(profile_dir: Path, login_name: str) -> Path:
    """A fresh state database of the profile whose stored login name is `login_name`."""
    db_path = profile_dir / "data" / "User" / "globalStorage" / "state.vscdb"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_path.unlink(missing_ok=True)
    value = json.dumps(
        {"antigravity-storage": {"agy.onboarding.lastLoginUsername": login_name}}
    )
    connection = sqlite3.connect(db_path)
    try:
        connection.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value TEXT)")
        connection.execute(
            "INSERT INTO ItemTable (key, value) VALUES (?, ?)",
            ("google.google-antigravity", value),
        )
        connection.commit()
    finally:
        connection.close()
    return db_path


def _stored_login_name(db_path: Path) -> str:
    connection = sqlite3.connect(db_path)
    try:
        row = connection.execute(
            "SELECT value FROM ItemTable WHERE key = ?", ("google.google-antigravity",)
        ).fetchone()
    finally:
        connection.close()
    return json.loads(row[0])["antigravity-storage"]["agy.onboarding.lastLoginUsername"]


def test_remediation_keeps_the_login_name_without_a_host_address(
    aeh_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Remediation writes no address into the state database unless a host address is configured to compare with."""
    audit = _load_audit_module(monkeypatch)
    profile_dir = aeh_home / "antigravity_homes" / PROFILE
    profile_dir.mkdir(parents=True)
    monkeypatch.setattr(
        audit, "terminate_profile_processes", lambda *a, **k: ([], False)
    )
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, *a, **k: subprocess.CompletedProcess(cmd, 1, b"", b""),
    )

    db_path = _make_state_db(profile_dir, "")
    audit.remediate_single_profile(str(profile_dir), PROFILE, set(), "20261224_000000")
    assert _stored_login_name(db_path) == ""

    monkeypatch.setenv("AGY_HOST_EMAIL", OWNER)
    audit._reset_host_email_notice()
    db_path = _make_state_db(profile_dir, OWNER)
    audit.remediate_single_profile(str(profile_dir), PROFILE, set(), "20261224_000000")
    assert _stored_login_name(db_path) == "@".join([PROFILE, "gmail.com"])


def test_identity_state_never_matches_an_empty_host_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An empty host address matches nothing, while a configured one matches the login name that equals it."""
    audit = _load_audit_module(monkeypatch)
    info = audit._classify_oauth_token_row("", PROFILE)

    assert audit._evaluate_identity_state("", None, False, info) == (False, False)

    monkeypatch.setenv("AGY_HOST_EMAIL", OWNER)
    audit._reset_host_email_notice()
    assert audit._evaluate_identity_state(OWNER, None, False, info) == (False, True)
