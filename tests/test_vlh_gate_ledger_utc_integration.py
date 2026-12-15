#!/usr/bin/env python3
"""Integration and unit tests for pure read-only gate ledger scans and UTC timestamp sorting.

Covers: VLH-HP-04, VLH-EC-03, VLH-ST-01, VLH-AR-03, VLH-FR-02
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
CHECK_TASKS_DIR = REPO_ROOT / "skills" / "check-tasks" / "resources" / "scripts"
RESUME_SCRIPT = SCRIPTS_DIR / "resume_context.py"
BACK_PRESSURE_SCRIPT = SCRIPTS_DIR / "back_pressure.py"

for _mod_dir in (SCRIPTS_DIR, CHECK_TASKS_DIR):
    if str(_mod_dir) not in sys.path:
        sys.path.insert(0, str(_mod_dir))

import back_pressure  # noqa: E402
import check_tasks  # noqa: E402
import resume_context  # noqa: E402

_AMBIENT_GIT_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
_MD_HEADER = (
    "# Gate Approval Ledger (Permanent)\n\n"
    "| Timestamp | Epic | Gate | Commit | Approved Scope | Deviations | By |\n"
    "|---|---|---|---|---|---|---|\n"
)
_OSS_CHARTER = (
    json.dumps(
        {
            "schema_version": 1,
            "tier": "oss",
            "load_bearing_paths": ["scripts/verify.sh"],
            "behaviour_doc_paths": ["skills/**/*.md"],
            "max_epics_awaiting_finish": 3,
        },
        indent=2,
    )
    + "\n"
)


def _isolated_env(base_dir: Path) -> dict[str, str]:
    home = base_dir / "_isolated_home"
    home.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    env.update(
        {
            "HOME": str(home),
            "REAL_HOME": str(home),
            "GIT_CONFIG_GLOBAL": "/dev/null",
        }
    )
    return env


def _git(repo: Path, env: Mapping[str, str], *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), *args],
        env=dict(env),
        capture_output=True,
        text=True,
        check=True,
    )


def _init_repo(
    tmp_path: Path,
    *,
    name: str = "repo",
    hld_statuses: Mapping[str, str] | None = None,
    with_charter: bool = False,
) -> tuple[Path, dict[str, str]]:
    env = _isolated_env(tmp_path)
    repo = tmp_path / name
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, env, "init", "-q", "-b", "main")
    _git(repo, env, "config", "user.email", "test@example.com")
    _git(repo, env, "config", "user.name", "Test Runner")
    (repo / "README.md").write_text("# VLH Test Repo\n", encoding="utf-8")
    if with_charter:
        charter = repo / ".agents" / "config" / "charter.json"
        charter.parent.mkdir(parents=True, exist_ok=True)
        charter.write_text(_OSS_CHARTER, encoding="utf-8")
    for slug, status in (hld_statuses or {}).items():
        hld = repo / ".devtool" / "epic" / slug / f"{slug}.md"
        hld.parent.mkdir(parents=True, exist_ok=True)
        hld.write_text(
            f"# {slug} High-Level Design\n\n## Meta Data\n\n"
            f"- **Epic name**: `{slug}`\n- **Status**: {status}\n",
            encoding="utf-8",
        )
    _git(repo, env, "add", ".")
    _git(repo, env, "commit", "-q", "-m", "Initial commit")
    (repo / ".devtool").mkdir(exist_ok=True)
    return repo, env


def _md_row(
    *,
    timestamp: str,
    epic: str,
    gate: int = 4,
    commit: str = "abc1234",
    approved: str = "Gate 4 passed",
    deviations: str = "",
    by: str = "developer",
) -> str:
    return f"| {timestamp} | {epic} | {gate} | {commit} | {approved} | {deviations} | {by} |\n"


def _write_jsonl(repo: Path, entries: Sequence[Mapping[str, object]]) -> Path:
    jsonl_path = repo / ".devtool" / "state" / "gate_ledger.jsonl"
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    jsonl_path.write_text(
        "".join(json.dumps(dict(entry)) + "\n" for entry in entries),
        encoding="utf-8",
    )
    return jsonl_path


def _write_markdown(repo: Path, rows: Sequence[str]) -> Path:
    md_path = repo / ".devtool" / "GATE_LEDGER.md"
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(_MD_HEADER + "".join(rows), encoding="utf-8")
    return md_path


def test_vlh_hp_04_all_three_gate_ledger_readers_agree_on_utc_ordering(
    tmp_path: Path,
) -> None:
    """[VLH-HP-04] [Tier C - Integration] All three gate ledger readers agree on UTC chronological ordering."""
    repo, _env = _init_repo(
        tmp_path,
        hld_statuses={"alpha": "Packaged", "beta": "Packaged"},
    )
    _write_jsonl(
        repo,
        [
            {
                "timestamp": "2026-12-14T10:00:00Z",
                "epic": "alpha",
                "gate": 4,
                "commit": "aaa1111",
                "approved": "Gate 4 passed",
                "deviations": "",
                "by": "developer",
            },
            {
                "timestamp": "2026-12-14T10:00:00.500000+00:00",
                "epic": "alpha",
                "gate": 4,
                "commit": "aaa2222",
                "approved": "REVOKED: Gate 4 withdrawn",
                "deviations": "withdrawn",
                "by": "developer",
                "status": "REVOKED",
            },
        ],
    )
    _write_markdown(
        repo,
        [
            _md_row(
                timestamp="2026-12-14T16:30:00+07:00",
                epic="beta",
                gate=4,
                commit="bbb1111",
                approved="REVOKED: Gate 4 withdrawn",
                deviations="superseded",
            ),
            _md_row(
                timestamp="2026-12-14T10:00:00Z",
                epic="beta",
                gate=4,
                commit="bbb2222",
                approved="Gate 4 passed",
            ),
        ],
    )

    assert resume_context.check_gate_approval(repo, "alpha", 4) is None
    beta_approved = resume_context.check_gate_approval(repo, "beta", 4)
    assert beta_approved is not None
    assert beta_approved["timestamp"] == "2026-12-14T10:00:00Z"

    assert back_pressure.awaiting_epics(repo, exclude="demo") == ["beta"]

    parsed = check_tasks.parse_gate_ledger_entries(repo)
    alpha_g4 = [e for e in parsed if e.get("epic") == "alpha" and e.get("gate") == 4]
    beta_g4 = [e for e in parsed if e.get("epic") == "beta" and e.get("gate") == 4]
    assert alpha_g4[-1].get("status") == "REVOKED"
    assert alpha_g4[-1].get("timestamp") == "2026-12-14T10:00:00.500000+00:00"
    assert beta_g4[-1].get("timestamp") == "2026-12-14T10:00:00Z"
    assert beta_g4[-1].get("approved") == "Gate 4 passed"


def test_vlh_ec_03_parse_gate_timestamp_utc_and_sort_key_ordering() -> None:
    """[VLH-EC-03] [Tier A - Unit] parse_gate_timestamp_utc and sort keys normalize offsets and order malformed timestamps."""
    entries: list[dict[str, object]] = [
        {"timestamp": "2026-12-14T17:00:01+07:00", "gate": 4},
        {"timestamp": "2026-12-14T10:00:00Z", "gate": 4},
        {"timestamp": "not-a-timestamp", "gate": 4},
        {"timestamp": "2026-12-14T10:00:00.250000+00:00", "gate": 4},
    ]

    ordered = sorted(entries, key=resume_context.gate_entry_utc_sort_key)
    expected_timestamps = [
        "2026-12-14T10:00:00Z",
        "2026-12-14T10:00:00.250000+00:00",
        "2026-12-14T17:00:01+07:00",
        "not-a-timestamp",
    ]
    assert [e["timestamp"] for e in ordered] == expected_timestamps
    assert resume_context._gate_entry_sort_key is resume_context.gate_entry_utc_sort_key

    assert resume_context.parse_gate_timestamp_utc(None) is None
    assert resume_context.parse_gate_timestamp_utc("") is None
    assert resume_context.parse_gate_timestamp_utc("   ") is None
    assert resume_context.parse_gate_timestamp_utc(12345) is None
    assert resume_context.parse_gate_timestamp_utc("2026-99-99") is None
    assert resume_context.parse_gate_timestamp_utc(
        "2026-12-14T17:00:01+07:00"
    ) == datetime(2026, 12, 14, 10, 0, 1, tzinfo=timezone.utc)
    assert resume_context.parse_gate_timestamp_utc("2026-12-14T10:00:00Z") == datetime(
        2026, 12, 14, 10, 0, 0, tzinfo=timezone.utc
    )
    assert resume_context.parse_gate_timestamp_utc("2026-12-14T10:00:00") == datetime(
        2026, 12, 14, 10, 0, 0, tzinfo=timezone.utc
    )

    ct_ordered = sorted(entries, key=check_tasks._gate_utc_sort_key)
    assert [e["timestamp"] for e in ct_ordered] == expected_timestamps

    # Fallback path when _load_state_envelope() is unavailable (standalone copy)
    with mock.patch.object(check_tasks, "_load_state_envelope", return_value=None):
        standalone_ordered = sorted(entries, key=check_tasks._gate_utc_sort_key)
    assert [e["timestamp"] for e in standalone_ordered] == expected_timestamps


def test_vlh_st_01_scan_gate_ledger_merges_in_memory_and_record_hydrates(
    tmp_path: Path,
) -> None:
    """[VLH-ST-01] [Tier C - Integration] scan_gate_ledger merges in memory without disk writes; record_gate_approval hydrates."""
    repo, _env = _init_repo(tmp_path)
    state_dir = repo / ".devtool" / "state"
    assert not state_dir.exists()

    # 1. Markdown-only ledger: scan returns Gate 1 without creating .devtool/state
    _write_markdown(
        repo,
        [
            _md_row(
                timestamp="2026-12-14T10:00:00Z",
                epic="demo",
                gate=1,
                commit="111aaaa",
                approved="Gate 1 spec approved",
            )
        ],
    )
    entries_md_only = resume_context.scan_gate_ledger(repo, "demo")
    assert [e["gate"] for e in entries_md_only] == [1]
    assert not state_dir.exists()

    # 2. Dual-file ledger (JSONL only holds Gate 2, MD holds Gate 1): merges in memory without modifying JSONL
    jsonl_path = _write_jsonl(
        repo,
        [
            {
                "timestamp": "2026-12-14T11:00:00Z",
                "epic": "demo",
                "gate": 2,
                "commit": "222bbbb",
                "approved": "Gate 2 HLD approved",
                "deviations": "",
                "by": "developer",
            }
        ],
    )
    jsonl_before = jsonl_path.read_text(encoding="utf-8")
    entries_merged = resume_context.scan_gate_ledger(repo, "demo")
    assert [e["gate"] for e in entries_merged] == [1, 2]
    assert jsonl_path.read_text(encoding="utf-8") == jsonl_before

    # 3. Record Gate 3: hydrates JSONL on disk with gates 1, 2, and 3
    resume_context.record_gate_approval(
        repo, "demo", 3, "Gate 3 execution plan approved"
    )
    hydrated = [
        json.loads(line)
        for line in jsonl_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert sorted(int(e["gate"]) for e in hydrated) == [1, 2, 3]

    # 4. JSONL-only and empty-ledger branches
    jsonl_only_repo, _ = _init_repo(tmp_path, name="jsonl_only")
    _write_jsonl(
        jsonl_only_repo,
        [
            {
                "timestamp": "2026-12-14T12:00:00Z",
                "epic": "solo",
                "gate": 1,
                "commit": "333cccc",
                "approved": "Solo Gate 1",
                "deviations": "",
                "by": "developer",
                "extra_meta": "kept",
            }
        ],
    )
    solo_entries = resume_context.scan_gate_ledger(jsonl_only_repo, "solo")
    assert len(solo_entries) == 1
    assert solo_entries[0]["extra_meta"] == "kept"

    # Duplicate entry between JSONL and Markdown preserves JSONL structured fields
    _write_markdown(
        jsonl_only_repo,
        [
            _md_row(
                timestamp="2026-12-14T12:00:00Z",
                epic="solo",
                gate=1,
                commit="333cccc",
                approved="Solo Gate 1",
            )
        ],
    )
    dedup_entries = resume_context.scan_gate_ledger(jsonl_only_repo, "solo")
    assert len(dedup_entries) == 1
    assert dedup_entries[0]["extra_meta"] == "kept"

    empty_repo, _ = _init_repo(tmp_path, name="empty_ledger")
    assert resume_context.scan_gate_ledger(empty_repo) == []


def test_vlh_ar_03_readonly_devtool_tree_exits_zero_without_permission_error(
    tmp_path: Path,
) -> None:
    """[VLH-AR-03] [Tier C - Integration] resume_context.py read-only modes succeed on 0o555/0o444 .devtool trees."""
    repo, env = _init_repo(tmp_path)
    devtool_dir = repo / ".devtool"
    state_dir = devtool_dir / "state"
    md_path = _write_markdown(
        repo,
        [
            _md_row(
                timestamp="2026-12-14T10:00:00Z",
                epic="demo",
                gate=1,
                commit="111aaaa",
                approved="Gate 1 approved",
            ),
            _md_row(
                timestamp="2026-12-14T11:00:00Z",
                epic="demo",
                gate=2,
                commit="222bbbb",
                approved="Gate 2 approved",
            ),
        ],
    )
    jsonl_path = _write_jsonl(
        repo,
        [
            {
                "timestamp": "2026-12-14T10:00:00Z",
                "epic": "demo",
                "gate": 1,
                "commit": "111aaaa",
                "approved": "Gate 1 approved",
                "deviations": "",
                "by": "developer",
            },
            {
                "timestamp": "2026-12-14T11:00:00Z",
                "epic": "demo",
                "gate": 2,
                "commit": "222bbbb",
                "approved": "Gate 2 approved",
                "deviations": "",
                "by": "developer",
            },
        ],
    )
    assert not (devtool_dir / "PROJECT_LEDGER.md").exists()

    try:
        md_path.chmod(0o444)
        jsonl_path.chmod(0o444)
        state_dir.chmod(0o555)
        devtool_dir.chmod(0o555)

        res_check = subprocess.run(
            [
                sys.executable,
                str(RESUME_SCRIPT),
                "--check-gate",
                "2",
                "--epic",
                "demo",
            ],
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert res_check.returncode == 0, res_check.stderr
        assert res_check.stderr == ""
        checked_payload = json.loads(res_check.stdout)
        assert checked_payload["gate"] == 2

        res_json = subprocess.run(
            [
                sys.executable,
                str(RESUME_SCRIPT),
                "--json",
                "--epic",
                "demo",
            ],
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert res_json.returncode == 0, res_json.stderr
        assert res_json.stderr == ""
        harvest_payload = json.loads(res_json.stdout)
        assert len(harvest_payload["gate_approvals"]) == 2
    finally:
        devtool_dir.chmod(0o755)
        state_dir.chmod(0o755)
        jsonl_path.chmod(0o644)
        md_path.chmod(0o644)


def test_readonly_legacy_harvest_and_flock_oserror_suppression(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """[SE-04] [LCD-2] Read-only scan_project_ledger, migrate_legacy_storage, and flock OSError suppression."""
    repo, _env = _init_repo(tmp_path)
    devtool_dir = repo / ".devtool"
    legacy_state = devtool_dir / "assistant_state.md"
    legacy_log = devtool_dir / "activity_stream.log"
    legacy_state.write_text("# Active Epic: demo\n- Status: Active\n", encoding="utf-8")
    legacy_log.write_text("2026-12-14T10:00:00Z demo action\n", encoding="utf-8")
    jsonl_path = _write_jsonl(
        repo,
        [
            {
                "timestamp": "2026-12-14T10:00:00Z",
                "epic": "demo",
                "gate": 1,
                "commit": "111aaaa",
                "approved": "Gate 1 approved",
                "deviations": "",
                "by": "developer",
            }
        ],
    )

    # Simulate flock OSError on read-only mount / sandbox
    with mock.patch.object(
        resume_context.fcntl, "flock", side_effect=OSError("ENOLCK")
    ):
        entries = resume_context.scan_gate_ledger(repo, "demo")
    assert len(entries) == 1
    assert entries[0]["gate"] == 1

    # Remove state/ to test migrate_legacy_storage OSError suppression on 0o555 .devtool
    jsonl_path.unlink()
    jsonl_path.parent.rmdir()
    try:
        legacy_state.chmod(0o444)
        legacy_log.chmod(0o444)
        devtool_dir.chmod(0o555)

        resume_context.migrate_legacy_storage(devtool_dir)
        assert not (devtool_dir / "state").exists()
        assert not (devtool_dir / "logs").exists()

        data = resume_context.collect_harvest_data(repo, epic_filter="demo")
        assert data["ledger"] == ""
        state_map = data["state"]
        assert isinstance(state_map, dict)
        assert "Active Epic: demo" in str(state_map.get("general", ""))

        resume_context.scan_project_ledger(repo)
        captured = capsys.readouterr()
        assert "PROJECT ARCHITECTURAL LEDGER" in captured.out
        assert "Project Architectural Ledger" in captured.out
    finally:
        devtool_dir.chmod(0o755)
        legacy_state.chmod(0o644)
        legacy_log.chmod(0o644)


def test_vlh_fr_02_back_pressure_fails_closed_on_unparsable_timestamps(
    tmp_path: Path,
) -> None:
    """[VLH-FR-02] [Tier C - Integration] back_pressure.py fails closed with exit 2 on unparsable timestamps."""
    repo, env = _init_repo(
        tmp_path,
        hld_statuses={"alpha": "Packaged"},
        with_charter=True,
    )
    jsonl_path = _write_jsonl(
        repo,
        [
            {
                "timestamp": "not-an-iso-date",
                "epic": "alpha",
                "gate": 4,
                "commit": "aaa1111",
                "approved": "Gate 4 passed",
                "deviations": "",
                "by": "developer",
            }
        ],
    )

    res_jsonl = subprocess.run(
        [sys.executable, str(BACK_PRESSURE_SCRIPT), "--epic", "demo"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_jsonl.returncode == 2
    assert res_jsonl.stdout.startswith("BACK_PRESSURE: status=stop")
    assert "timestamp" in res_jsonl.stderr.lower()

    # Empty / None / non-string timestamp variants in JSONL also fail closed
    for bad_ts in ("", None, 20261214):
        _write_jsonl(
            repo,
            [
                {
                    "timestamp": bad_ts,
                    "epic": "alpha",
                    "gate": 4,
                    "commit": "aaa1111",
                    "approved": "Gate 4 passed",
                    "deviations": "",
                    "by": "developer",
                }
            ],
        )
        res_bad = subprocess.run(
            [sys.executable, str(BACK_PRESSURE_SCRIPT), "--epic", "demo"],
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert res_bad.returncode == 2
        assert res_bad.stdout.startswith("BACK_PRESSURE: status=stop")
        assert "timestamp" in res_bad.stderr.lower()

    # Markdown corrupt timestamp fails closed when JSONL is removed
    jsonl_path.unlink()
    _write_markdown(
        repo,
        [
            _md_row(
                timestamp="2026-99-99",
                epic="alpha",
                gate=4,
                commit="aaa2222",
                approved="Gate 4 passed",
            )
        ],
    )
    res_md = subprocess.run(
        [sys.executable, str(BACK_PRESSURE_SCRIPT), "--epic", "demo"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_md.returncode == 2
    assert res_md.stdout.startswith("BACK_PRESSURE: status=stop")
    assert "timestamp" in res_md.stderr.lower()


class TestVlhGateLedgerUtcIntegration:
    """[Tier C - Integration] Provenance class exercising cross-reader UTC sorting and read-only safety."""

    def test_cross_reader_utc_consensus_and_readonly_harvest(
        self, tmp_path: Path
    ) -> None:
        test_vlh_hp_04_all_three_gate_ledger_readers_agree_on_utc_ordering(
            tmp_path / "hp04"
        )
        test_vlh_ar_03_readonly_devtool_tree_exits_zero_without_permission_error(
            tmp_path / "ar03"
        )
