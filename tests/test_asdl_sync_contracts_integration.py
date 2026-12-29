"""Tier C integration tests for Task 03: Shared-Contract Sync Hardening.

Covers: ASDL-HP-03, ASDL-EC-03, ASDL-ST-03, ASDL-AR-03, ASDL-FR-03.
"""

from __future__ import annotations

import fnmatch
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any
from unittest.mock import patch

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SYNC_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "sync-shared-contracts"
    / "resources"
    / "scripts"
    / "sync_contracts.py"
)
STATE_SNAPSHOT_EXCLUDES = (
    "quality_active.json",
    ".quality_active.lock",
    "*.lock",
    "*.tmp",
)

_SC_CACHE: Any | None = None


def _load_sync_contracts() -> Any:
    """Load sync_contracts.py directly from this worktree."""
    global _SC_CACHE
    if _SC_CACHE is not None:
        return _SC_CACHE
    spec = importlib.util.spec_from_file_location("asdl_sync_contracts", SYNC_SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["asdl_sync_contracts"] = mod
    spec.loader.exec_module(mod)
    _SC_CACHE = mod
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


def _git_env() -> dict[str, str]:
    """Return isolated git environment free of host global/system configs."""
    env = os.environ.copy()
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    return env


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=_git_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"git {' '.join(args)} failed in {cwd}: {res.stderr}"
    return res.stdout.strip()


def _init_git_repo(repo_dir: Path, branch: str = "main") -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    _git(repo_dir, "init", "-q", "-b", branch)
    _git(repo_dir, "config", "user.email", "asdl-test@example.com")
    _git(repo_dir, "config", "user.name", "ASDL Test Runner")


def _commit_all(repo_dir: Path, message: str) -> str:
    _git(repo_dir, "add", "-A")
    _git(repo_dir, "commit", "-q", "-m", message)
    return _git(repo_dir, "rev-parse", "HEAD")


def _scaffold_contracts(
    target_dir: Path,
    domain: str = "nexus",
    *,
    version: str = "1.0.0",
    extra_rfcs: str = "",
    json_payload: str | None = None,
) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    payload_block = (
        json_payload
        if json_payload is not None
        else '{\n  "item_id": "itm_1",\n  "cursor_token": null\n}'
    )
    (target_dir / "api_contract.md").write_text(
        f"# API Contract: {domain}\n\n"
        f"- **Domain**: `{domain}`\n"
        f"- **Version**: `{version}`\n\n"
        "## 2. Authentication and Headers\n"
        "| Header | Type | Required | Description |\n"
        "|---|---|---|---|\n"
        "| Authorization | String | Yes | Bearer token |\n\n"
        "## 3. Endpoints Matrix\n"
        "| Method | Endpoint | Auth | Purpose |\n"
        "|---|---|---|---|\n"
        f"| GET | /api/v1/{domain}/status | Public | Health check |\n"
        f"| POST | /api/v1/{domain}/sync | Authorization | Trigger sync |\n\n"
        "## 4. Payload Schemas\n"
        f"```json\n{payload_block}\n```\n",
        encoding="utf-8",
    )
    (target_dir / "architecture_and_flow.md").write_text(
        f"# Architecture and Flow: {domain}\n\n"
        "## 2. Pipeline Steps\n"
        "1. **Receive**: Accept request.\n"
        "2. **Respond**: Emit response.\n",
        encoding="utf-8",
    )
    (target_dir / "gaps_and_rfcs.md").write_text(
        f"# Gaps and RFCs Ledger: {domain}\n\n"
        "## 2. Active RFC Ledger\n"
        "| RFC ID | Title | Proposing Repo | Status | Target Release | Breaking? |\n"
        "|---|---|---|---|---|---|\n"
        "| RFC-001 | Baseline contract | Hub | Approved | 1.0.0 | No |\n"
        f"{extra_rfcs}",
        encoding="utf-8",
    )


def _run_cli_inproc(sc: Any, argv: list[str]) -> tuple[int, str, str]:
    out_buf = io.StringIO()
    err_buf = io.StringIO()
    with patch("sys.stdout", out_buf), patch("sys.stderr", err_buf):
        rc = sc.main(argv)
    return int(rc), out_buf.getvalue(), err_buf.getvalue()


def _run_cli_subprocess(cwd: Path, argv: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SYNC_SCRIPT), *argv],
        cwd=cwd,
        env=_git_env(),
        capture_output=True,
        text=True,
        check=False,
    )


# ---------------------------------------------------------------------------
# ASDL-HP-03: Separate PENDING_RFCS from DRIFT_DETECTED
# ---------------------------------------------------------------------------


