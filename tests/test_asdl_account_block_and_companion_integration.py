"""Tier C integration tests for Task 01: Account-Block Safety and Visual Companion Lifecycle.

Covers: ASDL-HP-01, ASDL-EC-01, ASDL-ST-01, ASDL-AR-01, ASDL-FR-01.
"""

from __future__ import annotations

import base64
import fnmatch
import importlib.util
import json
import os
from pathlib import Path
import signal
import sqlite3
import stat
import subprocess
import sys
import time
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
AUDIT_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "audit-account-block"
    / "resources"
    / "scripts"
    / "audit_account_block.py"
)
START_SERVER_SCRIPT = (
    REPO_ROOT / "skills" / "dev-brainstorming" / "scripts" / "start-server.sh"
)
STATE_SNAPSHOT_EXCLUDES = (
    "quality_active.json",
    ".quality_active.lock",
    "*.lock",
    "*.tmp",
)

_AUDITOR_CACHE: Any | None = None


def _load_auditor() -> Any:
    """Load audit_account_block.py directly from this worktree."""
    global _AUDITOR_CACHE
    if _AUDITOR_CACHE is not None:
        return _AUDITOR_CACHE
    spec = importlib.util.spec_from_file_location(
        "asdl_audit_account_block", AUDIT_SCRIPT
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["asdl_audit_account_block"] = mod
    spec.loader.exec_module(mod)
    _AUDITOR_CACHE = mod
    return mod


def _snapshot_devtool_state(repo_root: Path) -> dict[str, bytes]:
    """Snapshot checkout .devtool/state/ excluding volatile heartbeat and lock files."""
    state_dir = repo_root / ".devtool" / "state"
    if not state_dir.is_dir():
        return {}
    snap: dict[str, bytes] = {}
    for entry in sorted(state_dir.rglob("*")):
        if not entry.is_file():
            continue
        if any(fnmatch.fnmatch(entry.name, pat) for pat in STATE_SNAPSHOT_EXCLUDES):
            continue
        rel = entry.relative_to(state_dir).as_posix()
        snap[rel] = entry.read_bytes()
    return snap


def _create_isolated_profile(
    homes_dir: Path,
    name: str,
    *,
    machine_id: str = "mid_isolated_001",
    dev_id: str = "dev_isolated_001",
    user_scope: str = "u0123456789abcdef",
    db_conv_ids: list[str] | None = None,
    local_files: list[tuple[str, str]] | None = None,
    proto_bytes: bytes | None = None,
) -> Path:
    """Create a complete isolated profile tree inside tmp_path."""
    p_dir = homes_dir / name
    storage_dir = p_dir / "data" / "User" / "globalStorage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    (storage_dir / "storage.json").write_text(
        json.dumps(
            {
                "telemetry.machineId": machine_id,
                "telemetry.devDeviceId": dev_id,
            }
        ),
        encoding="utf-8",
    )

    user_dir = p_dir / "data" / "User"
    (user_dir / "settings.json").write_text(
        json.dumps(
            {
                "telemetry.telemetryLevel": "off",
                "terminal.integrated.env.osx": {"AGY_PROFILE": name},
            }
        ),
        encoding="utf-8",
    )

    scope_dir = p_dir / "Library" / "Application Support" / "antigravity"
    scope_dir.mkdir(parents=True, exist_ok=True)
    (scope_dir / "credential-user-scope").write_text(user_scope, encoding="utf-8")

    pref_dir = p_dir / "Library" / "Preferences"
    pref_dir.mkdir(parents=True, exist_ok=True)
    (pref_dir / "com.apple.security.plist").write_text(
        "<string>~/Library/Keychains/login.keychain</string>",
        encoding="utf-8",
    )

    gemini_dir = p_dir / ".gemini" / "antigravity"
    conv_dir = gemini_dir / "conversations"
    conv_dir.mkdir(parents=True, exist_ok=True)
    if local_files:
        for rel_sub, fname in local_files:
            target_dir = p_dir / rel_sub
            target_dir.mkdir(parents=True, exist_ok=True)
            (target_dir / fname).write_bytes(b"native_conversation_payload")

    db_path = gemini_dir / "conversation_summaries.db"
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "CREATE TABLE conversation_summaries "
            "(conversation_id TEXT PRIMARY KEY, title TEXT)"
        )
        for cid in db_conv_ids or []:
            conn.execute(
                "INSERT INTO conversation_summaries VALUES (?, ?)",
                (cid, f"Summary {cid}"),
            )
        conn.commit()
    finally:
        conn.close()

    if proto_bytes is not None:
        (gemini_dir / "agyhub_summaries_proto.pb").write_bytes(proto_bytes)

    return p_dir


def _write_vscdb_items(p_dir: Path, items: dict[str, str]) -> Path:
    """Create or populate data/User/globalStorage/state.vscdb ItemTable."""
    vscdb_path = p_dir / "data" / "User" / "globalStorage" / "state.vscdb"
    vscdb_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(vscdb_path)
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS ItemTable (key TEXT PRIMARY KEY, value TEXT)"
        )
        for key, value in items.items():
            conn.execute(
                "INSERT OR REPLACE INTO ItemTable (key, value) VALUES (?, ?)",
                (key, value),
            )
        conn.commit()
    finally:
        conn.close()
    return vscdb_path


