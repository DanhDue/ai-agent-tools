"""Tier C end-to-end integration acceptance tests for Wave C3a+C4c (Task 05).

Covers: ASDL-HP-05, ASDL-EC-05, ASDL-ST-05, ASDL-AR-05, ASDL-FR-05.
"""

from __future__ import annotations

import ast
import base64
import fnmatch
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
VERIFY_SH = REPO_ROOT / "scripts" / "verify.sh"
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
CHECK_DOCUMENT_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "doc_quality_check"
    / "resources"
    / "scripts"
    / "check_document.py"
)
SYNC_CONTRACTS_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "sync-shared-contracts"
    / "resources"
    / "scripts"
    / "sync_contracts.py"
)
CHECK_IMPACT_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "impact-analysis"
    / "resources"
    / "scripts"
    / "check_code_impact.py"
)
AGY_QUOTA_SCRIPT = REPO_ROOT / "scripts" / "agy_quota.py"
PROCESS_SAFETY_SCRIPT = REPO_ROOT / "scripts" / "_process_safety.py"
OBS_LOG_TOOLS_SCRIPT = REPO_ROOT / "scripts" / "observation_log_tools.py"

REMEDIATION_DOC = (
    REPO_ROOT
    / "skills"
    / "audit-account-block"
    / "references"
    / "profile-isolation-and-remediation.md"
)
VISUAL_COMPANION_DOC = (
    REPO_ROOT / "skills" / "dev-brainstorming" / "visual-companion.md"
)

STATE_SNAPSHOT_EXCLUDES: tuple[str, ...] = (
    "quality_active.json",
    ".quality_active.lock",
    "*.lock",
    "*.tmp",
)

TRACKED_ASDL_OBS_IDS: tuple[str, ...] = (
    "0037",
    "0040",
    "0047",
    "0051",
    "2032",
    "2034",
    "2061",
    "2062",
    "2075",
    "2175",
    "2211",
    "2224",
    "2316",
    "2322",
    "2323",
    "2358",
    "2364",
    "2397",
    "2425",
    "2437",
)

EXPECTED_SECTION_56_SUITES: tuple[tuple[str, str, str, int, bool], ...] = (
    (
        "56",
        "pytest",
        "tests/test_asdl_account_block_and_companion_integration.py",
        20,
        False,
    ),
    (
        "56",
        "pytest",
        "tests/test_asdl_check_document_and_quota_reload_integration.py",
        20,
        False,
    ),
    (
        "56",
        "pytest",
        "tests/test_asdl_sync_contracts_integration.py",
        25,
        False,
    ),
    (
        "56",
        "pytest",
        "tests/test_asdl_check_code_impact_integration.py",
        20,
        False,
    ),
    (
        "56",
        "pytest",
        "tests/test_asdl_e2e_acceptance_integration.py",
        20,
        True,
    ),
)

_MOD_CACHE: dict[str, Any] = {}


def _load_script_module(alias: str, path: Path) -> Any:
    """Load a standalone kit Python module from this worktree under a private name."""
    cached = _MOD_CACHE.get(alias)
    if cached is not None:
        return cached
    parent_dir = str(path.parent)
    if parent_dir not in sys.path:
        sys.path.insert(0, parent_dir)
    spec = importlib.util.spec_from_file_location(alias, str(path))
    assert spec is not None and spec.loader is not None, f"Cannot load {path}"
    mod = importlib.util.module_from_spec(spec)
    sys.modules[alias] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception:
        sys.modules.pop(alias, None)
        raise
    _MOD_CACHE[alias] = mod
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