def test_asdl_hp_03_pending_rfcs_separated_from_drift_detected(
    tmp_path: Path,
) -> None:
    """[ASDL-HP-03] [Tier C - Integration] sync_contracts separates PENDING_RFCS
    from DRIFT_DETECTED when canonical files match the watermark while keeping
    --strict non-zero with strict_failure_reason.
    """
    sc = _load_sync_contracts()
    pre_state = _snapshot_devtool_state(REPO_ROOT)

    hub_dir = tmp_path / "hub"
    _init_git_repo(hub_dir, "main")
    hub_domain = hub_dir / "shared-contracts" / "nexus"
    _scaffold_contracts(
        hub_domain,
        "nexus",
        extra_rfcs="| RFC-042 | Streaming delta feed | Satellite | Open | 1.1.0 | No |\n",
    )
    _commit_all(hub_dir, "Hub initial contracts with RFC-001 and RFC-042")

    sat_dir = tmp_path / "satellite"
    _init_git_repo(sat_dir, "main")
    os.symlink(os.path.relpath(hub_domain, sat_dir), sat_dir / "shared-contracts")

    # Acknowledge only RFC-001 so canonical hashes match watermark while RFC-042 stays pending
    rc_ack, _, err_ack = _run_cli_inproc(
        sc,
        [
            "ack",
            "--repo-root",
            str(sat_dir),
            "--domain",
            "nexus",
            "--rfc",
            "RFC-001",
            "--allow-on-base",
        ],
    )
    assert rc_ack == 0, err_ack

    # 1. check --json exits 0 with PENDING_RFCS, files_in_sync=True, has_drift=False, pending_rfc_count=1
    rc_chk, out_chk, _ = _run_cli_inproc(
        sc, ["check", "--repo-root", str(sat_dir), "--domain", "nexus", "--json"]
    )
    assert rc_chk == 0
    payload_chk = json.loads(out_chk)
    assert payload_chk["status"] == "PENDING_RFCS"
    assert payload_chk["files_in_sync"] is True
    assert payload_chk["has_drift"] is False
    assert payload_chk["pending_rfc_count"] == 1
    assert payload_chk["pending_rfcs"] == ["RFC-042"]

    # Human text mode also reports PENDING_RFCS cleanly
    rc_txt, out_txt, _ = _run_cli_inproc(
        sc, ["check", "--repo-root", str(sat_dir), "--domain", "nexus"]
    )
    assert rc_txt == 0
    assert "PENDING_RFCS" in out_txt
    assert "RFC-042" in out_txt

    # 2. check --strict --json exits 1 with strict_failure_reason == 'pending_rfcs'
    rc_strict, out_strict, _ = _run_cli_inproc(
        sc,
        [
            "check",
            "--repo-root",
            str(sat_dir),
            "--domain",
            "nexus",
            "--strict",
            "--json",
        ],
    )
    assert rc_strict == 1
    payload_strict = json.loads(out_strict)
    assert payload_strict["status"] == "PENDING_RFCS"
    assert payload_strict["files_in_sync"] is True
    assert payload_strict["has_drift"] is False
    assert payload_strict["pending_rfc_count"] == 1
    assert payload_strict["strict_failure_reason"] == "pending_rfcs"

    # Human text mode under --strict reports failure reason
    rc_strict_txt, out_strict_txt, _ = _run_cli_inproc(
        sc, ["check", "--repo-root", str(sat_dir), "--domain", "nexus", "--strict"]
    )
    assert rc_strict_txt == 1
    assert "PENDING_RFCS" in out_strict_txt
    assert "pending_rfcs" in out_strict_txt

    # 3. brief renders PENDING_RFCS
    brief_path = sat_dir / "pending_brief.md"
    rc_brief, _, err_brief = _run_cli_inproc(
        sc,
        [
            "brief",
            "--repo-root",
            str(sat_dir),
            "--domain",
            "nexus",
            "--output",
            str(brief_path),
        ],
    )
    assert rc_brief == 0, err_brief
    brief_md = brief_path.read_text(encoding="utf-8")
    assert "`PENDING_RFCS`" in brief_md

    # 4. Modifying api_contract.md without ack transitions status to DRIFT_DETECTED
    api_path = hub_domain / "api_contract.md"
    api_path.write_text(
        api_path.read_text(encoding="utf-8")
        + "| DELETE | /api/v1/nexus/items/{id} | Authorization | Delete item |\n",
        encoding="utf-8",
    )

    rc_drift, out_drift, _ = _run_cli_inproc(
        sc,
        [
            "check",
            "--repo-root",
            str(sat_dir),
            "--domain",
            "nexus",
            "--strict",
            "--json",
        ],
    )
    assert rc_drift == 1
    payload_drift = json.loads(out_drift)
    assert payload_drift["status"] == "DRIFT_DETECTED"
    assert payload_drift["files_in_sync"] is False
    assert payload_drift["has_drift"] is True
    assert payload_drift["strict_failure_reason"] == "contract_drift"

    # Checkout live .devtool/state/ remains untouched
    assert _snapshot_devtool_state(REPO_ROOT) == pre_state


# ---------------------------------------------------------------------------
# ASDL-EC-03: Bounded git ls-files -z scan (2 MiB) & #2437 unknown -> concrete
# ---------------------------------------------------------------------------


