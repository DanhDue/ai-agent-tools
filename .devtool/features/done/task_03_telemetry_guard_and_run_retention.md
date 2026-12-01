---
id: "task_03_telemetry_guard_and_run_retention"
status: "done"
priority: "high"
assignee: null
epic: "gate4_throughput"
dueDate: null
created: "2026-12-01T17:30:00+07:00"
modified: "2026-12-01T11:10:51Z"
completedAt: "2026-12-01T11:10:51Z"
labels: ["architecture", "telemetry", "isolation"]
order: "a03"
review_tier: "full"
---

# Task 03: Harness Telemetry Guard and Quality Run Retention

Epic: [gate4_throughput](../../epic/gate4_throughput/gate4_throughput.md)

## Requirement Analysis

Tests that drive the quality runner or the state envelope with a path inside the kit checkout write
fixture runs into the kit's real `.devtool/`: 2,682 of 3,768 archived lifecycle events are fixture
`quality_check` steps, and `quality_active.json` holds 883 runs that are never removed. Add a guard
at the single write choke point of `scripts/_state_envelope.py` so that, while a test harness is
active, nothing is written to any `.devtool` of the checkout family that hosts the module itself
(its primary checkout and every linked worktree); writes for any other repository are untouched.
Also drop finished quality runs older than 14 days on every write of `quality_active.json`
(`[SE-04]`, `[SE-16]`).

## Files

Allowed files:
- `scripts/_state_envelope.py`
- `tests/test_g4t_telemetry_guard.py` (new)

Read-only context:
- `.devtool/epic/gate4_throughput/gate4_throughput.md`
- `.devtool/epic/gate4_throughput/bdd_scenarios.md`
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `tests/test_rsdh_state_envelope.py`
- `tests/test_ltsp_state_and_producers.py`
- `tests/test_cehm_telemetry_stream.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Every writer (`update_epic_heartbeat`, `update_epic_checkpoint`, `record_pending_decision`,
  `clear_pending_decision`, `set_epic_execution_state`, `update_quality_run`) goes through
  `run_state_transaction`, and event-stream appends happen in its `on_commit` callback with the same
  target list. Filtering the target list there covers all of them.
- The guard mirrors the hermetic rule in `_host_heavy_semaphore.resolve_heavy_slot_count`, which
  already keys on `VERIFY_SH_ACTIVE` and `PYTEST_CURRENT_TEST`.
- The guard is scoped to the hosting checkout family, so tests that assert telemetry in temporary
  repositories keep working without an override variable.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/_state_envelope.py` (1270 lines): module constants (`L28-L36`); `resolve_shared_devtool_dirs` (`L194-L230`);
    `_resolve_git_path` (`L141-L149`); `_existing_anchor` (`L152-L162`);
    `_discover_active_mirror_dirs` (`L241-L273`); `_collect_target_devtool_dirs` (`L276-L299`);
    `_read_highest_snapshot` (`L350-L372`); `run_state_transaction` (`L388-L432`);
    `_append_epic_event_stream` (`L476-L494`); `update_quality_run` (`L1085-L1181`);
    `_expire_stale_quality_entry` (`L1199-L1237`); add `KIT_ROOT`, `QUALITY_RUN_RETENTION_DAYS`,
    `is_kit_telemetry_suppressed` and a private prune helper.
  - `tests/test_g4t_telemetry_guard.py` (new): Tier C1 tests for the five covered scenarios.
- **Downstream Callers**: `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (`_run_quality_state_transaction`, `_QualityRunCoordinator`),
  `scripts/resume_context.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`,
  `skills/check-tasks/resources/scripts/check_tasks.py`; suites `tests/test_rsdh_state_envelope.py`,
  `tests/test_ltsp_state_and_producers.py`, `tests/test_cehm_telemetry_stream.py`,
  `tests/test_rsdh_heartbeat_quality.py`, `tests/test_fpg_checkpoint_and_briefs.py`,
  `tests/test_check_tasks_fsm.py`, `tests/test_polyglot_gate4.py`, `scripts/test_resume_context.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: 100% of the new guard and prune code.

### BDD SCENARIOS

Covers: G4T-HP-02, G4T-HP-03, G4T-EC-03, G4T-ST-02, G4T-FR-01

