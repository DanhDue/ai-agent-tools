"""Unit and integration tests for full-lifecycle epic execution timing harvester.

Covers BDD Scenarios:
- TEET-HP-01: Harvester resolves earliest UTC lifecycle started_at and live doing duration
- TEET-EC-01: Harvester resolves active_epic_timing for Stage 1 Gate-1-only epic
- TEET-EC-02: Harvester clamps negative clock skew to 0 seconds
- TEET-ST-01: Pausing, cancelling, resuming, and completing transition ended_at & duration
- TEET-AR-01: Excludes naive local activity logs and skips archived streams for done epics
- TEET-FR-01: Tolerates corrupt stream lines and malformed timestamps gracefully
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECK_TASKS_SCRIPTS = REPO_ROOT / "skills" / "check-tasks" / "resources" / "scripts"
if str(CHECK_TASKS_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(CHECK_TASKS_SCRIPTS))

import check_tasks  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_home_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep host Antigravity profile directories out of repository scans."""
    fake_home = tmp_path / "fake_home"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("REAL_HOME", str(fake_home))
    monkeypatch.delenv("AGY_PROFILE", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_PROFILE", raising=False)


def _init_git_repo(repo_dir: Path) -> Path:
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo_dir, check=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"], cwd=repo_dir, check=True
    )
    subprocess.run(
        ["git", "config", "user.name", "Test User"], cwd=repo_dir, check=True
    )
    (repo_dir / "README.md").write_text("# Demo Repo\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo_dir, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo_dir, check=True)
    return repo_dir


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _write_jsonl(path: Path, records: list[dict[str, Any] | str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [rec if isinstance(rec, str) else json.dumps(rec) for rec in records]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _find_epic(meta: Any, slug: str) -> dict[str, Any]:
    assert meta.epics_summary is not None
    for ep in meta.epics_summary.epics:
        if ep.get("slug") == slug:
            return ep
    raise AssertionError(f"Epic {slug!r} not found in epics_summary.epics")


def _set_file_utc_mtime(path: Path, dt: datetime) -> None:
    epoch = dt.timestamp()
    os.utime(path, (epoch, epoch))


def test_teet_hp_01_harvester_resolves_earliest_utc_started_at_and_live_doing_duration(
    tmp_path: Path,
) -> None:
    """[TEET-HP-01] Module-level entry point delegating to the Tier C integration test."""
    TestTeetHarvesterTiming_Integration().test_teet_hp_01_harvester_resolves_earliest_utc_started_at_and_live_doing_duration(
        tmp_path
    )


class TestTeetHarvesterTiming_Integration:
    """Tier C integration suite exercising check_tasks.scan_repo against isolated Git repos."""

    def test_teet_hp_01_harvester_resolves_earliest_utc_started_at_and_live_doing_duration(
        self,
        tmp_path: Path,
    ) -> None:
        """[TEET-HP-01] Harvester resolves earliest UTC started_at and live doing duration across stream, Gate Ledger, and Spec files."""
        repo = _init_git_repo(tmp_path / "repo_hp01")
        devtool = repo / ".devtool"

        ep_dir = devtool / "epic" / "alpha_epic"
        ep_dir.mkdir(parents=True, exist_ok=True)
        hld_file = ep_dir / "alpha_epic.md"
        hld_file.write_text(
            "# Epic: alpha_epic\n\n- **Status**: In Progress\n- **PIC**: danhdue\n",
            encoding="utf-8",
        )

        _write_jsonl(
            devtool / "state" / "gate_ledger.jsonl",
            [
                {
                    "gate": 1,
                    "epic": "alpha_epic",
                    "timestamp": "2026-12-03T07:31:26+00:00",
                    "commit": "abc1234",
                    "scope": "Spec approved",
                }
            ],
        )
        _write_jsonl(
            devtool / "logs" / "events_alpha_epic.jsonl",
            [
                {
                    "ts": "2026-12-03T07:23:40Z",
                    "epic": "alpha_epic",
                    "stage": "Stage 1",
                    "sub_step": "brainstorming",
                    "message": "Started brainstorming session",
                }
            ],
        )

        spec_file = (
            repo / "docs" / "superpowers" / "specs" / "2026-12-03-alpha-epic-design.md"
        )
        spec_file.parent.mkdir(parents=True, exist_ok=True)
        spec_file.write_text("# Alpha Epic Design Spec\n", encoding="utf-8")
        _set_file_utc_mtime(spec_file, datetime(2026, 12, 3, 8, 0, 0, tzinfo=UTC))

        meta = check_tasks.scan_repo(
            repo, now_utc=datetime(2026, 12, 3, 9, 23, 40, tzinfo=UTC)
        )
        ep = _find_epic(meta, "alpha_epic")

        assert ep["started_at"] == "2026-12-03T07:23:40+00:00"
        assert ep["ended_at"] is None
        assert ep["duration_seconds"] == 7200
        assert meta.active_epic == "alpha_epic"
        assert meta.active_epic_timing == {
            "started_at": "2026-12-03T07:23:40+00:00",
            "ended_at": None,
            "duration_seconds": 7200,
        }

    def test_teet_ec_01_stage1_gate1_only_active_epic_timing_without_epic_dir(
        self,
        tmp_path: Path,
    ) -> None:
        """[TEET-EC-01] Harvester resolves active_epic_timing for a Stage 1 Gate-1-only epic before .devtool/epic/<slug> exists."""
        repo = _init_git_repo(tmp_path / "repo_ec01")
        devtool = repo / ".devtool"

        _write_jsonl(
            devtool / "state" / "gate_ledger.jsonl",
            [
                {
                    "gate": 1,
                    "epic": "stage1_only_epic",
                    "timestamp": "2026-12-03T10:00:00+00:00",
                    "commit": "def5678",
                    "scope": "Gate 1 Spec",
                }
            ],
        )
        _write_json(
            devtool / "state" / "pending_decision.json",
            {
                "generation": 1,
                "updated_at": "2026-12-03T10:05:00+00:00",
                "active": True,
                "epic": "stage1_only_epic",
                "gate": 1,
                "reason": "Waiting for HLD approval",
            },
        )

        assert not (devtool / "epic" / "stage1_only_epic").exists()
        meta = check_tasks.scan_repo(
            repo, now_utc=datetime(2026, 12, 3, 10, 45, 0, tzinfo=UTC)
        )

        assert meta.active_epic == "stage1_only_epic"
        assert meta.active_epic_timing == {
            "started_at": "2026-12-03T10:00:00+00:00",
            "ended_at": None,
            "duration_seconds": 2700,
        }

    def test_teet_ec_02_negative_clock_skew_clamps_ended_at_and_duration_to_zero(
        self,
        tmp_path: Path,
    ) -> None:
        """[TEET-EC-02] Harvester clamps negative clock skew to 0 seconds when ended_at precedes started_at."""
        repo = _init_git_repo(tmp_path / "repo_ec02")
        devtool = repo / ".devtool"

        ep_dir = devtool / "epic" / "skew_epic"
        ep_dir.mkdir(parents=True, exist_ok=True)
        (ep_dir / "skew_epic.md").write_text(
            "# Epic: skew_epic\n\n- **Status**: In Progress\n",
            encoding="utf-8",
        )
        _write_jsonl(
            devtool / "state" / "gate_ledger.jsonl",
            [
                {
                    "gate": 1,
                    "epic": "skew_epic",
                    "timestamp": "2026-12-03T12:00:00+00:00",
                    "commit": "111aaaa",
                    "scope": "Gate 1",
                }
            ],
        )
        _write_json(
            devtool / "state" / "epic_execution_state.json",
            {
                "generation": 1,
                "updated_at": "2026-12-03T11:55:00+00:00",
                "states": {
                    "skew_epic": {
                        "state": "pending",
                        "reason": "Paused with skewed clock",
                        "updated_at": "2026-12-03T11:55:00+00:00",
                    }
                },
            },
        )

        meta = check_tasks.scan_repo(repo)
        ep = _find_epic(meta, "skew_epic")

        assert ep["started_at"] == "2026-12-03T12:00:00+00:00"
        assert ep["ended_at"] == "2026-12-03T12:00:00+00:00"
        assert ep["duration_seconds"] == 0

    def test_teet_st_01_lifecycle_transitions_pending_cancelled_doing_done(
        self,
        tmp_path: Path,
    ) -> None:
        """[TEET-ST-01] Pausing, cancelling, resuming, and completing an epic transition ended_at and duration_seconds deterministically."""
        repo = _init_git_repo(tmp_path / "repo_st01")
        devtool = repo / ".devtool"

        ep_dir = devtool / "epic" / "lifecycle_epic"
        ep_dir.mkdir(parents=True, exist_ok=True)
        hld_file = ep_dir / "lifecycle_epic.md"
        hld_file.write_text(
            "# Epic: lifecycle_epic\n\n- **Status**: In Progress\n",
            encoding="utf-8",
        )
        gate_ledger = devtool / "state" / "gate_ledger.jsonl"
        gate1_row = {
            "gate": 1,
            "epic": "lifecycle_epic",
            "timestamp": "2026-12-03T08:00:00+00:00",
            "commit": "aaa1111",
            "scope": "Gate 1",
        }
        _write_jsonl(gate_ledger, [gate1_row])

        exec_state_file = devtool / "state" / "epic_execution_state.json"

        # 1. Pending transition
        _write_json(
            exec_state_file,
            {
                "generation": 1,
                "updated_at": "2026-12-03T09:30:00+00:00",
                "states": {
                    "lifecycle_epic": {
                        "state": "pending",
                        "reason": "Waiting on upstream",
                        "updated_at": "2026-12-03T09:30:00+00:00",
                    }
                },
            },
        )
        meta_pending = check_tasks.scan_repo(repo)
        ep_pending = _find_epic(meta_pending, "lifecycle_epic")
        assert ep_pending["started_at"] == "2026-12-03T08:00:00+00:00"
        assert ep_pending["ended_at"] == "2026-12-03T09:30:00+00:00"
        assert ep_pending["duration_seconds"] == 5400

        # 2. Cancelled transition
        _write_json(
            exec_state_file,
            {
                "generation": 2,
                "updated_at": "2026-12-03T09:45:00+00:00",
                "states": {
                    "lifecycle_epic": {
                        "state": "cancelled",
                        "reason": "Temporarily shelved",
                        "updated_at": "2026-12-03T09:45:00+00:00",
                    }
                },
            },
        )
        meta_cancelled = check_tasks.scan_repo(repo)
        ep_cancelled = _find_epic(meta_cancelled, "lifecycle_epic")
        assert ep_cancelled["ended_at"] == "2026-12-03T09:45:00+00:00"
        assert ep_cancelled["duration_seconds"] == 6300

        # 3. Resume to doing
        _write_json(
            exec_state_file,
            {
                "generation": 3,
                "updated_at": "2026-12-03T09:50:00+00:00",
                "states": {
                    "lifecycle_epic": {
                        "state": "doing",
                        "reason": "",
                        "updated_at": "2026-12-03T09:50:00+00:00",
                    }
                },
            },
        )
        meta_doing = check_tasks.scan_repo(
            repo, now_utc=datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC)
        )
        ep_doing = _find_epic(meta_doing, "lifecycle_epic")
        assert ep_doing["ended_at"] is None
        assert ep_doing["duration_seconds"] == 7200

        # 4. Complete via HLD Status Done + Gate 5
        hld_file.write_text(
            "# Epic: lifecycle_epic\n\n- **Status**: Done\n",
            encoding="utf-8",
        )
        _write_jsonl(
            gate_ledger,
            [
                gate1_row,
                {
                    "gate": 5,
                    "epic": "lifecycle_epic",
                    "timestamp": "2026-12-03T11:15:00+00:00",
                    "commit": "bbb2222",
                    "scope": "Gate 5 Release",
                },
            ],
        )
        meta_done = check_tasks.scan_repo(repo)
        ep_done = _find_epic(meta_done, "lifecycle_epic")
        assert ep_done["status"] == "done"
        assert ep_done["ended_at"] == "2026-12-03T11:15:00+00:00"
        assert ep_done["duration_seconds"] == 11700

    def test_teet_ar_01_excludes_naive_activity_log_and_skips_archived_done_streams(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """[TEET-AR-01] Harvester excludes naive local activity log timestamps and avoids reading archived JSONL streams for historical done epics."""
        repo = _init_git_repo(tmp_path / "repo_ar01")
        devtool = repo / ".devtool"

        tz_dir = devtool / "epic" / "tz_epic"
        tz_dir.mkdir(parents=True, exist_ok=True)
        (tz_dir / "tz_epic.md").write_text(
            "# Epic: tz_epic\n\n- **Status**: In Progress\n",
            encoding="utf-8",
        )
        _write_jsonl(
            devtool / "state" / "gate_ledger.jsonl",
            [
                {
                    "gate": 1,
                    "epic": "tz_epic",
                    "timestamp": "2026-12-03T07:30:00+00:00",
                    "commit": "ccc3333",
                    "scope": "Gate 1",
                }
            ],
        )
        activity_log = devtool / "logs" / "activity_tz_epic.log"
        activity_log.parent.mkdir(parents=True, exist_ok=True)
        activity_log.write_text("[2026-12-03 05:00:00] local note\n", encoding="utf-8")

        (devtool / "PROJECT_LEDGER.md").write_text(
            "# Project Ledger\n\n- **[2026-11-01] `old_done_epic`**: Archived milestone\n",
            encoding="utf-8",
        )
        archived_stream = (
            devtool / "archive" / "events_old_done_epic_20261101_1200.jsonl"
        )
        _write_jsonl(
            archived_stream,
            [
                {
                    "ts": "2026-10-31T10:00:00Z",
                    "epic": "old_done_epic",
                    "message": "Historical step event",
                }
            ],
        )

        read_stream_calls: list[Path] = []
        real_read_stream_events = check_tasks._read_stream_events

        def _spy_read_stream_events(
            stream_path: Path, norm_target: str, source: str
        ) -> list[dict[str, Any]]:
            read_stream_calls.append(stream_path)
            return real_read_stream_events(stream_path, norm_target, source)

        monkeypatch.setattr(check_tasks, "_read_stream_events", _spy_read_stream_events)

        meta = check_tasks.scan_repo(
            repo, now_utc=datetime(2026, 12, 3, 8, 30, 0, tzinfo=UTC)
        )
        tz_ep = _find_epic(meta, "tz_epic")
        done_ep = _find_epic(meta, "old_done_epic")

        assert tz_ep["started_at"] == "2026-12-03T07:30:00+00:00"
        assert tz_ep["ended_at"] is None
        assert tz_ep["duration_seconds"] == 3600
        assert done_ep["status"] == "done"
        assert all(
            p.name != "events_old_done_epic_20261101_1200.jsonl"
            for p in read_stream_calls
        )

    def test_teet_fr_01_tolerates_corrupt_stream_and_malformed_timestamps(
        self,
        tmp_path: Path,
    ) -> None:
        """[TEET-FR-01] Harvester tolerates corrupt stream lines and malformed timestamps without raising exceptions."""
        repo = _init_git_repo(tmp_path / "repo_fr01")
        devtool = repo / ".devtool"

        ep_dir = devtool / "epic" / "corrupt_epic"
        ep_dir.mkdir(parents=True, exist_ok=True)
        (ep_dir / "corrupt_epic.md").write_text(
            "# Epic: corrupt_epic\n\n- **Status**: In Progress\n",
            encoding="utf-8",
        )
        _write_jsonl(
            devtool / "logs" / "events_corrupt_epic.jsonl",
            [
                '{"ts": "2026-12-03T04:00:00Z", "epic": "corrupt_epic", "message":',
                {
                    "ts": "not-a-timestamp",
                    "epic": "corrupt_epic",
                    "message": "Malformed timestamp event",
                },
            ],
        )

        spec_file = (
            repo
            / "docs"
            / "superpowers"
            / "specs"
            / "2026-12-03-corrupt-epic-design.md"
        )
        spec_file.parent.mkdir(parents=True, exist_ok=True)
        spec_file.write_text("# Corrupt Epic Design\n", encoding="utf-8")
        _set_file_utc_mtime(spec_file, datetime(2026, 12, 3, 6, 15, 0, tzinfo=UTC))

        meta = check_tasks.scan_repo(
            repo, now_utc=datetime(2026, 12, 3, 7, 15, 0, tzinfo=UTC)
        )
        ep = _find_epic(meta, "corrupt_epic")

        assert ep["started_at"] == "2026-12-03T06:15:00+00:00"
        assert ep["ended_at"] is None
        assert ep["duration_seconds"] == 3600


@pytest.mark.parametrize(
    ("raw_ts", "expected"),
    [
        ("2026-12-03T07:23:40Z", datetime(2026, 12, 3, 7, 23, 40, tzinfo=UTC)),
        (" 2026-12-03T07:23:40z ", datetime(2026, 12, 3, 7, 23, 40, tzinfo=UTC)),
        ("2026-12-03T14:23:40+07:00", datetime(2026, 12, 3, 7, 23, 40, tzinfo=UTC)),
        ("2026-12-03T02:23:40-05:00", datetime(2026, 12, 3, 7, 23, 40, tzinfo=UTC)),
        (
            datetime(2026, 12, 3, 14, 23, 40, tzinfo=timezone(timedelta(hours=7))),
            datetime(2026, 12, 3, 7, 23, 40, tzinfo=UTC),
        ),
        (datetime(2026, 12, 3, 7, 23, 40), None),
        ("2026-12-03T07:23:40", None),
        ("2026-12-03 05:00:00", None),
        ("2026-12-03", None),
        ("not-a-timestamp", None),
        ("", None),
        (None, None),
        (12345, None),
    ],
)
def test_parse_strict_tz_datetime_rejects_naive_and_malformed(
    raw_ts: Any, expected: datetime | None
) -> None:
    """Strict timezone parser accepts only tz-aware values and returns None for naive/invalid inputs."""
    assert check_tasks._parse_strict_tz_datetime(raw_ts) == expected


def test_file_creation_utc_prefers_earliest_of_birthtime_and_mtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """_file_creation_utc handles real files, missing files, birthtime>0, and birthtime==0."""
    missing = tmp_path / "does_not_exist.md"
    assert check_tasks._file_creation_utc(missing) is None

    target = tmp_path / "spec.md"
    target.write_text("# Spec\n", encoding="utf-8")
    t1 = datetime(2026, 12, 3, 6, 0, 0, tzinfo=UTC)
    t2 = datetime(2026, 12, 3, 8, 0, 0, tzinfo=UTC)
    _set_file_utc_mtime(target, t1)
    assert check_tasks._file_creation_utc(target) == t1

    monkeypatch.setattr(
        Path,
        "stat",
        lambda _self: SimpleNamespace(
            st_birthtime=t1.timestamp(), st_mtime=t2.timestamp()
        ),
    )
    assert check_tasks._file_creation_utc(target) == t1

    monkeypatch.setattr(
        Path,
        "stat",
        lambda _self: SimpleNamespace(st_birthtime=0.0, st_mtime=t2.timestamp()),
    )
    assert check_tasks._file_creation_utc(target) == t2


def test_compute_epic_timing_edge_fallbacks_and_active_clock_skew(
    tmp_path: Path,
) -> None:
    """compute_epic_timing covers empty candidates, active skew clamp, done/abandoned fallbacks, and plan_path."""
    repo = _init_git_repo(tmp_path / "repo_edges")

    # Empty start_candidates -> all None
    assert check_tasks.compute_epic_timing(
        repo, "ghost_epic", status="in_progress", gate_entries=[]
    ) == {"started_at": None, "ended_at": None, "duration_seconds": None}

    # Active doing negative clock skew clamps duration_seconds to 0
    active_skew = check_tasks.compute_epic_timing(
        repo,
        "future_epic",
        status="in_progress",
        execution_state="doing",
        gate_entries=[{"gate": 1, "timestamp": "2026-12-03T12:00:00+00:00"}],
        now_utc=datetime(2026, 12, 3, 11, 0, 0, tzinfo=UTC),
    )
    assert active_skew == {
        "started_at": "2026-12-03T12:00:00+00:00",
        "ended_at": None,
        "duration_seconds": 0,
    }

    # Done fallback to latest non-Gate-5 entry, then last_updated_iso, then started_dt
    done_latest_gate = check_tasks.compute_epic_timing(
        repo,
        "done_no_g5",
        status="done",
        gate_entries=[
            {"gate": 1, "timestamp": "2026-12-03T08:00:00+00:00"},
            {"gate": 4, "timestamp": "2026-12-03T09:00:00+00:00"},
        ],
    )
    assert done_latest_gate == {
        "started_at": "2026-12-03T08:00:00+00:00",
        "ended_at": "2026-12-03T09:00:00+00:00",
        "duration_seconds": 3600,
    }

    plan_file = repo / "docs" / "superpowers" / "plans" / "2026-12-03-standalone.md"
    plan_file.parent.mkdir(parents=True, exist_ok=True)
    plan_file.write_text("# Standalone Plan\n", encoding="utf-8")
    _set_file_utc_mtime(plan_file, datetime(2026, 12, 3, 6, 0, 0, tzinfo=UTC))

    done_from_plan_and_last_updated = check_tasks.compute_epic_timing(
        repo,
        "standalone_plan",
        status="done",
        last_updated_iso="2026-12-03T07:30:00+00:00",
        plan_path="docs/superpowers/plans/2026-12-03-standalone.md",
        gate_entries=[],
    )
    assert done_from_plan_and_last_updated == {
        "started_at": "2026-12-03T06:00:00+00:00",
        "ended_at": "2026-12-03T07:30:00+00:00",
        "duration_seconds": 5400,
    }

    # Abandoned fallback uses heartbeat updated_at when execution_state_updated_at is empty
    _write_json(
        repo / ".devtool" / "state" / "abandoned_epic.heartbeat.json",
        {
            "generation": 1,
            "epic_slug": "abandoned_epic",
            "updated_at": "2026-12-03T09:15:00+00:00",
            "stage": "Stage 2",
            "events": [],
        },
    )
    abandoned_timing = check_tasks.compute_epic_timing(
        repo,
        "abandoned_epic",
        status="abandoned",
        execution_state="cancelled",
        gate_entries=[{"gate": 1, "timestamp": "2026-12-03T08:00:00+00:00"}],
    )
    assert abandoned_timing == {
        "started_at": "2026-12-03T08:00:00+00:00",
        "ended_at": "2026-12-03T09:15:00+00:00",
        "duration_seconds": 4500,
    }


def test_compute_epic_timing_ignores_colliding_spec_filenames(
    tmp_path: Path,
) -> None:
    """Anchored spec matching ignores unrelated specs sharing a slug substring."""
    repo = _init_git_repo(tmp_path / "repo_spec_collision")
    specs_dir = repo / "docs" / "superpowers" / "specs"
    specs_dir.mkdir(parents=True, exist_ok=True)

    older_dt = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
    for unrelated_name in (
        "2026-01-01-oauth-auth-extra-design.md",
        "2026-01-01-auth-schedule-design.md",
        "2026-01-01-oauth-refresh-design.md",
        "2026-01-01-refresh-session-schedule-design.md",
    ):
        unrelated = specs_dir / unrelated_name
        unrelated.write_text("# Unrelated Spec\n", encoding="utf-8")
        _set_file_utc_mtime(unrelated, older_dt)

    auth_spec = specs_dir / "2026-12-03-auth-design.md"
    auth_spec.write_text("# Auth Spec\n", encoding="utf-8")
    _set_file_utc_mtime(auth_spec, datetime(2026, 12, 3, 8, 0, 0, tzinfo=UTC))

    auth_timing = check_tasks.compute_epic_timing(
        repo,
        "auth",
        status="in_progress",
        execution_state="doing",
        gate_entries=[{"gate": 1, "timestamp": "2026-12-03T09:00:00+00:00"}],
        now_utc=datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC),
    )
    assert auth_timing == {
        "started_at": "2026-12-03T08:00:00+00:00",
        "ended_at": None,
        "duration_seconds": 7200,
    }

    refresh_timing = check_tasks.compute_epic_timing(
        repo,
        "refresh_session",
        status="in_progress",
        execution_state="doing",
        gate_entries=[{"gate": 1, "timestamp": "2026-12-03T09:00:00+00:00"}],
        now_utc=datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC),
    )
    assert refresh_timing == {
        "started_at": "2026-12-03T09:00:00+00:00",
        "ended_at": None,
        "duration_seconds": 3600,
    }