def test_asdl_ec_03_bounded_git_ls_files_scan_and_2437_unknown_to_concrete_parity(
    tmp_path: Path,
) -> None:
    """[ASDL-EC-03] [Tier C - Integration] sync_contracts scan_target_codebase
    bounds git ls-files -z scans to 2 MiB skipping .gitignore-excluded .venv and
    data trees while preserving #2437 unknown-to-concrete field parity.
    """
    sc = _load_sync_contracts()

    assert sc.MAX_SCAN_FILE_BYTES == 2 * 1024 * 1024
    assert ".venv" in sc.EXCLUDED_DIRS
    assert "data" in sc.EXCLUDED_DIRS

    # 1. Build git Satellite repository with ignored .venv/ and data/ poison trees + > 2.5 MiB untracked file
    sat_git = tmp_path / "sat_git"
    _init_git_repo(sat_git, "main")
    (sat_git / ".gitignore").write_text(".venv/\ndata/\n", encoding="utf-8")

    src_dir = sat_git / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "client.py").write_text(
        'def call_sync(client):\n    return client.get("/v1/sync")\n',
        encoding="utf-8",
    )
    _commit_all(sat_git, "Track src/client.py and .gitignore")

    # Ignored .venv/ and data/ with >3 MiB noise plus poison route tokens
    venv_dir = sat_git / ".venv" / "lib" / "site-packages"
    venv_dir.mkdir(parents=True)
    (venv_dir / "poison.py").write_text(
        'POISON = "/v1/poison"\n' + ("# pad\n" * 600_000),
        encoding="utf-8",
    )
    data_dir = sat_git / "data" / "raw"
    data_dir.mkdir(parents=True)
    (data_dir / "poison_dataset.json").write_text(
        '{"route": "/v1/poison", "pad": "' + ("x" * (3 * 1024 * 1024)) + '"}\n',
        encoding="utf-8",
    )

    # Untracked > 2.5 MiB oversized file in src/
    (src_dir / "huge_generated.py").write_text(
        'OVERSIZED = "/v1/oversized"\n' + ("# " + ("a" * 98) + "\n") * 27_000,
        encoding="utf-8",
    )
    assert (src_dir / "huge_generated.py").stat().st_size > 2_500_000

    # Also build a non-git copy to test bounded os.walk fallback
    sat_nongit = tmp_path / "sat_nongit"
    shutil.copytree(sat_git, sat_nongit, ignore=shutil.ignore_patterns(".git"))
    assert not (sat_nongit / ".git").exists()

    endpoints = ["GET /v1/sync", "GET /v1/poison", "GET /v1/oversized"]

    for label, target_root in (("git", sat_git), ("non-git", sat_nongit)):
        t0 = time.monotonic()
        res = sc.scan_target_codebase(target_root, endpoints, [], [])
        elapsed = time.monotonic() - t0
        assert elapsed < 1.5, f"{label} scan exceeded 1.5s: {elapsed:.3f}s"
        assert res["GET /v1/sync"] == "FOUND_IN_CODE", f"{label}: {res}"
        assert res["GET /v1/poison"] == "MISSING_IN_CODE", f"{label}: {res}"
        assert res["GET /v1/oversized"] == "MISSING_IN_CODE", f"{label}: {res}"

    # Verify lossless early-exit stops reading files once all targets are matched
    for idx in range(25):
        (src_dir / f"extra_{idx:02d}.py").write_text(
            f"EXTRA_{idx} = {idx}\n", encoding="utf-8"
        )
    early_res = sc.scan_target_codebase(sat_git, ["GET /v1/sync"], [], [])
    assert early_res == {"GET /v1/sync": "FOUND_IN_CODE"}

    # 2. Verify #2437 unknown -> concrete parity under --ignore-unacked-out-of-scope
    hub_dir = tmp_path / "hub_2437"
    _init_git_repo(hub_dir, "main")
    hub_dom = hub_dir / "shared-contracts" / "nexus"
    _scaffold_contracts(
        hub_dom,
        "nexus",
        version="1.0.0",
        json_payload='{\n  "item_id": "itm_1",\n  "cursor_token": null\n}',
    )
    _commit_all(hub_dir, "Baseline with null cursor_token (unknown)")

    sat_2437 = tmp_path / "sat_2437"
    _init_git_repo(sat_2437, "main")
    os.symlink(os.path.relpath(hub_dom, sat_2437), sat_2437 / "shared-contracts")
    rc_ack0, _, err_ack0 = _run_cli_inproc(
        sc,
        [
            "ack",
            "--repo-root",
            str(sat_2437),
            "--domain",
            "nexus",
            "--rfc",
            "RFC-001",
            "--allow-on-base",
        ],
    )
    assert rc_ack0 == 0, err_ack0

    # Hub evolves cursor_token from null ("unknown") -> " concrete " ("string") outside acked scope
    _scaffold_contracts(
        hub_dom,
        "nexus",
        version="1.1.0",
        extra_rfcs="| RFC-002 | Wave 0 additive field | Hub | Accepted | 1.1.0 | No |\n",
        json_payload='{\n  "item_id": "itm_1",\n  "cursor_token": " concrete "\n}',
    )
    _commit_all(hub_dir, "Evolve cursor_token unknown -> string")

    rc_2437, out_2437, err_2437 = _run_cli_inproc(
        sc,
        [
            "check",
            "--repo-root",
            str(sat_2437),
            "--domain",
            "nexus",
            "--rfc",
            "RFC-001",
            "--ignore-unacked-out-of-scope",
            "--strict",
            "--json",
        ],
    )
    assert rc_2437 == 0, out_2437 + err_2437
    assert json.loads(out_2437)["status"] == "IN_SYNC"

    # Concrete breaking wire-type change (string -> integer) still fails closed
    rc_ack1, _, err_ack1 = _run_cli_inproc(
        sc,
        [
            "ack",
            "--repo-root",
            str(sat_2437),
            "--domain",
            "nexus",
            "--rfc",
            "RFC-001",
            "--allow-on-base",
        ],
    )
    assert rc_ack1 == 0, err_ack1
    _scaffold_contracts(
        hub_dom,
        "nexus",
        version="2.0.0",
        extra_rfcs="| RFC-002 | Wave 0 additive field | Hub | Accepted | 1.1.0 | No |\n",
        json_payload='{\n  "item_id": "itm_1",\n  "cursor_token": 999\n}',
    )
    _commit_all(hub_dir, "Breaking type change string -> integer")
    rc_break, _, _ = _run_cli_inproc(
        sc,
        [
            "check",
            "--repo-root",
            str(sat_2437),
            "--domain",
            "nexus",
            "--rfc",
            "RFC-001",
            "--ignore-unacked-out-of-scope",
            "--strict",
        ],
    )
    assert rc_break == 1


