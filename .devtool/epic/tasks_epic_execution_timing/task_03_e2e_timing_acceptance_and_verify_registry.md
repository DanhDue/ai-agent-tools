---
id: "task_03_e2e_timing_acceptance_and_verify_registry"
status: "todo"
priority: "high"
assignee: null
epic: "tasks_epic_execution_timing"
dueDate: null
created: "2026-12-04T05:56:00+07:00"
modified: "2026-12-04T05:56:00+07:00"
completedAt: null
labels: ["dashboard", "e2e", "acceptance"]
order: "b01"
---

# Task 03: End-to-End TasksServer + Headless Chrome Timing Acceptance and verify.sh Registration

Epic: [tasks_epic_execution_timing](tasks_epic_execution_timing.md)

## Requirement Analysis

Register the three new epic test suites under Section 40 in `scripts/verify.sh` and implement end-to-end wire + Headless Chrome CDP acceptance tests in `tests/test_teet_e2e_acceptance.py` verifying that `TasksServer` serves `started_at`, `ended_at`, `duration_seconds`, and `active_epic_timing`, `tasks_dashboard.html` renders `[data-epic-timing]` to the right of the `PIC` badge on Row 1 without overlapping the stage badge or emitting console errors, and the 1-minute live duration ticker updates Doing cards in place while preserving `dataset.sig` across 5-second polls.

## Files

Allowed files:
- `scripts/verify.sh`
- `tests/test_teet_e2e_acceptance.py` (new)

Read-only context:
- `.devtool/epic/tasks_epic_execution_timing/tasks_epic_execution_timing.md`
- `.devtool/epic/tasks_epic_execution_timing/bdd_scenarios.md`
- `skills/check-tasks/resources/scripts/check_tasks.py`
- `skills/check-tasks/resources/scripts/tasks_server.py`
- `skills/check-tasks/resources/dashboard/tasks_dashboard.html`
- `tests/test_tasks_ui_epic_execution_tabs.py`
- `tests/test_rsdh_tasks_dashboard_ui.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:verification-before-completion`.
- Testing through real `TasksServer` HTTP responses and Headless Chrome DevTools Protocol (`getBoundingClientRect`, `Runtime.consoleAPICalled`, `Runtime.exceptionThrown`) proves end-to-end wire compatibility between Python `check_tasks.py` and browser JS `tasks_dashboard.html`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/verify.sh` (`L595-L602`): register Section 40 (`Tasks Epic Execution Timing suites`: `tests/test_teet_harvester_timing.py`, `tests/test_teet_dashboard_timing_ui.py`, `tests/test_teet_e2e_acceptance.py`) in `SUITES`.
  - `tests/test_teet_e2e_acceptance.py` (new): end-to-end `TasksServer` + Headless Chrome CDP suite covering `TEET-HP-03` and `TEET-ST-03` plus `scripts/verify.sh` registration check.
- **Downstream Callers**: `tests/test_tasks_ui_epic_execution_tabs.py`, `tests/test_check_tasks_e2e.py`, `tests/test_check_tasks_server.py`.
- **Cross-Platform Bridges**: Live HTTP `/api/tasks` and `/api/epic/execution-state` endpoints rendered in Headless Chrome.
- **Target Coverage Threshold**: 100% of Section 40 suites registered in `scripts/verify.sh` and 100% of `TEET-HP-03` and `TEET-ST-03` acceptance assertions passing.

### BDD SCENARIOS

Covers: TEET-HP-03, TEET-ST-03

```gherkin
Scenario: [TEET-HP-03] [Tier C - Integration] End-to-end TasksServer and Headless Chrome render inline timing right of PIC with zero console errors
Given a temporary workspace served by TasksServer with active Doing epic "handoff_epic" (PIC "danhdue", Gate 1 timestamp "2026-12-03T07:23:40+00:00") and Stage 1 epic "stage1_epic"
When Headless Chrome navigates to TasksServer and renders "#tier2-execution-epics-wrapper-ai-agent-tools"
Then zero uncaught page errors or console errors are emitted, GET "/api/tasks" includes started_at and duration_seconds on both epics, and getBoundingClientRect() confirms "[data-epic-timing='handoff_epic']" renders on Row 1 to the right of the PIC badge without overlapping the right-aligned stage badge