def _read_vscdb_items(p_dir: Path) -> dict[str, str]:
    """Read all rows from state.vscdb ItemTable."""
    vscdb_path = p_dir / "data" / "User" / "globalStorage" / "state.vscdb"
    conn = sqlite3.connect(vscdb_path)
    try:
        rows = conn.execute("SELECT key, value FROM ItemTable").fetchall()
        return {str(k): str(v) for k, v in rows}
    finally:
        conn.close()


def _write_jetski_token(p_dir: Path, email: str) -> Path:
    """Write .gemini/jetski-standalone-oauth-token with id_token_email."""
    token_path = p_dir / ".gemini" / "jetski-standalone-oauth-token"
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(json.dumps({"id_token_email": email}), encoding="utf-8")
    return token_path


# ---------------------------------------------------------------------------
# ASDL-HP-01: Native .pb trajectories, 0 foreign trajectories suppression, live-store sentinel
# ---------------------------------------------------------------------------


def test_asdl_hp_01_pb_conversations_preserved_and_zero_foreign_suppressed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[ASDL-HP-01] Preserve native .pb/.db trajectories across --audit and --fix,
    suppress '0 foreign trajectories' when only proto cache is stale, and keep
    checkout .devtool/state/ untouched byte-for-byte.
    """
    auditor = _load_auditor()
    monkeypatch.setattr(
        auditor, "terminate_profile_processes", lambda _profile: ([], False)
    )

    pre_state_snapshot = _snapshot_devtool_state(REPO_ROOT)

    homes_dir = tmp_path / "antigravity_homes"
    homes_dir.mkdir(parents=True, exist_ok=True)

    uuid_pb = "11111111-2222-3333-4444-555555555555"
    uuid_db = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"

    valid_proto = f"\n${uuid_pb}\x12\x02pb\n${uuid_db}\x12\x02db".encode("ascii")
    prof_pb = _create_isolated_profile(
        homes_dir,
        "prof_pb_native",
        machine_id="mid_pb_native_001",
        user_scope="u1111111111111111",
        db_conv_ids=[uuid_pb, uuid_db],
        local_files=[
            (".gemini/antigravity/conversations", f"{uuid_pb}.pb"),
            (".gemini/antigravity/conversations", f"{uuid_db}.db"),
        ],
        proto_bytes=valid_proto,
    )

    prof_corrupt = _create_isolated_profile(
        homes_dir,
        "prof_proto_only",
        machine_id="mid_proto_only_002",
        user_scope="u2222222222222222",
        db_conv_ids=[],
        local_files=[],
        proto_bytes=b"corrupt_non_uuid_proto_blob",
    )

    local_convs = auditor.collect_profile_local_conversations(str(prof_pb))
    assert uuid_pb in local_convs
    assert uuid_db in local_convs

    res_pb = auditor.audit_profile(str(prof_pb), "prof_pb_native", {}, {})
    assert res_pb["stale_conversation_count"] == 0
    assert res_pb["vulnerabilities"]["stale_proto_summaries"] is False
    assert res_pb["vulnerabilities"]["stale_trajectories"] is False
    assert res_pb["risk_level"] == "CLEAN"

    res_corrupt = auditor.audit_profile(str(prof_corrupt), "prof_proto_only", {}, {})
    assert res_corrupt["stale_conversation_count"] == 0
    assert res_corrupt["vulnerabilities"]["stale_proto_summaries"] is True

    remed = auditor.remediate_single_profile(
        str(prof_pb),
        "prof_pb_native",
        set(),
        "20261218_120000",
        set(),
    )
    assert remed["purged_trajectories"] == 0
    assert remed["purged_proto"] is False

    conn = sqlite3.connect(
        prof_pb / ".gemini" / "antigravity" / "conversation_summaries.db"
    )
    try:
        remaining_ids = {
            row[0]
            for row in conn.execute(
                "SELECT conversation_id FROM conversation_summaries"
            ).fetchall()
        }
    finally:
        conn.close()
    assert remaining_ids == {uuid_pb, uuid_db}
    assert (prof_pb / ".gemini" / "antigravity" / "agyhub_summaries_proto.pb").is_file()

    report = auditor.audit_all_profiles(str(homes_dir))
    auditor.print_audit_report(report)
    rendered = capsys.readouterr().out
    assert "Stale proto cache (agyhub_summaries_proto.pb)" in rendered
    assert "0 foreign trajectories" not in rendered

    post_state_snapshot = _snapshot_devtool_state(REPO_ROOT)
    assert post_state_snapshot == pre_state_snapshot


@pytest.mark.parametrize(
    "rel_dir",
    [
        ".gemini/antigravity/conversations",
        ".gemini/antigravity-cli/conversations",
        ".gemini/antigravity-ide/conversations",
        ".antigravity/antigravity/conversations",
        ".antigravity/antigravity-cli/conversations",
        ".antigravity/antigravity-ide/conversations",
    ],
)
def test_asdl_hp_01_collect_local_conversations_all_native_dirs(
    tmp_path: Path, rel_dir: str
) -> None:
    """[ASDL-HP-01] Verify .pb and .db files are collected across all six NATIVE_CONV_REL_DIRS."""
    auditor = _load_auditor()
    p_dir = tmp_path / "prof_dirs"
    conv_dir = p_dir / rel_dir
    conv_dir.mkdir(parents=True, exist_ok=True)
    (conv_dir / "conv_pb_id.pb").write_bytes(b"pb")
    (conv_dir / "conv_db_id.db").write_bytes(b"db")
    (conv_dir / "ignored_note.txt").write_text("ignore", encoding="utf-8")

    found = auditor.collect_profile_local_conversations(str(p_dir))
    assert found == {"conv_pb_id", "conv_db_id"}


# ---------------------------------------------------------------------------
# ASDL-EC-01: SignedOut sentinel exemption & identity parity
# ---------------------------------------------------------------------------


def test_asdl_ec_01_signed_out_sentinel_and_identity_parity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[ASDL-EC-01] Exempt benign authStateWithContextSentinelKey signedOut rows on verified
    isolated profiles while catching host bleed, cross-profile mismatches, and unauthenticated
    signedOut tokens across audit_profile() and remediate_single_profile().
    """
    auditor = _load_auditor()
    monkeypatch.setattr(
        auditor, "terminate_profile_processes", lambda _profile: ([], False)
    )

    homes_dir = tmp_path / "antigravity_homes"
    homes_dir.mkdir(parents=True, exist_ok=True)

    # Profile A ("trananh"): verified isolated identity + benign context sentinel signedOut
    sentinel_raw = base64.b64encode(
        b'\n\x1fauthStateWithContextSentinelKey\x12\x15{"state":"signedOut"}'
    ).decode("ascii")
    prof_a = _create_isolated_profile(
        homes_dir, "trananh", machine_id="mid_a", user_scope="uaaaaaaaaaaaaaaaa"
    )
    _write_jetski_token(prof_a, "user05@example.com")
    _write_vscdb_items(
        prof_a,
        {
            "google.google-antigravity": json.dumps(
                {
                    "antigravity-storage": {
                        "agy.onboarding.lastLoginUsername": "user05@example.com"
                    }
                }
            ),
            "antigravityUnifiedStateSync.oauthToken": sentinel_raw,
        },
    )

    # Profile B ("unauth"): base64 signedOut in oauthToken with no lastLoginUsername or authSync
    unauth_raw = base64.b64encode(b'\n\x1fauthState{"state":"signedOut"}').decode(
        "ascii"
    )
    prof_b = _create_isolated_profile(
        homes_dir, "unauth", machine_id="mid_b", user_scope="ubbbbbbbbbbbbbbbb"
    )
    _write_vscdb_items(
        prof_b,
        {"antigravityUnifiedStateSync.oauthToken": unauth_raw},
    )

    # Profile C ("mismatch"): lastLoginUsername == user03@example.com vs primary email user04@example.com
    prof_c = _create_isolated_profile(
        homes_dir, "mismatch", machine_id="mid_c", user_scope="ucccccccccccccccc"
    )
    _write_jetski_token(prof_c, "user04@example.com")
    _write_vscdb_items(
        prof_c,
        {
            "google.google-antigravity": json.dumps(
                {
                    "antigravity-storage": {
                        "agy.onboarding.lastLoginUsername": "user03@example.com"
                    }
                }
            ),
        },
    )

    # Profile D ("bleed"): host email owner@example.com inside oauthToken
    bleed_raw = base64.b64encode(b'{"email":"owner@example.com"}').decode("ascii")
    prof_d = _create_isolated_profile(
        homes_dir, "bleed", machine_id="mid_d", user_scope="udddddddddddddddd"
    )
    _write_jetski_token(prof_d, "user11@example.com")
    _write_vscdb_items(
        prof_d,
        {
            "google.google-antigravity": json.dumps(
                {
                    "antigravity-storage": {
                        "agy.onboarding.lastLoginUsername": "user11@example.com"
                    }
                }
            ),
            "antigravityUnifiedStateSync.oauthToken": bleed_raw,
        },
    )

    audit_a = auditor.audit_profile(str(prof_a), "trananh", {}, {})
    audit_b = auditor.audit_profile(str(prof_b), "unauth", {}, {})
    audit_c = auditor.audit_profile(str(prof_c), "mismatch", {}, {})
    audit_d = auditor.audit_profile(str(prof_d), "bleed", {}, {})

    assert audit_a["vulnerabilities"]["identity_bleed"] is False
    assert audit_a["risk_level"] == "CLEAN"
    assert audit_b["vulnerabilities"]["identity_bleed"] is True
    assert audit_c["vulnerabilities"]["identity_bleed"] is True
    assert audit_d["vulnerabilities"]["identity_bleed"] is True

    # Run --fix (remediate_single_profile) on all four profiles
    seen_mids: set[str] = set()
    seen_scopes: set[str] = set()
    auditor.remediate_single_profile(
        str(prof_a), "trananh", seen_mids, "20261218_120001", seen_scopes
    )
    auditor.remediate_single_profile(
        str(prof_b), "unauth", seen_mids, "20261218_120001", seen_scopes
    )
    auditor.remediate_single_profile(
        str(prof_c), "mismatch", seen_mids, "20261218_120001", seen_scopes
    )
    auditor.remediate_single_profile(
        str(prof_d), "bleed", seen_mids, "20261218_120001", seen_scopes
    )

    items_a = _read_vscdb_items(prof_a)
    items_b = _read_vscdb_items(prof_b)
    items_c = _read_vscdb_items(prof_c)
    items_d = _read_vscdb_items(prof_d)

    # Profile A preserves benign sentinel row
    assert items_a.get("antigravityUnifiedStateSync.oauthToken") == sentinel_raw

    # Profile B & D purge bleeding/unauthenticated oauthToken rows
    assert "antigravityUnifiedStateSync.oauthToken" not in items_b
    assert "antigravityUnifiedStateSync.oauthToken" not in items_d

    # Profile C repairs lastLoginUsername to primary email 'user04@example.com'
    c_google = json.loads(items_c["google.google-antigravity"])
    assert (
        c_google["antigravity-storage"]["agy.onboarding.lastLoginUsername"]
        == "user04@example.com"
    )

    # Re-audit after remediation: all four now clean of identity_bleed
    assert (
        auditor.audit_profile(str(prof_a), "trananh", {}, {})["vulnerabilities"][
            "identity_bleed"
        ]
        is False
    )
    assert (
        auditor.audit_profile(str(prof_b), "unauth", {}, {})["vulnerabilities"][
            "identity_bleed"
        ]
        is False
    )
    assert (
        auditor.audit_profile(str(prof_c), "mismatch", {}, {})["vulnerabilities"][
            "identity_bleed"
        ]
        is False
    )
    assert (
        auditor.audit_profile(str(prof_d), "bleed", {}, {})["vulnerabilities"][
            "identity_bleed"
        ]
        is False
    )


