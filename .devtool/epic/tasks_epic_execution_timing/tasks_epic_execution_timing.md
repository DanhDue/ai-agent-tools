# Tasks UI Epic Execution Timing (Start, End, Duration) High-Level Design

## Table of Contents

- [Meta Data](#meta-data)
- [Background](#background)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Architecture and Technical Design](#architecture-and-technical-design)
- [Feature Maintenance Map](#feature-maintenance-map)
- [Module Contracts and Interfaces](#module-contracts-and-interfaces)
- [Impact Analysis](#impact-analysis)
- [Shared Contract Impact](#shared-contract-impact)
- [Integration Test Plan and Boundary Matrix](#integration-test-plan-and-boundary-matrix)
- [Verification Environment](#verification-environment)
- [Comprehensive BDD Scenario Coverage](#comprehensive-bdd-scenario-coverage)
- [Rollout Strategy and Mitigation](#rollout-strategy-and-mitigation)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Meta Data

- **Epic name**: `tasks_epic_execution_timing`
- **Status**: Packaged (2026-12-03)
- **PIC**: `trananh`
- **Target release**: Next `d3nexus` plugin release
- **Platform**: Python 3 stdlib CLI/HTTP harvester and standalone Dark Mode HTML/JS Web Dashboard (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Tasks UI Epic Execution Timing Design](2026-12-04-tasks-epic-execution-timing-design.md)

## Background

Section II (**Worktree & Profile (PIC) Execution**) of the Check-Tasks Web Dashboard (`tasks_dashboard.html`) renders active, paused (`Pending`), and shelved (`Cancelled`) epics with their assigned PIC, worktree status, 6-stage lifecycle stepper, and recent execution logs. However, operators currently lack visibility into when an epic started, whether its end time is still running or frozen at a pause/cancel boundary, and its elapsed wall-clock duration without manually inspecting `.devtool/GATE_LEDGER.md` or archived `.jsonl` streams.

## Goals and Non-Goals

### Goals

- Compute deterministic, timezone-aware UTC `started_at`, `ended_at`, and `duration_seconds` fields for epics in `skills/check-tasks/resources/scripts/check_tasks.py`.
- Anchor `started_at` to the earliest verified full-lifecycle UTC timestamp of the epic (JSONL event streams/heartbeats, Gate 1+ ledger entries, or Spec/Epic file `st_birthtime`/`st_mtime`), while excluding naive local timestamps in `activity_*.log`.
- Render `Start: HH:mm DD/MM · End: Running · ⏱ <duration>` (or frozen `End: HH:mm DD/MM` for `Pending`/`Cancelled`/`Done`) directly to the right of the `👤 PIC` badge on Row 1 of every `.epic-execution-item` card, with full local `YYYY-MM-DD HH:mm:ss` hover tooltips.
- Tick live `Doing` durations every 1 minute (`60000ms`) via targeted `.textContent` updates on `[data-epic-live-duration]` without mutating `buildTier2Sig(repo)` or resetting `Execution Logs` scroll positions during 5-second `/api/tasks` polls.

### Non-Goals

- Adding stage-by-stage duration breakdown popovers or modifying Modal 4B (**Epic History Inspector**).
- Writing new state files or mutating git-tracked HLD, Spec, or task Markdown files.
- Changing the existing 5-second `/api/tasks` polling loop.

## Architecture and Technical Design

```mermaid
flowchart TD
    Streams["JSONL Streams & Heartbeats (events_*.jsonl, *.heartbeat.json)"] --> Timing["check_tasks.py compute_epic_timing()"]
    Gates["Gate Ledger (gate_ledger.jsonl, GATE_LEDGER.md)"] --> Timing
    Docs["Spec & Epic Docs (st_birthtime / st_mtime)"] --> Timing
    ExecState["Execution State (epic_execution_state.json updated_at)"] --> Timing
    Timing -->|"started_at, ended_at, duration_seconds"| Api["GET /api/tasks (epics_summary.epics & active_epic_timing)"]
    Api --> Card["tasks_dashboard.html renderExecutionEpics()"]
    Card -->|"Row 1 right of PIC badge"| Badge["[data-epic-timing] + [data-epic-live-duration]"]
    Ticker["setInterval(updateLiveEpicDurations, 60000)"] -->|"In-place .textContent every 1m"| Badge
```

## Feature Maintenance Map

| Capability | Canonical Entry Point | Paired Verification Suite |
| :--- | :--- | :--- |
| Full-lifecycle UTC `started_at`, `ended_at`, `duration_seconds`, and `RepoMetadata.active_epic_timing` resolution | `skills/check-tasks/resources/scripts/check_tasks.py` | `tests/test_teet_harvester_timing.py`, `tests/test_check_tasks_harvester.py` |
| Inline `Start / End / Duration` strip next to `PIC`, `buildTier2Sig` boundary stability, optimistic state freeze/resume, and 60s live ticker | `skills/check-tasks/resources/dashboard/tasks_dashboard.html` | `tests/test_teet_dashboard_timing_ui.py`, `tests/test_tasks_ui_epic_execution_tabs.py` |
| Wire `/api/tasks` + Headless Chrome CDP layout/console/ticker acceptance and `verify.sh` suite registration | `scripts/verify.sh`, `skills/check-tasks/resources/scripts/tasks_server.py` | `tests/test_teet_e2e_acceptance.py` |

## Module Contracts and Interfaces

1. **`skills/check-tasks/resources/scripts/check_tasks.py`**:
   - Adds `active_epic_timing: dict[str, Any] | None = None` to `RepoMetadata` (`L357-L390` and `_scan_repo_impl` return block `L5857-L5887`), and adds keyword-only `*, now_utc: datetime | None = None` to `scan_repo` (`L5531-L5535`) forwarded into `_scan_repo_impl` (`L5537-L5887`).
   - Adds `_parse_strict_tz_datetime(raw_ts: Any) -> datetime | None` accepting only ISO-8601 strings carrying an explicit timezone offset (`Z` or `±HH:MM`) for raw ledger `timestamp`, heartbeat `updated_at`, `execution_state_updated_at`, and `last_updated_iso` fields (`activity_*.log` is never read; `step_events[].ts` from `_merge_epic_heartbeats` already arrives normalized by `_normalize_step_event` with non-empty `message`).
   - Adds `_file_creation_utc(path: Path) -> datetime | None` returning `datetime.fromtimestamp(min(birthtime, st_mtime), tz=timezone.utc)` when `st_birthtime > 0` else `datetime.fromtimestamp(st_mtime, tz=timezone.utc)`.
   - Adds `compute_epic_timing(repo_path: Path, epic_slug: str, *, status: str, execution_state: str = "doing", execution_state_updated_at: str = "", last_updated_iso: str = "", plan_path: str | None = None, gate_entries: Sequence[Mapping[str, Any]] | None = None, now_utc: datetime | None = None) -> dict[str, Any]`:
     - When `status != "done"`, merges `_merge_epic_heartbeats(repo_path, epic_slug)` (`step_events[].ts` and `heartbeat.updated_at`), `gate_entries` (or `parse_gate_ledger_entries(repo_path, epic_slug)`), and `_file_creation_utc` across `.devtool/epic/<slug>/` (root + matching worktrees), `plan_path` when given, and matching `docs/superpowers/specs/*<slug>*-design*.md` files.
     - When `status == "done"`, resolves `started_at` and `ended_at` using `gate_entries` and `_file_creation_utc` + `last_updated_iso` **without** invoking `_merge_epic_heartbeats` / `_read_stream_events` on archived `.jsonl` streams.
     - Normalizes timestamps via `.astimezone(timezone.utc).replace(microsecond=0).isoformat()`; computes `ended_at = None` when `execution_state == "doing"` and `status not in ("done", "abandon", "abandoned", "discarded", "cancelled")`; otherwise resolves `ended_at` from `execution_state_updated_at` (for `pending`/`cancelled`), Gate 5 timestamp (for `done`), or latest stream/heartbeat/gate/`last_updated_iso` fallback, clamping `ended_dt = max(ended_dt, started_dt)` and `duration_seconds = max(0, int((ref_end - started_dt).total_seconds()))`.
   - Attaches `started_at`, `ended_at`, and `duration_seconds` to every epic dictionary in `epics_summary.epics` inside `_scan_repo_impl` (`L5667-L5844`) and populates `active_epic_timing` whenever `active_epic` is non-empty (covering Stage 1 epics not yet present in `epics_summary.epics`).

2. **`skills/check-tasks/resources/dashboard/tasks_dashboard.html`**:
   - Adds pure helpers:
     - `formatEpicShortLocalTime(isoStr)`: returns `"HH:mm DD/MM"` in local time or `"—"` when invalid.
     - `formatEpicFullLocalTime(isoStr)`: returns `"YYYY-MM-DD HH:mm:ss"` in local time or `"—"` when invalid.
     - `formatEpicDurationSeconds(totalSeconds)`: returns `"<1m"` (`< 60`, clamping negatives to `0`), `"${m}m"` (`< 3600`), `"${h}h"` or `"${h}h ${m}m"` (`< 86400`), and `"${d}d"` / `"${d}d ${h}h"` / `"${d}d ${h}h ${m}m"` (`>= 86400`).
     - `resolveEpicTimingMeta(repo, slug, epicMeta, epicExecState)`: resolves `{ startedAt, endedAt, durationSeconds, isRunning }` from `epicMeta` with fallback to `repo.active_epic_timing` when `slugsMatch(repo.active_epic, slug)`.
     - `renderEpicTimingInlineHtml(slug, timing)`: renders `<span data-epic-timing="...">` right after the `👤 PIC` badge in Row 1 (`L5481-L5484`), adding `data-epic-live-duration="${escapeHtml(startedAt)}"` only when `isRunning && validStart`.
     - `updateLiveEpicDurations(nowMs = Date.now())`: updates `.textContent` of every `[data-epic-live-duration]` node in place without replacing parent HTML.
   - Updates `updateEpicExecutionState` (`L5191-L5229`) to record `prevEndedAt` and `prevUpdatedAt`, optimistically set `ended_at = (targetState === 'doing' ? null : nowIso)` and `execution_state_updated_at = (targetState === 'doing' ? '' : nowIso)` (plus `repo.active_epic_timing` if matching), and restore both on fetch error.
   - Updates `buildTier2Sig(repo)` (`L6197-L6236`) to include `e.started_at || ''`, `e.ended_at || ''`, and `at: [repo.active_epic_timing?.started_at || '', repo.active_epic_timing?.ended_at || '']` while omitting `duration_seconds`.
   - Registers `setInterval(updateLiveEpicDurations, 60000);` in `initDashboard()` (`L8270-L8310`).

## Impact Analysis

`check_code_impact.py --base-ref main` reported **🟢 CLEAN** (0 divergent commits on `main`) and identified 8 downstream test callers:

- **Target Files > 200 lines (Bounded-Read Anchors)**:
  - `skills/check-tasks/resources/scripts/check_tasks.py` (`6544` lines): `RepoMetadata` (`L357-L390`), `harvest_epics_overview` (`L1769-L2020`), `_parse_utc_datetime` / `_normalize_utc_iso` (`L4312-L4346`), `_merge_epic_heartbeats` (`L4474-L4595`), `scan_repo` & `_scan_repo_impl` (`L5531-L5888`).
  - `skills/check-tasks/resources/dashboard/tasks_dashboard.html` (`8316` lines): `updateEpicExecutionState` (`L5191-L5295`), `renderExecutionEpics` (`L5297-L5505`), `buildTier2Sig` (`L6197-L6240`), `initDashboard` (`L8270-L8314`).
  - `scripts/verify.sh` (`679` lines): `SUITES` registry (`L590-L601`).
- **Downstream Regression Suites**:
  - `tests/test_check_tasks_harvester.py`, `tests/test_check_tasks_standalone_plans.py`, `tests/test_tasks_ui_epic_execution_tabs.py`, `tests/test_rsdh_tasks_dashboard_ui.py`, `tests/test_ltsp_dashboard_ui.py`, `tests/test_ltsp_harvester_pipeline.py`, `tests/test_fpg_dashboard_sync.py`, `tests/test_check_tasks_kanban_and_telemetry_fixes.py`.

## Shared Contract Impact

None — self-contained feature inside `ai-agent-tools` (`shared-contracts/` does not exist in this repository).

## Integration Test Plan and Boundary Matrix

Integration test roots: tests
Protected paths: .agents/quality/**, .devtool/epic/tasks_epic_execution_timing/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/tasks-epic-execution-timing.xml tests/test_teet_harvester_timing.py tests/test_teet_dashboard_timing_ui.py tests/test_teet_e2e_acceptance.py -> build/test-results/tasks-epic-execution-timing.xml

| Boundary | Producer | Consumer | Verification Tier |
| :--- | :--- | :--- | :--- |
| Epic UTC `started_at`, `ended_at`, `duration_seconds`, and `active_epic_timing` | `check_tasks.py::compute_epic_timing` & `scan_repo` | `TasksHandler` (`/api/tasks`), `tasks_dashboard.html` | Tier A Unit, Tier C Subcutaneous |
| Row 1 inline timing badge, optimistic state transitions, `buildTier2Sig`, and 60s ticker | `tasks_dashboard.html` | Browser DOM in Section II (`#tier2-execution-epics-wrapper-<repo>`) | Tier A Node VM DOM Harness, Tier C Integration |
| Live HTTP `/api/tasks` + Headless Chrome CDP layout, console cleanliness, and `verify.sh` registry | `tasks_server.py` + `tasks_dashboard.html` + `scripts/verify.sh` | End-to-end operator browser session & release gate | Tier C End-to-End Acceptance |

## Verification Environment

- **Data Isolation**: All unit, Node VM DOM, and Headless Chrome CDP tests construct isolated temporary Git repositories and `.devtool/` directories inside `pytest` `tmp_path` fixtures, binding `TasksServer` to ephemeral loopback ports (`127.0.0.1`).
- **Forbidden Live Stores**: Tests never mutate real workspace repositories under `~/AllProjects/*`, `~/.gemini/config/`, or running daemon PID files.
- **Needs Variables**: None (`Needs: none`; Headless Chrome binary is required by `_resolve_chrome_binary()` via `CHROME_BIN`, macOS Google Chrome, or `google-chrome`/`chromium` on `PATH`, matching `tests/test_rsdh_tasks_dashboard_ui.py`).

## Comprehensive BDD Scenario Coverage

All 13 adversarial scenarios (`TEET-HP-01`..`TEET-HP-03`, `TEET-EC-01`..`TEET-EC-03`, `TEET-ST-01`..`TEET-ST-03`, `TEET-AR-01`..`TEET-AR-02`, `TEET-FR-01`..`TEET-FR-02`) across Happy Path (`HP`), Edge Cases (`EC`), State Transitions (`ST`), Architecture and Isolation (`AR`), and Fault Resilience (`FR`) are defined in [bdd_scenarios.md](bdd_scenarios.md).

## Rollout Strategy and Mitigation

- **2-Wave Execution Plan (100% disjoint `Allowed files` in Wave 1)**:
  - **Wave 1 (Parallel)**: `task_01_harvester_epic_execution_timing` (`check_tasks.py` + `tests/test_teet_harvester_timing.py`) || `task_02_dashboard_pic_timing_and_live_ticker` (`tasks_dashboard.html` + `tests/test_teet_dashboard_timing_ui.py`).
  - **Wave 2**: `task_03_e2e_timing_acceptance_and_verify_registry` (`scripts/verify.sh` + `tests/test_teet_e2e_acceptance.py`).
- **Rollback Plan**: Purely additive JSON fields (`started_at`, `ended_at`, `duration_seconds`, `active_epic_timing`) and UI span (`[data-epic-timing]`); reverting the epic merge commit restores prior card headers cleanly.

## Kanban Tasks Breakdown

1. [Task 01](task_01_harvester_epic_execution_timing.md) — Implement `compute_epic_timing` and `RepoMetadata.active_epic_timing` in `check_tasks.py` with strict timezone hygiene, Stage 1 support, clock-skew clamping, and zero archived-stream overhead on completed epics (`Covers: TEET-HP-01, TEET-EC-01, TEET-EC-02, TEET-ST-01, TEET-AR-01, TEET-FR-01`).
2. [Task 02](task_02_dashboard_pic_timing_and_live_ticker.md) — Render `Start`, `End`, and `Duration` inline right of `PIC` in `tasks_dashboard.html` with local-time tooltips, optimistic Pending/Cancel/Resume freeze/unfreeze, `buildTier2Sig` stability, and a 1-minute (`60000ms`) live duration ticker (`Covers: TEET-HP-02, TEET-EC-03, TEET-ST-02, TEET-AR-02, TEET-FR-02`).
3. [Task 03](task_03_e2e_timing_acceptance_and_verify_registry.md) — Register Section 40 suites in `scripts/verify.sh` and certify end-to-end `TasksServer` + Headless Chrome CDP layout, zero-console-error, state transition, and live ticker behavior (`Covers: TEET-HP-03, TEET-ST-03`).

## Spec Errata

- **[SE-01] Deterministic `now_utc` Parameter in `scan_repo` and `compute_epic_timing`**: `scan_repo` (`check_tasks.py:5531`), `_scan_repo_impl`, and `compute_epic_timing` accept keyword-only `now_utc: datetime | None = None` (defaulting to `datetime.now(timezone.utc)`) so unit and subcutaneous tests assert exact `duration_seconds` values without `time.sleep` flakiness.
- **[SE-02] Optimistic Error Rollback in `updateEpicExecutionState`**: The optimistic state mutation function in `tasks_dashboard.html` (`L5191`) is `updateEpicExecutionState` (not `submitEpicExecutionState`). When `POST /api/epic/execution-state` fails, `updateEpicExecutionState` restores both `targetEp.ended_at` and `targetEp.execution_state_updated_at` (alongside `execution_state`, `execution_state_reason`, and `is_action_required`) to their pre-click values before re-rendering Tier 2.
- **[SE-03] Heartbeat Candidate Keys and Completed-Epic Fast Path**: Heartbeat snapshots expose `updated_at` and `events` (no top-level `started_at` key), so `compute_epic_timing` collects `step_events[].ts` plus `heartbeat.updated_at` for non-`done` epics and skips `_merge_epic_heartbeats` entirely when `status == "done"` (using `gate_entries`, `_file_creation_utc`, and `last_updated_iso`).
- **[SE-04] Dedicated Epic Test Suite Files**: New epic verification suites live in `tests/test_teet_harvester_timing.py`, `tests/test_teet_dashboard_timing_ui.py`, and `tests/test_teet_e2e_acceptance.py` (registered under Section 40 of `scripts/verify.sh`), keeping `Allowed files` disjoint across parallel Wave 1 tasks while running `tests/test_check_tasks_harvester.py` and `tests/test_tasks_ui_epic_execution_tabs.py` as `REGRESSION` rows.
