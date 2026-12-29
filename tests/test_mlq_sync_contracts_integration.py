"""Integration tests for Task 05: sync_contracts two-phase ack guards and Obs 2533/2534/2629."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SYNC_CONTRACTS_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "sync-shared-contracts"
    / "resources"
    / "scripts"
    / "sync_contracts.py"
)


def _git(repo_dir: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo_dir,
        capture_output=True,
        text=True,
        check=True,
    )


def _init_git_repo(repo_dir: Path, branch: str = "develop") -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    _git(repo_dir, "init", "-b", branch)
    _git(repo_dir, "config", "user.name", "Test Runner")
    _git(repo_dir, "config", "user.email", "test@example.com")


def _commit_all(repo_dir: Path, message: str) -> str:
    _git(repo_dir, "add", "-A")
    _git(repo_dir, "commit", "-q", "-m", message)
    return _git(repo_dir, "rev-parse", "HEAD").stdout.strip()


def _scaffold_contracts(
    domain_dir: Path,
    domain_name: str,
    version: str = "1.0.0",
    extra_note: str = "",
) -> None:
    domain_dir.mkdir(parents=True, exist_ok=True)
    (domain_dir / "api_contract.md").write_text(
        f"# API Contract: {domain_name}\n\n"
        f"- **Version**: `{version}`\n\n"
        "## 1. REST Endpoints\n"
        "| Method | Path | Auth | Summary |\n"
        "|---|---|---|---|\n"
        f"| GET | /api/v1/{domain_name}/items | Authorization | List items |\n"
        f"{extra_note}",
        encoding="utf-8",
    )
    (domain_dir / "architecture_and_flow.md").write_text(
        f"# Architecture and Flow: {domain_name}\n\n"
        "## 1. Pipeline\n"
        "1. Client requests items.\n",
        encoding="utf-8",
    )
    (domain_dir / "gaps_and_rfcs.md").write_text(
        f"# Gaps and RFCs Ledger: {domain_name}\n\n"
        "## 2. Active RFC Ledger\n"
        "| RFC ID | Title | Proposing Repo | Status | Target Release | Breaking? |\n"
        "|---|---|---|---|---|---|\n"
        "| RFC-001 | Initial baseline | Hub | Approved | 1.0.0 | No |\n",
        encoding="utf-8",
    )


def _run_sync(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SYNC_CONTRACTS_SCRIPT), *args],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )


def _setup_satellite(
    tmp_path: Path,
    *,
    sat_branch: str = "develop",
    map_base_ref: str = "develop",
    ack_on_base: bool = True,
) -> tuple[Path, Path, Path]:
    hub_dir = tmp_path / "hub"
    _init_git_repo(hub_dir, "main")
    hub_domain = hub_dir / "shared-contracts" / "lyrics-sync"
    _scaffold_contracts(hub_domain, "lyrics-sync")
    _commit_all(hub_dir, "Hub initial contracts")

    sat_dir = tmp_path / "satellite"
    _init_git_repo(sat_dir, sat_branch)
    os.symlink(os.path.relpath(hub_domain, sat_dir), sat_dir / "shared-contracts")

    sat_agents = sat_dir / ".agents"
    sat_agents.mkdir(parents=True, exist_ok=True)
    contract_map = {
        "schema_version": 1,
        "base_ref": map_base_ref,
        "domains": {"lyrics-sync": {"paths": ["src/api/**"]}},
        "waivers": [],
    }
    (sat_agents / "contract_map.json").write_text(
        json.dumps(contract_map, indent=2) + "\n", encoding="utf-8"
    )
    dto_file = sat_dir / "src" / "api" / "dto.py"
    dto_file.parent.mkdir(parents=True, exist_ok=True)
    dto_file.write_text("SCHEMA = 1\n", encoding="utf-8")

    if ack_on_base:
        ack_res = _run_sync(
            sat_dir,
            "ack",
            "--repo-root",
            str(sat_dir),
            "--domain",
            "lyrics-sync",
            "--rfc",
            "RFC-001",
            "--allow-on-base",
        )
        assert ack_res.returncode == 0, ack_res.stderr

    _commit_all(sat_dir, "Satellite base commit")
    return hub_dir, hub_domain, sat_dir


def test_mlq_hp_07_pre_acknowledged_live_snapshot(tmp_path: Path) -> None:
    """[MLQ-HP-07] diff-check accepts unchanged Satellite live snapshot already acknowledged at merge base."""
    hub_dir, hub_domain, sat_dir = _setup_satellite(tmp_path)

    _git(sat_dir, "checkout", "-q", "-b", "feat/use-live-contract", "develop")
    (sat_dir / "src" / "api" / "dto.py").write_text("SCHEMA = 2\n", encoding="utf-8")
    _commit_all(sat_dir, "Edit mapped source without touching contract_sync.json")

    res_pass = _run_sync(
        sat_dir,
        "diff-check",
        "--repo-root",
        str(sat_dir),
        "--base-ref",
        "develop",
        "--json",
    )
    assert res_pass.returncode == 0, res_pass.stdout + res_pass.stderr
    report = json.loads(res_pass.stdout)
    assert report["status"] == "PASS"
    assert report["mode"] == "satellite"
    assert report["violations"] == []
    assert report["domains"][0]["domain"] == "lyrics-sync"
    assert report["domains"][0]["proof"] == "pre_acknowledged_live_snapshot"

    # Negative: altering contract_sync.json on branch must still fail closed.
    sync_json = sat_dir / ".agents" / "contract_sync.json"
    orig_sync_text = sync_json.read_text(encoding="utf-8")
    tampered = json.loads(orig_sync_text)
    tampered["domains"]["lyrics-sync"]["snapshot_id"] = "sha256:stale_branch_edit"
    sync_json.write_text(json.dumps(tampered, indent=2) + "\n", encoding="utf-8")
    _commit_all(sat_dir, "Tamper with branch watermark")
    res_tampered = _run_sync(
        sat_dir,
        "diff-check",
        "--repo-root",
        str(sat_dir),
        "--base-ref",
        "develop",
        "--json",
    )
    assert res_tampered.returncode == 1
    assert json.loads(res_tampered.stdout)["status"] == "FAIL"

    # Restore clean watermark matching merge_base, then advance Hub so base snapshot is outdated.
    sync_json.write_text(orig_sync_text, encoding="utf-8")
    _commit_all(sat_dir, "Restore pre-acknowledged watermark")
    _scaffold_contracts(
        hub_domain,
        "lyrics-sync",
        version="1.1.0",
        extra_note="<!-- hub contract moved -->\n",
    )
    _commit_all(hub_dir, "Advance Hub contract snapshot")

    res_outdated = _run_sync(
        sat_dir,
        "diff-check",
        "--repo-root",
        str(sat_dir),
        "--base-ref",
        "develop",
        "--json",
    )
    assert res_outdated.returncode == 1
    outdated_report = json.loads(res_outdated.stdout)
    assert outdated_report["status"] == "FAIL"
    assert outdated_report["domains"][0]["proof"] == "uncovered"


def test_mlq_ec_06_diff_check_trunk_fallback(tmp_path: Path) -> None:
    """[MLQ-EC-06] diff-check falls back across trunk refs when configured trunk base_ref is missing locally."""
    # Case 1: contract_map.json says develop, only local main exists -> resolves main.
    repo_main = tmp_path / "repo_main"
    _init_git_repo(repo_main, "main")
    _scaffold_contracts(repo_main / "shared-contracts" / "lyrics-sync", "lyrics-sync")
    agents = repo_main / ".agents"
    agents.mkdir(parents=True, exist_ok=True)
    contract_map = {
        "schema_version": 1,
        "base_ref": "develop",
        "domains": {"lyrics-sync": {"paths": ["src/**"]}},
        "waivers": [],
    }
    (agents / "contract_map.json").write_text(
        json.dumps(contract_map, indent=2) + "\n", encoding="utf-8"
    )
    _commit_all(repo_main, "Initial main commit")

    res_main = _run_sync(
        repo_main, "diff-check", "--repo-root", str(repo_main), "--json"
    )
    assert res_main.returncode == 0, res_main.stdout + res_main.stderr
    report_main = json.loads(res_main.stdout)
    assert report_main["status"] == "PASS"
    assert report_main["base_ref"] == "main"

    # Explicit --base-ref develop must still fail closed BLOCKED when develop does not exist.
    res_explicit = _run_sync(
        repo_main,
        "diff-check",
        "--repo-root",
        str(repo_main),
        "--base-ref",
        "develop",
        "--json",
    )
    assert res_explicit.returncode == 2
    assert json.loads(res_explicit.stdout)["status"] == "BLOCKED"

    # Case 2: configured origin/HEAD pointing to origin/main ahead of local main -> resolves origin/main.
    remote_dir = tmp_path / "remote.git"
    _git(tmp_path, "init", "--bare", "-b", "main", str(remote_dir))
    _git(repo_main, "remote", "add", "origin", str(remote_dir))
    _git(repo_main, "push", "-q", "origin", "main")
    _git(repo_main, "remote", "set-head", "origin", "main")
    _git(repo_main, "checkout", "-q", "-b", "feat/ahead-remote", "main")
    (repo_main / "docs.md").write_text("ahead\n", encoding="utf-8")
    _commit_all(repo_main, "Advance branch to push to origin/main")
    _git(repo_main, "push", "-q", "origin", "HEAD:main")
    _git(repo_main, "fetch", "-q", "origin")

    res_origin_head = _run_sync(
        repo_main, "diff-check", "--repo-root", str(repo_main), "--json"
    )
    assert res_origin_head.returncode == 0, (
        res_origin_head.stdout + res_origin_head.stderr
    )
    assert json.loads(res_origin_head.stdout)["base_ref"] == "origin/main"

    # Case 3: configured standard trunk missing while both develop and main exist -> picks fork trunk.
    repo_both = tmp_path / "repo_both"
    _init_git_repo(repo_both, "main")
    _scaffold_contracts(repo_both / "shared-contracts" / "lyrics-sync", "lyrics-sync")
    agents_both = repo_both / ".agents"
    agents_both.mkdir(parents=True, exist_ok=True)
    contract_map_master = dict(contract_map, base_ref="master")
    (agents_both / "contract_map.json").write_text(
        json.dumps(contract_map_master, indent=2) + "\n", encoding="utf-8"
    )
    _commit_all(repo_both, "Base main")
    _git(repo_both, "checkout", "-q", "-b", "develop", "main")
    (repo_both / "dev_only.md").write_text("dev\n", encoding="utf-8")
    _commit_all(repo_both, "Advance develop")
    _git(repo_both, "checkout", "-q", "-b", "feat/from-dev", "develop")
    (repo_both / "feat.md").write_text("feat\n", encoding="utf-8")
    _commit_all(repo_both, "Feature commit on develop")

    res_fork = _run_sync(
        repo_both, "diff-check", "--repo-root", str(repo_both), "--json"
    )
    assert res_fork.returncode == 0, res_fork.stdout + res_fork.stderr
    assert json.loads(res_fork.stdout)["base_ref"] == "develop"

    # Case 4: neither develop nor main exists -> fails closed BLOCKED.
    repo_none = tmp_path / "repo_none"
    _init_git_repo(repo_none, "sandbox")
    _scaffold_contracts(repo_none / "shared-contracts" / "lyrics-sync", "lyrics-sync")
    agents_none = repo_none / ".agents"
    agents_none.mkdir(parents=True, exist_ok=True)
    (agents_none / "contract_map.json").write_text(
        json.dumps(contract_map, indent=2) + "\n", encoding="utf-8"
    )
    _commit_all(repo_none, "Sandbox commit only")

    res_none = _run_sync(
        repo_none, "diff-check", "--repo-root", str(repo_none), "--json"
    )
    assert res_none.returncode == 2
    assert json.loads(res_none.stdout)["status"] == "BLOCKED"

    # Case 5: non-trunk configured base_ref fails closed BLOCKED.
    (agents / "contract_map.json").write_text(
        json.dumps(dict(contract_map, base_ref="nonexistent_branch_12345"), indent=2)
        + "\n",
        encoding="utf-8",
    )
    _git(repo_main, "checkout", "-q", "main")
    (agents / "contract_map.json").write_text(
        json.dumps(dict(contract_map, base_ref="nonexistent_branch_12345"), indent=2)
        + "\n",
        encoding="utf-8",
    )
    _commit_all(repo_main, "Set non-trunk missing base_ref")
    res_nontrunk = _run_sync(
        repo_main, "diff-check", "--repo-root", str(repo_main), "--json"
    )
    assert res_nontrunk.returncode == 2
    assert json.loads(res_nontrunk.stdout)["status"] == "BLOCKED"


def test_mlq_ar_05_ack_base_guard_and_stale_ref_warning(tmp_path: Path) -> None:
    """[MLQ-AR-05] ack refuses base branches without --allow-on-base and warns on stale tracked snapshot refs."""
    hub_dir, hub_domain, sat_dir = _setup_satellite(tmp_path)

    sync_path = sat_dir / ".agents" / "contract_sync.json"
    prev_snapshot_id = json.loads(sync_path.read_text(encoding="utf-8"))["domains"][
        "lyrics-sync"
    ]["snapshot_id"]

    # Track brief referencing prev_snapshot_id plus excluded archive and log files.
    brief_path = sat_dir / "docs" / "contract_brief.md"
    brief_path.parent.mkdir(parents=True, exist_ok=True)
    brief_path.write_text(
        f"# Contract Brief\n- Snapshot ID: `{prev_snapshot_id}`\n",
        encoding="utf-8",
    )
    archive_path = sat_dir / ".devtool" / "archive" / "old_brief.md"
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    archive_path.write_text(f"Archived: {prev_snapshot_id}\n", encoding="utf-8")
    log_path = sat_dir / "debug.log"
    log_path.write_text(f"Logged: {prev_snapshot_id}\n", encoding="utf-8")
    _commit_all(sat_dir, "Track brief, archive, and log referencing prev snapshot")

    # Advance Hub contracts so snapshot changes.
    _scaffold_contracts(
        hub_domain,
        "lyrics-sync",
        version="1.1.0",
        extra_note="| POST | /api/v1/lyrics-sync/items | Authorization | Create item |\n",
    )
    _commit_all(hub_dir, "Hub v1.1.0")

    # 1. Unflagged ack directly on develop refuses exit 1 without mutating contract_sync.json.
    res_develop = _run_sync(
        sat_dir,
        "ack",
        "--repo-root",
        str(sat_dir),
        "--domain",
        "lyrics-sync",
        "--rfc",
        "RFC-001",
    )
    assert res_develop.returncode == 1
    assert "develop" in res_develop.stderr
    assert "--allow-on-base" in res_develop.stderr
    assert (
        json.loads(sync_path.read_text(encoding="utf-8"))["domains"]["lyrics-sync"][
            "snapshot_id"
        ]
        == prev_snapshot_id
    )

    # 2. Custom configured base_ref branch is also guarded.
    contract_map_path = sat_dir / ".agents" / "contract_map.json"
    contract_map = json.loads(contract_map_path.read_text(encoding="utf-8"))
    _git(sat_dir, "checkout", "-q", "-b", "release/v1", "develop")
    contract_map["base_ref"] = "release/v1"
    contract_map_path.write_text(
        json.dumps(contract_map, indent=2) + "\n", encoding="utf-8"
    )
    _commit_all(sat_dir, "Configure release/v1 base_ref")
    res_custom_base = _run_sync(
        sat_dir,
        "ack",
        "--repo-root",
        str(sat_dir),
        "--domain",
        "lyrics-sync",
        "--rfc",
        "RFC-001",
    )
    assert res_custom_base.returncode == 1
    assert "release/v1" in res_custom_base.stderr

    # 3. Feature branch ack succeeds and warns on tracked stale snapshot reference (excluding archive/log/contract_sync.json).
    _git(sat_dir, "checkout", "-q", "-b", "feat/contract-refresh", "develop")
    res_feat = _run_sync(
        sat_dir,
        "ack",
        "--repo-root",
        str(sat_dir),
        "--domain",
        "lyrics-sync",
        "--rfc",
        "RFC-001",
    )
    assert res_feat.returncode == 0, res_feat.stderr
    assert "WARNING: STALE_SNAPSHOT_REFERENCES:" in res_feat.stderr
    assert "docs/contract_brief.md" in res_feat.stderr
    assert ".devtool/archive/old_brief.md" not in res_feat.stderr
    assert "debug.log" not in res_feat.stderr
    assert ".agents/contract_sync.json" not in res_feat.stderr

    # 4. --allow-on-base permits Unit 0 ack directly on develop.
    _git(sat_dir, "checkout", "--", ".agents/contract_sync.json")
    _git(sat_dir, "checkout", "-q", "develop")
    res_allow = _run_sync(
        sat_dir,
        "ack",
        "--repo-root",
        str(sat_dir),
        "--domain",
        "lyrics-sync",
        "--rfc",
        "RFC-001",
        "--allow-on-base",
    )
    assert res_allow.returncode == 0, res_allow.stderr
    assert "WARNING: STALE_SNAPSHOT_REFERENCES:" in res_allow.stderr
    assert "docs/contract_brief.md" in res_allow.stderr

    # 5. Detached HEAD is unaffected by base-branch guard.
    _git(sat_dir, "checkout", "-q", "--detach", "HEAD")
    res_detached = _run_sync(
        sat_dir,
        "ack",
        "--repo-root",
        str(sat_dir),
        "--domain",
        "lyrics-sync",
        "--rfc",
        "RFC-001",
    )
    assert res_detached.returncode == 0, res_detached.stderr
