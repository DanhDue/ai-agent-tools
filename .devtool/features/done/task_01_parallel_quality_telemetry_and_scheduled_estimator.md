---
id: "task_01_parallel_quality_telemetry_and_scheduled_estimator"
status: "done"
priority: "high"
assignee: null
epic: "tasks_dashboard_parallel_telemetry_and_timing"
dueDate: null
created: "2026-12-21T13:30:00+07:00"
modified: "2026-12-21T07:17:44Z"
completedAt: "2026-12-21T07:17:44Z"
labels: ["concurrency", "telemetry", "contract"]
order: "a1"
review_tier: "full"
---

# Task 1: Parallel `quality_check` Telemetry Mirroring and `scheduled` Estimator Profile

Epic: [tasks_dashboard_parallel_telemetry_and_timing](../../epic/tasks_dashboard_parallel_telemetry_and_timing/tasks_dashboard_parallel_telemetry_and_timing.md)

## Requirement Analysis

Close observations `#2339` (backend) and `#2454`:

1. Extend `_QualityRunCoordinator` in `skills/quality_check/resources/scripts/verify_polyglot_registry.py` so concurrent provider threads emit additive parallel capability fields (`worktree`, `total_checks`, `completed_checks`, `cached_checks`, `failed_checks`, and `running_checks` with per-check `started_at`) into the mirrored `quality_active.json` snapshot while preserving all legacy fields (`provider`, `capability`, `capability_label`, `step_index`, `step_total`, `steps`). Track cache hits via `complete_step(..., cached=...)` (`LCD-1`).
2. Update `scripts/estimate_heartbeat.py` to accept `--quality-profile scheduled` with the same `245s` baseline as `release`, and update `--profile` help text in `verify_polyglot_registry.py` to list `pr, epic, scheduled, release`.

## Files

Allowed files:
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `scripts/estimate_heartbeat.py`
- `tests/test_tdpt_parallel_quality_and_estimator_integration.py` (new)

Read-only context:
- `.devtool/epic/tasks_dashboard_parallel_telemetry_and_timing/tasks_dashboard_parallel_telemetry_and_timing.md`
- `.devtool/epic/tasks_dashboard_parallel_telemetry_and_timing/bdd_scenarios.md`
- `skills/quality_check/SKILL.md`
- `tests/test_rsdh_heartbeat_quality.py`
- `tests/test_gfhs_semaphore_and_estimator.py`

## Design Rationale & Applicable Skills

- Applicable skills: `d3nexus:python-quality-check`, `d3nexus:test-driven-development`, `d3nexus:verification-before-completion`.
- Keeps `_QualityRunCoordinator` lock discipline strict: all mutations and snapshot derivations occur under `self._lock`, and file writes go through `_run_quality_state_transaction` (`_IN_PROCESS_STATE_LOCK` + `fcntl.flock` + monotonic `generation`). Addresses `LCD-1`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py`: `_estimate_ttl_sec` (`L185-L195`), `_QualityRunCoordinator` (`L510-L850`), `execute_provider` `complete_step` call (`L2790-L2860`), `--profile` CLI help (`L3695-L3705`)
  - `scripts/estimate_heartbeat.py`: `PROFILE_BASELINES` (`L23-L29`), `build_parser` `--quality-profile` choices (`L405-L415`)
- **Downstream Callers**: `tests/test_rsdh_heartbeat_quality.py`, `tests/test_hwt_wait_telemetry.py`, `tests/test_gfhs_semaphore_and_estimator.py`
- **Cross-Platform Bridges**: None
- **Target Coverage Threshold**: >= 85% on modified functions

### BDD SCENARIOS

Covers: TDPT-HP-01, TDPT-HP-02, TDPT-ST-01


```gherkin
Scenario: [TDPT-HP-01] [Tier C - Integration] Parallel QualityRunCoordinator mirrors concurrent capability progress from worktree to primary quality_active.json
  Given a git repository with a linked worktree at ".worktrees/alpha_epic"
  And a _QualityRunCoordinator initialized for the worktree with 3 planned steps ("rust-core:lint", "python-quality:test", "web-quality:build")
  When thread 1 calls start_step("rust-core", "lint") and thread 2 calls start_step("python-quality", "test") concurrently
  And thread 1 calls complete_step("rust-core", "lint", status="passed", elapsed_sec=1.2, cached=True)
  Then the primary repository ".devtool/state/quality_active.json" contains the run entry with "worktree" matching the worktree path
  And the run entry reports "total_checks" == 3, "completed_checks" == 1, "cached_checks" == 1, and "failed_checks" == 0
  And "running_checks" contains exactly 1 item for "python-quality:test" with a non-empty ISO-8601 "started_at"
  And legacy fields "step_index", "step_total", and "steps" remain populated