Scenario: [TEET-ST-03] [Tier C - Integration] Headless Chrome 1-minute live duration ticker updates Doing durations in place without mutating Tier 2 DOM signature
Given Headless Chrome rendering Doing epic "handoff_epic" with "[data-epic-live-duration]" and wrapper signature "dataset.sig"
When the client wall clock advances by 120 seconds and updateLiveEpicDurations() fires (registered on a 60000ms setInterval in initDashboard) and a 5-second poll returns an incremented duration_seconds with unchanged started_at and ended_at
Then the displayed duration text advances by 2 minutes in place while "#tier2-execution-epics-wrapper-ai-agent-tools" preserves the exact same "dataset.sig" string without rebuilding innerHTML
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_teet_e2e_acceptance.py::test_teet_suites_registered_in_verify_sh` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_teet_e2e_acceptance.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_tasks_ui_epic_execution_tabs.py tests/test_check_tasks_e2e.py tests/test_check_tasks_server.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py tests/test_teet_harvester_timing.py tests/test_teet_dashboard_timing_ui.py tests/test_teet_e2e_acceptance.py && ruff format --check tests/test_teet_harvester_timing.py tests/test_teet_dashboard_timing_ui.py tests/test_teet_e2e_acceptance.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py tests/test_teet_harvester_timing.py tests/test_teet_dashboard_timing_ui.py tests/test_teet_e2e_acceptance.py --ignore-missing-imports --follow-imports=silent && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/tasks-epic-execution-timing.xml tests/test_teet_harvester_timing.py tests/test_teet_dashboard_timing_ui.py tests/test_teet_e2e_acceptance.py` | exit 0; results build/test-results/tasks-epic-execution-timing.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/verify.sh` `L598-L601`; `tests/test_tasks_ui_epic_execution_tabs.py` `L293-L360`)**:
  - `SUITES` in `scripts/verify.sh` currently ends at Section 39 (`("39", "pytest", "tests/test_htr_host_tuning.py", 5, False)`). Append Section 40 entries for `tests/test_teet_harvester_timing.py` (weight `10`), `tests/test_teet_dashboard_timing_ui.py` (weight `15`), and `tests/test_teet_e2e_acceptance.py` (weight `25`).
  - Reuse `_NODE_CDP_HELPER`, `_resolve_chrome_binary`, and `_run_node_script` from `tests.test_rsdh_tasks_dashboard_ui` on a module-scoped `TasksServer` + Headless Chrome session (`scope="module"`) so both `TEET-HP-03` and `TEET-ST-03` share one fast browser launch.
- **New contract**:
  - `test_teet_suites_registered_in_verify_sh` asserts all 3 `tests/test_teet_*.py` paths appear in `scripts/verify.sh` (producing a deterministic `RED` failure in `V1` before `scripts/verify.sh` is updated).
  - In `TEET-HP-03`, attach CDP listeners for `Runtime.exceptionThrown` and `Runtime.consoleAPICalled` (`type === 'error'`), render at viewport `1440x900` so Row 1 stays on one horizontal line, and verify via `getBoundingClientRect()` that `timingRect.left >= picRect.right - 2` and `timingRect.right <= stageRect.left + 2` (and zero overlap between `timingRect` and `stageRect`), plus verify `/api/tasks` JSON exposes `started_at` and `duration_seconds` for both `handoff_epic` and `stage1_epic`.
  - In `TEET-ST-03`, inspect `initDashboard.toString()` (or captured `setInterval` registrations) to confirm `(updateLiveEpicDurations, 60000)` is registered, record `sigBefore = wrapper.dataset.sig` and a sentinel DOM attribute `wrapper.firstElementChild.dataset.keepAlive = '1'`, invoke `updateLiveEpicDurations(Date.now() + 120000)` and trigger `fetchTasks()` when only `duration_seconds` changed on the backend, and verify the `[data-epic-live-duration]` text advanced by 2 minutes while `wrapper.dataset.sig === sigBefore` and `wrapper.firstElementChild.dataset.keepAlive === '1'`.

## Definition of Done

- [ ] `scripts/verify.sh` registers `tests/test_teet_harvester_timing.py`, `tests/test_teet_dashboard_timing_ui.py`, and `tests/test_teet_e2e_acceptance.py` under Section 40 (V2, V5)
- [ ] Both assigned scenarios (`TEET-HP-03`, `TEET-ST-03`) pass end-to-end against `TasksServer` and Headless Chrome CDP with JUnit XML written to `build/test-results/tasks-epic-execution-timing.xml` covering all 13 `TEET-*` scenarios (V2, V5)
- [ ] Existing Section II execution tabs, server, and E2E regression suites pass without regressions (V3)
- [ ] `ruff check`, `ruff format --check`, `mypy`, and `scripts/verify.sh --static-only --quiet` pass with exit 0 (V4)

## Dependencies & Blockers

- Blocked by [Task 01](task_01_harvester_epic_execution_timing.md) and [Task 02](task_02_dashboard_pic_timing_and_live_ticker.md).

## References & Rollback

- Reference HLD: [tasks_epic_execution_timing.md](tasks_epic_execution_timing.md)
- Rollback: Revert Section 40 additions in `scripts/verify.sh` and delete `tests/test_teet_e2e_acceptance.py`.
