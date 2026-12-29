---
id: "task_02_heavy_gate_turn_and_disk_preflight"
status: "todo"
priority: "high"
assignee: null
epic: "multi-epic-landing-queue"
dueDate: null
created: "2026-12-29T15:45:00+07:00"
modified: "2026-12-29T15:45:00+07:00"
completedAt: null
labels: ["concurrency", "architecture", "reliability"]
order: "02"
review_tier: "full"
---

# Task 02: Unify Lock Dir, Add Heavy-Gate Turn Lock, and Extend Disk Preflight

## Epic Reference

- **HLD**: [multi_epic_landing_queue.md](../epic/multi_epic_landing_queue/multi_epic_landing_queue.md)
- **Source Spec**: [2026-12-29-multi-epic-landing-queue-design.md](../epic/multi_epic_landing_queue/2026-12-29-multi-epic-landing-queue-design.md)
- **BDD Suite**: [bdd_scenarios.md](../epic/multi_epic_landing_queue/bdd_scenarios.md)
- **LCD**: `LCD-2`

## Requirement Analysis

1. Update `_host_heavy_semaphore.resolve_lock_dir()` (`L138-L152`) so that when `D3NEXUS_LOCK_DIR` is unset, it strips `/antigravity_homes/<profile>` using `persona_config.get_real_home()` (matching `scripts/persona_config.py:273-284`) even when `REAL_HOME` is unset, keeping `D3NEXUS_LOCK_DIR` and explicit `REAL_HOME` precedence unchanged (`LCD-2`).
2. Add machine-wide `acquire_heavy_gate_turn(...)` context manager in `_host_heavy_semaphore.py`:
   - Locks `<lock_dir>/heavy_gate_turn.lock` via `fcntl.flock(LOCK_EX | LOCK_NB)` polling up to `D3NEXUS_GATE_TURN_WAIT` (default `7200.0` s; `0` / `no_wait=True` fails immediately).
   - Writes sanitized `<lock_dir>/heavy_gate_holder.json` (`pid`, `started` via `_worker_records.process_start_time`, `repo_name`, `repo_common_dir`, `epic_slug`, `profile`, `phase`, `started_at`, `heartbeat_at`; zero emails or account profile names) atomically **only after** `flock` succeeds, and unlinks/clears it before unlocking.
   - Adds `read_heavy_gate_holder(lock_dir)` helper trusting `flock(LOCK_SH | LOCK_NB)` first (never metadata alone).
   - Guarantees `SIGKILL` immediately drops the kernel lock so the next waiter acquires cleanly without waiting for TTL.
3. Extend `preflight_low_swap_disk()` (`L1198-L1254`) without breaking existing Rule B `5.0 GiB` + memory-pressure behavior:
   - Add optional `gate_profile: str | None = None` (and env `D3NEXUS_GATE_MIN_FREE_DISK_GB` default `20.0` GiB for `epic`/`release` profiles, `D3NEXUS_GATE_MIN_FREE_MEMORY_GB` optional floor default `0.0`, `D3NEXUS_GATE_WARN_FREE_DISK_GB` default `8.0` GiB).
   - Support optional `measured_peak_gib` (or `heavy_step_costs.json` `peak_disk_gib`) computing `required = max(floor, 1.25 * measured_peak_gib)`.
   - Unconditional on `epic`/`release`: blocks with `code: "host_low_swap_disk"` even when `_under_memory_pressure()` is `False`, recommending `d3nexus worktree-gc` and `target/debug/incremental`.
   - Hermetic safe (`LCD-2`): under `VERIFY_SH_ACTIVE=1` or `PYTEST_CURRENT_TEST`, the new `20.0 GiB` gate floor defaults to `0.0` unless `D3NEXUS_GATE_MIN_FREE_DISK_GB` or `D3NEXUS_LOW_SWAP_DISK_PREFLIGHT_GB` is explicitly set.

## Impact Analysis & Blast Radius

