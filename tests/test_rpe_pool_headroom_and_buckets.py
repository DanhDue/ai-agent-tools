"""Unit tests for Task 1: agy pool model-bucket matching, headroom ordering, and bucket cooldown."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from typing import Any

import pytest  # type: ignore[import-not-found,unused-ignore]

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import agy_profile_pool as pool  # noqa: E402

THRESHOLDS = {
    "5h_min_fraction": 0.15,
    "7d_min_fraction": 0.02,
    "agy_argon_min_fraction": 0.10,
}


def _seed_pool(real_home: Path, profiles: list[tuple[str, int]]) -> None:
    d3_dir = real_home / ".d3nexus"
    d3_dir.mkdir(parents=True, exist_ok=True)
    entries = []
    for name, prio in profiles:
        (real_home / "antigravity_homes" / name).mkdir(parents=True, exist_ok=True)
        entries.append({"profile": name, "priority": prio, "max_concurrent": 2})
    (d3_dir / "agy_profiles.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "pool": entries,
                "lease_ttl_seconds": 180,
                "heartbeat_seconds": 30,
                "exhausted_recheck_seconds": 600,
                "agy_extra_args": [],
            }
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    ("model_id", "expected_pool"),
    [
        ("gemini-4-argon-high", "argonWeekly"),
        ("gemini-pro-orchestrator-g1-pro", "argonWeekly"),
        ("gemini-4-hydrogen-xhigh", "gemini5h"),
        ("gemini-4-carbon-medium", "gemini5h"),
        ("gemini-pro-orchestrator-neon", "gemini5h"),
        ("claude-opus-5-5-high", "claude5h"),
        ("claude-sonnet-5.5", "claude5h"),
        ("gpt-oss-120b", "claude5h"),
    ],
)
def test_agy_quota_pool_for_model_maps_families(
    model_id: str, expected_pool: str
) -> None:
    assert pool.agy_quota_pool_for_model(model_id) == expected_pool


def test_sanitize_quota_preserves_third_party_and_entitlement_fields() -> None:
    now = datetime(2026, 12, 4, 4, 0, tzinfo=timezone.utc)
    raw = {
        "status": "ACTIVE",
        "hasArgon": False,
        "availableModels": ["gemini-4-hydrogen-xhigh", "claude-opus-5-5-high"],
        "gemini5h": {
            "fraction": 0.85,
            "resetTime": "2026-12-04T08:00:00Z",
            "unavailable": False,
        },
        "geminiWeekly": {"fraction": 0.70, "resetTime": "2026-12-09T00:00:00Z"},
        "claude5h": {
            "fraction": 0.40,
            "resetTime": "2026-12-04T07:00:00Z",
            "unavailable": False,
        },
        "claudeWeekly": {"fraction": 0.55, "resetTime": "2026-12-09T00:00:00Z"},
        "argonWeekly": {"fraction": 0.0, "unavailable": True, "sharedPool": False},
    }
    clean = pool._sanitize_quota_payload(raw, fetched_at=now)
    assert clean is not None
    assert clean["hasArgon"] is False
    assert clean["availableModels"] == [
        "gemini-4-hydrogen-xhigh",
        "claude-opus-5-5-high",
    ]
    assert clean["claude5h"]["fraction"] == pytest.approx(0.40)
    assert clean["claudeWeekly"]["fraction"] == pytest.approx(0.55)
    assert clean["argonWeekly"]["unavailable"] is True


@pytest.mark.parametrize(
    ("quota_pool", "payload", "expected_ok"),
    [
        # Observation 2272: Gemini/Argon healthy, third-party claude5h exhausted -> False
        (
            "claude5h",
            {
                "status": "ACTIVE",
                "gemini5h": {"fraction": 0.83},
                "argonWeekly": {"fraction": 0.73},
                "claude5h": {"fraction": 0.0},
                "claudeWeekly": {"fraction": 0.50},
            },
            False,
        ),
        # Null-safe: missing claudeWeekly or fraction=None must never raise TypeError
        (
            "claude5h",
            {
                "status": "ACTIVE",
                "claude5h": {"fraction": 0.60},
                "claudeWeekly": {"fraction": None},
            },
            True,
        ),
        (
            "gemini5h",
            {
                "status": "ACTIVE",
                "gemini5h": {"fraction": 0.50},
                "geminiWeekly": None,
            },
            True,
        ),
        (
            "gemini5h",
            {
                "status": "ACTIVE",
                "gemini5h": {"fraction": None},
                "geminiWeekly": {"fraction": 0.80},
            },
            True,
        ),
        # Shared Argon pool with exhausted gemini5h must fail
        (
            "argonWeekly",
            {
                "status": "ACTIVE",
                "argonWeekly": {"fraction": 0.50, "sharedPool": True},
                "gemini5h": {"fraction": 0.05},
            },
            False,
        ),
        # Unavailable bucket must fail even if fraction=1.0
        (
            "argonWeekly",
            {
                "status": "ACTIVE",
                "argonWeekly": {"fraction": 1.0, "unavailable": True},
            },
            False,
        ),
    ],
)
def test_evaluate_agy_quota_null_safe_and_bucket_specific(
    quota_pool: str, payload: dict[str, Any], expected_ok: bool
) -> None:
    verdict = pool.evaluate_agy_quota(payload, quota_pool, THRESHOLDS)
    assert verdict.sufficient is expected_ok


def test_max_headroom_selects_highest_fraction_and_ties_by_pool_order(
    tmp_path: Path,
) -> None:
    _seed_pool(tmp_path, [("prof_a", 1), ("prof_b", 1), ("prof_c", 1), ("prof_d", 1)])
    now = datetime(2026, 12, 4, 4, 0, tzinfo=timezone.utc)
    payloads: dict[str, dict[str, Any]] = {
        # Within priority 1: prof_a has active 30% Argon, prof_b lacks Argon entitlement,
        # prof_c and prof_d tie at 85% Argon (prof_c precedes prof_d in pool order).
        "prof_a": {
            "status": "ACTIVE",
            "hasArgon": True,
            "availableModels": ["gemini-4-argon-high"],
            "argonWeekly": {"fraction": 0.30},
        },
        "prof_b": {
            "status": "ACTIVE",
            "hasArgon": False,
            "availableModels": ["gemini-4-hydrogen-xhigh"],
            "argonWeekly": {"fraction": 0.99, "unavailable": True},
        },
        "prof_c": {
            "status": "ACTIVE",
            "hasArgon": True,
            "availableModels": ["gemini-4-argon-high"],
            "argonWeekly": {"fraction": 0.85},
        },
        "prof_d": {
            "status": "ACTIVE",
            "hasArgon": True,
            "availableModels": ["gemini-4-argon-high"],
            "argonWeekly": {"fraction": 0.85},
        },
    }

    acq1 = pool.acquire(
        "rev-1",
        real_home=tmp_path,
        quota_pool="argonWeekly",
        thresholds=THRESHOLDS,
        fetcher=lambda p: payloads[p],
        resident_probe=lambda _p: False,
        now=now,
        required_model="gemini-4-argon-high",
        selection_strategy="max_headroom",
    )
    assert acq1.profile == "prof_c"
    assert acq1.skipped.get("prof_b") == "model_not_offered"
    pool.release(acq1.owner_id, real_home=tmp_path, now=now)

    # Excluding prof_c picks prof_d (85%), then excluding both picks prof_a (30%).
    acq2 = pool.acquire(
        "rev-2",
        real_home=tmp_path,
        quota_pool="argonWeekly",
        thresholds=THRESHOLDS,
        fetcher=lambda p: payloads[p],
        resident_probe=lambda _p: False,
        now=now,
        exclude_profiles={"prof_c"},
        required_model="gemini-4-argon-high",
        selection_strategy="max_headroom",
    )
    assert acq2.profile == "prof_d"
    pool.release(acq2.owner_id, real_home=tmp_path, now=now)

    acq3 = pool.acquire(
        "rev-3",
        real_home=tmp_path,
        quota_pool="argonWeekly",
        thresholds=THRESHOLDS,
        fetcher=lambda p: payloads[p],
        resident_probe=lambda _p: False,
        now=now,
        exclude_profiles={"prof_c", "prof_d"},
        required_model="gemini-4-argon-high",
        selection_strategy="max_headroom",
    )
    assert acq3.profile == "prof_a"
    pool.release(acq3.owner_id, real_home=tmp_path, now=now)


def test_claude5h_cooldown_isolated_within_120s_cache_ttl(tmp_path: Path) -> None:
    _seed_pool(tmp_path, [("prof_1", 1), ("prof_2", 2)])
    now = datetime(2026, 12, 4, 4, 0, tzinfo=timezone.utc)
    fetch_calls: list[str] = []

    def fake_fetcher(p: str) -> dict[str, Any]:
        fetch_calls.append(p)
        return {
            "status": "ACTIVE",
            "hasArgon": True,
            "availableModels": ["claude-opus-5-5-high", "gemini-4-hydrogen-xhigh"],
            "gemini5h": {"fraction": 0.90},
            "geminiWeekly": {"fraction": 0.80},
            "claude5h": {"fraction": 0.75 if p == "prof_1" else 0.50},
            "claudeWeekly": {"fraction": 0.60},
            "argonWeekly": {"fraction": 0.70},
        }

    # First claude5h review acquires prof_1 (75% > 50%) and caches its quota at t=0.
    acq1 = pool.acquire(
        "rev-cld-1",
        real_home=tmp_path,
        quota_pool="claude5h",
        thresholds=THRESHOLDS,
        fetcher=fake_fetcher,
        resident_probe=lambda _p: False,
        now=now,
        required_model="claude-opus-5-5-high",
        selection_strategy="max_headroom",
    )
    assert acq1.profile == "prof_1"
    pool.release(acq1.owner_id, real_home=tmp_path, now=now)

    # Runtime Third-party quota reached on prof_1 marks bucket_exhausted["claude5h"].
    pool.mark_exhausted(
        "prof_1",
        until=now + timedelta(hours=3),
        reason="quota:claude5h",
        real_home=tmp_path,
        now=now + timedelta(seconds=10),
        quota_pool="claude5h",
    )

    # 30s later (inside 120s cache TTL): next claude5h review skips prof_1 and picks prof_2!
    acq2 = pool.acquire(
        "rev-cld-2",
        real_home=tmp_path,
        quota_pool="claude5h",
        thresholds=THRESHOLDS,
        fetcher=fake_fetcher,
        resident_probe=lambda _p: False,
        now=now + timedelta(seconds=30),
        required_model="claude-opus-5-5-high",
        selection_strategy="max_headroom",
    )
    assert acq2.profile == "prof_2"
    assert acq2.skipped.get("prof_1") == "exhausted"
    pool.release(acq2.owner_id, real_home=tmp_path, now=now + timedelta(seconds=30))

    # Meanwhile, Role 2.3 programmer (gemini5h) STILL acquires prof_1 without obstruction!
    acq_gem = pool.acquire(
        "prog-1",
        real_home=tmp_path,
        quota_pool="gemini5h",
        thresholds=THRESHOLDS,
        fetcher=fake_fetcher,
        resident_probe=lambda _p: False,
        now=now + timedelta(seconds=35),
    )
    assert acq_gem.profile == "prof_1"
    pool.release(acq_gem.owner_id, real_home=tmp_path, now=now + timedelta(seconds=35))

    # clear_exhausted clears bucket_exhausted so prof_1 is eligible for claude5h again.
    pool.clear_exhausted("prof_1", real_home=tmp_path)
    acq3 = pool.acquire(
        "rev-cld-3",
        real_home=tmp_path,
        quota_pool="claude5h",
        thresholds=THRESHOLDS,
        fetcher=fake_fetcher,
        resident_probe=lambda _p: False,
        now=now + timedelta(seconds=40),
        required_model="claude-opus-5-5-high",
        selection_strategy="max_headroom",
    )
    assert acq3.profile == "prof_1"
    pool.release(acq3.owner_id, real_home=tmp_path, now=now + timedelta(seconds=40))


def test_agy_profile_offers_model_entitlement_and_cold_cache() -> None:
    # Cold cache (empty payload or empty availableModels) admits unless capability flag rejects
    assert pool.agy_profile_offers_model({}, "gemini-4-argon-high") == (True, "")
    assert pool.agy_profile_offers_model(
        {"status": "ACTIVE", "hasArgon": True, "availableModels": []},
        "gemini-4-argon-high",
    ) == (True, "")

    # Third-party unavailable rejects claude/gpt models
    offered_cld, reason_cld = pool.agy_profile_offers_model(
        {"status": "ACTIVE", "claude5h": {"fraction": 1.0, "unavailable": True}},
        "claude-opus-5-5-high",
    )
    assert offered_cld is False
    assert "third-party bucket unavailable" in reason_cld

    # Non-empty availableModels enforces case-insensitive membership
    offered_missing, reason_missing = pool.agy_profile_offers_model(
        {"status": "ACTIVE", "availableModels": ["gemini-4-hydrogen-xhigh"]},
        "claude-sonnet-5.5",
    )
    assert offered_missing is False
    assert "not in availableModels" in reason_missing


def test_elapsed_claude5h_reset_bypasses_120s_cache_and_status_stays_account_wide(
    tmp_path: Path,
) -> None:
    _seed_pool(tmp_path, [("prof_1", 1), ("prof_2", 2)])
    t0 = datetime(2026, 12, 4, 4, 0, tzinfo=timezone.utc)
    reset_at = t0 + timedelta(seconds=25)
    clock = t0
    fetch_count = 0

    def fake_fetcher(p: str) -> dict[str, Any]:
        nonlocal fetch_count
        if p == "prof_1":
            fetch_count += 1
            frac = 0.05 if clock < reset_at else 0.90
            return {
                "status": "ACTIVE",
                "availableModels": ["claude-opus-5-5-high"],
                "gemini5h": {"fraction": 0.85},
                "claude5h": {
                    "fraction": frac,
                    "resetTime": "2026-12-04T04:00:25Z"
                    if clock < reset_at
                    else "2026-12-04T09:00:00Z",
                },
            }
        return {
            "status": "ACTIVE",
            "availableModels": ["claude-opus-5-5-high"],
            "gemini5h": {"fraction": 0.85},
            "claude5h": {"fraction": 0.40},
        }

    # At t=0, prof_1 fails preflight claude5h (< 15%) -> bucket_exhausted["claude5h"] until t+25s; prof_2 wins.
    acq1 = pool.acquire(
        "rev-1",
        real_home=tmp_path,
        quota_pool="claude5h",
        thresholds=THRESHOLDS,
        fetcher=fake_fetcher,
        resident_probe=lambda _p: False,
        now=clock,
        required_model="claude-opus-5-5-high",
        selection_strategy="max_headroom",
    )
    assert acq1.profile == "prof_2"
    assert acq1.skipped.get("prof_1") == "quota"
    assert fetch_count == 1
    pool.release(acq1.owner_id, real_home=tmp_path, now=clock)

    # At t=30s (within 120s TTL, after reset_at=t+25s), prof_1 bypasses cache, refetches 90%, and wins!
    clock = t0 + timedelta(seconds=30)
    acq2 = pool.acquire(
        "rev-2",
        real_home=tmp_path,
        quota_pool="claude5h",
        thresholds=THRESHOLDS,
        fetcher=fake_fetcher,
        resident_probe=lambda _p: False,
        now=clock,
        required_model="claude-opus-5-5-high",
        selection_strategy="max_headroom",
    )
    assert acq2.profile == "prof_1"
    assert fetch_count == 2
    pool.release(acq2.owner_id, real_home=tmp_path, now=clock)

    # Account-wide status:DISABLED via mark_exhausted(..., quota_pool="claude5h") blocks gemini5h too.
    pool.mark_exhausted(
        "prof_1",
        until=clock + timedelta(hours=1),
        reason="status:DISABLED",
        real_home=tmp_path,
        now=clock,
        quota_pool="claude5h",
    )
    acq_gem = pool.acquire(
        "prog-disabled-check",
        real_home=tmp_path,
        quota_pool="gemini5h",
        thresholds=THRESHOLDS,
        fetcher=fake_fetcher,
        resident_probe=lambda _p: False,
        now=clock + timedelta(seconds=5),
    )
    assert acq_gem.profile == "prof_2"
    assert acq_gem.skipped.get("prof_1") == "exhausted"
    pool.release(acq_gem.owner_id, real_home=tmp_path, now=clock + timedelta(seconds=5))


def test_default_pool_order_preserves_priority_over_higher_headroom(
    tmp_path: Path,
) -> None:
    _seed_pool(tmp_path, [("prof_prio1", 1), ("prof_prio2", 2)])
    now = datetime(2026, 12, 4, 4, 0, tzinfo=timezone.utc)
    payloads = {
        "prof_prio1": {
            "status": "ACTIVE",
            "gemini5h": {"fraction": 0.30, "resetTime": "2026-12-04T06:00:00Z"},
            "geminiWeekly": {"fraction": 0.80, "resetTime": "2026-12-09T00:00:00Z"},
        },
        "prof_prio2": {
            "status": "ACTIVE",
            "gemini5h": {"fraction": 0.95, "resetTime": "2026-12-04T08:00:00Z"},
            "geminiWeekly": {"fraction": 0.95, "resetTime": "2026-12-09T00:00:00Z"},
        },
    }
    acq_default = pool.acquire(
        "prog-edf",
        real_home=tmp_path,
        quota_pool="gemini5h",
        thresholds=THRESHOLDS,
        fetcher=lambda p: payloads[p],
        resident_probe=lambda _p: False,
        now=now,
    )
    assert acq_default.profile == "prof_prio1"
    pool.release(acq_default.owner_id, real_home=tmp_path, now=now)


def test_persist_cached_quotas_preserves_invalidated_claude5h_during_active_cooldown(
    tmp_path: Path,
) -> None:
    _seed_pool(tmp_path, [("prof_1", 1), ("prof_2", 1)])
    now = datetime(2026, 12, 4, 4, 0, tzinfo=timezone.utc)
    leases_path = pool.leases_file_path(tmp_path)

    # Mark prof_1 claude5h exhausted until t+3h.
    pool.mark_exhausted(
        "prof_1",
        until=now + timedelta(hours=3),
        reason="quota:claude5h",
        real_home=tmp_path,
        now=now,
        quota_pool="claude5h",
    )

    # Concurrent gemini5h max_headroom acquire fetches fresh quotas for both profiles (prof_2 wins at 0.95 > 0.80),
    # calling _persist_cached_quotas for prof_1 while prof_1's claude5h cooldown is still unexpired.
    payloads = {
        "prof_1": {
            "status": "ACTIVE",
            "availableModels": ["gemini-4-hydrogen-xhigh", "claude-opus-5-5-high"],
            "gemini5h": {"fraction": 0.80},
            "claude5h": {"fraction": 0.75},
        },
        "prof_2": {
            "status": "ACTIVE",
            "availableModels": ["gemini-4-hydrogen-xhigh", "claude-opus-5-5-high"],
            "gemini5h": {"fraction": 0.95},
            "claude5h": {"fraction": 0.60},
        },
    }
    acq = pool.acquire(
        "gem-headroom",
        real_home=tmp_path,
        quota_pool="gemini5h",
        thresholds=THRESHOLDS,
        fetcher=lambda p: payloads[p],
        resident_probe=lambda _p: False,
        now=now + timedelta(seconds=15),
        required_model="gemini-4-hydrogen-xhigh",
        selection_strategy="max_headroom",
    )
    assert acq.profile == "prof_2"
    pool.release(acq.owner_id, real_home=tmp_path, now=now + timedelta(seconds=15))

    doc = json.loads(leases_path.read_text(encoding="utf-8"))
    prof1_quota = doc["profiles"]["prof_1"]["quota"]
    assert prof1_quota["gemini5h"]["fraction"] == pytest.approx(0.80)
    assert prof1_quota["claude5h"]["fraction"] == pytest.approx(0.0)
