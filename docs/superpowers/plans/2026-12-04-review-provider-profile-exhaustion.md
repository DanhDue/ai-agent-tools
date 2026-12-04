# External Review Provider and Profile Exhaustion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use d3nexus:subagent-driven-development (recommended) or d3nexus:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Walk Principal Review and Cross-Model Review candidates as nested `(provider, profile)` loops with headroom-ordered `agy` pool leases, per-model entitlement and bucket matching, bucket-isolated `claude5h` cooldown, grounded failure classification, verdict-only round persistence, and distinct exit code `3` when every candidate pair is spent.

**Architecture:** `scripts/agy_profile_pool.py` gains model-to-bucket resolution (`argonWeekly`, `gemini5h`, `claude5h`), per-profile model-entitlement checks, null-safe window extraction, `selection_strategy="max_headroom"` candidate ordering (`(-target_bucket_fraction, pool_order_index)`), and `bucket_exhausted["claude5h"]` cooldown without touching persona `dispatch`'s default EDF rules. `run_external_review.py` runs mechanical pre-checks once, walks providers and profiles through one shared coordinator across all four external CLI review paths, launches non-host `agy` profiles via `zsh -ic 'ag_run "$0" cli "$@"'` with `--sandbox --mode plan` and lease heartbeats, classifies output with structural-verdict precedence over `stderr`/short-`stdout` error patterns, writes rounds only on verdict, and exits `3` when all pairs are exhausted; `lifecycle_runner.py` and the review/config/lifecycle skills align to exit `3` and exit `2`.

**Tech Stack:** Python 3 standard library only, `pytest`, `unittest`, `ruff`, `mypy`, `bash` (`scripts/verify.sh`).

**Spec:** [2026-12-04-review-provider-profile-exhaustion-design.md](../specs/2026-12-04-review-provider-profile-exhaustion-design.md)

## Table of Contents

