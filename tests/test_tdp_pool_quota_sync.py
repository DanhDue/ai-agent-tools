from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import threading
import urllib.request

import pytest
import rvi_support

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "skills" / "check-tasks" / "resources" / "scripts"))

import agy_profile_pool
import agy_quota
import tasks_server


def test_sync_cached_quota_updates_pool_record_and_recovers_stale_exhaustion(
    tmp_path: Path,
) -> None:
    d3 = tmp_path / ".d3nexus"
    d3.mkdir(parents=True)
    (d3 / "agy_profiles.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "pool": [{"profile": "danhdue", "priority": 1, "max_concurrent": 2}],
            }
        ),
        encoding="utf-8",
    )
    (d3 / "agy_profile_leases.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "profiles": {
                    "danhdue": {
                        "leases": [],
                        "exhausted_until": "2026-12-03T12:00:00Z",
                        "exhausted_checked_at": "2026-11-30T01:00:00Z",
                        "exhausted_reason": "5h",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    now = datetime(2026, 11, 30, 12, 0, 0, tzinfo=timezone.utc)
    ok = agy_profile_pool.sync_cached_quota(
        "danhdue",
        {
            "status": "ACTIVE",
            "gemini5h": {"fraction": 0.92, "resetTime": "2026-11-30T17:00:00Z"},
            "geminiWeekly": {"fraction": 0.65, "resetTime": "2026-12-05T12:00:00Z"},
        },
        real_home=tmp_path,
        now=now,
    )
    assert ok is True
    leases = json.loads((d3 / "agy_profile_leases.json").read_text(encoding="utf-8"))
    rec = leases["profiles"]["danhdue"]
    assert rec["quota"]["gemini5h"]["fraction"] == pytest.approx(0.92)
    assert rec["quota"]["geminiWeekly"]["fraction"] == pytest.approx(0.65)
    assert rec["exhausted_until"] is None
    assert rec["exhausted_checked_at"] is None
    assert rec["exhausted_reason"] is None


@pytest.mark.parametrize(
    ("status", "f5h", "f7d", "reason", "expect_cleared"),
    [
        ("ACTIVE", 0.75, 0.01, "weekly", False),
        ("ACTIVE", 0.05, 0.80, "5h", False),
        ("DISABLED", 1.0, 1.0, "5h", False),
        ("ACTIVE", 0.60, 0.50, "weekly", True),
        ("ACTIVE", 0.60, 0.50, "argonWeekly", False),
    ],
)
def test_sync_cached_quota_exhaustion_recovery_rules(
    tmp_path: Path,
    status: str,
    f5h: float,
    f7d: float,
    reason: str,
    expect_cleared: bool,
) -> None:
    d3 = tmp_path / ".d3nexus"
    d3.mkdir(parents=True)
    (d3 / "agy_profiles.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "pool": [{"profile": "brother", "priority": 2, "max_concurrent": 2}],
            }
        ),
        encoding="utf-8",
    )
    (d3 / "agy_profile_leases.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "profiles": {
                    "brother": {
                        "leases": [],
                        "exhausted_until": "2026-12-03T12:00:00Z",
                        "exhausted_checked_at": "2026-11-30T01:00:00Z",
                        "exhausted_reason": reason,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    ok = agy_profile_pool.sync_cached_quota(
        "brother",
        {
            "status": status,
            "gemini5h": {"fraction": f5h, "resetTime": "2026-11-30T17:00:00Z"},
            "geminiWeekly": {"fraction": f7d, "resetTime": "2026-12-03T12:00:00Z"},
            "argonWeekly": {"fraction": 0.01, "resetTime": "2026-12-03T12:00:00Z"},
        },
        real_home=tmp_path,
        now=datetime(2026, 11, 30, 12, 0, 0, tzinfo=timezone.utc),
    )
    assert ok is True
    leases = json.loads((d3 / "agy_profile_leases.json").read_text(encoding="utf-8"))
    rec = leases["profiles"]["brother"]
    if expect_cleared:
        assert rec["exhausted_until"] is None
        assert rec["exhausted_reason"] is None
    else:
        assert rec["exhausted_until"] == "2026-12-03T12:00:00Z"
        assert rec["exhausted_reason"] == reason


@pytest.mark.parametrize(
    ("profile_name", "payload"),
    [
        ("claude", {"status": "ACTIVE", "gemini5h": {"fraction": 0.5}}),
        ("codex", {"status": "ACTIVE", "gemini5h": {"fraction": 0.5}}),
        ("kiro", {"status": "ACTIVE", "gemini5h": {"fraction": 0.5}}),
        ("not_in_pool", {"status": "ACTIVE", "gemini5h": {"fraction": 0.5}}),
        ("peter", None),
    ],
)
def test_sync_cached_quota_ignores_non_agy_and_non_pool_profiles(
    tmp_path: Path, profile_name: str, payload: dict | None
) -> None:
    d3 = tmp_path / ".d3nexus"
    d3.mkdir(parents=True)
    (d3 / "agy_profiles.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "pool": [{"profile": "peter", "priority": 1, "max_concurrent": 2}],
            }
        ),
        encoding="utf-8",
    )
    assert (
        agy_profile_pool.sync_cached_quota(profile_name, payload, real_home=tmp_path)
        is False
    )


