# Release Notes: d3nexus v1.40.0

**Release Date:** December 4, 2026  
**Version:** `1.40.0`  
**Git Tag:** `v1.40.0`, `d3nexus--v1.40.0`

---

## Executive Summary

`v1.40.0` adds **Tasks UI Epic Execution Timing** (`tasks_epic_execution_timing`, merge `00b11659`) to `check-tasks`. Every epic card in Section II (**Worktree & Profile (PIC) Execution**) of the Task Dashboard now renders full-lifecycle `Start Time`, `End Time`, and `Duration` directly to the right of the `PIC` badge, backed by timezone-aware UTC timestamp resolution in `check_tasks.py` and a lightweight 1-minute live duration ticker in `tasks_dashboard.html`.

---

## Full-Lifecycle Epic Timing Harvester

- **Deterministic `started_at` resolution (`check_tasks.py`)**: `compute_epic_timing()` selects the earliest verified UTC timestamp across JSONL event streams (`step_events[].ts`), heartbeats (`updated_at`), Gate 1+ ledger entries, and Spec/Epic document creation timestamps (`_file_creation_utc()`), anchored on `re.fullmatch` for `docs/superpowers/specs/(YYYY-MM-DD-)?<slug>-design(.<lang>)?.md` to prevent substring collisions across epics.
- **State-aware `ended_at` and `duration_seconds`**:
  - **Doing** (`execution_state == "doing"` and `status != "done"`): `ended_at` is `null` and `duration_seconds` reflects elapsed wall-clock seconds (`now_utc - started_at`).
  - **Pending / Cancelled**: freezes `ended_at` at `execution_state_updated_at` from `epic_execution_state.json` (with stream/heartbeat/gate/`last_updated` fallback for HLD-abandoned epics) and clamps negative clock skew to `0`.
  - **Done**: resolves `ended_at` from Gate 5 / gate ledger / `last_updated` without reading archived `.jsonl` streams on 5-second `/api/tasks` polls.
- **Stage 1 coverage (`RepoMetadata.active_epic_timing`)**: attaches timing both to every entry in `epics_summary.epics` and to `RepoMetadata.active_epic_timing` so newly initiated Stage 1 epics (present in `GATE_LEDGER` or `pending_decision.json` before `.devtool/epic/<slug>/` exists) display timing immediately.

---

## Dashboard Inline Timing & 1-Minute Live Ticker

- **Inline placement next to `PIC` (`tasks_dashboard.html`)**: Row 1 of each `.epic-execution-item` card renders `Start: HH:mm DD/MM · End: Running · ⏱ <duration>` (emerald `Running` for active Doing epics; frozen local `HH:mm DD/MM` for Pending/Cancelled/Done; safe `—` fallbacks on missing or invalid timestamps) immediately to the right of the `👤 PIC` badge, with full local `YYYY-MM-DD HH:mm:ss` hover tooltips.
- **Zero-flicker 1-minute live ticker**: `initDashboard()` registers `setInterval(updateLiveEpicDurations, 60000)` to update `[data-epic-live-duration]` `.textContent` every 60 seconds in place, while `buildTier2Sig(repo)` tracks `started_at` and `ended_at` boundaries (excluding `duration_seconds`) so 5-second `/api/tasks` polls preserve `Execution Logs` scroll positions and hover states.
- **Optimistic transitions & rollback**: `updateEpicExecutionState()` immediately freezes `ended_at` when moving an epic to **Pending** or **Cancelled**, clears `ended_at` when resuming to **Doing**, and restores prior timing fields if the server request fails.

---

## Key Highlights

### 1. Tasks UI Epic Execution Timing (`tasks_epic_execution_timing`, merge `00b11659`)
- **Result**: Operators can inspect when each active, paused, or cancelled epic started, whether it is actively running or frozen at a state transition, and its elapsed wall-clock duration directly beside `PIC` in Section II, including retroactive support for already-running epics across tracked repositories.
- **Entry points**: `skills/check-tasks/resources/scripts/check_tasks.py`, `skills/check-tasks/resources/dashboard/tasks_dashboard.html`, `scripts/verify.sh`.

---

## Verifications & Quality Gates Passed

- `bash scripts/verify.sh`: **176 test suites PASS** (`PASS — safe to publish`), including Section 40 (`tests/test_teet_harvester_timing.py`, `tests/test_teet_dashboard_timing_ui.py`, `tests/test_teet_e2e_acceptance.py` — 48 tests covering 13/13 `TEET-*` BDD scenarios).
- Principal Review (2 rounds) and Cross-Model Review (2 rounds): **PASS (`0` open findings)**; Gate 4 (`--profile epic`): **PASS (`gate4_complete: true`)**.
