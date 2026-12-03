# Tasks UI Epic Execution Timing (Start, End, Duration) Design

- **PIC**: trananh
- **Date**: 2026-12-04
- **Scope**: `skills/check-tasks/resources/scripts/check_tasks.py`, `skills/check-tasks/resources/dashboard/tasks_dashboard.html`, `scripts/verify.sh`, `tests/test_teet_harvester_timing.py`, `tests/test_teet_dashboard_timing_ui.py`, `tests/test_teet_e2e_acceptance.py`

## Table of Contents

- [Overview](#overview)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Architecture and Data Flow](#architecture-and-data-flow)
- [Backend Timestamp Resolution and Payload Schema](#backend-timestamp-resolution-and-payload-schema)
- [Frontend UI Layout and Live Duration Ticker](#frontend-ui-layout-and-live-duration-ticker)
- [Dependencies, Assumptions, and Risks](#dependencies-assumptions-and-risks)
- [Error Handling and Edge Cases](#error-handling-and-edge-cases)
- [Testing Plan](#testing-plan)

## Overview

In Section II (**Worktree & Profile (PIC) Execution**) of the Check-Tasks Web Dashboard, each epic card currently displays its slug, assigned PIC, worktree path, lifecycle stepper, and execution logs, without showing when the epic started, when it stopped or completed, or how long it has been running. This design adds normalized full-lifecycle `Start Time`, `End Time`, and `Duration` metadata directly to the right of the `PIC` badge on each epic execution card, with a lightweight 1-minute live duration ticker for active `Doing` epics.

## Goals and Non-Goals

### Goals

- Resolve deterministic, timezone-aware UTC `started_at`, `ended_at`, and `duration_seconds` fields for each epic in `check_tasks.py`.
- Measure `Start Time` from the earliest full-lifecycle timestamp of the epic (earliest event stream entry, Gate 1+ ledger record, or Spec/HLD file creation timestamp).
- Display `End: Running` and a live-updating `Duration` (`now - started_at`) when an epic is executing in the **Doing** tab.
- Freeze `End Time` and `Duration` (`ended_at - started_at`) at the pause, cancellation, or completion timestamp when an epic is in **Pending**, **Cancelled**, or **Done**.
- Render the timing strip directly to the right of the `👤 PIC` badge on Row 1 of every `.epic-execution-item` card in compact local-time format (`HH:mm DD/MM`), with full local timestamps (`YYYY-MM-DD HH:mm:ss`) in the hover tooltip.
- Refresh live durations on a 1-minute (`60000ms`) client-side interval via targeted `.textContent` updates without mutating `buildTier2Sig(repo)` or resetting `Execution Logs` scroll positions.

### Non-Goals

- Adding per-stage duration breakdown popovers or modifying Modal 4B (**Epic History Inspector**).
- Persisting new files or mutating git-tracked HLD, Spec, or task Markdown documents.
- Changing the existing 5-second `/api/tasks` polling interval.

## Shared Contract Warnings

`shared-contracts/` is not present in this repository (`ai-agent-tools` is a standalone agent kit). No cross-repository wire contract warnings apply.

## Architecture and Data Flow

```mermaid
flowchart TD
    SRC1["Event Streams & Heartbeats (events_*.jsonl, *.heartbeat.json)"] --> HARVEST["check_tasks.py compute_epic_timing()"]
    SRC2["Gate Ledger (gate_ledger.jsonl, GATE_LEDGER.md)"] --> HARVEST
    SRC3["Spec & Epic Docs (st_birthtime / st_mtime)"] --> HARVEST
    SRC4["Execution State (epic_execution_state.json updated_at)"] --> HARVEST
    HARVEST -->|"started_at, ended_at, duration_seconds"| PAYLOAD["GET /api/tasks (epics_summary.epics & active_epic_timing)"]
    PAYLOAD --> CARD["tasks_dashboard.html renderExecutionEpics()"]
    CARD -->|"Row 1 right of PIC badge"| DOM["Span with data-epic-live-duration"]
    TICKER["setInterval(updateLiveEpicDurations, 60000)"] -->|"Update .textContent every 1m"| DOM
```

## Backend Timestamp Resolution and Payload Schema

### Timestamp Resolution Rules (`compute_epic_timing`)

`skills/check-tasks/resources/scripts/check_tasks.py` introduces `compute_epic_timing(...) -> dict[str, Any]` returning:

```json
{
  "started_at": "2026-12-03T07:23:40+00:00",
  "ended_at": null,
  "duration_seconds": 54920
}
```

1. **`started_at` (Earliest Verified UTC Lifecycle Timestamp)**:
   - Collect all valid timezone-aware timestamps across root and matching worktree checkouts for `epic_slug`:
     - Earliest `step_events[].ts` and `heartbeat.updated_at` from `_merge_epic_heartbeats(repo_path, epic_slug)` (`events_*.jsonl` in `logs/` and `archive/`, plus active/archived heartbeats).
     - Earliest timestamp from `parse_gate_ledger_entries(repo_path, epic_slug)` (`gate >= 1`).
     - File creation timestamp (`min(st_birthtime, st_mtime)` when `st_birthtime > 0`, else `st_mtime`) across `.devtool/epic/<slug>/` files and matching `docs/superpowers/specs/*<slug>*-design*.md` or standalone plan files.
   - Select `min(candidates)` normalized to ISO-8601 UTC (`+00:00`). If no candidate exists, `started_at` is `None`.
   - **Timezone Hygiene**: `activity_*.log` files are never read by `compute_epic_timing`, and raw ledger/heartbeat/execution-state timestamps must carry an explicit timezone offset (`Z` or `±HH:MM`) because `activity_*.log` records local wall-clock strings without UTC offsets.

2. **`ended_at` and `duration_seconds`**:
   - **Active Execution (`execution_state == "doing"` and `status != "done"`)**:
     - `ended_at = None`
     - `duration_seconds = max(0, int((now_utc - started_dt).total_seconds()))` when `started_at` is present, else `None`.
   - **Paused or Cancelled (`execution_state in ("pending", "cancelled")` or `status in ("abandon", "abandoned", "discarded", "cancelled")`)**:
     - Primary: `execution_state_updated_at` from `epic_execution_state.json` (written in UTC ISO by `set_epic_execution_state`).
     - Fallback (when marked abandoned in HLD without an `epic_execution_state.json` entry): latest timestamp among stream/heartbeat `updated_at`, gate ledger entries, or `last_updated_iso`.
     - Clamp `ended_dt = max(ended_dt, started_dt)` so clock skew never produces negative durations, and compute `duration_seconds = int((ended_dt - started_dt).total_seconds())`.
   - **Completed (`status == "done"`)**:
     - Primary: latest Gate 5 timestamp in `parse_gate_ledger_entries`, else latest gate timestamp, else `last_updated_iso` (without reading archived `.jsonl` streams on 5-second polls).
     - Clamp `ended_dt = max(ended_dt, started_dt)` and compute `duration_seconds = int((ended_dt - started_dt).total_seconds())`.

3. **Payload Attachment**:
   - Attach `started_at`, `ended_at`, and `duration_seconds` onto each entry in `epics_summary.epics` after `execution_state` and `execution_state_updated_at` are resolved in `scan_repo` (`_scan_repo_impl`).
   - Also attach `active_epic_timing` on `RepoMetadata` when `active_epic` is set, ensuring Stage 1 epics (which may only exist in `GATE_LEDGER` or `pending_decision.json` prior to `.devtool/epic/<slug>/` creation) still render accurate timing in Section II.

## Frontend UI Layout and Live Duration Ticker

### Row 1 Placement Next to PIC

Inside `renderExecutionEpics(repo)` in `skills/check-tasks/resources/dashboard/tasks_dashboard.html`, Row 1 of `.epic-execution-item` updates its left title flex group (`display: flex; align-items: center; gap: 8px; flex-wrap: wrap;`) to append a compact monospace timing cluster immediately to the right of the `👤 PIC` badge:

```html
<span data-epic-timing="${escapeHtml(slug)}"
      title="${escapeHtml(timingTooltip)}"
      style="font-size: 11px; font-weight: 400; font-family: monospace; color: #94a3b8; display: inline-flex; align-items: center; gap: 6px; flex-wrap: wrap;">
  <span style="color: #475569;">•</span>
  <span>Start: <strong style="color: #cbd5e1;">14:23 03/12</strong></span>
  <span style="color: #475569;">·</span>
  <span>End: <strong style="color: #34d399;">Running</strong></span>
  <span style="color: #475569;">·</span>
  <span>⏱ <strong data-epic-live-duration="${escapeHtml(startedAt)}" style="color: #fbbf24;">15h 14m</strong></span>
</span>
```

- **Local Time Formatting (`formatEpicShortLocalTime`)**: Parses ISO UTC strings via `new Date(iso)` and formats in the browser's local timezone as `HH:mm DD/MM` (zero-padded 24-hour clock).
- **Hover Tooltip (`formatEpicFullLocalTime`)**: Shows `Start: YYYY-MM-DD HH:mm:ss • End: Running (or YYYY-MM-DD HH:mm:ss)` in local time.
- **Duration Formatting (`formatEpicDurationSeconds`)**:
  - `< 60s`: `<1m`
  - `< 3600s`: `${mins}m` (e.g., `42m`)
  - `< 86400s`: `${hours}h ${mins}m` (or `${hours}h` when `mins === 0`, e.g., `15h 14m`)
  - `>= 86400s`: `${days}d ${hours}h ${mins}m` (omitting zero trailing units cleanly, e.g., `2d 3h 12m`)
- **State Colors for `End`**:
  - `Doing` (`ended_at == null`): `Running` in `#34d399` (emerald).
  - `Pending` / `Cancelled` / `Done`: formatted local `HH:mm DD/MM` in `#cbd5e1` (slate).

### 1-Minute Live Duration Ticker & Signature Stability

- **`setInterval(updateLiveEpicDurations, 60000)`**: Registered once inside `initDashboard()`. Every 60 seconds, `updateLiveEpicDurations()` queries all `[data-epic-live-duration]` elements currently mounted in the DOM, computes `Math.max(0, Math.floor((Date.now() - Date.parse(startedAt)) / 1000))`, and updates `.textContent` in place.
- **`buildTier2Sig(repo)` Preservation**: `buildTier2Sig(repo)` includes `e.started_at || ''`, `e.ended_at || ''`, and `repo.active_epic_timing?.started_at || ''`, `repo.active_epic_timing?.ended_at || ''`, while **excluding** `duration_seconds`. This guarantees the 5-second `/api/tasks` poll does not rebuild Tier 2 DOM HTML unless actual state, tasks, logs, or start/end boundaries change.
- **Optimistic State Transitions**: In `updateEpicExecutionState(repoName, epicSlug, targetState, ...)`, optimistic model updates also set `ep.execution_state_updated_at = (targetState === 'doing' ? '' : nowIso)` and `ep.ended_at = (targetState === 'doing' ? null : nowIso)` (restoring prior values on fetch failure) so switching between `Doing`, `Pending`, and `Cancelled` freezes or resumes `End` and `Duration` immediately.

## Dependencies, Assumptions, and Risks

- **Dependencies**: Relies on existing `_merge_epic_heartbeats`, `parse_gate_ledger_entries`, and `epic_execution_state.json` readers in `check_tasks.py` (within `_scan_cache_scope()` so repeated per-epic lookups stay fast).
- **Assumptions**: Browser client clock and host machine clock share the same wall-clock epoch within normal NTP tolerance.
- **Risk — Scan Latency Across Many Epics**: Calling `_merge_epic_heartbeats` for dozens of historical `done` epics on every `/api/tasks` poll could add unnecessary disk I/O.
  - **Mitigation**: Compute full stream/gate timing for non-`done` epics (the ones rendered in Section II: `in_progress`, `pending`, `cancelled`, `packaged`, and `active_epic`), while `done` epics use already-loaded `all_gates`, `ledger_milestones`, and directory `mtimes`/`birthtimes` without reading archived `.jsonl` streams on every 5s poll.

## Error Handling and Edge Cases

- **Missing or Unparseable Timestamps**: If `started_at` is `null` or `Date.parse(startedAt)` is `NaN`, render `Start: — · End: — · ⏱ —` and omit `data-epic-live-duration`.
- **Clock Skew (`ended_at < started_at`)**: Both backend and frontend clamp `duration_seconds` to `>= 0` (`<1m`), preventing negative values.
- **Resumed Epics (`Pending` -> `Doing`)**: When resumed to `Doing`, `ended_at` clears to `null` and `Duration` resumes counting total lifecycle wall-clock elapsed time (`now - started_at`), consistent with full-lifecycle semantics.
- **Narrow Viewports**: Both Row 1 and the timing cluster use `flex-wrap: wrap`, wrapping cleanly beneath the epic title/PIC without overlapping the right-aligned stage badge.

## Testing Plan

1. **Backend Unit Tests (`tests/test_teet_harvester_timing.py`)**:
   - Verify `started_at` picks the earliest UTC timestamp across Gate 1 ledger, stream events, and Spec/HLD files while ignoring naive `activity_*.log` timestamps.
   - Verify `Doing` epics return `ended_at is None` and `duration_seconds >= 0` (including Stage 1 `active_epic_timing` before `.devtool/epic/<slug>/` exists).
   - Verify `Pending` and `Cancelled` epics freeze `ended_at` at `execution_state_updated_at` and compute fixed `duration_seconds`.
   - Verify `ended_at < started_at` clock skew clamps `duration_seconds` to `0`.
2. **Frontend UI & E2E Tests (`tests/test_teet_dashboard_timing_ui.py` & `tests/test_teet_e2e_acceptance.py`)**:
   - Verify `.epic-execution-item` renders `data-epic-timing` immediately after the `PIC` badge with formatted `Start`, `End: Running`, and `data-epic-live-duration` for `Doing` epics.
   - Verify `Pending` and `Cancelled` epics render fixed `End` timestamps without `data-epic-live-duration`.
   - Verify `buildTier2Sig(repo)` remains unchanged when only `duration_seconds` advances across 5-second polls, and verify `setInterval(updateLiveEpicDurations, 60000)` updates live duration text in place.