@pytest.mark.parametrize(
    ("raw_val", "profile_name", "expected"),
    [
        (
            "",
            "trananh",
            {
                "host_email_bleed": False,
                "has_signed_out": False,
                "is_context_sentinel": False,
            },
        ),
        (
            "authStateWithContextSentinelKey:"
            + base64.b64encode(b'{"state":"signedOut"}').decode("ascii"),
            "trananh",
            {
                "host_email_bleed": False,
                "has_signed_out": True,
                "is_context_sentinel": True,
            },
        ),
        (
            json.dumps(
                {
                    "authStateWithContextSentinelKey": base64.b64encode(
                        b'{"state":"signedOut"}'
                    ).decode("ascii")
                }
            ),
            "trananh",
            {
                "host_email_bleed": False,
                "has_signed_out": True,
                "is_context_sentinel": True,
            },
        ),
        (
            base64.b64encode(b'{"email":"owner@example.com"}').decode("ascii"),
            "trananh",
            {
                "host_email_bleed": True,
                "has_signed_out": False,
                "is_context_sentinel": False,
            },
        ),
        (
            base64.b64encode(b'{"email":"owner@example.com"}').decode("ascii"),
            "danhdue",
            {
                "host_email_bleed": False,
                "has_signed_out": False,
                "is_context_sentinel": False,
            },
        ),
    ],
)
def test_asdl_ec_01_classify_oauth_token_row_variants(
    raw_val: str, profile_name: str, expected: dict[str, bool]
) -> None:
    """[ASDL-EC-01] Verify _classify_oauth_token_row handles raw, whole-b64, prefixed, and JSON-wrapped payloads."""
    auditor = _load_auditor()
    assert auditor._classify_oauth_token_row(raw_val, profile_name) == expected


