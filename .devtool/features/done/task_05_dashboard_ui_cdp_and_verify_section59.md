---
id: "task_05_dashboard_ui_cdp_and_verify_section59"
status: "done"
priority: "high"
assignee: null
epic: "tasks_dashboard_parallel_telemetry_and_timing"
dueDate: null
created: "2026-12-21T13:30:00+07:00"
modified: "2026-12-21T08:36:44Z"
completedAt: "2026-12-21T08:36:44Z"
labels: ["architecture", "ui", "e2e"]
order: "a5"
review_tier: "full"
---

# Task 5: Dashboard Parallel Quality Progress UI, Timing `!= null` Fallback, Headless Chrome CDP E2E, and `verify.sh` Section `"59"`

Epic: [tasks_dashboard_parallel_telemetry_and_timing](../../epic/tasks_dashboard_parallel_telemetry_and_timing/tasks_dashboard_parallel_telemetry_and_timing.md)

## Requirement Analysis

Close the UI portion of `#2339` and `#2340` (`LCD-3`) and register this epic's integration suites in `scripts/verify.sh` Section `"59"` (load-bearing path per `.agents/config/charter.json`):

1. Upgrade `renderLiveTelemetryBanner` in `skills/check-tasks/resources/dashboard/tasks_dashboard.html` (`L4682-L4735`) to render concurrent `running_checks` with per-check elapsed seconds, `completed_checks/total_checks` progress bar percentage, optional `cached_checks` / `failed_checks` pills, and a `worktree` badge when running in a linked worktree, while degrading cleanly on legacy payloads lacking `running_checks` / `total_checks`.
2. Fix `resolveEpicTimingMeta` in `tasks_dashboard.html` (`L5434-L5440`) replacing `!== undefined` with `!= null` so `{started_at: null, ended_at: null}` falls back to `repo.active_epic_timing`.
3. Add Node VM unit tests and a **Headless Chrome CDP** browser E2E test in `tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py` asserting zero console/page errors, visible concurrent progress bar elements, and positive `getComputedStyle`/`getBoundingClientRect` layout geometry.
4. Register all three Batch 2C integration test suites exclusively under **Section `"59"`** in `scripts/verify.sh`.

## Files

Allowed files:
- `skills/check-tasks/resources/dashboard/tasks_dashboard.html`
- `tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py`
- `scripts/verify.sh`

Read-only context:
- `.devtool/epic/tasks_dashboard_parallel_telemetry_and_timing/tasks_dashboard_parallel_telemetry_and_timing.md`
- `.devtool/epic/tasks_dashboard_parallel_telemetry_and_timing/bdd_scenarios.md`
- `tests/test_rsdh_tasks_dashboard_ui.py`
- `tests/test_teet_dashboard_timing_ui.py`

## Design Rationale & Applicable Skills

- Applicable skills: `d3nexus:python-quality-check`, `d3nexus:test-driven-development`, `d3nexus:verification-before-completion`.
- Uses the repository's established Headless Chrome CDP helper pattern (`tests/test_rsdh_tasks_dashboard_ui.py`) so real DOM rendering, CSS layout, and zero-console-error invariants are proven in a real browser (`LCD-3`).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/check-tasks/resources/dashboard/tasks_dashboard.html`: `renderLiveTelemetryBanner` (`L4655-L4735`), `resolveEpicTimingMeta` (`L5434-L5455`)
  - `scripts/verify.sh`: `SUITES` list Section `"59"` (`L855-L865`)
- **Downstream Callers**: `tests/test_rsdh_tasks_dashboard_ui.py`, `tests/test_teet_dashboard_timing_ui.py`, `tests/test_cehm_dashboard_modal_ui.py`
- **Cross-Platform Bridges**: None
- **Target Coverage Threshold**: >= 80% UI paths exercised in Node VM + Headless Chrome CDP

### BDD SCENARIOS

Covers: TDPT-HP-06, TDPT-FR-01