def _isolated_git_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Return isolated environment free of host global/system git configuration."""
    env = os.environ.copy()
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_AUTHOR_NAME"] = "ASDL E2E Tester"
    env["GIT_AUTHOR_EMAIL"] = "asdl-e2e@example.com"
    env["GIT_COMMITTER_NAME"] = "ASDL E2E Tester"
    env["GIT_COMMITTER_EMAIL"] = "asdl-e2e@example.com"
    if extra:
        env.update(extra)
    return env


def _git(repo: Path, *args: str) -> str:
    """Run git in an isolated temporary repository and return stripped stdout."""
    proc = subprocess.run(
        ["git", *args],
        cwd=repo,
        env=_isolated_git_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"git {' '.join(args)} failed in {repo}: {proc.stderr}"
    return proc.stdout.strip()


def _init_git_repo(repo: Path, branch: str = "main") -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", branch)
    _git(repo, "config", "user.email", "asdl-e2e@example.com")
    _git(repo, "config", "user.name", "ASDL E2E Tester")


def _commit_all(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _write_text(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _scaffold_hub_contracts(target_dir: Path, domain: str = "nexus") -> None:
    """Create canonical Hub shared-contract files for a domain."""
    _write_text(
        target_dir / "api_contract.md",
        f"# API Contract: {domain}\n\n"
        f"- **Domain**: `{domain}`\n"
        "- **Version**: `1.0.0`\n\n"
        "## 2. Authentication and Headers\n"
        "| Header | Type | Required | Description |\n"
        "|---|---|---|---|\n"
        "| Authorization | String | Yes | Bearer token |\n\n"
        "## 3. Endpoints Matrix\n"
        "| Method | Endpoint | Auth | Purpose |\n"
        "|---|---|---|---|\n"
        f"| GET | /api/v1/{domain}/health | Public | Health check |\n"
        f"| POST | /api/v1/{domain}/sync | Authorization | Trigger sync |\n\n"
        "## 4. Payload Schemas\n"
        "```json\n"
        '{\n  "badge_id": "bdg_1",\n  "cursor_token": null\n}\n'
        "```\n",
    )
    _write_text(
        target_dir / "architecture_and_flow.md",
        f"# Architecture and Flow: {domain}\n\n"
        "## 2. Pipeline Steps\n"
        "1. **Receive**: Accept request.\n"
        "2. **Respond**: Emit response.\n",
    )
    _write_text(
        target_dir / "gaps_and_rfcs.md",
        f"# Gaps and RFCs Ledger: {domain}\n\n"
        "## 2. Active RFC Ledger\n"
        "| RFC ID | Title | Proposing Repo | Status | Target Release | Breaking? |\n"
        "|---|---|---|---|---|---|\n"
        "| RFC-001 | Baseline contract | Hub | Approved | 1.0.0 | No |\n",
    )


def _run_sync_contracts_cli(
    cwd: Path, cli_args: list[str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SYNC_CONTRACTS_SCRIPT), *cli_args],
        cwd=cwd,
        env=_isolated_git_env(),
        capture_output=True,
        text=True,
        check=False,
    )


def _parse_verify_sh_suites(verify_sh: Path) -> list[tuple[str, str, str, int, bool]]:
    """Parse the SUITES literal from scripts/verify.sh safely via AST."""
    text = verify_sh.read_text(encoding="utf-8")
    match = re.search(r"^SUITES = \[\n(.*?)\n\]$", text, flags=re.MULTILINE | re.DOTALL)
    assert match is not None, (
        "Could not locate SUITES = [...] list in scripts/verify.sh"
    )
    raw_list = "[\n" + match.group(1) + "\n]"
    parsed = ast.literal_eval(raw_list)
    assert isinstance(parsed, list)
    result: list[tuple[str, str, str, int, bool]] = []
    for entry in parsed:
        assert isinstance(entry, tuple) and len(entry) == 5, (
            f"Unexpected entry: {entry!r}"
        )
        sec, mode, path, prio, smoke = entry
        result.append((str(sec), str(mode), str(path), int(prio), bool(smoke)))
    return result


def _create_isolated_profile_with_pb_and_sentinel(
    homes_dir: Path,
    profile_name: str,
    email: str,
    uuid_pb: str,
    canonical_plist: str,
) -> Path:
    """Create a clean isolated Antigravity profile with native .pb trajectory and benign sentinel."""
    p_dir = homes_dir / profile_name
    global_storage = p_dir / "data" / "User" / "globalStorage"
    global_storage.mkdir(parents=True, exist_ok=True)
    _write_text(
        global_storage / "storage.json",
        json.dumps(
            {
                "telemetry.machineId": f"mid_{profile_name}_unique",
                "telemetry.devDeviceId": f"dev_{profile_name}_unique",
            }
        ),
    )
    _write_text(
        p_dir / "data" / "User" / "settings.json",
        json.dumps(
            {
                "telemetry.telemetryLevel": "off",
                "terminal.integrated.env.osx": {"AGY_PROFILE": profile_name},
            }
        ),
    )
    _write_text(
        p_dir
        / "Library"
        / "Application Support"
        / "antigravity"
        / "credential-user-scope",
        "uabcdef0123456789",
    )
    _write_text(
        p_dir / "Library" / "Preferences" / "com.apple.security.plist",
        canonical_plist,
    )
    _write_text(
        p_dir / ".gemini" / "jetski-standalone-oauth-token",
        json.dumps({"id_token_email": email}),
    )

    conv_dir = p_dir / ".gemini" / "antigravity" / "conversations"
    conv_dir.mkdir(parents=True, exist_ok=True)
    (conv_dir / f"{uuid_pb}.pb").write_bytes(b"native-pb-trajectory-payload")

    db_path = p_dir / ".gemini" / "antigravity" / "conversation_summaries.db"
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY)"
        )
        conn.execute(
            "INSERT INTO conversation_summaries (conversation_id) VALUES (?)",
            (uuid_pb,),
        )
        conn.commit()
    finally:
        conn.close()

    pb_summary = p_dir / ".gemini" / "antigravity" / "agyhub_summaries_proto.pb"
    pb_summary.write_bytes(b"\n$" + uuid_pb.encode("ascii") + b"\x10\x01")

    sentinel_b64 = base64.b64encode(
        json.dumps({"authStateWithContextSentinelKey": {"state": "signedOut"}}).encode(
            "utf-8"
        )
    ).decode("ascii")
    vscdb_path = global_storage / "state.vscdb"
    vconn = sqlite3.connect(vscdb_path)
    try:
        vconn.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value TEXT)")
        vconn.execute(
            "INSERT INTO ItemTable (key, value) VALUES (?, ?)",
            (
                "google.google-antigravity",
                json.dumps(
                    {"antigravity-storage": {"agy.onboarding.lastLoginUsername": email}}
                ),
            ),
        )
        vconn.execute(
            "INSERT INTO ItemTable (key, value) VALUES (?, ?)",
            ("antigravityUnifiedStateSync.oauthToken", sentinel_b64),
        )
        vconn.commit()
    finally:
        vconn.close()

    return p_dir


# ---------------------------------------------------------------------------
# ASDL-HP-05: End-to-end Hub + symlinked Satellite workflow
# ---------------------------------------------------------------------------


def test_asdl_hp_05_e2e_hub_satellite_sync_impact_and_tracked_docs(
    tmp_path: Path,
) -> None:
    """[ASDL-HP-05] [Tier C - Integration] End-to-end Hub and symlinked Satellite workflow coordinates committed-Hub ack, polyglot manifest impact analysis, and tracked-link document validation."""
    pre_state = _snapshot_devtool_state(REPO_ROOT)

    check_code_impact = _load_script_module(
        "asdl_e2e_check_code_impact", CHECK_IMPACT_SCRIPT
    )
    check_document = _load_script_module(
        "asdl_e2e_check_document", CHECK_DOCUMENT_SCRIPT
    )

    # 1. Create isolated Hub repository with committed shared-contracts/nexus/
    hub_dir = tmp_path / "hub"
    _init_git_repo(hub_dir, "main")
    hub_nexus = hub_dir / "shared-contracts" / "nexus"
    _scaffold_hub_contracts(hub_nexus, domain="nexus")
    hub_head_sha = _commit_all(hub_dir, "Hub initial committed nexus contracts")

    # 2. Create isolated Satellite repository linking shared-contracts via relative symlink
    sat_dir = tmp_path / "satellite"
    _init_git_repo(sat_dir, "main")
    os.symlink(
        os.path.relpath(hub_dir / "shared-contracts", sat_dir),
        sat_dir / "shared-contracts",
    )
    _write_text(
        sat_dir / ".agents" / "contract_map.json",
        json.dumps(
            {
                "schema_version": 1,
                "base_ref": "main",
                "domains": {
                    "nexus": {
                        "paths": ["src/ui/**", "pubspec.yaml"],
                    }
                },
                "waivers": [],
            },
            indent=2,
        )
        + "\n",
    )
    _write_text(
        sat_dir / "pubspec.yaml",
        "name: demo_workspace\nworkspace:\n  - packages/core\n",
    )
    _write_text(
        sat_dir / "test" / "workspace_manifest_parity_test.dart",
        "import 'dart:io';\n"
        "void main() {\n"
        "  final raw = File('pubspec.yaml').readAsStringSync();\n"
        "  if (!raw.contains('workspace')) throw StateError('missing workspace');\n"
        "}\n",
    )
    _write_text(
        sat_dir / "src" / "ui" / "Badge.tsx",
        "export function Badge(label: string): string {\n  return `[${label}]`;\n}\n",
    )
    _write_text(
        sat_dir / "src" / "pages" / "Home.tsx",
        'import { Badge } from "../ui/Badge";\n'
        'export const renderBanner = (): string => Badge("v1");\n',
    )
    _write_text(
        sat_dir / "tests" / "Badge.spec.ts",
        'import { Badge } from "../src/ui/Badge";\n'
        'if (Badge("ok") !== "[ok]") throw new Error("mismatch");\n',
    )
    _write_text(
        sat_dir / "tests" / "test_contract_gate.py",
        "import subprocess\n"
        "def test_contract_gate() -> None:\n"
        '    cmd = ["python3", "sync_contracts.py", "diff-check", "--json"]\n'
        '    assert "diff-check" in cmd and subprocess is not None\n',
    )
    _write_text(
        sat_dir / "docs" / "tracked_reference.md",
        "# Tracked Reference\n\nCommitted reference specification.\n",
    )
    design_doc = _write_text(
        sat_dir / "docs" / "design.md",
        "# Satellite Design\n\n"
        "## Table of Contents\n\n"
        "- [Overview](#overview)\n\n"
        "## Overview\n\n"
        "See [tracked reference](tracked_reference.md) for details.\n",
    )
    _commit_all(sat_dir, "Satellite baseline on main")

    # 3. Branch and modify pubspec.yaml, src/ui/Badge.tsx, and tests/test_contract_gate.py
    _git(sat_dir, "checkout", "-q", "-b", "feat/asdl-hp-05")
    _write_text(
        sat_dir / "pubspec.yaml",
        "name: demo_workspace\nworkspace:\n  - packages/core\n  - packages/badge\n",
    )
    _write_text(
        sat_dir / "src" / "ui" / "Badge.tsx",
        "export function Badge(label: string): string {\n  return `(${label})`;\n}\n",
    )
    _write_text(
        sat_dir / "tests" / "test_contract_gate.py",
        "import subprocess\n"
        "def test_contract_gate() -> None:\n"
        '    cmd = ["python3", "sync_contracts.py", "diff-check", "--base-ref", "main", "--json"]\n'
        '    assert "diff-check" in cmd and subprocess is not None\n',
    )

    # 4. Run sync_contracts.py brief -> committed-Hub ack -> commit -> diff-check
    brief_proc = _run_sync_contracts_cli(
        sat_dir,
        ["brief", "--repo-root", str(sat_dir), "--domain", "nexus"],
    )
    assert brief_proc.returncode == 0, brief_proc.stdout + brief_proc.stderr
    assert "UNREPRODUCIBLE_HUB_PROOF" not in brief_proc.stdout
    assert "UNREPRODUCIBLE_HUB_PROOF" not in brief_proc.stderr

    ack_proc = _run_sync_contracts_cli(
        sat_dir,
        ["ack", "--repo-root", str(sat_dir), "--domain", "nexus", "--all-rfcs"],
    )
    assert ack_proc.returncode == 0, ack_proc.stdout + ack_proc.stderr
    assert "UNREPRODUCIBLE_HUB_PROOF" not in ack_proc.stdout
    assert "UNREPRODUCIBLE_HUB_PROOF" not in ack_proc.stderr

    sync_state = json.loads(
        (sat_dir / ".agents" / "contract_sync.json").read_text(encoding="utf-8")
    )
    assert sync_state["domains"]["nexus"]["hub_commit_sha"] == hub_head_sha

    _commit_all(sat_dir, "Apply mapped satellite changes and fresh committed-Hub ack")

    diff_proc = _run_sync_contracts_cli(
        sat_dir,
        [
            "diff-check",
            "--repo-root",
            str(sat_dir),
            "--base-ref",
            "main",
            "--json",
        ],
    )
    assert diff_proc.returncode == 0, diff_proc.stdout + diff_proc.stderr
    assert "UNREPRODUCIBLE_HUB_PROOF" not in diff_proc.stdout
    assert "UNREPRODUCIBLE_HUB_PROOF" not in diff_proc.stderr
    diff_payload = json.loads(diff_proc.stdout)
    assert diff_payload["status"] == "PASS"
    assert diff_payload["warnings"] == []
    assert diff_payload["domains"][0]["domain"] == "nexus"
    assert diff_payload["domains"][0]["proof"] == "ack"

    # 5. Run polyglot check_code_impact.run_impact_analysis()
    report = check_code_impact.run_impact_analysis(
        root=sat_dir,
        files=["pubspec.yaml", "src/ui/Badge.tsx", "tests/test_contract_gate.py"],
        symbols=["Badge"],
        base_ref="main",
    )
    assert "test/workspace_manifest_parity_test.dart" in report.manifest_parity_tests
    assert "tests/test_contract_gate.py" in report.contract_gate_tests
    assert "src/pages/Home.tsx" in report.callers
    assert report.coverage["src/ui/Badge.tsx"]["has_test_file"] is True
    assert report.coverage["src/ui/Badge.tsx"]["test_file"] == "tests/Badge.spec.ts"
    assert report.coverage["pubspec.yaml"]["has_test_file"] is True

    # 6. Run check_document.check_file(..., require_toc=True, check_tracked_links=True)
    findings = check_document.check_file(
        design_doc,
        require_toc=True,
        check_tracked_links=True,
    )
    assert findings == [], f"Expected 0 doc findings, got: {findings}"

    assert _snapshot_devtool_state(REPO_ROOT) == pre_state


# ---------------------------------------------------------------------------
# ASDL-EC-05: Cross-subsystem C-B3-14 runtime acceptance
# ---------------------------------------------------------------------------


def test_asdl_ec_05_cross_subsystem_cb314_pb_allowlist_companion_and_quota_reload(
    tmp_path: Path,
) -> None:
    """[ASDL-EC-05] [Tier C - Integration] Cross-subsystem C-B3-14 acceptance verifies native .pb preservation, narrow process allowlist, ANTIGRAVITY_AGENT Visual Companion foreground env, and agy_quota sibling reload together."""
    pre_state = _snapshot_devtool_state(REPO_ROOT)

    auditor = _load_script_module("asdl_e2e_audit_account_block", AUDIT_SCRIPT)
    agy_quota = _load_script_module("asdl_e2e_agy_quota", AGY_QUOTA_SCRIPT)

    # 1. Isolated profile with native .pb trajectory + benign signedOut sentinel
    homes_dir = tmp_path / "antigravity_homes"
    uuid_pb = "11111111-2222-3333-4444-555555555555"
    profile_dir = _create_isolated_profile_with_pb_and_sentinel(
        homes_dir=homes_dir,
        profile_name="tran",
        email="tran@example.com",
        uuid_pb=uuid_pb,
        canonical_plist=auditor.CANONICAL_SECURITY_PLIST,
    )
    audit_res = auditor.audit_profile(str(profile_dir), "tran", {})
    assert audit_res["risk_level"] == "CLEAN", audit_res
    assert audit_res["stale_conversation_count"] == 0
    assert audit_res["vulnerabilities"]["stale_trajectories"] is False
    assert audit_res["vulnerabilities"]["stale_proto_summaries"] is False
    assert audit_res["vulnerabilities"]["identity_bleed"] is False
    assert (
        profile_dir / ".gemini" / "antigravity" / "conversations" / f"{uuid_pb}.pb"
    ).is_file()

    # 2. Narrow Antigravity executable allowlist rejects third-party LSPs & Docker VMs
    assert (
        auditor.is_antigravity_profile_process(
            "/Applications/Antigravity.app/Contents/Resources/app/extensions/"
            "antigravity/bin/language_server_macos_arm --user-data-dir "
            "/tmp/antigravity_homes/tran",
            "tran",
        )
        is True
    )
    assert (
        auditor.is_antigravity_profile_process(
            "/opt/homebrew/bin/yaml-language-server --stdio "
            "/tmp/antigravity_homes/tran/.gemini/antigravity/project.yaml",
            "tran",
        )
        is False
    )
    assert (
        auditor.is_antigravity_profile_process(
            "com.docker.virtualization --disk /tmp/antigravity_homes/tran/Docker.raw",
            "tran",
        )
        is False
    )
    assert (
        auditor.is_antigravity_profile_process(
            "/Applications/Antigravity.app/Contents/MacOS/Electron --user-data-dir "
            "/tmp/antigravity_homes/trananh",
            "tran",
        )
        is False
    )

    # 3. Visual Companion start-server.sh under ANTIGRAVITY_AGENT=1 with fake node shim
    proj_dir = tmp_path / "companion_proj"
    proj_dir.mkdir(parents=True)
    bin_dir = tmp_path / "fake_bin"
    bin_dir.mkdir(parents=True)
    capture_file = tmp_path / "node_env_capture.json"
    fake_node = bin_dir / "node"
    fake_node.write_text(
        f"#!{sys.executable}\n"
        "import json, os, pathlib, sys\n"
        f"out = pathlib.Path({str(capture_file)!r})\n"
        "out.write_text(\n"
        "    json.dumps({\n"
        '        "argv": sys.argv[1:],\n'
        '        "owner_pid": os.environ.get("BRAINSTORM_OWNER_PID"),\n'
        '        "owner_pid_present": "BRAINSTORM_OWNER_PID" in os.environ,\n'
        '        "brainstorm_dir": os.environ.get("BRAINSTORM_DIR", ""),\n'
        "    }),\n"
        '    encoding="utf-8",\n'
        ")\n",
        encoding="utf-8",
    )
    fake_node.chmod(
        fake_node.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
    )

    companion_env = os.environ.copy()
    companion_env["PATH"] = f"{bin_dir}:{companion_env.get('PATH', '')}"
    companion_env["ANTIGRAVITY_AGENT"] = "1"
    companion_env.pop("CODEX_CI", None)
    companion_env.pop("BRAINSTORM_OWNER_PID", None)

    start_proc = subprocess.run(
        ["bash", str(START_SERVER_SCRIPT), "--project-dir", str(proj_dir)],
        cwd=proj_dir,
        env=companion_env,
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert start_proc.returncode == 0, start_proc.stdout + start_proc.stderr
    assert capture_file.is_file(), (
        "Fake node shim did not run synchronously in foreground"
    )
    captured = json.loads(capture_file.read_text(encoding="utf-8"))
    assert captured["argv"] == ["server.cjs"]
    assert captured["owner_pid_present"] is True
    assert captured["owner_pid"] == ""
    assert captured["brainstorm_dir"].startswith(
        str(proj_dir / ".superpowers" / "brainstorm")
    )

    # 4. Isolated copy of _process_safety.py hot-reloaded via agy_quota._load_sibling_module()
    helper_dir = tmp_path / "isolated_helpers"
    helper_dir.mkdir(parents=True)
    helper_copy = helper_dir / "_process_safety.py"
    shutil.copy2(PROCESS_SAFETY_SCRIPT, helper_copy)
    base_source = helper_copy.read_text(encoding="utf-8")
    helper_copy.write_text(
        base_source + '\nASDL_E2E_REVISION = "rev_1"\n', encoding="utf-8"
    )
    mod_name = "asdl_e2e_isolated_process_safety"
    try:
        mod_v1 = agy_quota._load_sibling_module(mod_name, (helper_copy,))
        assert mod_v1 is not None
        assert mod_v1.ASDL_E2E_REVISION == "rev_1"
        assert (
            mod_v1.is_protected_host_or_vm_process(
                "com.docker.virtualization --disk /tmp/Docker.raw"
            )
            is True
        )

        prev_st = helper_copy.stat()
        updated_source = base_source + '\nASDL_E2E_REVISION = "rev_2_hot_reloaded"\n'
        helper_copy.write_text(updated_source, encoding="utf-8")
        bumped_ns = prev_st.st_mtime_ns + 5_000_000
        os.utime(helper_copy, ns=(bumped_ns, bumped_ns))

        mod_v2 = agy_quota._load_sibling_module(mod_name, (helper_copy,))
        assert mod_v2 is not None
        assert mod_v2 is not mod_v1
        assert mod_v2.ASDL_E2E_REVISION == "rev_2_hot_reloaded"
    finally:
        agy_quota._SIBLING_MOD_CACHE.pop(mod_name, None)
        sys.modules.pop(mod_name, None)

    assert _snapshot_devtool_state(REPO_ROOT) == pre_state


# ---------------------------------------------------------------------------
# ASDL-ST-05: Isolated obs-close, worktree-safe live store check, #2437 parity
# ---------------------------------------------------------------------------


def test_asdl_st_05_isolated_obs_close_live_store_audit_and_2437_field_merge(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[ASDL-ST-05] [Tier C - Integration] Isolated obs-close fixtures verify open-to-actioned archival preservation, worktree-safe resolve_log_dir checks active or archived entries when present, and #2437 code invariants hold."""
    pre_state = _snapshot_devtool_state(REPO_ROOT)

    olt = _load_script_module("asdl_e2e_observation_log_tools", OBS_LOG_TOOLS_SCRIPT)
    sc = _load_script_module("asdl_e2e_sync_contracts", SYNC_CONTRACTS_SCRIPT)

    # 1. Isolated tmp_path open -> actioned archival transition via close_observations()
    iso_log_dir = tmp_path / "skill-observations" / "observation-log"
    iso_log_dir.mkdir(parents=True)
    obs_2425 = _write_text(
        iso_log_dir / "2425-visual-companion-foreground.md",
        "---\n"
        "id: 2425\n"
        'title: "Visual Companion auto-foreground under ANTIGRAVITY_AGENT"\n'
        "status: open\n"
        "type: internal\n"
        "skill: [dev-brainstorming]\n"
        "siblings_checked: none\n"
        "date: 2026-12-18\n"
        "parked_until:\n"
        "---\n\n"
        "## Context\n\n"
        "Isolated fixture body for 2425.\n",
    )
    obs_2437 = _write_text(
        iso_log_dir / "2437-null-json-field-merge.md",
        "---\n"
        "id: 2437\n"
        'title: "Preserve concrete JSON field types across null array rows"\n'
        "status: open\n"
        "type: internal\n"
        "skill: [sync-shared-contracts]\n"
        "siblings_checked: none\n"
        "date: 2026-12-18\n"
        "parked_until:\n"
        "---\n\n"
        "## Context\n\n"
        "Isolated fixture body for 2437.\n",
    )
    assert olt.validate_observation_file(obs_2425, active_root=True) == []
    assert olt.validate_observation_file(obs_2437, active_root=True) == []

    archived_paths = olt.close_observations(
        ["2425", "2437"],
        resolution="Resolved in Wave C3a+C4c E2E fixture test",
        log_dir=iso_log_dir,
        resolved_date="2026-12-18",
    )
    assert len(archived_paths) == 2
    assert not obs_2425.exists()
    assert not obs_2437.exists()
    for arch_path in archived_paths:
        assert arch_path.parent == iso_log_dir / "archive"
        assert arch_path.is_file()
        assert olt.validate_observation_file(arch_path, active_root=False) == []
        fields, body = olt.parse_frontmatter_fields(
            arch_path.read_text(encoding="utf-8")
        )
        assert fields is not None
        assert fields["status"].scalar_value == "actioned"
        assert fields["resolved"].scalar_value == "2026-12-18"
        assert "Resolved in Wave C3a+C4c" in fields["resolution"].scalar_value
        assert "Isolated fixture body" in body
    assert (iso_log_dir / "archive" / ".id-floor").read_text(
        encoding="utf-8"
    ).strip() == "2437"

    # 2. Verify #2437 _merge_field_types & extract_json_fields invariants (commit 5766aff2)
    _, concrete_then_null = sc.extract_json_fields(
        {
            "rows": [
                {"cursor": "abc", "count": 4, "flag": True},
                {"cursor": None, "count": None, "flag": None},
            ]
        }
    )
    assert concrete_then_null["rows.cursor"] == "string"
    assert concrete_then_null["rows.count"] == "integer"
    assert concrete_then_null["rows.flag"] == "boolean"

    _, null_then_concrete = sc.extract_json_fields(
        {
            "rows": [
                {"cursor": None, "count": None, "score": None},
                {"cursor": "xyz", "count": 9, "score": 1.5},
            ]
        }
    )
    assert null_then_concrete["rows.cursor"] == "string"
    assert null_then_concrete["rows.count"] == "integer"
    assert null_then_concrete["rows.score"] == "number"

    merged: dict[str, str] = {"a": "string", "b": "unknown"}
    sc._merge_field_types(merged, {"a": "unknown", "b": "integer", "c": "unknown"})
    assert merged == {"a": "string", "b": "integer", "c": "unknown"}

    # 3. Verify fresh-clone absent observation-log resolution degrades cleanly
    monkeypatch.delenv("D3NEXUS_OBS_LOG", raising=False)
    fresh_repo = tmp_path / "fresh_clone"
    _init_git_repo(fresh_repo, "main")
    absent_resolved = olt.resolve_log_dir(cwd=fresh_repo, allow_pinned_fallback=False)
    assert absent_resolved is None or not absent_resolved.is_dir()

    # 4. Read-only validation of the repository's gitignored observation store (when present)
    live_log_dir = olt.resolve_log_dir(cwd=REPO_ROOT, allow_pinned_fallback=False)
    if live_log_dir is not None and live_log_dir.is_dir():
        archive_dir = live_log_dir / "archive"
        for obs_id in TRACKED_ASDL_OBS_IDS:
            active_matches = sorted(
                p
                for p in live_log_dir.glob(f"{obs_id}-*.md")
                if p.is_file() and not p.name.lower().endswith(".vi.md")
            )
            archive_matches = (
                sorted(
                    p
                    for p in archive_dir.glob(f"{obs_id}-*.md")
                    if p.is_file() and not p.name.lower().endswith(".vi.md")
                )
                if archive_dir.is_dir()
                else []
            )
            for active_path in active_matches:
                fields, _ = olt.parse_frontmatter_fields(
                    active_path.read_text(encoding="utf-8")
                )
                assert fields is not None, f"Missing frontmatter in {active_path}"
                status_val = fields["status"].scalar_value
                assert status_val in olt.ACTIVE_ROOT_STATUSES, (
                    f"Active observation {active_path.name} has invalid status {status_val!r}"
                )
            for arch_path in archive_matches:
                fields, _ = olt.parse_frontmatter_fields(
                    arch_path.read_text(encoding="utf-8")
                )
                assert fields is not None, f"Missing frontmatter in {arch_path}"
                status_val = fields["status"].scalar_value
                assert status_val in olt.VALID_STATUSES, (
                    f"Archived observation {arch_path.name} has invalid status {status_val!r}"
                )
                if status_val == "actioned":
                    res_field = fields.get("resolution")
                    assert res_field is not None and res_field.scalar_value.strip(), (
                        f"Actioned observation {arch_path.name} missing resolution metadata"
                    )

    assert _snapshot_devtool_state(REPO_ROOT) == pre_state