Scenario: [TDPT-HP-02] [Tier C - Integration] Heartbeat estimator accepts scheduled profile matching release baseline and all canonical registry profiles
  Given scripts/estimate_heartbeat.py and the 4 canonical quality_check profiles ("pr", "epic", "scheduled", "release")
  When estimate_heartbeat.py is invoked with "--quality-profile scheduled --json"
  Then the command exits with code 0
  And the JSON payload reports "quality_profile" == "scheduled" and "estimated_sec" == 250 (base 5s + scheduled 245s) matching "--quality-profile release --json"
  And invoking estimate_heartbeat.py for every profile in ("pr", "epic", "scheduled", "release") exits with code 0
  And "verify_polyglot_registry.py --help" mentions "scheduled" in the "--profile" help text

Scenario: [TDPT-ST-01] [Tier C - Integration] Multi-threaded capability lifecycle transitions and out-of-order writes keep parallel telemetry counters monotonic through finalize
  Given a _QualityRunCoordinator with 4 planned steps
  When 2 steps start concurrently, 1 completes as passed (cached=False), 1 completes as passed (cached=True), 1 completes as failed, and an older snapshot_seq write arrives after a newer snapshot_seq write before finalize("failed") is called
  Then the stale lower snapshot_seq write is ignored without regressing completed_checks or resurrecting finished checks into running_checks
  And after finalize("failed") running_checks is empty, completed_checks == 4, cached_checks == 1, failed_checks == 2, and status == "failed"