# ---------------------------------------------------------------------------
# ASDL-ST-03: Container/domain symlinks, single-read committed ack, warnings
# ---------------------------------------------------------------------------


def test_asdl_st_03_symlink_topologies_committed_hub_ack_and_reproducibility_warnings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[ASDL-ST-03] [Tier C - Integration] sync_contracts resolves Satellite
    container and domain symlinks across root and nested worktrees, binds cmd_ack
    to single-read committed Hub bytes, and warns on unreproducible Hub commits.
    """
    sc = _load_sync_contracts()

    hub_dir = tmp_path / "hub"
    _init_git_repo(hub_dir, "main")
    hub_nexus = hub_dir / "shared-contracts" / "nexus"
    _scaffold_contracts(hub_nexus, "nexus", version="1.0.0")
    initial_hub_sha = _commit_all(hub_dir, "Hub initial nexus contract")

    # Container-symlinked Satellite (shared-contracts -> ../hub/shared-contracts) + nested worktree
    sat_container = tmp_path / "sat_container"
    _init_git_repo(sat_container, "main")
    (sat_container / ".gitignore").write_text(".worktrees/\n", encoding="utf-8")
    os.symlink(
        os.path.relpath(hub_dir / "shared-contracts", sat_container),
        sat_container / "shared-contracts",
    )
    (sat_container / ".agents").mkdir(parents=True)
    contract_map = {
        "schema_version": 1,
        "base_ref": "main",
        "domains": {"nexus": {"paths": ["src/api/**"]}},
        "waivers": [],
    }
    (sat_container / ".agents" / "contract_map.json").write_text(
        json.dumps(contract_map, indent=2) + "\n", encoding="utf-8"
    )
    (sat_container / "src" / "api").mkdir(parents=True)
    (sat_container / "src" / "api" / "dto.py").write_text("V = 1\n", encoding="utf-8")
    _commit_all(sat_container, "Container satellite baseline")

    wt_container = sat_container / ".worktrees" / "epic_demo"
    wt_container.parent.mkdir(parents=True, exist_ok=True)
    _git(
        sat_container,
        "worktree",
        "add",
        "-q",
        "-b",
        "feat/epic-demo",
        str(wt_container),
        "main",
    )

    # Domain-symlinked Satellite (shared-contracts -> ../hub/shared-contracts/nexus)
    sat_domain = tmp_path / "sat_domain"
    _init_git_repo(sat_domain, "main")
    os.symlink(
        os.path.relpath(hub_nexus, sat_domain),
        sat_domain / "shared-contracts",
    )
    (sat_domain / ".agents").mkdir(parents=True)
    (sat_domain / ".agents" / "contract_map.json").write_text(
        json.dumps(contract_map, indent=2) + "\n", encoding="utf-8"
    )
    (sat_domain / "src" / "api").mkdir(parents=True)
    (sat_domain / "src" / "api" / "dto.py").write_text("V = 1\n", encoding="utf-8")
    _commit_all(sat_domain, "Domain satellite baseline")

    # Verify topology & default domain inference across container (root + worktree) and domain symlinks
    for sat_root in (sat_container, wt_container, sat_domain):
        assert sc.resolve_default_domain(sat_root) == "nexus"
        topo = sc.resolve_topology(sat_root, "nexus")
        assert topo["mode"] == "satellite"
        assert topo["contract_dir"].resolve() == hub_nexus.resolve()

    # Step (1a): Pre-existing uncommitted edit in Hub -> ack fails closed without writing watermark
    api_file = hub_nexus / "api_contract.md"
    orig_api = api_file.read_text(encoding="utf-8")
    dirty_api = orig_api + "\n<!-- uncommitted hub edit -->\n"
    api_file.write_text(dirty_api, encoding="utf-8")

    sync_json_container = sat_container / ".agents" / "contract_sync.json"
    assert not sync_json_container.exists()

    proc_dirty = _run_cli_subprocess(
        sat_container,
        [
            "ack",
            "--repo-root",
            str(sat_container),
            "--domain",
            "nexus",
            "--all-rfcs",
            "--allow-on-base",
        ],
    )
    assert proc_dirty.returncode == 1
    assert "ERROR: UNCOMMITTED_HUB_CONTRACTS" in proc_dirty.stderr
    assert not sync_json_container.exists()

    # Step (1b): Interleaved Hub byte mutation between inspect_hub_git_state and byte verification
    api_file.write_text(orig_api, encoding="utf-8")
    orig_inspect = sc.inspect_hub_git_state

    def _inspect_then_mutate(contract_dir: Path) -> dict[str, Any]:
        state = orig_inspect(contract_dir)
        api_file.write_text(
            orig_api + "\n<!-- interleaved race edit -->\n", encoding="utf-8"
        )
        return state

    with monkeypatch.context() as mp:
        mp.setattr(sc, "inspect_hub_git_state", _inspect_then_mutate)
        rc_race, _, err_race = _run_cli_inproc(
            sc,
            [
                "ack",
                "--repo-root",
                str(sat_container),
                "--domain",
                "nexus",
                "--all-rfcs",
                "--allow-on-base",
            ],
        )
    assert rc_race == 1
    assert "ERROR: UNCOMMITTED_HUB_CONTRACTS" in err_race
    assert not sync_json_container.exists()

    # Step (2): Dirty Hub with --allow-uncommitted-hub records 'uncommitted' and emits UNREPRODUCIBLE_HUB_PROOF
    api_file.write_text(dirty_api, encoding="utf-8")
    _git(sat_container, "checkout", "-q", "-b", "feat/uncommitted-proof")
    (sat_container / "src" / "api" / "dto.py").write_text("V = 2\n", encoding="utf-8")

    rc_allow, _, err_allow = _run_cli_inproc(
        sc,
        [
            "ack",
            "--repo-root",
            str(sat_container),
            "--domain",
            "nexus",
            "--all-rfcs",
            "--allow-uncommitted-hub",
        ],
    )
    assert rc_allow == 0, err_allow
    state_uncomm = json.loads(sync_json_container.read_text(encoding="utf-8"))
    dom_uncomm = state_uncomm["domains"]["nexus"]
    assert dom_uncomm["hub_commit_sha"] == "uncommitted"
    for fn in sc.CANONICAL_FILES:
        expected_hash = sc.compute_file_hash(hub_nexus / fn)
        assert dom_uncomm["file_hashes"][fn].startswith("sha256:")
        assert dom_uncomm["file_hashes"][fn] == expected_hash

    _commit_all(sat_container, "Satellite ack with uncommitted hub override")

    # check --json emits WARNING: UNREPRODUCIBLE_HUB_PROOF in warnings array
    rc_chk_u, out_chk_u, err_chk_u = _run_cli_inproc(
        sc, ["check", "--repo-root", str(sat_container), "--domain", "nexus", "--json"]
    )
    assert rc_chk_u == 0
    chk_u_data = json.loads(out_chk_u)
    assert any(
        "WARNING: UNREPRODUCIBLE_HUB_PROOF" in w for w in chk_u_data["warnings"]
    ), chk_u_data
    assert "WARNING: UNREPRODUCIBLE_HUB_PROOF" in err_chk_u

    # diff-check (JSON and text) emits WARNING: UNREPRODUCIBLE_HUB_PROOF
    rc_dc_u, out_dc_u, err_dc_u = _run_cli_inproc(
        sc, ["diff-check", "--repo-root", str(sat_container), "--json"]
    )
    assert rc_dc_u == 0, out_dc_u
    dc_u_data = json.loads(out_dc_u)
    assert dc_u_data["status"] == "PASS"
    assert any(
        "WARNING: UNREPRODUCIBLE_HUB_PROOF" in w for w in dc_u_data["warnings"]
    ), dc_u_data
    assert "WARNING: UNREPRODUCIBLE_HUB_PROOF" in err_dc_u

    rc_dc_txt, _, err_dc_txt = _run_cli_inproc(
        sc, ["diff-check", "--repo-root", str(sat_container)]
    )
    assert rc_dc_txt == 0
    assert "WARNING: UNREPRODUCIBLE_HUB_PROOF" in err_dc_txt

    # Reproducibility check also warns when a 40-hex recorded SHA lacks the live file bytes
    stale_sha_dom = dict(dom_uncomm)
    stale_sha_dom["hub_commit_sha"] = initial_hub_sha
    stale_warnings = sc.check_hub_commit_reproducibility(
        hub_nexus,
        stale_sha_dom,
        {fn: sc.compute_file_hash(hub_nexus / fn) for fn in sc.CANONICAL_FILES},
    )
    assert any("WARNING: UNREPRODUCIBLE_HUB_PROOF" in w for w in stale_warnings)

    # Step (3): Commit Hub edit, then clean ack across container (root + worktree) & domain symlinks
    committed_hub_sha = _commit_all(hub_dir, "Commit Hub nexus edit")
    assert len(committed_hub_sha) == 40 and committed_hub_sha != initial_hub_sha

    # 3a. Container root (clean ack)
    rc_ack_c, _, err_ack_c = _run_cli_inproc(
        sc,
        [
            "ack",
            "--repo-root",
            str(sat_container),
            "--domain",
            "nexus",
            "--all-rfcs",
            "--allow-on-base",
        ],
    )
    assert rc_ack_c == 0, err_ack_c
    state_c = json.loads(sync_json_container.read_text(encoding="utf-8"))
    assert state_c["domains"]["nexus"]["hub_commit_sha"] == committed_hub_sha
    for fn in sc.CANONICAL_FILES:
        assert state_c["domains"]["nexus"]["file_hashes"][fn] == sc.compute_file_hash(
            hub_nexus / fn
        )
    _commit_all(sat_container, "Container clean committed ack")

    # 3b. Container nested worktree (clean ack)
    (wt_container / "src" / "api" / "dto.py").write_text("V = 3\n", encoding="utf-8")
    rc_ack_wt, _, err_ack_wt = _run_cli_inproc(
        sc,
        [
            "ack",
            "--repo-root",
            str(wt_container),
            "--domain",
            "nexus",
            "--all-rfcs",
            "--allow-on-base",
        ],
    )
    assert rc_ack_wt == 0, err_ack_wt
    state_wt = json.loads(
        (wt_container / ".agents" / "contract_sync.json").read_text(encoding="utf-8")
    )
    assert state_wt["domains"]["nexus"]["hub_commit_sha"] == committed_hub_sha
    _commit_all(wt_container, "Worktree clean committed ack")

    # 3c. Domain symlink WITH --allow-uncommitted-hub on a CLEAN committed Hub preserves committed 40-hex SHA
    _git(sat_domain, "checkout", "-q", "-b", "feat/clean-domain")
    (sat_domain / "src" / "api" / "dto.py").write_text("V = 4\n", encoding="utf-8")
    rc_ack_d, _, err_ack_d = _run_cli_inproc(
        sc,
        [
            "ack",
            "--repo-root",
            str(sat_domain),
            "--domain",
            "nexus",
            "--all-rfcs",
            "--allow-uncommitted-hub",
        ],
    )
    assert rc_ack_d == 0, err_ack_d
    state_d = json.loads(
        (sat_domain / ".agents" / "contract_sync.json").read_text(encoding="utf-8")
    )
    assert state_d["domains"]["nexus"]["hub_commit_sha"] == committed_hub_sha
    for fn in sc.CANONICAL_FILES:
        assert state_d["domains"]["nexus"]["file_hashes"][fn] == sc.compute_file_hash(
            hub_nexus / fn
        )
    _commit_all(sat_domain, "Domain clean committed ack")

    # All three topologies report IN_SYNC / PASS with 0 warnings
    for sat_root in (sat_container, wt_container, sat_domain):
        rc_c, out_c, err_c = _run_cli_inproc(
            sc, ["check", "--repo-root", str(sat_root), "--domain", "nexus", "--json"]
        )
        assert rc_c == 0, out_c + err_c
        data_c = json.loads(out_c)
        assert data_c["status"] == "IN_SYNC"
        assert data_c["warnings"] == []
        assert "UNREPRODUCIBLE_HUB_PROOF" not in err_c

        rc_d, out_d, err_d = _run_cli_inproc(
            sc, ["diff-check", "--repo-root", str(sat_root), "--json"]
        )
        assert rc_d == 0, out_d + err_d
        data_d = json.loads(out_d)
        assert data_d["status"] == "PASS"
        assert data_d["warnings"] == []
        assert "UNREPRODUCIBLE_HUB_PROOF" not in err_d


# ---------------------------------------------------------------------------
# ASDL-AR-03: Tiered watermark-pinning test detection and --fail-on-pinned-tests
# ---------------------------------------------------------------------------


def test_asdl_ar_03_watermark_pinning_test_detection_and_fail_flag(
    tmp_path: Path,
) -> None:
    """[ASDL-AR-03] [Tier C - Integration] sync_contracts
    detect_watermark_pinning_tests filters synthetic 40-hex fixtures and gates
    --fail-on-pinned-tests strictly on high-confidence live-repo pins.
    """
    sc = _load_sync_contracts()

    prev_sha_sample = "8f4b2c91e3d7056a1c4e9b2071d3f8a65c2e4190"
    new_sha_sample = "3c079eeb41a8d62f905c1e73b4a908d2f6e1c547"
    unrelated_real_sha = "4d9e8a71b2c50f63a8e19d47c2b6058e1f3a7c92"

    # Synthetic SHA filter unit checks
    assert sc._is_synthetic_hex_sha("short") is True
    assert sc._is_synthetic_hex_sha("a" * 40) is True
    assert sc._is_synthetic_hex_sha("0" * 40) is True
    assert sc._is_synthetic_hex_sha("deadbeef" * 5) is True
    assert sc._is_synthetic_hex_sha("cafebabe" * 5) is True
    assert sc._is_synthetic_hex_sha("0123456789abcdef" + "0" * 24) is True
    assert sc._is_synthetic_hex_sha("a1b2c3d4e5f6" + "0" * 28) is True
    assert sc._is_synthetic_hex_sha("ab" * 20) is True
    assert sc._is_synthetic_hex_sha("abcd" * 10) is True
    assert sc._is_synthetic_hex_sha("12345678" * 5) is True
    assert sc._is_synthetic_hex_sha(prev_sha_sample) is False
    assert sc._is_synthetic_hex_sha(new_sha_sample) is False
    assert sc._is_synthetic_hex_sha(unrelated_real_sha) is False

    # Build git Hub + Satellite repository
    hub_dir = tmp_path / "hub"
    _init_git_repo(hub_dir, "main")
    hub_dom = hub_dir / "shared-contracts" / "nexus"
    _scaffold_contracts(hub_dom, "nexus", version="1.0.0")
    hub_sha_1 = _commit_all(hub_dir, "Hub v1")

    sat_dir = tmp_path / "sat"
    _init_git_repo(sat_dir, "main")
    os.symlink(os.path.relpath(hub_dom, sat_dir), sat_dir / "shared-contracts")
    tests_dir = sat_dir / "tests"
    tests_dir.mkdir(parents=True)

    # (1) Synthetic + tmp_path mock schema test -> must produce 0 matches
    (tests_dir / "test_mock_schema.py").write_text(
        "def test_mock_schema(tmp_path):\n"
        '    fake_a = "a" * 40\n'
        f'    lit_a = "{"a" * 40}"\n'
        f'    lit_0 = "{"0" * 40}"\n'
        f'    lit_dead = "{"deadbeef" * 5}"\n'
        '    mock_file = tmp_path / "contract_sync.json"\n'
        '    mock_file.write_text(f\'{{"hub_commit_sha": "{{lit_dead}}"}}\')\n'
        "    assert fake_a == lit_a and lit_0 != lit_dead\n",
        encoding="utf-8",
    )

    # (2) Unbound heuristic allow-list test -> confidence == 'advisory'
    (tests_dir / "test_advisory_allowlist.py").write_text(
        "ALLOWED_SHAS = {\n"
        f'    "hub_commit_sha": "{unrelated_real_sha}",\n'
        "}\n"
        "def test_allowlist_has_sha():\n"
        '    assert len(ALLOWED_SHAS["hub_commit_sha"]) == 40\n',
        encoding="utf-8",
    )
    _commit_all(sat_dir, "Add mock schema and advisory allowlist tests")

    # Initial ack at hub_sha_1
    rc_init, _, err_init = _run_cli_inproc(
        sc,
        [
            "ack",
            "--repo-root",
            str(sat_dir),
            "--domain",
            "nexus",
            "--all-rfcs",
            "--allow-on-base",
        ],
    )
    assert rc_init == 0, err_init

    # First Hub transition (only (1) and (2) present)
    _scaffold_contracts(hub_dom, "nexus", version="1.1.0")
    hub_sha_2 = _commit_all(hub_dir, "Hub v2")
    assert hub_sha_2 != hub_sha_1

    direct_matches_12 = sc.detect_watermark_pinning_tests(
        sat_dir,
        prev_hub_sha=prev_sha_sample,
        new_hub_sha=new_sha_sample,
        prev_snapshot_id="sha256:" + "1" * 64,
        new_snapshot_id="sha256:" + "2" * 64,
    )
    by_path_12 = {m["path"]: m for m in direct_matches_12}
    assert "tests/test_mock_schema.py" not in by_path_12
    assert "tests/test_advisory_allowlist.py" in by_path_12
    assert by_path_12["tests/test_advisory_allowlist.py"]["confidence"] == "advisory"

    rc_fail_12, _, err_fail_12 = _run_cli_inproc(
        sc,
        [
            "ack",
            "--repo-root",
            str(sat_dir),
            "--domain",
            "nexus",
            "--all-rfcs",
            "--fail-on-pinned-tests",
            "--allow-on-base",
        ],
    )
    assert rc_fail_12 == 0, err_fail_12
    assert "WARNING: WATERMARK_PINNING_TESTS_DETECTED" in err_fail_12
    assert "tests/test_advisory_allowlist.py" in err_fail_12
    assert "confidence=advisory" in err_fail_12
    assert "tests/test_mock_schema.py" not in err_fail_12

    # (3) Add live-repo pin asserting hub_sha_2 against .agents/contract_sync.json
    (tests_dir / "test_live_pin.py").write_text(
        "import json\n"
        "from pathlib import Path\n\n"
        "def test_pinned_hub_sha():\n"
        '    data = json.loads(Path(".agents/contract_sync.json").read_text())\n'
        f'    assert data["domains"]["nexus"]["hub_commit_sha"] == "{hub_sha_2}"\n',
        encoding="utf-8",
    )
    _commit_all(sat_dir, "Add live watermark pin test")

    # Second Hub transition (hub_sha_2 -> hub_sha_3)
    _scaffold_contracts(hub_dom, "nexus", version="1.2.0")
    hub_sha_3 = _commit_all(hub_dir, "Hub v3")
    assert hub_sha_3 != hub_sha_2

    direct_matches_123 = sc.detect_watermark_pinning_tests(
        sat_dir,
        prev_hub_sha=hub_sha_2,
        new_hub_sha=hub_sha_3,
        prev_snapshot_id=None,
        new_snapshot_id="sha256:fresh",
    )
    by_path_123 = {m["path"]: m for m in direct_matches_123}
    assert "tests/test_mock_schema.py" not in by_path_123
    assert by_path_123["tests/test_advisory_allowlist.py"]["confidence"] == "advisory"
    assert by_path_123["tests/test_live_pin.py"]["confidence"] == "high"

    # Default ack (without --fail-on-pinned-tests) exits 0 with warning
    rc_default_3, _, err_default_3 = _run_cli_inproc(
        sc,
        [
            "ack",
            "--repo-root",
            str(sat_dir),
            "--domain",
            "nexus",
            "--all-rfcs",
            "--allow-on-base",
        ],
    )
    assert rc_default_3 == 0
    assert "WARNING: WATERMARK_PINNING_TESTS_DETECTED" in err_default_3
    assert "tests/test_live_pin.py" in err_default_3
    assert "confidence=high" in err_default_3

    # ack --fail-on-pinned-tests exits 1 on high-confidence live pin
    rc_fail_3, _, err_fail_3 = _run_cli_inproc(
        sc,
        [
            "ack",
            "--repo-root",
            str(sat_dir),
            "--domain",
            "nexus",
            "--all-rfcs",
            "--fail-on-pinned-tests",
            "--allow-on-base",
        ],
    )
    assert rc_fail_3 == 1
    assert "WARNING: WATERMARK_PINNING_TESTS_DETECTED" in err_fail_3
    assert "tests/test_live_pin.py" in err_fail_3
    assert "confidence=high" in err_fail_3

    # Verify prefix pin, snapshot_id pin, and non-test source exclusion directly
    (sat_dir / "src").mkdir(exist_ok=True)
    (sat_dir / "src" / "prod_file.py").write_text(
        f'HUB_SHA = "{prev_sha_sample}"\n', encoding="utf-8"
    )
    (tests_dir / "test_prefix_pin.py").write_text(
        f'EXPECTED_HUB = "hub_commit_sha:{prev_sha_sample[:10]}"\n',
        encoding="utf-8",
    )
    prev_snap = "sha256:" + "9f8e7d6c5b4a3210" * 4
    new_snap = "sha256:" + "10234a5b6c7d8e9f" * 4
    (tests_dir / "test_snapshot_pin.py").write_text(
        f'EXPECTED_SNAP = "{prev_snap}"\n', encoding="utf-8"
    )
    extra_matches = sc.detect_watermark_pinning_tests(
        sat_dir,
        prev_hub_sha=prev_sha_sample,
        new_hub_sha=new_sha_sample,
        prev_snapshot_id=prev_snap,
        new_snapshot_id=new_snap,
    )
    by_extra = {m["path"]: m for m in extra_matches}
    assert "src/prod_file.py" not in by_extra
    assert by_extra["tests/test_prefix_pin.py"]["confidence"] == "high"
    assert by_extra["tests/test_snapshot_pin.py"]["confidence"] == "high"


# ---------------------------------------------------------------------------
# ASDL-FR-03: Non-git bypass & unborn-HEAD git Hub fail-closed guard
# ---------------------------------------------------------------------------


def test_asdl_fr_03_nongit_bypass_and_unborn_head_fail_closed(
    tmp_path: Path,
) -> None:
    """[ASDL-FR-03] [Tier C - Integration] sync_contracts cmd_ack bypasses git
    dirty checks on non-git scratch directories while failing closed on
    unborn-HEAD git Hub repositories unless --allow-uncommitted-hub is passed.
    """
    sc = _load_sync_contracts()

    # Workspace A: non-git scratch directory (also verify nonexistent path returns in_git=False)
    assert sc.inspect_hub_git_state(tmp_path / "does_not_exist")["in_git"] is False
    ws_a = tmp_path / "nongit_workspace"
    _scaffold_contracts(ws_a / "shared-contracts" / "demo", "demo")

    git_state_a = sc.inspect_hub_git_state(ws_a / "shared-contracts" / "demo")
    assert git_state_a["in_git"] is False
    assert git_state_a["head_sha"] is None
    assert git_state_a["dirty_files"] == []

    rc_a, _, err_a = _run_cli_inproc(
        sc,
        [
            "ack",
            "--repo-root",
            str(ws_a),
            "--domain",
            "demo",
            "--all-rfcs",
            "--allow-on-base",
        ],
    )
    assert rc_a == 0, err_a
    sync_a = json.loads(
        (ws_a / ".agents" / "contract_sync.json").read_text(encoding="utf-8")
    )
    assert sync_a["domains"]["demo"]["hub_commit_sha"] == "uncommitted"

    # Workspace B: git init Hub repository with zero commits (unborn HEAD)
    ws_b = tmp_path / "unborn_hub"
    _init_git_repo(ws_b, "main")
    _scaffold_contracts(ws_b / "shared-contracts" / "demo", "demo")

    git_state_b = sc.inspect_hub_git_state(ws_b / "shared-contracts" / "demo")
    assert git_state_b["in_git"] is True
    assert git_state_b["head_sha"] is None

    sync_b_path = ws_b / ".agents" / "contract_sync.json"
    assert not sync_b_path.exists()

    # Without --allow-uncommitted-hub -> fails closed with exit 1, leaving watermark unwritten
    rc_b_fail, _, err_b_fail = _run_cli_inproc(
        sc,
        [
            "ack",
            "--repo-root",
            str(ws_b),
            "--domain",
            "demo",
            "--all-rfcs",
            "--allow-on-base",
        ],
    )
    assert rc_b_fail == 1
    assert "ERROR: UNCOMMITTED_HUB_CONTRACTS" in err_b_fail
    assert not sync_b_path.exists()

    # With --allow-uncommitted-hub -> exits 0 recording hub_commit_sha == 'uncommitted'
    rc_b_allow, _, err_b_allow = _run_cli_inproc(
        sc,
        [
            "ack",
            "--repo-root",
            str(ws_b),
            "--domain",
            "demo",
            "--all-rfcs",
            "--allow-uncommitted-hub",
            "--allow-on-base",
        ],
    )
    assert rc_b_allow == 0, err_b_allow
    assert sync_b_path.is_file()
    sync_b = json.loads(sync_b_path.read_text(encoding="utf-8"))
    assert sync_b["domains"]["demo"]["hub_commit_sha"] == "uncommitted"


def test_scan_target_codebase_scans_nested_env_dirs_while_excluding_root_env(
    tmp_path: Path,
) -> None:
    """Discover endpoints and headers under src/config/env/api.py while keeping root env/ excluded."""
    sc = _load_sync_contracts()

    assert "env" in sc._ROOT_ONLY_EXCLUDED_DIRS
    assert "env" not in sc._ALWAYS_EXCLUDED_DIRS

    sat_git = tmp_path / "sat_env_git"
    _init_git_repo(sat_git, "main")

    nested_env = sat_git / "src" / "config" / "env"
    nested_env.mkdir(parents=True)
    (nested_env / "api.py").write_text(
        'HEADER = "X-Nested-Env-Token"\n'
        'def fetch_env(client):\n    return client.get("/v1/env/config")\n',
        encoding="utf-8",
    )

    root_env = sat_git / "env" / "lib" / "site-packages"
    root_env.mkdir(parents=True)
    (root_env / "virtualenv_poison.py").write_text(
        'HEADER = "X-Root-Env-Poison"\n'
        'def call_poison(client):\n    return client.get("/v1/env/root-poison")\n',
        encoding="utf-8",
    )
    _commit_all(sat_git, "Add nested src/config/env/api.py and root env/ virtualenv")

    sat_nongit = tmp_path / "sat_env_nongit"
    shutil.copytree(sat_git, sat_nongit, ignore=shutil.ignore_patterns(".git"))

    endpoints = ["GET /v1/env/config", "GET /v1/env/root-poison"]
    headers = ["X-Nested-Env-Token", "X-Root-Env-Poison"]

    for label, target_root in (("git", sat_git), ("non-git", sat_nongit)):
        res = sc.scan_target_codebase(target_root, endpoints, headers, [])
        assert res["GET /v1/env/config"] == "FOUND_IN_CODE", f"{label}: {res}"
        assert res["X-Nested-Env-Token"] == "FOUND_IN_CODE", f"{label}: {res}"
        assert res["GET /v1/env/root-poison"] == "MISSING_IN_CODE", f"{label}: {res}"
        assert res["X-Root-Env-Poison"] == "MISSING_IN_CODE", f"{label}: {res}"