def test_asdl_ec_01_auth_sync_fallback_when_primary_email_unavailable(
    tmp_path: Path,
) -> None:
    """[ASDL-EC-01] Exempt signedOut when primary_email is None if non-host lastLoginUsername
    and antigravity.authSync row are both present.
    """
    auditor = _load_auditor()
    homes_dir = tmp_path / "antigravity_homes"
    homes_dir.mkdir(parents=True, exist_ok=True)
    prof = _create_isolated_profile(
        homes_dir, "authsync_prof", machine_id="mid_as", user_scope="u9999999999999999"
    )
    _write_vscdb_items(
        prof,
        {
            "google.google-antigravity": json.dumps(
                {
                    "antigravity-storage": {
                        "agy.onboarding.lastLoginUsername": "user12@example.com"
                    }
                }
            ),
            'secret://{"extensionId":"google.google-antigravity","key":"antigravity.authSync"}': "encrypted-token",
            "antigravityUnifiedStateSync.oauthToken": '{"state":"signedOut"}',
        },
    )
    res = auditor.audit_profile(str(prof), "authsync_prof", {}, {})
    assert res["vulnerabilities"]["identity_bleed"] is False


# ---------------------------------------------------------------------------
# ASDL-ST-01: Visual Companion start-server.sh auto-foreground & OWNER_PID
# ---------------------------------------------------------------------------