```

#### Scenario: [TDPT-HP-01] [Tier C - Integration] Parallel QualityRunCoordinator mirrors concurrent capability progress from worktree to primary quality_active.json

```gherkin
Given a git repository with a linked worktree at ".worktrees/alpha_epic"
And a _QualityRunCoordinator initialized for the worktree with 3 planned steps ("rust-core:lint", "python-quality:test", "web-quality:build")
When thread 1 calls start_step("rust-core", "lint") and thread 2 calls start_step("python-quality", "test") concurrently
And thread 1 calls complete_step("rust-core", "lint", status="passed", elapsed_sec=1.2, cached=True)
Then the primary repository ".devtool/state/quality_active.json" contains the run entry with "worktree" matching the worktree path
And the run entry reports "total_checks" == 3, "completed_checks" == 1, "cached_checks" == 1, and "failed_checks" == 0
And "running_checks" contains exactly 1 item for "python-quality:test" with a non-empty ISO-8601 "started_at"
And legacy fields "step_index", "step_total", and "steps" remain populated
```

#### Scenario: [TDPT-HP-02] [Tier C - Integration] Heartbeat estimator accepts scheduled profile matching release baseline and all canonical registry profiles

```gherkin
Given scripts/estimate_heartbeat.py and the 4 canonical quality_check profiles ("pr", "epic", "scheduled", "release")
When estimate_heartbeat.py is invoked with "--quality-profile scheduled --json"
Then the command exits with code 0
And the JSON payload reports "quality_profile" == "scheduled" and "estimated_sec" == 250 (base 5s + scheduled 245s) matching "--quality-profile release --json"
And invoking estimate_heartbeat.py for every profile in ("pr", "epic", "scheduled", "release") exits with code 0
And "verify_polyglot_registry.py --help" mentions "scheduled" in the "--profile" help text
```

#### Scenario: [TDPT-ST-01] [Tier C - Integration] Multi-threaded capability lifecycle transitions and out-of-order writes keep parallel telemetry counters monotonic through finalize

```gherkin
Given a _QualityRunCoordinator with 4 planned steps
When 2 steps start concurrently, 1 completes as passed (cached=False), 1 completes as passed (cached=True), 1 completes as failed, and an older snapshot_seq write arrives after a newer snapshot_seq write before finalize("failed") is called
Then the stale lower snapshot_seq write is ignored without regressing completed_checks or resurrecting finished checks into running_checks
And after finalize("failed") running_checks is empty, completed_checks == 4, cached_checks == 1, failed_checks == 2, and status == "failed"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `pytest -q --tb=short tests/test_tdpt_parallel_quality_and_estimator_integration.py::test_tdpt_hp_01_parallel_coordinator_mirrors_concurrent_progress` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `pytest -q --tb=short tests/test_tdpt_parallel_quality_and_estimator_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `pytest -q --tb=short tests/test_rsdh_heartbeat_quality.py tests/test_hwt_wait_telemetry.py tests/test_gfhs_semaphore_and_estimator.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff format --check skills/quality_check/resources/scripts/verify_polyglot_registry.py scripts/estimate_heartbeat.py tests/test_tdpt_parallel_quality_and_estimator_integration.py && ruff check skills/quality_check/resources/scripts/verify_polyglot_registry.py scripts/estimate_heartbeat.py tests/test_tdpt_parallel_quality_and_estimator_integration.py && mypy skills/quality_check/resources/scripts/verify_polyglot_registry.py scripts/estimate_heartbeat.py tests/test_tdpt_parallel_quality_and_estimator_integration.py` | exit 0 | — |
| V5 | TIER-C | `pytest -q --tb=short tests/test_tdpt_parallel_quality_and_estimator_integration.py --junitxml=build/test-results/task_01.xml` | exit 0; results build/test-results/task_01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or
  Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source** (`verify_polyglot_registry.py:L250-L342`): `_resolve_shared_devtool_dirs` and `_run_quality_state_transaction` already resolve `--git-common-dir` and mirror `quality_active.json` across primary and worktree `.devtool/state/` under `_IN_PROCESS_STATE_LOCK` and `fcntl.flock`.
- **Source** (`verify_polyglot_registry.py:L615-L715`, `L770-L815`): `_QualityRunCoordinator.start_step`, `complete_step`, and `_write_run_state` mutate `self._steps` under `self._lock`.
- **New contract (`LCD-1`)**:
  - `start_step` sets `item["started_at"] = _utc_now_iso()` on the running step dict.
  - `complete_step(..., cached: bool = False)` sets `item["cached"] = bool(cached)` and `execute_provider` (`L2848`) passes `cached=bool(cache_outcome and cache_outcome.get("hit"))`.
  - `_write_run_state` increments a per-coordinator monotonic `self._snapshot_seq` under `self._lock`, attaches `"snapshot_seq": seq` to `entry`, and inside `_mutate` preserves the existing `runs[self.run_id]` entry whenever `existing.get("snapshot_seq", 0) >= seq` (preventing out-of-order thread writes from regressing `completed_checks` or resurrecting finished checks into `running_checks`).
  - `_write_run_state` computes inside `with self._lock:` and writes into `entry`: `worktree` (`str(self.repo_root)`), `total_checks` (`max(self.step_total, len(steps_copy))`), `completed_checks` (steps with `status in ("passed", "failed", "aborted")`), `cached_checks` (steps with `status == "passed"` and `bool(s.get("cached"))`), `failed_checks` (steps with `status in ("failed", "aborted")`), and `running_checks` (list of `{"provider", "capability", "label", "started_at"}` for steps with `status == "running"`).
- **Source** (`scripts/estimate_heartbeat.py:L23-L29`, `L409-L410`, `verify_polyglot_registry.py:L185-L195`): `PROFILE_BASELINES` has `fast: 15, pr: 120, epic: 210, release: 245, full: 245`. Add `"scheduled": 245` and include `"scheduled"` in `--quality-profile` choices; add `"scheduled"` to `_estimate_ttl_sec`'s `valid_profiles` (`verify_polyglot_registry.py:L185-L195`); update `verify_polyglot_registry.py:L3699` help text to `"Quality profile (pr, epic, scheduled, release)"`.

## Definition of Done

- [x] `_QualityRunCoordinator` emits `worktree`, `total_checks`, `completed_checks`, `cached_checks`, `failed_checks`, and `running_checks` mirrored to primary `quality_active.json` while preserving legacy fields (V2, V5) — V2 exit 0, 7 passed; V5 exit 0, 7 passed, 0 failed (build/test-results/task_01.xml)
- [x] `estimate_heartbeat.py` accepts `--quality-profile scheduled` (`245s`) and `verify_polyglot_registry.py --help` lists `scheduled` (V2, V5) — V2 exit 0, 7 passed; scheduled estimated_sec 250 == release
- [x] Regression suites (`test_rsdh_heartbeat_quality.py`, `test_hwt_wait_telemetry.py`, `test_gfhs_semaphore_and_estimator.py`) pass cleanly (V3) — V3 exit 0, 42 passed
- [x] `ruff format --check`, `ruff check`, and `mypy` pass across all Allowed files (V4) — V4 exit 0 (ruff format also applied to pre-existing drift in verify_polyglot_registry.py; mypy clean on both source files)

## Dependencies & Blockers

None (Wave 1 parallel task).

## References & Rollback

- Spec: `.devtool/epic/tasks_dashboard_parallel_telemetry_and_timing/2026-12-21-tasks-dashboard-parallel-telemetry-and-timing-design.md`
- Rollback: Revert this task's commit cleanly; all added `quality_active.json` fields and the `scheduled` profile choice are strictly additive.