- `skills/quality_check/resources/scripts/_host_heavy_semaphore.py` (`L63`, `L83`, `L138-L152`: `resolve_lock_dir`, `L1198-L1254`: `preflight_low_swap_disk`, new `acquire_heavy_gate_turn`, `read_heavy_gate_holder`).
- Downstream callers verified via Check 1:
  - `tests/test_gfhs_semaphore_and_estimator.py`
  - `tests/test_gfhs_fast_path_and_runner.py`
  - `tests/test_heavy_step_budget.py`
  - `tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py` (pins `preflight_low_swap_disk` at `L281-323`)
  - `scripts/host_tuning.py`, `scripts/heavy_run.py`, `skills/web-quality-check/resources/scripts/validate_web_quality.py`, `skills/dev-implementation/resources/scripts/run_task_checks.py`.

## Files

Allowed files:
- `skills/quality_check/resources/scripts/_host_heavy_semaphore.py`
- `tests/test_mlq_gate_turn_and_preflight_integration.py` (new)

Read-only context:
- `scripts/persona_config.py`
- `scripts/_worker_records.py`
- `tests/test_gfhs_semaphore_and_estimator.py`
- `tests/test_heavy_step_budget.py`
- `tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py`

## Decisions Already Made

- **Source (`skills/quality_check/resources/scripts/_host_heavy_semaphore.py:138-152`)**: Currently checks `D3NEXUS_LOCK_DIR`, `REAL_HOME`, then `HOME`/`Path.home()` without stripping `/antigravity_homes/`. Keep `D3NEXUS_LOCK_DIR` and explicit `REAL_HOME` first, then strip `/antigravity_homes/` before falling back to `Path.home()`.
- **Source (`skills/quality_check/resources/scripts/_host_heavy_semaphore.py:83,1198-1254`)**: Existing `preflight_low_swap_disk()` preserves `DEFAULT_LOW_SWAP_DISK_CRITICAL_GB = 5.0` gated by `_under_memory_pressure()` when called with default arguments, keeping `test_qgcch_host_pressure_bench_and_harnesses_integration.py:281-323` unchanged (`LCD-2`).
- **New contract (`_host_heavy_semaphore.py`)**: `DEFAULT_GATE_MIN_FREE_DISK_GB = 20.0`, `DEFAULT_GATE_WARN_FREE_DISK_GB = 8.0`, `DEFAULT_GATE_TURN_WAIT_SECONDS = 7200.0`. `heavy_gate_turn.lock` uses kernel `fcntl.flock` independently of the 4-slot capability semaphore (`heavy_quality_slot_*.lock`).
- **New contract (`_host_heavy_semaphore.py`)**: `read_heavy_gate_holder(lock_dir)` attempts `flock(LOCK_SH | LOCK_NB)`; if lock succeeds, it reports `held=False` even if a stale `heavy_gate_holder.json` exists on disk.

### BDD SCENARIOS

Covers: MLQ-HP-04, MLQ-EC-03, MLQ-ST-03, MLQ-FR-02

```gherkin
Scenario: [MLQ-HP-04] [Tier C - Integration] Machine heavy-gate turn lock serializes concurrent epic gates across profiles
  Given two subprocesses launched with HOME=<tmp>/antigravity_homes/p1 and HOME=<tmp>/antigravity_homes/p2 and REAL_HOME unset
  When both call acquire_heavy_gate_turn() against the shared host lock directory
  Then resolve_lock_dir() resolves both to <tmp>/.d3nexus/locks, only one process holds heavy_gate_turn.lock at any instant, the second waits until release, and heavy_gate_holder.json is cleared upon release

Scenario: [MLQ-EC-03] [Tier C - Integration] Unconditional 20.0 GiB disk preflight blocks heavy gate start without pressure while Rule B keeps 5.0 GiB
  Given D3NEXUS_SIMULATE_FREE_DISK_GB=19.5 and normal macOS memory pressure (level=1)
  When preflight_low_swap_disk() runs with epic gate defaults (D3NEXUS_GATE_MIN_FREE_DISK_GB=20.0)
  Then it returns BLOCKED code host_low_swap_disk recommending d3nexus worktree-gc and target/debug/incremental, while calling preflight_low_swap_disk() without the gate floor preserves the existing Rule B 5.0 GiB + memory-pressure contract

Scenario: [MLQ-ST-03] [Tier C - Integration] VERIFYING lease does not expire while matching heavy_gate_turn.lock is live, and expires 15m after lock exit
  Given epic-1 holds VERIFYING with matching (pid, started) in heavy_gate_holder.json while heavy_gate_turn.lock is held
  When status runs after 90 minutes with the lock still held, and then runs again 16 minutes after the lock closes without state transition
  Then at 90 minutes active_turn stays VERIFYING with no expiry, and at 16 minutes post-exit it releases cleanly to PARKED_READY (if receipt exists) or QUEUED

Scenario: [MLQ-FR-02] [Tier C - Integration] Killed heavy-gate process releases kernel flock immediately for the next waiter
  Given child process A acquires heavy_gate_turn.lock and child process B waits to acquire it
  When child process A receives SIGKILL
  Then child process B acquires heavy_gate_turn.lock immediately without waiting for any timeout and overwrites heavy_gate_holder.json cleanly with B's (pid, started)
```