# ---------------------------------------------------------------------------
# ASDL-AR-05 (V1 RED target): Section 56 suite registration & doc lint
# ---------------------------------------------------------------------------


def test_asdl_ar_05_verify_sh_section_56_registers_all_five_asdl_suites_and_docs_pass_lint() -> (
    None
):
    """[ASDL-AR-05] [Tier C - Integration] scripts/verify.sh Section 56 registers all 5 ASDL integration suites and updated remediation and Visual Companion docs pass check_document.py."""
    suites = _parse_verify_sh_suites(VERIFY_SH)
    section_56 = [entry for entry in suites if entry[0] == "56"]

    assert section_56 == list(EXPECTED_SECTION_56_SUITES), (
        f"scripts/verify.sh Section '56' entries mismatch.\n"
        f"Expected: {list(EXPECTED_SECTION_56_SUITES)}\n"
        f"Actual:   {section_56}"
    )

    e2e_entries = [
        entry
        for entry in section_56
        if entry[2] == "tests/test_asdl_e2e_acceptance_integration.py"
    ]
    assert len(e2e_entries) == 1
    assert e2e_entries[0][4] is True

    for _sec, _mode, rel_path, _prio, _smoke in section_56:
        assert (REPO_ROOT / rel_path).is_file(), f"Registered suite missing: {rel_path}"

    verify_text = VERIFY_SH.read_text(encoding="utf-8")
    assert (
        "# 56. Account Safety, Document Linter, Quota Hot-Reload, "
        "Shared Contracts, and Impact Analysis suites"
    ) in verify_text

    check_document = _load_script_module(
        "asdl_e2e_check_document", CHECK_DOCUMENT_SCRIPT
    )
    remediation_findings = check_document.check_file(REMEDIATION_DOC)
    assert remediation_findings == [], (
        f"Expected 0 findings on {REMEDIATION_DOC}, got: {remediation_findings}"
    )

    visual_findings = check_document.check_file(VISUAL_COMPANION_DOC)
    assert visual_findings == [], (
        f"Expected 0 findings on {VISUAL_COMPANION_DOC}, got: {visual_findings}"
    )