```gherkin
Scenario: [TDPT-HP-06] [Tier C - Integration] Dashboard renders concurrent quality progress bars, null timing fallback, and default verdicted review round in Headless Chrome CDP
  Given tasks_dashboard.html loaded in Headless Chrome CDP against a mocked repo payload
  And the payload contains a running quality_active entry with total_checks=4, completed_checks=2, cached_checks=1, worktree=".worktrees/alpha_epic", and 2 concurrent running_checks ("rust-core:coverage", "web-quality:e2e")
  And the active epic entry has started_at=null, ended_at=null while repo.active_epic_timing has started_at="2026-12-10T08:00:00+00:00"
  And the epic history review payload reports principal available_rounds=[1, 2] and default round=2
  When the dashboard renders the telemetry banner, epic timing row, and review tab
  Then zero browser console errors or uncaught page errors occur
  And the quality banner displays "2/4" progress, "50%" bar width, both concurrent running_checks labels, the cached badge, and the non-root worktree badge with positive bounding-box dimensions
  And the epic timing element resolves and displays the fallback start time from repo.active_epic_timing instead of "—"
  And the review round tab for Round 2 carries the "active" class by default

Scenario: [TDPT-FR-01] [Tier C - Integration] Dashboard degrades cleanly on legacy quality_active payloads and null epic timing without NaN or console errors
  Given tasks_dashboard.html evaluating a legacy quality_active payload with only step_index=1, step_total=3, provider="python-quality", capability="lint", and no running_checks or total_checks fields
  And an epic metadata object with started_at=null, ended_at=null and no active_epic_timing fallback
  When renderLiveTelemetryBanner and resolveEpicTimingMeta run
  Then the progress bar width renders as "33%" without "NaN" or thrown exceptions
  And resolveEpicTimingMeta returns hasValidStart=false and durationText="—"
```

#### Scenario: [TDPT-HP-06] [Tier C - Integration] Dashboard renders concurrent quality progress bars, null timing fallback, and default verdicted review round in Headless Chrome CDP

```gherkin
Given tasks_dashboard.html loaded in Headless Chrome CDP against a mocked repo payload
And the payload contains a running quality_active entry with total_checks=4, completed_checks=2, cached_checks=1, worktree=".worktrees/alpha_epic", and 2 concurrent running_checks ("rust-core:coverage", "web-quality:e2e")
And the active epic entry has started_at=null, ended_at=null while repo.active_epic_timing has started_at="2026-12-10T08:00:00+00:00"
And the epic history review payload reports principal available_rounds=[1, 2] and default round=2
When the dashboard renders the telemetry banner, epic timing row, and review tab
Then zero browser console errors or uncaught page errors occur
And the quality banner displays "2/4" progress, "50%" bar width, both concurrent running_checks labels, the cached badge, and the non-root worktree badge with positive bounding-box dimensions
And the epic timing element resolves and displays the fallback start time from repo.active_epic_timing instead of "—"
And the review round tab for Round 2 carries the "active" class by default
```

#### Scenario: [TDPT-FR-01] [Tier C - Integration] Dashboard degrades cleanly on legacy quality_active payloads and null epic timing without NaN or console errors

```gherkin
Given tasks_dashboard.html evaluating a legacy quality_active payload with only step_index=1, step_total=3, provider="python-quality", capability="lint", and no running_checks or total_checks fields
And an epic metadata object with started_at=null, ended_at=null and no active_epic_timing fallback
When renderLiveTelemetryBanner and resolveEpicTimingMeta run
Then the progress bar width renders as "33%" without "NaN" or thrown exceptions
And resolveEpicTimingMeta returns hasValidStart=false and durationText="—"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `pytest -q --tb=short tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py::test_tdpt_hp_06_node_vm_parallel_banner_and_null_timing_fallback` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `pytest -q --tb=short tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short tests/test_rsdh_tasks_dashboard_ui.py tests/test_teet_dashboard_timing_ui.py tests/test_cehm_dashboard_modal_ui.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff format --check tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py && ruff check tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py && mypy tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `pytest -q --tb=short tests/test_tdpt_parallel_quality_and_estimator_integration.py tests/test_tdpt_review_worktree_and_sdd_plans_integration.py tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py --junitxml=build/test-results/tdpt_integration.xml` | exit 0; results build/test-results/tdpt_integration.xml | — |
| V6 | TIER-C | `pytest -q --tb=short tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py::test_tdpt_hp_06_headless_chrome_cdp_parallel_banner_and_timing --junitxml=build/test-results/task_05_cdp.xml # tier: C2` | exit 0; results build/test-results/task_05_cdp.xml | CHROME_BIN |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or
  Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source** (`tasks_dashboard.html:L4682-L4716`): `renderLiveTelemetryBanner` currently reads `step_index / step_total` and renders one `provider · capability` line.