## Verification

| ID | Phase | Command | Expect | Needs |
|---|---|---|---|---|
| V1 | RED | `python3 -m pytest -q --tb=short tests/test_mlq_gate_turn_and_preflight_integration.py::test_mlq_hp_04_cross_profile_gate_turn_serialization` | exit 1; contains "FAILED" | — |
| V2 | RED | `python3 -m pytest -q --tb=short tests/test_mlq_gate_turn_and_preflight_integration.py::test_mlq_ec_03_unconditional_20gib_disk_preflight` | exit 1; contains "FAILED" | — |
| V3 | GREEN | `python3 -m pytest -q --tb=short tests/test_mlq_gate_turn_and_preflight_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short tests/test_gfhs_semaphore_and_estimator.py tests/test_heavy_step_budget.py tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py tests/test_gfhs_fast_path_and_runner.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff format --check skills/quality_check/resources/scripts/_host_heavy_semaphore.py tests/test_mlq_gate_turn_and_preflight_integration.py && ruff check skills/quality_check/resources/scripts/_host_heavy_semaphore.py tests/test_mlq_gate_turn_and_preflight_integration.py && mypy --ignore-missing-imports skills/quality_check/resources/scripts/_host_heavy_semaphore.py tests/test_mlq_gate_turn_and_preflight_integration.py` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mlq_gate_turn_and_preflight_integration.py --junitxml=build/test-results/task_02_mlq.xml` | exit 0; results build/test-results/task_02_mlq.xml | — |

## Stop and Report If

- Any file outside `Allowed files` needs to be edited to make tests pass.
- Any pre-existing test in `test_gfhs_*`, `test_heavy_step_budget.py`, or `test_qgcch_*` fails (`LCD-2`).
- `resolve_lock_dir()` breaks hermetic isolation when `D3NEXUS_LOCK_DIR` is set.
- A secret, host profile name, or real account address appears in `heavy_gate_holder.json` or logs.
- Verification requires weakening Rule B `5.0 GiB` assertions or raising a size cap.

## Dependencies & Blockers

- Blocked by: None (Wave 1)

## Definition of Done

- [ ] `resolve_lock_dir()` strips `/antigravity_homes/<profile>` when `REAL_HOME` is unset while preserving `D3NEXUS_LOCK_DIR` and explicit `REAL_HOME` precedence (V1, V3, V6)
- [ ] `acquire_heavy_gate_turn()` serializes concurrent runs via kernel `flock`, clears `heavy_gate_holder.json` cleanly, and recovers immediately on `SIGKILL` (V1, V3, V6)
- [ ] `preflight_low_swap_disk()` enforces unconditional `20.0 GiB` free disk for `epic`/`release` while keeping Rule B `5.0 GiB` + pressure contract unchanged (V2, V3, V4, V6)
- [ ] All semaphore/pressure regression suites and `TIER-B` checks pass cleanly (V4, V5)
- [ ] Human review of `task_02` diff completes (Gate 5)