def test_agy_quota_update_cached_profile_syncs_pool_leases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    d3 = tmp_path / ".d3nexus"
    d3.mkdir(parents=True)
    (d3 / "agy_profiles.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "pool": [{"profile": "tess", "priority": 1, "max_concurrent": 2}],
            }
        ),
        encoding="utf-8",
    )
    fake_html = tmp_path / "quota_dashboard.html"
    fake_html.write_text(
        "<html><script>const PROFILES_DATA = {};</script></html>",
        encoding="utf-8",
    )
    monkeypatch.setattr(agy_quota, "REAL_HOME", str(tmp_path))
    monkeypatch.setattr(agy_quota, "get_dashboard_html_path", lambda: fake_html)
    monkeypatch.setattr(agy_quota, "CACHED_PROFILES_DATA", {})
    # The update looks for a login in the keychain; a stand-in that finds none keeps it off the host.
    stand_in = rvi_support.stub(tmp_path / "bin", "security", "exit 44")
    monkeypatch.setenv(
        "PATH", os.pathsep.join([str(stand_in.parent), os.environ["PATH"]])
    )

    agy_quota.update_cached_profile(
        "tess",
        {
            "status": "ACTIVE",
            "gemini5h": {"fraction": 0.85, "resetTime": "2026-11-30T17:00:00Z"},
            "geminiWeekly": {"fraction": 0.72, "resetTime": "2026-12-06T12:00:00Z"},
        },
    )
    leases = json.loads((d3 / "agy_profile_leases.json").read_text(encoding="utf-8"))
    assert leases["profiles"]["tess"]["quota"]["gemini5h"]["fraction"] == pytest.approx(
        0.85
    )


def test_tasks_server_invalidates_warmup_cache_when_leases_mtime_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    d3 = tmp_path / ".d3nexus"
    d3.mkdir(parents=True)
    (d3 / "agy_profiles.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "pool": [{"profile": "peter", "priority": 1, "max_concurrent": 2}],
            }
        ),
        encoding="utf-8",
    )
    leases_path = d3 / "agy_profile_leases.json"
    leases_path.write_text(
        json.dumps({"schema_version": 1, "profiles": {}}), encoding="utf-8"
    )
    ws = tmp_path / "workspace"
    repo = ws / "demo_repo"
    (repo / ".git").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("REAL_HOME", str(tmp_path))
    monkeypatch.setenv("D3NEXUS_AGY_POOL_HOME", str(tmp_path))

    srv = tasks_server.TasksServer(
        port=0,
        workspace_root=ws,
        pid_file=tmp_path / "srv.pid",
        agy_pool_real_home=tmp_path,
    )
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        # Warm full payload and seed warmup cache
        warm = srv.get_coalesced_tasks_payload(store_warmup_ttl=60.0)
        assert warm["repos"][0]["agy_profiles"][0]["quota_5h"] is None

        # Simulate external CLI/detached-tab quota refresh updating agy_profile_leases.json
        agy_profile_pool.sync_cached_quota(
            "peter",
            {
                "status": "ACTIVE",
                "gemini5h": {"fraction": 0.91, "resetTime": "2026-11-30T17:00:00Z"},
                "geminiWeekly": {"fraction": 0.88, "resetTime": "2026-12-06T12:00:00Z"},
            },
            real_home=tmp_path,
        )

        # Next HTTP /api/tasks request must detect mtime change and return fresh quota
        with urllib.request.urlopen(
            f"http://127.0.0.1:{srv.server_port}/api/tasks", timeout=10
        ) as resp:
            fresh = json.loads(resp.read().decode("utf-8"))
        peter_row = fresh["repos"][0]["agy_profiles"][0]
        assert peter_row["quota_5h"]["fraction"] == pytest.approx(0.91)
        assert peter_row["quota_weekly"]["fraction"] == pytest.approx(0.88)
    finally:
        srv.shutdown()
        srv.server_close()