- **Source** (`tasks_dashboard.html:L5434-L5440`): `resolveEpicTimingMeta` currently checks `epicMeta.started_at !== undefined || epicMeta.ended_at !== undefined`, which treats `null` as present and blocks fallback to `repo.active_epic_timing`.
- **New contract (`LCD-3`)**:
  - In `renderLiveTelemetryBanner`: when `run.total_checks != null` or `Array.isArray(run.running_checks)`, compute `completedChecks = Number(run.completed_checks || 0)`, `totalChecks = Number(run.total_checks || run.step_total || 0)`, `pct = totalChecks > 0 ? Math.min(100, Math.round((completedChecks / totalChecks) * 100)) : 0`; render each entry in `running_checks` with `data-running-check="<provider>:<capability>"`, cached/failed badges when `> 0`, and a `data-quality-worktree` badge only when normalized `run.worktree` is non-empty and differs from normalized `repo.path` (omitted for main-checkout runs). When legacy payload omits `total_checks` and `running_checks`, fall back to `step_index / step_total` (`Math.round((stepIndex / stepTotal) * 100)`).
  - In `resolveEpicTimingMeta`: use `epicMeta.started_at != null || epicMeta.ended_at != null`.
  - In `scripts/verify.sh`: append Section `"59"` with the three `tests/test_tdpt_*_integration.py` suites.

## Definition of Done

- [x] `tasks_dashboard.html` renders concurrent `running_checks`, `completed/total` progress bar, cached/worktree badges, and legacy fallback without NaN or errors (V2, V5) — V2 exit 0, 15 passed; V5 exit 0, 53 passed, build/test-results/tdpt_integration.xml
- [x] `resolveEpicTimingMeta` uses `!= null` so `null` timing falls back cleanly to `repo.active_epic_timing` (V2, V5) — V2 exit 0, 15 passed; V5 exit 0, 53 passed; reverting to `!== undefined` fails both the VM and CDP tests
- [x] Headless Chrome CDP browser E2E verifies zero console errors and positive DOM bounding-box geometry (V6) — V6 exit 0, 1 passed, build/test-results/task_05_cdp.xml
- [x] `scripts/verify.sh` Section `"59"` registers all three Batch 2C integration suites and passes static checks (V4, V5) — V4 exit 0 (ruff format/check clean, mypy no issues in 1 file, verify.sh --static-only PASS); V5 exit 0, 53 passed
- [x] Dashboard regression suites (`test_rsdh_tasks_dashboard_ui.py`, `test_teet_dashboard_timing_ui.py`) pass cleanly (V3) — V3 exit 0, 36 passed (rsdh, teet, cehm modal)

## Dependencies & Blockers

- Blocked by [Task 1](../../epic/tasks_dashboard_parallel_telemetry_and_timing/task_01_parallel_quality_telemetry_and_scheduled_estimator.md), [Task 2](../../epic/tasks_dashboard_parallel_telemetry_and_timing/task_02_side_worktree_review_discovery_and_verdict_round.md), and [Task 4](../../epic/tasks_dashboard_parallel_telemetry_and_timing/task_04_stage1_epic_timing_anchoring.md).

## References & Rollback

- Spec: `.devtool/epic/tasks_dashboard_parallel_telemetry_and_timing/2026-12-21-tasks-dashboard-parallel-telemetry-and-timing-design.md`
- Rollback: Revert this task's commit to restore the single-capability banner and `!== undefined` check.