- [Global Constraints](#global-constraints)
- [File Structure](#file-structure)
- [Task 1: Pool Bucket Matching, Headroom Ordering, and Bucket Cooldown](#task-1-pool-bucket-matching-headroom-ordering-and-bucket-cooldown)
- [Task 2: Nested Candidate Exhaustion, Leased Launch, and Grounded Classification](#task-2-nested-candidate-exhaustion-leased-launch-and-grounded-classification)
- [Task 3: Autonomous Lifecycle Runner Halt Handling for Exit 3 and Exit 2](#task-3-autonomous-lifecycle-runner-halt-handling-for-exit-3-and-exit-2)
- [Task 4: Skill Documentation Alignment, Spec Status Stamp, and Final Quality Gate](#task-4-skill-documentation-alignment-spec-status-stamp-and-final-quality-gate)

## Global Constraints

- Python 3 standard library only in all production modules (`scripts/agy_profile_pool.py`, `skills/dev-implementation/resources/scripts/run_external_review.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`).
- All unit and integration tests must use fake pools, fake quota fetchers, and fake CLI launchers/binaries in temporary directories; no test may call a real LLM model, run `security`, launch real `agy` / `ag_run` / `<profile>-cli`, or read host credentials or shell startup files.
- Never export or mutate `HOME`, `AGY_PROFILE`, or `TMPDIR` in the runner process; non-host `agy` launches pass `REAL_HOME` in the child environment to `zsh -ic 'ag_run "$0" cli "$@"'` after verifying `_ag_link_ok`, `_ag_rel_link`, and `ag_run`.
- Persona subagent dispatch (`scripts/agy_dispatch.py` / `dev_config.py dispatch`) keeps its existing fail-fast `model_unavailable` rule and default `"pool_order"` EDF selection.
- Preserve repository size and contract ceilings: `rules/CRITICAL_RULES.md <= 8192` bytes (do not grow it), `skills/dev-lifecycle/SKILL.md <= 2500` words, `skills/dev-implementation/SKILL.md <= 4500` words.
- Never open, grep, glob, or list `*.vi.md` files.
- Work strictly inside the isolated worktree `.worktrees/review_provider_profile_exhaustion` on branch `feat/review-provider-profile-exhaustion`; never touch the main checkout or sibling worktrees, never run `git push`, and never add `Co-Authored-By:` or other commit trailers. Commit titles follow `[SCOPE] Imperative title`.

---

## File Structure

| File | Responsibility | Change |
|---|---|---|
| `scripts/agy_profile_pool.py` | `agy_quota_pool_for_model`, `agy_profile_offers_model`, null-safe `evaluate_agy_quota` (`claude5h`, `argonWeekly`, `gemini5h`), `selection_strategy="max_headroom"`, `exclude_profiles`, `required_model`, and `bucket_exhausted["claude5h"]` cooldown | Modify |
| `skills/dev-implementation/resources/scripts/run_external_review.py` | Flag validation (`--auto-quota` vs `--model`/`--cli`), nested `(provider, profile)` walk across all 4 external CLI paths, leased `ag_run` sandbox launch + heartbeat + tree-mutation guard, grounded `classify_review_attempt()`, verdict-only round persistence with `Profile`, `len(completed) + 1` delta numbering, and exit code `3` | Modify |
| `skills/dev-implementation/resources/scripts/test_run_external_review.py` | Align existing failure/tree-modified assertions to verdict-only review-file persistence while keeping legacy `check()` / `record_round()` coverage | Modify |
| `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` | Handle `run_external_review.py` exit `3` (`REVIEW_PROVIDERS_EXHAUSTED`) and exit `2` (`REVIEW_EXECUTION_FAILED`) in both `step_principal_review()` and `step_cross_model_review()` | Modify |
| `skills/principal-review/SKILL.md` | Document nested `(provider, profile)` exhaustion, `agy` pool headroom & bucket rules, verdict-only round recording, and exit `3` halt | Modify |
| `skills/cross-model-review/SKILL.md` | Document nested `(provider, profile)` exhaustion, `--cli ... [--model]` synopsis, verdict-only round recording, exit `3` halt, and unchanged `review-fixer` fail-fast rule | Modify |
| `skills/dev-config/SKILL.md` | Document review pool leasing, model-entitlement & `claude5h` bucket checks, and `bucket_exhausted` isolation from persona `dispatch` | Modify |
| `skills/dev-lifecycle/SKILL.md` | Clarify persona-only no-fallback vs external review `(provider, profile)` exhaustion within `<= 2500` words | Modify |
| `skills/dev-implementation/SKILL.md` | Document exit `3` (`--pending-decision` & stop) in Automated Transition to Cross-Model Review within `<= 4500` words | Modify |
| `skills/dev-lifecycle/references/governance-checklists.md` | Update `§1.1` (`agy` bucket rules + nested exhaustion) and `§2.2` (persona scope of `model_unavailable`) | Modify |
| `skills/dev-lifecycle/references/principal-review.md` | Align Stage 2 review procedure to layered `dev-config review`, verdict-only round commits, and exit `3` stop | Modify |
| `skills/dev-lifecycle/references/autonomous-mode.md` | Align `PRINCIPAL_REVIEW` / `CROSS_MODEL_REVIEW` `REVIEW_PROVIDERS_EXHAUSTED` vs persona `MODEL_UNAVAILABLE` | Modify |
| `docs/superpowers/specs/2026-12-04-review-provider-profile-exhaustion-design.md` | Stamp `Status: Approved (Gate 1, 2026-12-04)` | Modify |
| `scripts/verify.sh` | Register section `41` test suites | Modify |
| `tests/test_rpe_pool_headroom_and_buckets.py` | Unit tests for Task 1 pool bucket matching, null-safety, `max_headroom` tie-breaking, `exclude_profiles`, and `bucket_exhausted["claude5h"]` | Create |
| `tests/test_rpe_review_exhaustion.py` | Unit & integration tests for Task 2 nested `(provider, profile)` walk, fake `ag_run` lease launch, grounded error classification, verdict-only persistence, and exit `3` | Create |
| `tests/test_rpe_lifecycle_and_docs.py` | Unit & contract tests for Task 3 `lifecycle_runner.py` halts and Task 4 skill/governance contracts | Create |

---

### Task 1: Pool Bucket Matching, Headroom Ordering, and Bucket Cooldown

**Files:**
- Modify: `scripts/agy_profile_pool.py`
- Modify: `scripts/verify.sh`
- Create: `tests/test_rpe_pool_headroom_and_buckets.py`

**Interfaces:**
- Consumes: `scripts/persona_config.py` (`get_real_home`, `_atomic_write_json`).
- Produces in `scripts/agy_profile_pool.py`:
  - `ALLOWED_AGY_QUOTA_POOLS: frozenset[str] = frozenset({"argonWeekly", "gemini5h", "claude5h"})`
  - `agy_quota_pool_for_model(model_id: str) -> str`
  - `agy_profile_offers_model(payload: Mapping[str, Any], model_id: str) -> tuple[bool, str]`
  - `evaluate_agy_quota(payload: Mapping[str, Any], quota_pool: str, thresholds: Mapping[str, float]) -> QuotaVerdict`
  - `acquire(owner, *, real_home=None, host_profile=None, quota_pool="gemini5h", thresholds=None, fetcher=None, resident_probe=None, wait_seconds=0, poll_seconds=15, now=None, dry_run=False, exclude_profiles: Collection[str] = (), required_model: str | None = None, selection_strategy: str = "pool_order") -> Acquisition`
  - `mark_exhausted(profile, until=None, *, reason=None, quota=None, real_home=None, now=None, quota_pool: str | None = None) -> None`

- [ ] **Step 1: Write the failing unit tests for Task 1**

Create `tests/test_rpe_pool_headroom_and_buckets.py`:

```python
"""Unit tests for Task 1: agy pool model-bucket matching, headroom ordering, and bucket cooldown."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from typing import Any

import pytest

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
        "gemini5h": {"fraction": 0.85, "resetTime": "2026-12-04T08:00:00Z", "unavailable": False},
        "geminiWeekly": {"fraction": 0.70, "resetTime": "2026-12-09T00:00:00Z"},
        "claude5h": {"fraction": 0.40, "resetTime": "2026-12-04T07:00:00Z", "unavailable": False},
        "claudeWeekly": {"fraction": 0.55, "resetTime": "2026-12-09T00:00:00Z"},
        "argonWeekly": {"fraction": 0.0, "unavailable": True, "sharedPool": False},
    }
    clean = pool._sanitize_quota_payload(raw, fetched_at=now)
    assert clean is not None
    assert clean["hasArgon"] is False
    assert clean["availableModels"] == ["gemini-4-hydrogen-xhigh", "claude-opus-5-5-high"]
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
        #Unavailable bucket must fail even if fraction=1.0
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
    _seed_pool(tmp_path, [("prof_a", 1), ("prof_b", 2), ("prof_c", 3), ("prof_d", 4)])
    now = datetime(2026, 12, 4, 4, 0, tzinfo=timezone.utc)
    payloads: dict[str, dict[str, Any]] = {
        # prof_a has priority 1 and active 30% Argon, prof_b lacks Argon entitlement,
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
```

- [ ] **Step 2: Run the new unit tests to verify they fail**

Run: `python3 -m pytest tests/test_rpe_pool_headroom_and_buckets.py -q`
Expected: FAIL with `AttributeError: module 'agy_profile_pool' has no attribute 'agy_quota_pool_for_model'`.

- [ ] **Step 3: Implement Task 1 in `scripts/agy_profile_pool.py` and register in `scripts/verify.sh`**

In `scripts/agy_profile_pool.py`:
1. Update `_QUOTA_WINDOW_KEYS` (`L80`) and add `ALLOWED_AGY_QUOTA_POOLS` + `ALLOWED_SELECTION_STRATEGIES`:
   ```python
   _QUOTA_WINDOW_KEYS: tuple[str, ...] = (
       "gemini5h",
       "geminiWeekly",
       "claude5h",
       "claudeWeekly",
       "argonWeekly",
   )
   ALLOWED_AGY_QUOTA_POOLS: frozenset[str] = frozenset(
       {"argonWeekly", "gemini5h", "claude5h"}
   )
   ALLOWED_SELECTION_STRATEGIES: frozenset[str] = frozenset(
       {"pool_order", "max_headroom"}
   )
   ```
2. Add `agy_quota_pool_for_model(model_id: str) -> str`, `_safe_window_info(payload: Mapping[str, Any], key: str) -> tuple[Mapping[str, Any] | None, float | None, bool]`, and `agy_profile_offers_model(payload: Mapping[str, Any], model_id: str) -> tuple[bool, str]`:
   ```python
   def agy_quota_pool_for_model(model_id: str) -> str:
       """Return the agy quota pool ('claude5h', 'argonWeekly', or 'gemini5h') consumed by `model_id`."""
       low = str(model_id or "").strip().lower()
       if any(tok in low for tok in ("claude", "sonnet", "opus", "haiku", "gpt")):
           return "claude5h"
       if "argon" in low or ("orchestrator" in low and "g1-pro" in low):
           return "argonWeekly"
       return "gemini5h"


   def _safe_window_info(
       payload: Mapping[str, Any] | None, key: str
   ) -> tuple[Mapping[str, Any] | None, float | None, bool]:
       """Null-safely extract (window_dict, finite_fraction_or_none, unavailable_bool)."""
       if not isinstance(payload, Mapping):
           return None, None, False
       win = payload.get(key)
       if not isinstance(win, Mapping):
           return None, None, False
       unavailable = bool(win.get("unavailable", False))
       raw_frac = win.get("fraction")
       if (
           raw_frac is not None
           and not isinstance(raw_frac, bool)
           and isinstance(raw_frac, (int, float))
       ):
           fval = float(raw_frac)
           if math.isfinite(fval):
               return win, fval, unavailable
       return win, None, unavailable


   def agy_profile_offers_model(
       payload: Mapping[str, Any] | None, model_id: str
   ) -> tuple[bool, str]:
       """Check whether a profile's quota/discovery payload offers `model_id`."""
       clean_model = str(model_id or "").strip()
       if not clean_model or not isinstance(payload, Mapping) or not payload:
           return True, ""
       q_pool = agy_quota_pool_for_model(clean_model)
       if q_pool == "argonWeekly":
           _, _, argon_unavail = _safe_window_info(payload, "argonWeekly")
           if payload.get("hasArgon") is False or argon_unavail:
               return False, f"model {clean_model} not offered (Argon unavailable)"
       elif q_pool == "claude5h":
           _, _, cld_unavail = _safe_window_info(payload, "claude5h")
           if cld_unavail:
               return False, f"model {clean_model} not offered (third-party bucket unavailable)"
       avail = payload.get("availableModels")
       if isinstance(avail, list):
           normalized = {
               str(item).strip().lower()
               for item in avail
               if isinstance(item, str) and item.strip()
           }
           if normalized and clean_model.lower() not in normalized:
               return False, f"model {clean_model} not in availableModels"
       return True, ""
   ```
   (Import `math` and `Collection` from `collections.abc` at top of `scripts/agy_profile_pool.py`.)
3. Extend `_empty_profile_record()`, `_load_or_init_leases_doc()`, `_ensure_profile_record()`, and `clear_exhausted()` to include `"bucket_exhausted": {}` (normalizing mapping entries `{bucket: {"until": ..., "checked_at": ..., "reason": ...}}`).
4. Extend `_sanitize_quota_payload()` (`L526`) to preserve `"hasArgon"` (`bool`), `"availableModels"` (non-empty `list[str]`), and per-window `"unavailable"` (`bool`) and `"sharedPool"` (`bool`) alongside `"fraction"` (via `_safe_window_info`) and `"resetTime"`.
5. Update `evaluate_agy_quota()` (`L552`) using `_safe_window_info()`:
   - `argonWeekly`: fail if `argon_unavail` is `True` or (`argon_frac is not None` and `argon_frac < thresh_argon`); if `isinstance(argon_win, Mapping) and bool(argon_win.get("sharedPool"))`, also check `gemini5h` (`gem_unavail` or `gem_frac < thresh_5h`).
   - `claude5h`: check `claude5h` (`cld5_unavail` -> fail; `cld5_frac is not None and cld5_frac < thresh_5h` -> fail) and `claudeWeekly` (`cldw_unavail` -> fail; `cldw_frac is not None and cldw_frac <= thresh_7d` -> fail; missing `claudeWeekly` or `fraction is None` with `unavailable == False` does not fail).
   - `gemini5h`: check `gemini5h` (`gem5_unavail` -> fail; `gem5_frac is not None and gem5_frac < thresh_5h` -> fail) and `geminiWeekly` (`gemw_unavail` -> fail; `gemw_frac is not None and gemw_frac <= thresh_7d` -> fail).
6. Add `_is_bucket_entry_exhausted(entry, *, now, recheck_seconds)` reading `"until"` and `"checked_at"` on `bucket_exhausted[bucket]` sub-records, and `_is_bucket_exhausted_skip(rec, quota_pool, *, now, recheck_seconds)` combining top-level `_is_exhausted_skip(rec, ...)` (`"exhausted_until"` / `"exhausted_checked_at"`) with `_is_bucket_entry_exhausted(rec.get("bucket_exhausted", {}).get("claude5h"), ...)` when `quota_pool == "claude5h"`. Pass `quota_pool: str = "gemini5h"` into `_claim_tentative_lease(...)` so lock-time claims also enforce `_is_bucket_exhausted_skip`, and pass the active bucket's `until` into `_get_quota_for_candidate(...)` so an elapsed `claude5h` reset bypasses the 120s cache.
7. Extend `mark_exhausted(..., quota_pool: str | None = None)` and `_finalize_claim(..., quota_pool: str = "gemini5h", skip_exhaustion_mark: bool = False)`:
   - When `passed=True`, pop `rec["bucket_exhausted"].pop(quota_pool, None)`, and clear top-level `rec["exhausted_until"]`, `rec["exhausted_checked_at"]`, and `rec["exhausted_reason"]` when `quota_pool != "claude5h"` (or when top-level `exhausted_until` has already elapsed).
   - When `skip_exhaustion_mark=True` (`model_not_offered`), `_finalize_claim` releases the tentative lease without touching `exhausted_until` or `bucket_exhausted`.
   - When `quota_pool == "claude5h"` and the failure is bucket quota exhaustion (not account-wide `status:DISABLED` / `status:AUTH_NEEDED`), write `rec["bucket_exhausted"]["claude5h"] = {"until": ..., "checked_at": _format_utc(now), "reason": ...}` and invalidate cached `claude5h` (`rec["quota"]["claude5h"]["fraction"] = 0.0` when present, or `rec["quota"] = None` when `sanitized_quota` is `None`), leaving top-level `rec["exhausted_until"]` unchanged!
8. Extend `acquire()` and `_attempt_acquire_once()` with `exclude_profiles: Collection[str] = ()`, `required_model: str | None = None`, and `selection_strategy: str = "pool_order"`:
   - Under `"pool_order"` (default): existing candidate loop plus `exclude_profiles`, `_is_bucket_exhausted_skip`, and `required_model` check.
   - Under `"max_headroom"`: keep normalized pool entries indexed `0..N-1` (`pool_order_index`); skip excluded, disabled, exhausted (account or `bucket_exhausted[quota_pool]`), leased, and resident-process profiles; fetch/read quota (`_get_quota_for_candidate`) for remaining candidates, persist fresh sanitized quota / preflight rejections (`status:<X>`, `model_not_offered`, `quota`), sort passing candidates by `(-target_fraction, pool_order_index)` where `target_fraction` is `_safe_window_info(payload, quota_pool)[1]` (default `-1.0` if `None`), and claim + finalize the highest-ranked candidate that still has capacity under `_claim_tentative_lease`.
9. Register `("41", "pytest", "tests/test_rpe_pool_headroom_and_buckets.py", 10, False),` in `scripts/verify.sh` right after section `40`.

- [ ] **Step 4: Run Task 1 tests, regression suites, and scoped static checks**

Run:
```bash
python3 -m pytest tests/test_rpe_pool_headroom_and_buckets.py tests/test_fpg_agy_profile_pool.py tests/test_fpg_agy_dispatch.py -q
ruff format --check scripts/agy_profile_pool.py tests/test_rpe_pool_headroom_and_buckets.py
ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/agy_profile_pool.py tests/test_rpe_pool_headroom_and_buckets.py
mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/agy_profile_pool.py tests/test_rpe_pool_headroom_and_buckets.py
```
Expected: all tests and static checks PASS with `0` errors.

- [ ] **Step 5: Commit Task 1**

```bash
git add scripts/agy_profile_pool.py scripts/verify.sh tests/test_rpe_pool_headroom_and_buckets.py
git commit -m "[REVIEW] Add model bucket matching, headroom ordering, and claude5h cooldown" -m "- Map agy models to claude5h, argonWeekly, or gemini5h with null-safe window checks
- Add max_headroom selection_strategy, exclude_profiles, and required_model filtering to acquire
- Isolate claude5h cooldown in bucket_exhausted without blocking gemini5h or argonWeekly"
```

---

### Task 2: Nested Candidate Exhaustion, Leased Launch, and Grounded Classification

**Files:**
- Modify: `skills/dev-implementation/resources/scripts/run_external_review.py`
- Modify: `skills/dev-implementation/resources/scripts/test_run_external_review.py`
- Modify: `scripts/verify.sh`
- Create: `tests/test_rpe_review_exhaustion.py`

**Interfaces:**
- Consumes from `scripts/agy_profile_pool.py`: `acquire`, `heartbeat`, `release`, `mark_exhausted`, `load_pool_config`, `detect_host_profile`, `agy_quota_pool_for_model`, `agy_profile_offers_model`, `evaluate_agy_quota`.
- Produces in `skills/dev-implementation/resources/scripts/run_external_review.py`:
  - `EXIT_CANDIDATES_EXHAUSTED: int = 3`
  - `@dataclass(frozen=True) class AttemptClassification(kind: str, category: str | None, verdict: str | None, findings: list[tuple[str, str, str]], reason: str, reset_hint: str | None = None)`
  - `classify_review_attempt(code: int | None, out: str, err: str, changed: Sequence[str]) -> AttemptClassification`
  - `evaluate_provider_quota(cli: str, quota_data: Mapping[str, Any], *, thresholds: Mapping[str, float] | None = None, model_id: str | None = None) -> tuple[bool, str]`

- [ ] **Step 1: Write the failing unit & integration tests for Task 2**

Create `tests/test_rpe_review_exhaustion.py` covering:
1. Flag validation: `--auto-quota --model opus` and `--auto-quota --cli claude` both exit `2` before running any pre-check or CLI (`0` calls to fake launcher/fetcher).
2. Full nested `(provider, profile)` exhaustion with `--auto-quota`:
   - `claude/default` skipped on low `5H` (`4% < 15%`),
   - `codex/default` passes preflight then fails at runtime on `stderr` with `"ERROR: You've hit your usage limit ... try again at 6:29 PM"` (no round persisted),
   - `kiro/default` skipped (`binary not found on PATH`),
   - `agy` pool has `prof_unentitled` (`hasArgon=False`), `prof_low_headroom` (`argonWeekly=35%`), and `prof_high_headroom` (`argonWeekly=85%`): `prof_high_headroom` is tried first (`max_headroom`), fails at runtime with `RESOURCE_EXHAUSTED (code 429): Individual quota reached ... Resets in 3h27m` (added to `exclude_profiles` + `mark_exhausted`), then `prof_low_headroom` runs via `zsh -ic 'ag_run "$0" cli "$@"'` with `--sandbox --mode plan`, refreshes lease heartbeat, releases lease, and returns `Verdict: PASS` -> exits `0`, writes `Round 1` with `- **CLI**: agy` and `- **Profile**: prof_low_headroom`!
3. Runtime `exclude_profiles` mandatory invariant on `claude5h`: when `agy` is bound to `claude-opus-5-5-high`, `prof_1` (`claude5h=80%`) fails at runtime with `HTTP 429 RESOURCE_EXHAUSTED: Third-party quota reached`, `prof_1` is added to `exclude_profiles` and `bucket_exhausted["claude5h"]` (while top-level `exhausted_until` stays `None`), and `prof_2` (`claude5h=60%`) completes the review without re-selecting `prof_1`.
4. All pairs spent -> exits `3` (`EXIT_CANDIDATES_EXHAUSTED`), prints structured per-pair reason lines to `stderr`, and leaves `review_results.md` / `principal_review.md` absent (clean git tree).
5. Explicit `--cli agy` loops only over `agy` pool profiles; explicit `--cli claude` checks `claude/default` quota before launch and exits `3` when below threshold (Observation `2242`).
6. Classification precedence & prose safety:
   - Valid `PASS` or `CHANGES REQUIRED` output quoting `"HTTP 429 Too Many Requests"`, `"RESOURCE_EXHAUSTED"`, `"PERMISSION_DENIED"`, and `"You've hit your usage limit"` in `stdout` classifies as `"verdict"` (never rotates!).
   - Long `stdout` (`> 8` lines) without `Verdict:` quoting `"HTTP 429 RESOURCE_EXHAUSTED"` classifies as `"bad_review"` -> exits `2` immediately without rotating or writing `review_results.md`.
   - Short non-zero `claude -p` error on `stdout` (`code=1`, `out="Credit balance is too low\n"`, `err=""`) classifies as `"profile_unusable"` (`category="quota"`) -> rotates to next provider!
   - Bare `CHANGES REQUIRED` with `0` findings, timeout (`code=None`), and working-tree modification (`changed` non-empty) all stop immediately with exit `2`, write raw output to `build/reviews/`, and write nothing to `review_results.md`.
7. Completed-only round numbering (`delta_round_context`): when `review_results.md` has `Round 1 (completed)` and a legacy `Round 2 (no verdict)`, the next review prompts as `Delta Review (Round 2)` (from `len(completed) + 1`), not `Convergence Mode (Round 3)`.
8. Ad-hoc modes (`--kind principal --doc <path>` and ad-hoc branch code review without `--epic-dir`) use the same nested loop and exit `3` when all candidates are spent.

Also update `skills/dev-implementation/resources/scripts/test_run_external_review.py` so existing unit tests stay hermetic and match verdict-only persistence and exit `3` candidate exhaustion:
- In `ReviewCase.setUp()`: isolate `REAL_HOME` to `self.home` (or install a clean fake quota fetcher override in `tearDown`-managed cleanup) so zero host Keychain or live quota state is ever read.
- Update `test_changes_required_without_a_finding_line_is_no_verdict`, `test_vth_fr_07_a_reviewer_that_modifies_the_tree_is_discarded`, and `test_srs_ar_01_streaming_timeout_clean_termination`: assert exit code `2`, `self.results.exists()` is `False`, and raw attempt log exists under `self.root / "build" / "reviews"` containing the captured error/timeout/tree-modified note.
- Update `test_vth_fr_08_a_failing_silent_or_slow_cli_records_no_verdict`: assert `mode="fail"` (`"credit balance is too low"`, `profile_unusable:quota` on single candidate `claude/default`) exits `3`, `mode="silent"` (`bad_review`) and `mode="slow"` (`timeout`) exit `2`, `self.results.exists()` remains `False` across all three, and all three write raw logs under `self.root / "build" / "reviews"`.
- Update `test_rts_st_02_incomplete_round_reflects_status`: seed a legacy `no verdict` round fixture directly into `self.results` before calling `main(["triage", "--epic-dir", "demo"])` so backward-compatible `triage` over historical incomplete rounds remains covered.
- Update `test_vth_fr_06_a_missing_cli_or_a_dirty_tree_stops_the_review_before_it_runs` and `test_srs_ec_03_missing_external_cli_guidance`: assert missing `claude` binary exits `3` (`EXIT_CANDIDATES_EXHAUSTED`) with `"not found on PATH"` in `stderr` (`claude/default: SKIPPED (binary not found on PATH)`), while dirty working tree continues to fail preflight with exit `2`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python3 -m pytest tests/test_rpe_review_exhaustion.py -q`
Expected: FAIL (`EXIT_CANDIDATES_EXHAUSTED` / `classify_review_attempt` not yet implemented).

- [ ] **Step 3: Implement Task 2 in `skills/dev-implementation/resources/scripts/run_external_review.py` and register in `scripts/verify.sh`**

Key implementation details in `run_external_review.py`:
1. Load `scripts/agy_profile_pool.py` via `_load_pool_module()` (alongside `_load_persona_config_module()`). Define `EXIT_CANDIDATES_EXHAUSTED = 3`.
2. Keep `_default_quota_fetcher(cli: str, profile: str | None = None) -> dict[str, Any]` callable with a single positional `cli` argument (for `scripts/dev_config.py` and 1-arg test mocks) and make it strictly hermetic under isolated `REAL_HOME`:
   - Resolve `real_home = _load_persona_config_module().get_real_home()`. Before calling `agy_quota`, return `{}` immediately if the provider's local state directory/file does not exist under `real_home` (`claude`: neither `.claude.json` nor `.claude/.credentials.json`; `codex`: no `.codex/`; `kiro`: none of `.kiro`, `.aws/sso/cache`, `.local/share/kiro-cli`; `agy`: neither `antigravity_homes/<prof>` nor `.gemini/antigravity`). This guarantees subprocess tests with `REAL_HOME = tmp_dir` never invoke `/usr/bin/security` against the host macOS Keychain or make network calls.
   - Make `evaluate_provider_quota(cli, quota_data, *, thresholds=None, model_id=None)` null-safe across all providers (`_safe_num(win, key, default)` so `{"fraction": None}` or missing `geminiWeekly` never raises `TypeError`):
     - When `quota_data` is empty `{}` (unconfigured telemetry in hermetic environments with no `status` and no window dicts), return `(True, "quota_unknown")` (matching `dev_config._evaluate_binding_quota` and `agy_profile_pool.evaluate_agy_quota`).
     - For `claude` and `codex`, accept `status in ("ACTIVE", "IDLE")` (`agy_quota.py` reports `status == "IDLE"` with `fraction == 1.0` whenever no 5-hour rolling window is currently active), require `frac_5h >= eff_thresholds["5h_min_fraction"]`, and require `frac_7d > eff_thresholds["7d_min_fraction"]` when `geminiWeekly.fraction` is a finite number.
     - For `cli == "agy"`, delegate to `pool.agy_quota_pool_for_model(eff_model)`, `pool.agy_profile_offers_model(quota_data, eff_model)`, and `pool.evaluate_agy_quota(quota_data, q_pool, eff_thresholds)`.
3. Implement `classify_review_attempt(code, out, err, changed)` enforcing the exact 5-step precedence order:
   - `changed` non-empty -> `AttemptClassification("tree_modified", None, None, [], ...)`
   - `code is None` -> `AttemptClassification("timeout", None, None, [], ...)`
   - Parse `verdict` (`VERDICT` last match) and `findings = parse_findings(out, verdict)`:
     - `code == 0` and `verdict is not None` and not (`verdict == "CHANGES REQUIRED"` and not `findings`) -> `AttemptClassification("verdict", None, verdict, findings, "completed")`
     - `verdict == "CHANGES REQUIRED"` and not `findings` -> `AttemptClassification("unparseable_verdict", None, verdict, [], "CHANGES REQUIRED with 0 parsed findings")`
   - Otherwise inspect `err` against grounded regex tables (`_QUOTA_PATTERNS`, `_DISABLED_PATTERNS`, `_AUTH_PATTERNS`, `_MODEL_UNAVAILABLE_PATTERNS`, `_BINARY_MISSING_PATTERNS` + `code == 127`), and inspect `out` **only** when `code != 0`, `verdict is None`, `not findings`, `len([ln for ln in out.splitlines() if ln.strip()]) <= 8`, and `len(out.encode("utf-8")) <= 1024`. Extract optional reset hint (`Resets in ...`, `try again at ...`, `resets ...`). If matched, return `AttemptClassification("profile_unusable", category, None, [], reason, reset_hint)`; else return `AttemptClassification("bad_review", None, None, [], reason)`.
4. Implement `_write_attempt_raw_log(root, target_slug, kind, attempt_num, cli, profile, sha, out, err, code, timeout, status_note) -> Path` writing to `build/reviews/<target_slug>_<kind>_attempt<attempt_num>_<cli>_<profile>_<sha7>.raw.log`.
5. Implement `_execute_candidate(...)` supporting:
   - Direct non-pool CLI launch (`claude`, `codex`, `kiro`, or host `agy`): when no child `env` override is required, delegate directly to `execute(cmd, root, args.timeout, prompt)` with its exact 4-positional-argument signature so `mock.patch("run_external_review.execute")` in `test_rwe_ec_04_facts_timeout_separated_from_cli_timeout` continues to intercept the 4th call; when restoring `HOME=str(real_home)` for `kiro` inside `antigravity_homes/`, pass `env` via a small helper invoked inside `execute` (keeping `D3NEXUS_HEADLESS=1` set),
   - Leased non-host `agy` launch (`via_ag_run=True`): run once-per-process `zsh -ic 'typeset -f _ag_link_ok _ag_rel_link ag_run >/dev/null'` preflight with `REAL_HOME=str(real_home)` in child `env`, then spawn `["zsh", "-ic", 'ag_run "$0" cli "$@"', profile, "--sandbox", "--mode", "plan", "--model", model_id, *agy_extra_args]` in `start_new_session=True` with daemon heartbeat thread (`pool.heartbeat(owner_id, real_home=real_home)`) and `SIGTERM` forwarding; release lease in `finally:`.
   - Injectable module-level hooks (`_pool_override`, `_quota_fetcher_override`, `_launcher_override`, `_preflight_override`, `_binary_resolver_override`) so tests inject fakes cleanly without spawning real CLIs.
   - Render `delta_round_context(..., cli=provider, model=model_id)` per candidate attempt so `- **Current Reviewer**:` in the prompt reflects the actual candidate `(provider, model_id)` executing that attempt. Note: completed verdict rounds continue writing `<epic>_<kind>_round<N>_<sha7>.raw.log` via `record_round()`; only non-verdict attempts call `_write_attempt_raw_log(...)`.
6. Implement `_run_with_candidate_exhaustion(...)` shared by `run()` (epic code), `run_principal()` (epic principal), `run_principal_doc()` (`--doc`), and `run_adhoc_code()` (ad-hoc diff):
   - Validate flags upfront in `run()`:
     - Reject `--auto-quota` + `--cli` with exit `2`.
     - Reject `--auto-quota` + `--model` with exit `2` (`"error: --model cannot be combined with --auto-quota; pass --cli <provider> --model <name> or configure per-provider models via 'dev-config review set'"`).
   - Run mechanical pre-checks **once** before entering the outer provider loop.
   - Outer loop over `providers`: `effective_priority` when `--auto-quota`, else `(resolved_single_cli,)`. (Skip `ollama` in `--auto-quota`; `--cli ollama` continues to `run_local()`.)
   - Inner loop for each `provider`:
     - Resolve `(model_id, thinking_level)` for `provider` (applying `args.model` in single-provider mode, or `config["providers"][provider]` in `--auto-quota`).
     - Check `binary_resolver(provider)`: if missing, append `f"{provider}/default: SKIPPED (binary not found on PATH)"` and move to next provider.
     - For non-`agy` (`claude`, `codex`, `kiro`): probe quota for `"default"` via `quota_fetcher(provider)`. If `not ok`, append `f"{provider}/default: SKIPPED ({detail})"` and continue. Otherwise launch, check `tree_changes()`, classify, and act.
     - For `agy`: compute `q_pool = pool.agy_quota_pool_for_model(model_id)`. If `pool_cfg["pool"]` is non-empty, loop calling `pool.acquire(owner, real_home=real_home, host_profile=host_prof, quota_pool=q_pool, thresholds=thresholds, fetcher=agy_profile_fetcher, wait_seconds=0, exclude_profiles=tried_agy_profiles, required_model=model_id, selection_strategy="max_headroom")`. Record any newly skipped pool profiles (`acq.skipped`) into the diagnostic ledger once. When `acq.profile` is `None`, move to the next provider. On runtime `profile_unusable`: **always** `tried_agy_profiles.add(profile)`, update `mark_exhausted` per category (`quota` with `quota_pool=q_pool`, `disabled` with `reason="status:DISABLED"`, `auth` with `reason="status:AUTH_NEEDED"`, skipping `mark_exhausted` on `model_not_offered`), record failure reason in ledger, and iterate. When `pool_cfg["pool"]` is empty, evaluate single host profile `host_prof or "default"` against `evaluate_provider_quota("agy", ..., model_id=model_id)` and run once directly (`via_ag_run=False`).
   - On `verdict`: for epic reviews call `record_round(..., extra={"Profile": profile_label, ...})` and `format_triage_header(..., profile=profile_label)`; for `--doc` and ad-hoc reviews print triage output and `update_sticky_review_config()`; return `1` if blocking findings else `0`.
   - When outer loop finishes with no verdict: print structured exhaustion summary to `stderr` and return `EXIT_CANDIDATES_EXHAUSTED` (`3`).
7. In `delta_round_context()` (`L1709`), change `next_round = len(all_rounds) + 1` to `next_round = len(completed) + 1`.
8. Register `("41", "pytest", "tests/test_rpe_review_exhaustion.py", 20, False),` in `scripts/verify.sh`.

- [ ] **Step 4: Run Task 2 tests, local/external review suites, and scoped static checks**

Run:
```bash
python3 -m pytest tests/test_rpe_review_exhaustion.py skills/dev-implementation/resources/scripts/test_run_external_review.py skills/dev-implementation/resources/scripts/test_local_review.py tests/test_urc_external_review_integration.py tests/test_g4t_pre_review_gate.py tests/test_token_throttling_acceptance.py -q
ruff format --check skills/dev-implementation/resources/scripts/run_external_review.py skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_rpe_review_exhaustion.py
ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/dev-implementation/resources/scripts/run_external_review.py skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_rpe_review_exhaustion.py
mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/dev-implementation/resources/scripts/run_external_review.py skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_rpe_review_exhaustion.py
```
Expected: all tests and static checks PASS with `0` errors.

- [ ] **Step 5: Commit Task 2**

```bash
git add skills/dev-implementation/resources/scripts/run_external_review.py skills/dev-implementation/resources/scripts/test_run_external_review.py scripts/verify.sh tests/test_rpe_review_exhaustion.py
git commit -m "[REVIEW] Exhaust review provider and profile candidates before stopping" -m "- Walk providers and pool profiles with max_headroom leases, ag_run sandbox, and tree guards
- Classify CLI infrastructure errors without matching prose inside valid reviews
- Record rounds with CLI and Profile only on verdict and exit 3 when all pairs are spent"
```

---

### Task 3: Autonomous Lifecycle Runner Halt Handling for Exit 3 and Exit 2

**Files:**
- Modify: `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- Modify: `scripts/verify.sh`
- Create: `tests/test_rpe_lifecycle_and_docs.py`

**Interfaces:**
- Consumes: `run_external_review.py` exit codes (`0`, `1`, `2`, `3`) and `LifecycleRunner._halt_with_decision(...)`.
- Produces in `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`:
  - `LifecycleRunner._recorded_review_rounds(self, kind: str) -> int`
  - `LifecycleRunner._handle_review_run_failure(self, kind: str, review_res: subprocess.CompletedProcess[str], rounds_before: int) -> bool`

- [ ] **Step 1: Write the failing unit tests for Task 3**

Create `tests/test_rpe_lifecycle_and_docs.py` testing:
1. `step_principal_review()` when `run_external_review.py run` exits `3` (`EXIT_CANDIDATES_EXHAUSTED` with quota diagnostics on `stderr`):
   - Does **not** invoke `run_external_review.py triage`,
   - Decrements `state.principal_round` back to `0`,
   - Halts at `StageName.HALTED.value` with `halt_reason == "REVIEW_PROVIDERS_EXHAUSTED"`,
   - Writes `pending_decision.json` (`kind == "quota"`) containing the per-pair exhaustion summary and checkpoint `quota_low`.
2. `step_principal_review()` when `run_external_review.py run` exits `2` (timeout / bad review / precondition blocked):
   - Does **not** invoke `triage`,
   - Decrements `state.principal_round` back to `0`,
   - Halts at `StageName.HALTED.value` with `halt_reason == "REVIEW_EXECUTION_FAILED"` and `kind == "blocker"` in `pending_decision.json`.
3. `step_cross_model_review()` when `run_external_review.py run` exits `3` (all pairs failed on auth/missing CLI without quota failure -> checkpoint `model_unavailable`, `kind == "blocker"`, `halt_reason == "REVIEW_PROVIDERS_EXHAUSTED"`) and when it exits `2` (`halt_reason == "REVIEW_EXECUTION_FAILED"`), never calling `triage`.

- [ ] **Step 2: Run the new tests to verify they fail**

Run: `python3 -m pytest tests/test_rpe_lifecycle_and_docs.py -q`
Expected: FAIL (`step_principal_review` currently ignores `returncode` and calls `triage`).

- [ ] **Step 3: Implement Task 3 in `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` and register in `scripts/verify.sh`**

In `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`:
1. Add `_recorded_review_rounds(self, kind: str) -> int` reading `principal_review.md` (`kind == "principal"`) or `review_results.md` (`kind == "code"`) and keeping `_recorded_code_rounds()` delegating to `self._recorded_review_rounds("code")`.
2. Add `_handle_review_run_failure(self, kind: str, review_res: subprocess.CompletedProcess[str], rounds_before: int) -> bool`:
   ```python
   def _handle_review_run_failure(
       self,
       kind: str,
       review_res: subprocess.CompletedProcess[str],
       rounds_before: int,
   ) -> bool:
       """Return True and halt cleanly when `run_external_review.py run` did not complete a round."""
       rc = review_res.returncode
       review_file = (
           self.root
           / ".devtool"
           / "epic"
           / self.epic_slug
           / ("principal_review.md" if kind == "principal" else "review_results.md")
       )
       no_new_round = (
           review_file.is_file()
           and self._recorded_review_rounds(kind) <= rounds_before
       )
       if rc == 0 or (rc == 1 and not no_new_round):
           return False

       if kind == "principal":
           self.state.principal_round = max(0, self.state.principal_round - 1)
       else:
           self.state.cross_model_round = max(0, self.state.cross_model_round - 1)

       stderr_lines = [
           line.strip() for line in (review_res.stderr or "").splitlines() if line.strip()
       ]
       detail = (
           "\n".join(stderr_lines[-8:])
           if stderr_lines
           else f"review run exited {rc}"
       )
       if rc == 3:
           has_quota = bool(
               re.search(
                   r"\bquota\b|5h_min_fraction|7d_min_fraction|agy_argon_min_fraction|kiro_min",
                   review_res.stderr or "",
                   re.IGNORECASE,
               )
           )
           self._halt_with_decision(
               halt_reason="REVIEW_PROVIDERS_EXHAUSTED",
               checkpoint_event="quota_low" if has_quota else "model_unavailable",
               decision_kind="quota" if has_quota else "blocker",
               decision_reason=f"All external review provider/profile pairs exhausted:\n{detail}",
           )
           return True

       self._halt_with_decision(
           halt_reason="REVIEW_EXECUTION_FAILED",
           checkpoint_event="model_unavailable",
           decision_kind="blocker",
           decision_reason=f"External review failed before verdict (exit {rc}): {detail}",
       )
       return True
   ```
3. Wire `_handle_review_run_failure` into both `step_principal_review()` (`L2557`) and `step_cross_model_review()` (`L4157`).
4. Register `("41", "pytest", "tests/test_rpe_lifecycle_and_docs.py", 15, True),` in `scripts/verify.sh`.

- [ ] **Step 4: Run Task 3 tests, existing runner suites, and scoped static checks**

Run:
```bash
python3 -m pytest tests/test_rpe_lifecycle_and_docs.py tests/test_lifecycle_runner.py tests/test_urc_lifecycle_runner_review_config.py tests/test_fpg_runner_personas.py -q
ruff format --check skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_rpe_lifecycle_and_docs.py
ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_rpe_lifecycle_and_docs.py
mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_rpe_lifecycle_and_docs.py
```
Expected: all tests and static checks PASS with `0` errors.

- [ ] **Step 5: Commit Task 3**

```bash
git add skills/dev-lifecycle/resources/scripts/lifecycle_runner.py scripts/verify.sh tests/test_rpe_lifecycle_and_docs.py
git commit -m "[LIFECYCLE] Halt cleanly on review candidate exhaustion and execution failures" -m "- Check run_external_review exit code in step_principal_review before running triage
- Record REVIEW_PROVIDERS_EXHAUSTED on exit 3 and REVIEW_EXECUTION_FAILED on exit 2"
```

---

### Task 4: Skill Documentation Alignment, Spec Status Stamp, and Final Quality Gate

**Files:**
- Modify: `docs/superpowers/specs/2026-12-04-review-provider-profile-exhaustion-design.md`
- Modify: `skills/principal-review/SKILL.md`
- Modify: `skills/cross-model-review/SKILL.md`
- Modify: `skills/dev-config/SKILL.md`
- Modify: `skills/dev-lifecycle/SKILL.md`
- Modify: `skills/dev-implementation/SKILL.md`
- Modify: `skills/dev-lifecycle/references/governance-checklists.md`
- Modify: `skills/dev-lifecycle/references/principal-review.md`
- Modify: `skills/dev-lifecycle/references/autonomous-mode.md`
- Modify: `tests/test_rpe_lifecycle_and_docs.py`

**Interfaces:**
- Consumes: CLI flags, exit code `3`, `- **Profile**:` metadata, and headroom/cooldown rules delivered in Tasks 1–3.
- Produces: Synchronized skill and reference documentation passing all governance text, word-cap, byte-cap, and CLI synopsis contract suites, plus full kit Gate 4 verification.

- [ ] **Step 1: Add failing documentation contract tests to `tests/test_rpe_lifecycle_and_docs.py`**

Extend `tests/test_rpe_lifecycle_and_docs.py` with tests asserting:
1. `skills/principal-review/SKILL.md` and `skills/cross-model-review/SKILL.md` document:
   - nested `(provider, profile)` exhaustion,
   - `agy` pool headroom ordering (`max_headroom`) and model-bucket matching (`argonWeekly`, `gemini5h`, `claude5h`),
   - verdict-only round recording with `- **Profile**:`,
   - single-provider requirement for `--model` (`[--auto-quota | --cli <...> [--model <model>]]`), and
   - exit code `3` halt with `--pending-decision`.
2. `skills/dev-config/SKILL.md` documents `run_external_review.py` pool leasing, `claude5h` bucket-isolated cooldown (`bucket_exhausted`), and unchanged persona `dispatch` fail-fast behavior.
3. `skills/dev-lifecycle/SKILL.md` (`<= 2500` words), `skills/dev-implementation/SKILL.md` (`<= 4500` words), and `rules/CRITICAL_RULES.md` (`<= 8192` bytes) stay within their strict caps while clarifying persona-only no-fallback vs external review exhaustion.
4. `skills/dev-lifecycle/references/governance-checklists.md`, `principal-review.md`, and `autonomous-mode.md` align to `REVIEW_PROVIDERS_EXHAUSTED` and bucket-specific `agy` checks.

- [ ] **Step 2: Run the documentation tests to verify they fail**

Run: `python3 -m pytest tests/test_rpe_lifecycle_and_docs.py -k "docs" -q`
Expected: FAIL on missing nested-exhaustion / exit-`3` / `claude5h` documentation clauses.

- [ ] **Step 3: Update the spec status stamp and the 8 skill/reference files**

1. Stamp `- **Status**: Approved (Gate 1, 2026-12-04)` in `docs/superpowers/specs/2026-12-04-review-provider-profile-exhaustion-design.md`.
2. Update `skills/principal-review/SKILL.md` (`§2`), `skills/cross-model-review/SKILL.md` (`Ad-Hoc Mode` CLI synopses at `L41`, `L46` and `§2` at `L63`), `skills/dev-config/SKILL.md` (`Agy Profile Pool` & `External Review Settings`), `skills/dev-lifecycle/SKILL.md` (`L30`, trimming adjacent wording so word count stays `<= 2500` while preserving all required contract phrases tested by `scripts/test_lifecycle_document_contract.py` and `tests/test_urc_end_to_end_acceptance.py`), `skills/dev-implementation/SKILL.md` (`Automated Transition to Cross-Model Review`, keeping word count `<= 4500`), and the three `skills/dev-lifecycle/references/*.md` files. Ensure every quoted/fenced `run_external_review.py run` snippet that carries flags includes `--base <...>` (`tests/test_fpg_governance_text.py`) and never introduces `HOME=` or `AGY_PROFILE=` literals in dispatch docs.

- [ ] **Step 4: Run all governance, contract, lint, type-check, and full kit verification suites**

Run:
```bash
python3 -m pytest tests/test_rpe_lifecycle_and_docs.py tests/test_fpg_governance_text.py tests/test_trc_reviewer_briefs_and_governance.py scripts/test_lifecycle_signals.py scripts/test_verifiable_handoff_text.py -q
python3 scripts/test_lifecycle_document_contract.py
python3 skills/doc_quality_check/resources/scripts/check_document.py --require-toc docs/superpowers/specs/2026-12-04-review-provider-profile-exhaustion-design.md docs/superpowers/plans/2026-12-04-review-provider-profile-exhaustion.md
python3 skills/dev-implementation/resources/scripts/check_task_contract.py --check-plan docs/superpowers/plans/2026-12-04-review-provider-profile-exhaustion.md
ruff format --check scripts/agy_profile_pool.py skills/dev-implementation/resources/scripts/run_external_review.py skills/dev-implementation/resources/scripts/test_run_external_review.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_rpe_pool_headroom_and_buckets.py tests/test_rpe_review_exhaustion.py tests/test_rpe_lifecycle_and_docs.py
ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/agy_profile_pool.py skills/dev-implementation/resources/scripts/run_external_review.py skills/dev-implementation/resources/scripts/test_run_external_review.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_rpe_pool_headroom_and_buckets.py tests/test_rpe_review_exhaustion.py tests/test_rpe_lifecycle_and_docs.py
mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/agy_profile_pool.py skills/dev-implementation/resources/scripts/run_external_review.py skills/dev-implementation/resources/scripts/test_run_external_review.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_rpe_pool_headroom_and_buckets.py tests/test_rpe_review_exhaustion.py tests/test_rpe_lifecycle_and_docs.py
bash scripts/verify.sh
python3 skills/quality_check/resources/scripts/verify_polyglot_registry.py .agents/quality/check_quality.json --profile epic --execute --compact
```
Expected: `PASS — safe to publish` from `scripts/verify.sh`, `GATE_VERDICT: PASS` from `verify_polyglot_registry.py`, and `0` findings on both `check_document.py` and `check_task_contract.py --check-plan`.

- [ ] **Step 5: Commit Task 4**

```bash
git add docs/superpowers/specs/2026-12-04-review-provider-profile-exhaustion-design.md skills/principal-review/SKILL.md skills/cross-model-review/SKILL.md skills/dev-config/SKILL.md skills/dev-lifecycle/SKILL.md skills/dev-implementation/SKILL.md skills/dev-lifecycle/references/governance-checklists.md skills/dev-lifecycle/references/principal-review.md skills/dev-lifecycle/references/autonomous-mode.md tests/test_rpe_lifecycle_and_docs.py
git commit -m "[DOCS] Align review, config, and lifecycle skills with candidate exhaustion" -m "- Document nested provider/profile walk, agy headroom leases, and claude5h cooldown
- Clarify persona-only no-fallback versus external review exhaustion within skill word caps"
```