```gherkin
Scenario: [G4T-HP-02] [Tier C - Integration] State writes that target the kit's own checkout are dropped while a test harness is active
Given a kit stand-in whose ".devtool/state/quality_active.json" and ".devtool/logs/events_demo.jsonl" already exist with known bytes, and the environment variable PYTEST_CURRENT_TEST set
When update_quality_run(stand_in, "run-1", epic_slug="demo", profile="epic", status="passed") and update_epic_heartbeat(stand_in, "demo", stage="Stage 3", sub_step="quality_check") run
Then neither call raises
And both files are byte-identical to their state before the calls and no other file exists under ".devtool/" that was absent before

Scenario: [G4T-HP-03] [Tier C - Integration] State writes for any other repository are unaffected by the harness guard
Given a kit stand-in, a second temporary git repository "consumer" that is not the stand-in, and the environment variable PYTEST_CURRENT_TEST set
When update_quality_run(consumer, "run-1", epic_slug="demo", profile="epic", status="passed") and update_epic_heartbeat(consumer, "demo", stage="Stage 3") run
Then "consumer/.devtool/state/quality_active.json" has a "runs" entry "run-1" with status "passed"
And "consumer/.devtool/logs/events_demo.jsonl" has at least 1 line

Scenario: [G4T-EC-03] [Tier C - Integration] The harness guard keys on both harness variables and is off without them
Given a kit stand-in with no ".devtool/" directory
When update_quality_run(stand_in, "run-a", status="passed") runs with VERIFY_SH_ACTIVE "1" and PYTEST_CURRENT_TEST unset, and then update_quality_run(stand_in, "run-b", status="passed") runs with both variables unset
Then after the first call "stand_in/.devtool" does not exist
And after the second call "stand_in/.devtool/state/quality_active.json" has a "runs" entry "run-b" and no entry "run-a"

Scenario: [G4T-ST-02] [Tier C - Integration] Finished quality runs older than the retention window are pruned on write
Given a temporary git repository whose "quality_active.json" holds run "old" with status "passed" finished 15 days ago, run "recent" with status "failed" finished 13 days ago, and run "live" with status "running", the pid of the current process and an "updated_at" of now
When run_state_transaction(repo, "quality_active.json", <mutator that adds run "new" with status "passed">) runs, as the quality runner does
Then the "runs" keys are exactly "recent", "live" and "new"
And a second transaction whose mutator re-adds run "old" with a "finished_at" of 15 days ago keeps "old", because a run written by the current transaction is never pruned

Scenario: [G4T-FR-01] [Tier C - Integration] The harness guard covers a linked worktree of the kit
Given a kit stand-in with a linked worktree "wt" created by "git worktree add", "_state_envelope.KIT_ROOT" patched to "wt", and PYTEST_CURRENT_TEST set
When update_quality_run(wt, "run-1", status="passed") and update_epic_heartbeat(wt, "demo", stage="Stage 3") run
Then neither "stand_in/.devtool" nor "wt/.devtool" exists afterwards
And a second linked worktree "sibling" of the stand-in that already holds ".devtool/state/quality_active.json" keeps that file byte-identical
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_telemetry_guard.py::test_g4t_hp_02_harness_writes_to_kit_checkout_are_dropped` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_telemetry_guard.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m unittest scripts/test_resume_context.py && python3 -m pytest -q --tb=short --maxfail=3 tests/test_rsdh_state_envelope.py tests/test_ltsp_state_and_producers.py tests/test_cehm_telemetry_stream.py tests/test_rsdh_heartbeat_quality.py tests/test_fpg_checkpoint_and_briefs.py tests/test_check_tasks_fsm.py tests/test_polyglot_gate4.py` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py && ruff format --check scripts/_state_envelope.py tests/test_g4t_telemetry_guard.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py tests/test_g4t_telemetry_guard.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_telemetry_guard.py --junitxml=build/test-results/g4t_task_03.xml` | exit 0; results build/test-results/g4t_task_03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/_state_envelope.py` `L388-L432`)**: `run_state_transaction(start_path, filename, mutator, default=None, *, extra_devtool_dirs=None, on_commit=None)`
  computes `target_dirs = _collect_target_devtool_dirs(start_path, safe_filename, extra_devtool_dirs)`,
  takes `_state_lock(target_dirs[0])`, reads the highest snapshot, applies `mutator`, bumps
  `generation`, writes one mirror per target with `_write_versioned_mirror`, calls
  `on_commit(target_dirs, next_state)` and returns a deep copy of `next_state`.
- **Source (`L276-L299`, `L194-L230`, `L241-L273`)**: targets are the shared dirs from
  `resolve_shared_devtool_dirs(start_path)` (primary checkout first, then the work tree unless it is
  a pool slot), the mirrors from `_discover_active_mirror_dirs` (every linked non-slot worktree of
  the same repository that already holds the state file), and `extra_devtool_dirs`, all resolved
  and deduplicated. `_read_highest_snapshot` (`L350-L372`) merges the highest generation found in
  any target back into all of them.
- **Source (`verify_polyglot_registry.py` `L238-L262`, `L716-L750`)**: the quality runner writes
  `quality_active.json` through `run_state_transaction(start_path, "quality_active.json", mutator, default)`
  from `_QualityRunCoordinator`; `update_quality_run` has no caller outside tests.
- **Source (`L1085-L1181`, `L31`)**: `update_quality_run(start_path, run_id, *, epic_slug=None, profile=None, status="running", ..., finished_at=None, elapsed_sec=None, extra_devtool_dirs=None)`
  mutates `state["runs"][run_id]` inside `run_state_transaction(start_path, "quality_active.json", ...)`;
  `TERMINAL_QUALITY_STATUSES = frozenset({"passed", "failed", "aborted", "stale"})`.
- **New contract — constants**: `KIT_ROOT = Path(__file__).resolve().parents[1]` and
  `QUALITY_RUN_RETENTION_DAYS = 14`.
- **New contract — guard predicate**:
  `is_kit_telemetry_suppressed(devtool_dir: Path, env: Mapping[str, str] | None = None) -> bool`.
  With `active = os.environ if env is None else env`, return `False` unless
  `active.get("PYTEST_CURRENT_TEST")` is non-empty or `active.get("VERIFY_SH_ACTIVE") == "1"`.
  Otherwise return `True` when `devtool_dir.resolve() == (KIT_ROOT / ".devtool").resolve()`, or when
  `kit_common = _resolve_git_path(KIT_ROOT, "--git-common-dir")` is not `None` and
  `_resolve_git_path(_existing_anchor(devtool_dir), "--git-common-dir")` (taken only when the anchor
  is not `None`) resolves to the same path as `kit_common`; `False` otherwise. This covers the
  primary checkout and every linked worktree of the kit, including sibling worktrees returned by
  `_discover_active_mirror_dirs`. `KIT_ROOT` is read at call time so tests can patch the module
  attribute.
- **New contract — choke point**: in `run_state_transaction`, after computing `target_dirs`, build
  `writable = [d for d in target_dirs if not is_kit_telemetry_suppressed(d)]`. When `writable` is
  empty: do not take the lock, do not create any directory, apply `mutator` to a deep copy of
  `base_default` with `generation` 0, skip `on_commit`, and return the resulting dict (never raise).
  Otherwise run the existing transaction over `writable` only, including the `on_commit` call.
- **New contract — retention**: in `run_state_transaction`, only when
  `safe_filename == "quality_active.json"`, after `mutator` has produced `next_state` and before the
  mirrors are written: delete every `next_state["runs"]` entry whose `status` is in
  `TERMINAL_QUALITY_STATUSES`, whose `finished_at` (fallback `updated_at`) parses with
  `_parse_iso_datetime` to more than `QUALITY_RUN_RETENTION_DAYS` days before now, and whose key was
  already present with an equal value in the snapshot read before `mutator` ran. Entries added or
  changed by the current transaction, entries without a parseable timestamp and non-terminal
  entries are kept. `update_quality_run` needs no change of its own.
- **New contract — tests**: each docstring starts with its bracketed scenario ID. The kit stand-in
  is a `git init` repository under `tmp_path` with one commit; tests patch
  `_state_envelope.KIT_ROOT` with `monkeypatch.setattr` and set or delete `PYTEST_CURRENT_TEST` and
  `VERIFY_SH_ACTIVE` with `monkeypatch.setenv` / `monkeypatch.delenv(..., raising=False)`; the
  module is loaded by path under a private name so the patch cannot leak to other suites.

## Definition of Done

- [x] With a harness variable set, writes aimed at the kit stand-in, its linked worktree or a sibling worktree change no file and raise nothing (V2, V5) — exit 0, 9 passed
- [x] Writes for another repository and writes without a harness variable behave as before (V2, V3, V5) — exit 0, 9 passed; V3 exit 0
- [x] Finished runs older than 14 days are pruned on every `quality_active.json` transaction while recent, live and just-written runs stay (V2, V5) — exit 0, 9 passed
- [x] All five assigned scenarios pass with JUnit XML at `build/test-results/g4t_task_03.xml` (V5) — exit 0, 9 passed, 0 failed
- [x] State envelope, telemetry, checkpoint and Gate 4 suites pass (V3) — exit 0, 27 unittest OK, pytest suites passed
- [x] `ruff`, `ruff format --check` and `mypy` pass for the Allowed files (V4) — exit 0, all checks passed, no mypy issues

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/gate4_throughput/task_01_restore_green_baseline.md).

## References & Rollback

- Reference HLD: [gate4_throughput.md](../../epic/gate4_throughput/gate4_throughput.md)
- Rollback: revert `scripts/_state_envelope.py` and delete `tests/test_g4t_telemetry_guard.py`.