def _write_stub_node(
    bin_dir: Path, capture_file: Path, *, stay_alive: bool = False
) -> Path:
    """Write an executable stub node script recording args and BRAINSTORM_OWNER_PID."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    node_path = bin_dir / "node"
    sleep_snippet = "time.sleep(3.0)\n" if stay_alive else ""
    script = (
        f"#!{sys.executable}\n"
        "import json, os, sys, time\n"
        f"capture_path = {str(capture_file)!r}\n"
        "payload = {\n"
        "    'argv': sys.argv[1:],\n"
        "    'owner_pid': os.environ.get('BRAINSTORM_OWNER_PID'),\n"
        "    'owner_pid_present': 'BRAINSTORM_OWNER_PID' in os.environ,\n"
        "    'brainstorm_dir': os.environ.get('BRAINSTORM_DIR', ''),\n"
        "}\n"
        "with open(capture_path, 'w', encoding='utf-8') as f:\n"
        "    json.dump(payload, f)\n"
        "print(json.dumps({'type': 'server-started', 'port': 55555}), flush=True)\n"
        f"{sleep_snippet}"
    )
    node_path.write_text(script, encoding="utf-8")
    node_path.chmod(
        node_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
    )
    return node_path


def _cleanup_background_stub(proj_dir: Path) -> None:
    """Terminate any lingering background stub server PID recorded under .superpowers."""
    for pid_file in proj_dir.glob(".superpowers/brainstorm/*/state/server.pid"):
        raw = pid_file.read_text(encoding="utf-8").strip()
        if raw.isdigit():
            try:
                os.kill(int(raw), signal.SIGTERM)
            except OSError:
                pass


@pytest.mark.parametrize(
    ("case_id", "cli_args", "env_overrides", "expected_owner_pid", "expect_foreground"),
    [
        (
            "antigravity_agent_auto_foreground",
            [],
            {"ANTIGRAVITY_AGENT": "1", "BRAINSTORM_OWNER_PID": None},
            "",
            True,
        ),
        (
            "explicit_foreground_unset_owner_pid",
            ["--foreground"],
            {"ANTIGRAVITY_AGENT": None, "BRAINSTORM_OWNER_PID": None},
            "",
            True,
        ),
        (
            "explicit_foreground_preserves_caller_owner_pid",
            ["--foreground"],
            {"ANTIGRAVITY_AGENT": None, "BRAINSTORM_OWNER_PID": "42424"},
            "42424",
            True,
        ),
        (
            "background_preserves_explicit_empty_owner_pid",
            ["--background"],
            {"ANTIGRAVITY_AGENT": "1", "BRAINSTORM_OWNER_PID": ""},
            "",
            False,
        ),
    ],
)
def test_asdl_st_01_start_server_foreground_and_owner_pid(
    tmp_path: Path,
    case_id: str,
    cli_args: list[str],
    env_overrides: dict[str, str | None],
    expected_owner_pid: str,
    expect_foreground: bool,
) -> None:
    """[ASDL-ST-01] Verify start-server.sh auto-enables foreground under ANTIGRAVITY_AGENT,
    preserves explicit BRAINSTORM_OWNER_PID overrides (including ''), and clears OWNER_PID
    in foreground mode.
    """
    proj_dir = tmp_path / f"proj_{case_id}"
    proj_dir.mkdir(parents=True, exist_ok=True)
    bin_dir = tmp_path / f"bin_{case_id}"
    capture_file = tmp_path / f"capture_{case_id}.json"

    _write_stub_node(bin_dir, capture_file, stay_alive=not expect_foreground)

    env = os.environ.copy()
    env.pop("CODEX_CI", None)
    env.pop("MSYSTEM", None)
    env.pop("ANTIGRAVITY_AGENT", None)
    env.pop("BRAINSTORM_OWNER_PID", None)
    env["PATH"] = f"{bin_dir}:{env.get('PATH', '')}"
    for key, val in env_overrides.items():
        if val is None:
            env.pop(key, None)
        else:
            env[key] = val

    cmd = ["bash", str(START_SERVER_SCRIPT), "--project-dir", str(proj_dir), *cli_args]
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        elapsed = time.monotonic() - t0
    finally:
        if not expect_foreground:
            _cleanup_background_stub(proj_dir)

    assert proc.returncode == 0, f"stderr={proc.stderr!r} stdout={proc.stdout!r}"
    assert capture_file.is_file()
    captured = json.loads(capture_file.read_text(encoding="utf-8"))
    assert captured["argv"] == ["server.cjs"]
    assert captured["owner_pid_present"] is True
    assert captured["owner_pid"] == expected_owner_pid

    if expect_foreground:
        # Foreground runs synchronously without the 2-second background liveness sleep loop
        assert elapsed < 2.0
        assert "server-started" in proc.stdout
    else:
        # Background mode waits through its liveness window and prints server-started from log
        assert "server-started" in proc.stdout


def test_asdl_st_01_background_ppid_one_falls_back_to_empty(tmp_path: Path) -> None:
    """[ASDL-ST-01] Verify background mode sets OWNER_PID='' (never $PPID or 1) when ps -o ppid= returns 1."""
    proj_dir = tmp_path / "proj_ppid_one"
    proj_dir.mkdir(parents=True, exist_ok=True)
    bin_dir = tmp_path / "bin_ppid_one"
    capture_file = tmp_path / "capture_ppid_one.json"

    _write_stub_node(bin_dir, capture_file, stay_alive=True)

    # Stub ps returning "1" to simulate orphaned/init grandparent
    ps_stub = bin_dir / "ps"
    ps_stub.write_text("#!/usr/bin/env bash\necho 1\n", encoding="utf-8")
    ps_stub.chmod(ps_stub.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    env = os.environ.copy()
    env.pop("CODEX_CI", None)
    env.pop("MSYSTEM", None)
    env.pop("ANTIGRAVITY_AGENT", None)
    env.pop("BRAINSTORM_OWNER_PID", None)
    env["PATH"] = f"{bin_dir}:{env.get('PATH', '')}"

    try:
        proc = subprocess.run(
            ["bash", str(START_SERVER_SCRIPT), "--project-dir", str(proj_dir)],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    finally:
        _cleanup_background_stub(proj_dir)

    assert proc.returncode == 0, f"stderr={proc.stderr!r} stdout={proc.stdout!r}"
    captured = json.loads(capture_file.read_text(encoding="utf-8"))
    assert captured["owner_pid"] == ""


# ---------------------------------------------------------------------------
# ASDL-AR-01: Executable-only Antigravity binary allowlist & profile boundary
# ---------------------------------------------------------------------------


_ASDL_AR_01_CANDIDATES: list[tuple[int, str, bool]] = [
    (
        1001,
        "/Applications/Antigravity.app/Contents/Resources/app/extensions/antigravity/bin/language_server_macos_arm --user-data-dir /tmp/antigravity_homes/tran",
        True,
    ),
    (
        1002,
        "/opt/profiles/demo/.gemini/antigravity/bin/language_server --profile /tmp/antigravity_homes/tran",
        True,
    ),
    (
        1003,
        "/opt/homebrew/bin/yaml-language-server --stdio /tmp/antigravity_homes/tran/.gemini/antigravity/project.yaml",
        False,
    ),
    (
        1004,
        "python3 /opt/scripts/worker.py --log /tmp/antigravity_homes/tran/.gemini/antigravity/daemon.log",
        False,
    ),
    (
        1005,
        "dart language-server --client-id=vscode /tmp/antigravity_homes/tran/app",
        False,
    ),
    (
        1006,
        "com.docker.virtualization --disk /tmp/antigravity_homes/tran/Docker.raw",
        False,
    ),
    (
        1007,
        "/Applications/Antigravity.app/Contents/MacOS/Electron --user-data-dir /tmp/antigravity_homes/trananh",
        False,
    ),
    # Additional boundary / unquoted macOS .app with space / AGY_PROFILE / VM coverage
    (
        1008,
        "/Applications/Antigravity IDE.app/Contents/MacOS/Electron --user-data-dir=/tmp/antigravity_homes/tran/data",
        True,
    ),
    (
        1009,
        "/Users/demo/.gemini/bin/agy --flag AGY_PROFILE=tran",
        True,
    ),
    (
        1010,
        "/Users/demo/.gemini/bin/agy --flag AGY_PROFILE=trananh",
        False,
    ),
    (
        1011,
        "/opt/homebrew/bin/limactl start /tmp/antigravity_homes/tran/vm",
        False,
    ),
    (
        1012,
        "",
        False,
    ),
]


def test_asdl_ar_01_extract_executable_and_args_edge_cases() -> None:
    """[ASDL-AR-01] Verify _extract_executable_and_args handles empty, macOS .app, and malformed quotes."""
    auditor = _load_auditor()
    assert auditor._extract_executable_and_args("") == ("", [])
    assert auditor._extract_executable_and_args(
        "/Applications/Antigravity IDE.app/Contents/MacOS/Electron"
    ) == ("/Applications/Antigravity IDE.app/Contents/MacOS/Electron", [])
    exe, args = auditor._extract_executable_and_args(
        "/Applications/Antigravity.app/Contents/MacOS/Electron --title 'unterminated"
    )
    assert exe == "/Applications/Antigravity.app/Contents/MacOS/Electron"
    assert args == ["--title", "'unterminated"]
    exe2, args2 = auditor._extract_executable_and_args("python3 'unterminated")
    assert exe2 == "python3"
    assert args2 == ["'unterminated"]


@pytest.mark.parametrize(
    ("pid", "cmd", "expected"),
    _ASDL_AR_01_CANDIDATES,
)
def test_asdl_ar_01_is_antigravity_profile_process_matrix(
    pid: int, cmd: str, expected: bool
) -> None:
    """[ASDL-AR-01] Validate executable identity separately from argv[1:] and enforce exact profile boundaries."""
    _ = pid
    auditor = _load_auditor()
    assert auditor.is_antigravity_profile_process(cmd, "tran") is expected


def test_asdl_ar_01_terminate_profile_processes_fencing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[ASDL-AR-01] terminate_profile_processes sends SIGKILL only to genuine Antigravity
    executables matching exact profile boundary, sparing LSPs, Python jobs, Docker VMs,
    and prefix-overlapping sibling profiles.
    """
    auditor = _load_auditor()
    monkeypatch.setattr(auditor, "is_current_session_profile", lambda _p: False)
    monkeypatch.setattr(auditor, "_get_ancestor_pids", lambda: set())

    # Use the exact 7 ASDL-AR-01 candidate command lines
    seven_candidates = _ASDL_AR_01_CANDIDATES[:7]
    pid_to_cmd = {pid: cmd for pid, cmd, _ in seven_candidates}

    def fake_run(
        cmd: list[str], *args: Any, **kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        _ = (args, kwargs)
        if cmd[:2] == ["pgrep", "-f"]:
            stdout = "\n".join(str(p) for p in pid_to_cmd) + "\n"
            return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")
        if cmd[:2] == ["ps", "-p"]:
            pid = int(cmd[2])
            return subprocess.CompletedProcess(
                cmd, 0, stdout=pid_to_cmd.get(pid, "") + "\n", stderr=""
            )
        raise AssertionError(f"Unexpected subprocess.run command: {cmd!r}")

    killed_calls: list[tuple[int, int]] = []

    def fake_kill(pid: int, sig: int) -> None:
        killed_calls.append((pid, sig))

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(os, "kill", fake_kill)

    killed_pids, skipped = auditor.terminate_profile_processes("tran")
    assert skipped is False
    assert killed_pids == [1001, 1002]
    assert killed_calls == [
        (1001, signal.SIGKILL),
        (1002, signal.SIGKILL),
    ]


# ---------------------------------------------------------------------------
# ASDL-FR-01: Headless keychain unlock-before-secret-read & fail-closed empty ps
# ---------------------------------------------------------------------------


def test_asdl_fr_01_headless_keychain_unlock_and_empty_ps_fail_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[ASDL-FR-01] _resolve_profile_primary_email runs unlock-keychain -p unconditionally
    before any -w secret read (never trusting show-keychain-info), never invokes -w when
    unlock-keychain -p exits 1, handles relock (-w exit 36) quietly, and
    terminate_profile_processes fails closed on empty ps lookup.
    """
    auditor = _load_auditor()

    p_dir = tmp_path / "antigravity_homes" / "locked_prof"
    kc_dir = p_dir / "Library" / "Keychains"
    kc_dir.mkdir(parents=True, exist_ok=True)
    kc_path = kc_dir / "locked_prof.keychain-db"
    kc_path.write_bytes(b"mock_keychain_db")

    # Case 1: show-keychain-info and metadata-only find-generic-password exit 0 on locked keychain,
    # while unlock-keychain -p exits 1 -> must NOT invoke -w / -g secret reads.
    recorded_cmds_locked: list[list[str]] = []

    def fake_run_locked(
        cmd: list[str], *args: Any, **kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        _ = args
        recorded_cmds_locked.append(list(cmd))
        assert kwargs.get("stdin") is subprocess.DEVNULL
        if cmd[:2] == ["security", "show-keychain-info"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if cmd[:2] == ["security", "find-generic-password"]:
            if "-w" in cmd or "-g" in cmd:
                raise AssertionError(f"Secret read invoked while locked: {cmd!r}")
            return subprocess.CompletedProcess(
                cmd, 0, stdout="keychain metadata", stderr=""
            )
        if cmd[:2] == ["security", "unlock-keychain"]:
            assert "-p" in cmd, f"unlock-keychain called without -p: {cmd!r}"
            return subprocess.CompletedProcess(
                cmd, 1, stdout="", stderr="wrong password"
            )
        raise AssertionError(f"Unexpected security command: {cmd!r}")

    monkeypatch.setenv("AGY_KEYCHAIN_PASS", "test-pass")
    monkeypatch.setattr(subprocess, "run", fake_run_locked)

    assert auditor._resolve_profile_primary_email(str(p_dir), "locked_prof") is None
    unlock_cmds = [
        c for c in recorded_cmds_locked if c[:2] == ["security", "unlock-keychain"]
    ]
    secret_cmds = [
        c
        for c in recorded_cmds_locked
        if c[:2] == ["security", "find-generic-password"] and ("-w" in c or "-g" in c)
    ]
    assert len(unlock_cmds) == 1
    assert "-p" in unlock_cmds[0]
    assert len(secret_cmds) == 0

    # Case 2: Relock / access-denial where unlock-keychain -p exits 0 then -w exits 36
    recorded_cmds_relock: list[list[str]] = []

    def fake_run_relock(
        cmd: list[str], *args: Any, **kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        _ = (args, kwargs)
        recorded_cmds_relock.append(list(cmd))
        if cmd[:2] == ["security", "find-generic-password"] and "-w" not in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout="metadata", stderr="")
        if cmd[:2] == ["security", "unlock-keychain"]:
            assert "-p" in cmd
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if cmd[:2] == ["security", "find-generic-password"] and "-w" in cmd:
            return subprocess.CompletedProcess(
                cmd, 36, stdout="", stderr="User interaction is not allowed."
            )
        raise AssertionError(f"Unexpected command: {cmd!r}")

    monkeypatch.setattr(subprocess, "run", fake_run_relock)
    assert auditor._resolve_profile_primary_email(str(p_dir), "locked_prof") is None
    assert any("-w" in c for c in recorded_cmds_relock)

    # Case 3: Empty AGY_KEYCHAIN_PASS -> return None without unlock-keychain or -w
    recorded_cmds_nopass: list[list[str]] = []

    def fake_run_nopass(
        cmd: list[str], *args: Any, **kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        _ = (args, kwargs)
        recorded_cmds_nopass.append(list(cmd))
        if cmd[:2] == ["security", "find-generic-password"] and "-w" not in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout="metadata", stderr="")
        raise AssertionError(
            f"Should not unlock or read secret when kc_pass is empty: {cmd!r}"
        )

    monkeypatch.setenv("AGY_KEYCHAIN_PASS", "")
    monkeypatch.setenv("REAL_HOME", str(tmp_path))
    monkeypatch.setattr(subprocess, "run", fake_run_nopass)
    assert auditor._resolve_profile_primary_email(str(p_dir), "locked_prof") is None

    # Case 4: Unlocked success decoding go-keyring-base64 JSON id_token_email
    token_b64 = base64.b64encode(
        json.dumps({"id_token_email": "user13@example.com"}).encode("utf-8")
    ).decode("ascii")

    def fake_run_unlocked(
        cmd: list[str], *args: Any, **kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        _ = (args, kwargs)
        if cmd[:2] == ["security", "find-generic-password"] and "-w" not in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout="metadata", stderr="")
        if cmd[:2] == ["security", "unlock-keychain"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if cmd[:2] == ["security", "find-generic-password"] and "-w" in cmd:
            return subprocess.CompletedProcess(
                cmd, 0, stdout=f"go-keyring-base64:{token_b64}\n", stderr=""
            )
        raise AssertionError(f"Unexpected command: {cmd!r}")

    monkeypatch.setenv("AGY_KEYCHAIN_PASS", "test-pass")
    monkeypatch.setattr(subprocess, "run", fake_run_unlocked)
    assert (
        auditor._resolve_profile_primary_email(str(p_dir), "locked_prof")
        == "user13@example.com"
    )

    # Case 4b: Fallback to -s gemini -w when -a antigravity -w exits 44 (item not found)
    def fake_run_fallback_secret(
        cmd: list[str], *args: Any, **kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        _ = (args, kwargs)
        if cmd[:2] == ["security", "find-generic-password"] and "-w" not in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout="metadata", stderr="")
        if cmd[:2] == ["security", "unlock-keychain"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if "-a" in cmd and "-w" in cmd:
            return subprocess.CompletedProcess(cmd, 44, stdout="", stderr="not found")
        if "-w" in cmd:
            return subprocess.CompletedProcess(
                cmd, 0, stdout=f"go-keyring-base64:{token_b64}\n", stderr=""
            )
        raise AssertionError(f"Unexpected command: {cmd!r}")

    monkeypatch.setattr(subprocess, "run", fake_run_fallback_secret)
    assert (
        auditor._resolve_profile_primary_email(str(p_dir), "locked_prof")
        == "user13@example.com"
    )

    # Case 4c: Metadata check returns non-zero (44) -> returns None without unlock or -w
    def fake_run_no_item(
        cmd: list[str], *args: Any, **kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        _ = (args, kwargs)
        assert cmd[:2] == ["security", "find-generic-password"] and "-w" not in cmd
        return subprocess.CompletedProcess(cmd, 44, stdout="", stderr="not found")

    monkeypatch.setattr(subprocess, "run", fake_run_no_item)
    assert auditor._resolve_profile_primary_email(str(p_dir), "locked_prof") is None

    # Case 4d: Symlinked keychain-db is ignored without invoking security CLI
    sym_prof = tmp_path / "antigravity_homes" / "sym_prof"
    sym_kc_dir = sym_prof / "Library" / "Keychains"
    sym_kc_dir.mkdir(parents=True, exist_ok=True)
    os.symlink(str(kc_path), str(sym_kc_dir / "sym_prof.keychain-db"))
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, *a, **kw: (_ for _ in ()).throw(
            AssertionError(f"security should not run on symlinked keychain: {cmd!r}")
        ),
    )
    assert auditor._resolve_profile_primary_email(str(sym_prof), "sym_prof") is None

    # Case 5: terminate_profile_processes fails closed when ps returns empty stdout
    monkeypatch.setattr(auditor, "is_current_session_profile", lambda _p: False)
    monkeypatch.setattr(auditor, "_get_ancestor_pids", lambda: set())

    def fake_run_empty_ps(
        cmd: list[str], *args: Any, **kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        _ = (args, kwargs)
        if cmd[:2] == ["pgrep", "-f"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="54321\n", stderr="")
        if cmd[:2] == ["ps", "-p"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        raise AssertionError(f"Unexpected command: {cmd!r}")

    kill_calls: list[tuple[int, int]] = []
    monkeypatch.setattr(subprocess, "run", fake_run_empty_ps)
    monkeypatch.setattr(os, "kill", lambda pid, sig: kill_calls.append((pid, sig)))

    killed_pids, skipped = auditor.terminate_profile_processes("locked_prof")
    assert skipped is False
    assert killed_pids == []
    assert kill_calls == []


@pytest.mark.parametrize(
    ("cmd", "profile_name", "expected"),
    [
        (
            "/Users/alice/.antigravity/extensions/thirdparty.lsp/bin/language_server --profile /Users/alice/antigravity_homes/alice",
            "alice",
            False,
        ),
        (
            ".antigravity/extensions/thirdparty.lsp/bin/language_server --profile /Users/alice/antigravity_homes/alice",
            "alice",
            False,
        ),
        (
            "/Users/alice/antigravity_homes/alice/custom_tools/bin/language_server --user-data-dir /Users/alice/antigravity_homes/alice/data",
            "alice",
            False,
        ),
        (
            "antigravity_homes/alice/custom_tools/bin/language_server --user-data-dir antigravity_homes/alice/data",
            "alice",
            False,
        ),
        (
            "/Applications/Antigravity.app/Contents/Resources/app/extensions/thirdparty.lsp/bin/language_server --user-data-dir /Users/alice/antigravity_homes/alice/data",
            "alice",
            False,
        ),
        (
            "/Applications/Antigravity.app/Contents/Resources/app/extensions/antigravity/bin/language_server_macos_arm --user-data-dir /Users/alice/antigravity_homes/alice/data",
            "alice",
            True,
        ),
        (
            "/opt/antigravity/bin/language_server --user-data-dir /Users/alice/antigravity_homes/alice/data",
            "alice",
            True,
        ),
        (
            "/Users/alice/.antigravity/extensions/google.google-antigravity-1.2.0/bin/language_server --user-data-dir /Users/alice/antigravity_homes/alice/data",
            "alice",
            True,
        ),
        (
            "/Users/alice/.antigravity/extensions/antigravity.core-1.0.0/bin/agy --flag AGY_PROFILE=alice",
            "alice",
            True,
        ),
        (
            "/Users/alice/.gemini/antigravity/bin/language_server --profile /Users/alice/antigravity_homes/alice",
            "alice",
            True,
        ),
        (
            "/Users/alice/.gemini/bin/agy --flag AGY_PROFILE=alice",
            "alice",
            True,
        ),
    ],
)
def test_trusted_exe_allowlist_rejects_thirdparty_extensions_and_antigravity_homes(
    cmd: str, profile_name: str, expected: bool
) -> None:
    """Reject third-party extension and antigravity_homes custom tool binaries while keeping official Antigravity roots trusted."""
    auditor = _load_auditor()
    assert auditor.is_antigravity_profile_process(cmd, profile_name) is expected