# ---------------------------------------------------------------------------
# ASDL-FR-05: bash -n syntax validation and verify.sh --static-only governance
# ---------------------------------------------------------------------------


def test_asdl_fr_05_verify_sh_passes_bash_syntax_and_static_only_governance() -> None:
    """[ASDL-FR-05] [Tier C - Integration] scripts/verify.sh passes bash -n syntax validation and verify.sh --static-only exits 0 with Section 56 registered."""
    pre_state = _snapshot_devtool_state(REPO_ROOT)

    suites = _parse_verify_sh_suites(VERIFY_SH)
    suite_paths = [entry[2] for entry in suites]
    duplicates = sorted({p for p in suite_paths if suite_paths.count(p) > 1})
    assert duplicates == [], (
        f"Duplicate suite entries in scripts/verify.sh: {duplicates}"
    )

    bash_syntax = subprocess.run(
        ["bash", "-n", str(VERIFY_SH)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert bash_syntax.returncode == 0, bash_syntax.stdout + bash_syntax.stderr

    static_env = os.environ.copy()
    static_env["VERIFY_SH_ACTIVE"] = "1"
    static_proc = subprocess.run(
        ["bash", str(VERIFY_SH), "--static-only", "--quiet"],
        cwd=REPO_ROOT,
        env=static_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert static_proc.returncode == 0, static_proc.stdout + static_proc.stderr

    assert _snapshot_devtool_state(REPO_ROOT) == pre_state
