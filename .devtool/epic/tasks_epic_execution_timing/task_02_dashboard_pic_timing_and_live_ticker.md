---
id: "task_02_dashboard_pic_timing_and_live_ticker"
status: "todo"
priority: "high"
assignee: null
epic: "tasks_epic_execution_timing"
dueDate: null
created: "2026-12-04T05:56:00+07:00"
modified: "2026-12-04T05:56:00+07:00"
completedAt: null
labels: ["dashboard", "ui", "frontend"]
order: "a02"
---

# Task 02: Render Inline Start, End, and Live Duration Next to PIC in tasks_dashboard.html

Epic: [tasks_epic_execution_timing](tasks_epic_execution_timing.md)

## Requirement Analysis

Update `skills/check-tasks/resources/dashboard/tasks_dashboard.html` so Row 1 of every `.epic-execution-item` card in Section II (**Worktree & Profile (PIC) Execution**) renders `Start`, `End` (`Running` in Doing or frozen local timestamp in Pending/Cancelled/Done), and `Duration` directly to the right of the `👤 PIC` badge, updates live `Doing` durations every 1 minute (`60000ms`) in place without triggering `buildTier2Sig(repo)` full DOM re-renders, and freezes/restores `ended_at` optimistically across state transitions and error rollbacks.

## Files

Allowed files:
- `skills/check-tasks/resources/dashboard/tasks_dashboard.html`
- `tests/test_teet_dashboard_timing_ui.py` (new)

Read-only context:
- `.devtool/epic/tasks_epic_execution_timing/tasks_epic_execution_timing.md`
- `.devtool/epic/tasks_epic_execution_timing/bdd_scenarios.md`
- `tests/test_rsdh_tasks_dashboard_ui.py`
- `tests/test_tasks_ui_epic_execution_tabs.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:web-quality-check` (XSS-safe `escapeHtml` rendering, zero external JS libraries, scroll/hover stability across 5-second polls).
- Keeping `duration_seconds` out of `buildTier2Sig(repo)` while updating `[data-epic-live-duration]` via `.textContent` on a `60000ms` interval preserves `Execution Logs` scroll offsets and button hover states.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/check-tasks/resources/dashboard/tasks_dashboard.html` (`L5191-L5295`, `L5425-L5500`, `L6197-L6240`, `L8270-L8314`): add `formatEpicShortLocalTime`, `formatEpicFullLocalTime`, `formatEpicDurationSeconds`, `resolveEpicTimingMeta`, `renderEpicTimingInlineHtml`, and `updateLiveEpicDurations`; render `[data-epic-timing]` right after the `PIC` badge inside Row 1 of `renderExecutionEpics()`; update `updateEpicExecutionState()` optimistic `ended_at` / `execution_state_updated_at` mutations and error rollback; include `started_at` and `ended_at` (excluding `duration_seconds`) in `buildTier2Sig()`; and register `setInterval(updateLiveEpicDurations, 60000)` in `initDashboard()`.
  - `tests/test_teet_dashboard_timing_ui.py` (new): Node VM DOM harness unit/integration tests covering `TEET-HP-02`, `TEET-EC-03`, `TEET-ST-02`, `TEET-AR-02`, and `TEET-FR-02`.
- **Downstream Callers**: `tests/test_rsdh_tasks_dashboard_ui.py`, `tests/test_ltsp_dashboard_ui.py`, `tests/test_tasks_ui_epic_execution_tabs.py`, `tests/test_fpg_dashboard_sync.py`.
- **Cross-Platform Bridges**: Consumes `started_at`, `ended_at`, `duration_seconds`, and `active_epic_timing` from `/api/tasks`.
- **Target Coverage Threshold**: 100% across all new JS timing/duration helper branches, optimistic rollback paths, and `buildTier2Sig` boundary cases.

### BDD SCENARIOS

Covers: TEET-HP-02, TEET-EC-03, TEET-ST-02, TEET-AR-02, TEET-FR-02

```gherkin
Scenario: [TEET-HP-02] [Tier C - Integration] Dashboard renders Start, End Running, and live Duration inline to the right of PIC on Doing epic cards
Given a repository payload in tasks_dashboard.html with Doing epic "alpha_epic" assigned to PIC "danhdue", started_at "2026-12-03T07:23:40+00:00", ended_at null, and duration_seconds 54840
When renderExecutionEpics(repo) renders the Doing tab in a deterministic timezone environment ("Asia/Ho_Chi_Minh", UTC+7) at wall-clock epoch "2026-12-03T22:37:40Z"
Then the ".epic-execution-item" card for "alpha_epic" contains a "[data-epic-timing='alpha_epic']" span placed immediately after the "@danhdue" PIC badge inside Row 1
And the timing span text contains "Start: 14:23 03/12", "End: Running", and "15h 14m", carries a "[data-epic-live-duration='2026-12-03T07:23:40+00:00']" element, and exposes local tooltip text containing "Start: 2026-12-03 14:23:40" and "End: Running"

Scenario: [TEET-EC-03] [Tier C - Integration] Duration formatter handles sub-minute, minute, multi-hour, multi-day, and negative spans deterministically
Given duration spans of -15, 0, 59, 60, 2520, 54000, 54840, and 184320 seconds in tasks_dashboard.html
When formatEpicDurationSeconds(seconds) formats each span
Then the returned strings equal "<1m", "<1m", "<1m", "1m", "42m", "15h", "15h 14m", and "2d 3h 12m" respectively

Scenario: [TEET-ST-02] [Tier C - Integration] Optimistic Pending, Cancel, and Resume transitions freeze and unfreeze End time immediately and roll back on server error
Given a rendered Doing epic "alpha_epic" in tasks_dashboard.html with started_at "2026-12-03T07:00:00+00:00" and ended_at null
When updateEpicExecutionState("ai-agent-tools", "alpha_epic", "pending", "Wait for API") runs optimistically before fetch resolves, and a second call fails with HTTP 500
Then the optimistic Pending render sets targetEp.ended_at to a non-null ISO timestamp, replaces "End: Running" with a formatted local timestamp, and omits "[data-epic-live-duration]", while the failed HTTP 500 transition restores targetEp.execution_state and targetEp.ended_at to their prior values

Scenario: [TEET-AR-02] [Tier C - Integration] buildTier2Sig includes started_at and ended_at boundaries while excluding volatile duration_seconds
Given two repository snapshots in tasks_dashboard.html identical in all fields except epic duration_seconds (3600 vs 3605), and a third snapshot where ended_at changes from null to "2026-12-03T09:00:00+00:00"
When buildTier2Sig(repo) computes signatures for all three snapshots
Then snapshot 1 and snapshot 2 produce the exact same signature string, while snapshot 3 produces a distinct signature string

Scenario: [TEET-FR-02] [Tier C - Integration] Dashboard renders safe placeholder dashes and escapes untrusted strings when started_at is null or unparseable
Given an epic entry in tasks_dashboard.html with started_at null (or unparseable "<img src=x onerror=alert(1)>") and ended_at null
When renderExecutionEpics(repo) renders the epic card
Then the timing span renders "Start: —", "End: —", and "⏱ —" with zero "NaN" or "Invalid Date" substrings, omits "[data-epic-live-duration]", and escapes all HTML special characters
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_teet_dashboard_timing_ui.py::test_teet_hp_02_dashboard_renders_start_end_running_and_live_duration_right_of_pic` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_teet_dashboard_timing_ui.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rsdh_tasks_dashboard_ui.py tests/test_ltsp_dashboard_ui.py tests/test_tasks_ui_epic_execution_tabs.py tests/test_fpg_dashboard_sync.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py tests/test_teet_dashboard_timing_ui.py && ruff format --check tests/test_teet_dashboard_timing_ui.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py tests/test_teet_dashboard_timing_ui.py --ignore-missing-imports --follow-imports=silent && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_teet_dashboard_timing_ui.py --junitxml=build/test-results/teet_task_02.xml` | exit 0; results build/test-results/teet_task_02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/check-tasks/resources/dashboard/tasks_dashboard.html` `L5191-L5295`, `L5480-L5492`, `L6197-L6240`, `L8270-L8310`)**:
  - Row 1 title group at `L5481-L5484` currently renders:
    `<div style="font-size: 15px; font-weight: 700; color: #f8fafc; display: flex; align-items: center; gap: 8px;">`
    with `⚡ Epic: ...` followed by `👤 PIC: ...`. Add `flex-wrap: wrap;` to that `div` and append `${renderEpicTimingInlineHtml(slug, epicTiming)}` immediately after the PIC `<span>`.
  - `updateEpicExecutionState` (`L5191-L5295`) performs optimistic updates on `targetEp` and rolls back `prevState`, `prevReason`, `prevActionReq` in both non-ok HTTP responses (`L5264-L5278`) and `.catch()` (`L5280-L5294`). Save `prevEndedAt = targetEp ? (targetEp.ended_at ?? null) : null` and `prevExecUpdatedAt = targetEp ? (targetEp.execution_state_updated_at || '') : ''` (and matching `repo.active_epic_timing` if `slugsMatch(repo?.active_epic, epicSlug)`), set `const nowIso = new Date().toISOString(); targetEp.ended_at = targetState === 'doing' ? null : nowIso; targetEp.execution_state_updated_at = targetState === 'doing' ? '' : nowIso;` optimistically, and restore `prevEndedAt` / `prevExecUpdatedAt` in both rollback branches before re-rendering Tier 2!
- **New contract**:
  - `parseEpicIsoMs(isoStr)`: returns finite epoch ms ONLY when `typeof isoStr === 'string'` and `/^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}/.test(isoStr.trim())` and `Number.isFinite(Date.parse(isoStr))`; otherwise `NaN` (rejecting strings like `"<img src=x onerror=alert(1)>"` or `"123"` cleanly).
  - `formatEpicShortLocalTime(isoStr)`: uses `new Date(ms)` getters (`getHours`, `getMinutes`, `getDate`, `getMonth() + 1` zero-padded to 2 digits) -> `"HH:mm DD/MM"`, or `"—"` when `Number.isNaN(ms)`.
  - `formatEpicFullLocalTime(isoStr)`: uses `new Date(ms)` local getters -> `"YYYY-MM-DD HH:mm:ss"`, or `"—"` when `Number.isNaN(ms)`.
  - `formatEpicDurationSeconds(totalSeconds)`: if `totalSeconds === null || totalSeconds === undefined || Number.isNaN(Number(totalSeconds))`, return `"—"`; let `sec = Math.max(0, Math.floor(Number(totalSeconds)))`; if `sec < 60` return `"<1m"`; if `sec < 3600` return `${Math.floor(sec / 60)}m`; if `sec < 86400` { `h = Math.floor(sec / 3600)`, `m = Math.floor((sec % 3600) / 60)`, return `m > 0 ? "${h}h ${m}m" : "${h}h"`; } else { `d = Math.floor(sec / 86400)`, `h = Math.floor((sec % 86400) / 3600)`, `m = Math.floor((sec % 3600) / 60)`, parts = [`${d}d`]; if `h > 0` parts.push(`${h}h`); if `m > 0` parts.push(`${m}m`); return parts.join(' '); }.
  - `resolveEpicTimingMeta(repo, slug, epicMeta, epicExecState, nowMs = Date.now())`: reads source object `src = (epicMeta && (epicMeta.started_at !== undefined || epicMeta.ended_at !== undefined)) ? epicMeta : (slugsMatch(repo?.active_epic, slug) ? repo?.active_epic_timing : null)`. Let `startMs = parseEpicIsoMs(src?.started_at)`. If `Number.isNaN(startMs)`, return `{ hasValidStart: false, startedAt: null, endedAt: null, isRunning: false, durationText: '—', startShort: '—', endShort: '—', tooltip: 'Start: — • End: —' }`. Let `isDoneStatus = String(epicMeta?.status || '').toLowerCase() === 'done'`. Let `isRunning = (epicExecState === 'doing' && !isDoneStatus && !src?.ended_at)`. If `isRunning`, compute live elapsed `sec = Math.max(0, Math.floor((nowMs - startMs) / 1000))` (falling back to `src?.duration_seconds` if needed, though `(nowMs - startMs) / 1000` matches client live clock seamlessly!), `endShort = 'Running'`, `tooltip = "Start: " + formatEpicFullLocalTime(src.started_at) + " • End: Running"`. Otherwise, let `endMs = parseEpicIsoMs(src?.ended_at)`; if `!Number.isNaN(endMs)`, clamp `clampedEndMs = Math.max(startMs, endMs)`, `sec = Math.floor((clampedEndMs - startMs) / 1000)`, `endIso = new Date(clampedEndMs).toISOString()`, `endShort = formatEpicShortLocalTime(endIso)`, `tooltip = "Start: " + formatEpicFullLocalTime(src.started_at) + " • End: " + formatEpicFullLocalTime(endIso)`; else fallback `endShort = '—'`, `sec = src?.duration_seconds ?? null`.
  - `updateLiveEpicDurations(nowMs = Date.now())`: iterates `document.querySelectorAll('[data-epic-live-duration]')`, parses `el.getAttribute('data-epic-live-duration')` via `parseEpicIsoMs`, and when valid sets `el.textContent = formatEpicDurationSeconds(Math.max(0, Math.floor((nowMs - startMs) / 1000)))`. Also invoke `updateLiveEpicDurations()` inside `fetchTasks()` after `renderRepoDetailView(activeFocusTab)` so even 5s polls where `buildTier2Sig` is unchanged keep displayed minute boundaries fresh, in addition to `setInterval(updateLiveEpicDurations, 60000)` in `initDashboard()`.
  - In `tests/test_teet_dashboard_timing_ui.py`, pass `TZ="Asia/Ho_Chi_Minh"` in the subprocess environment when invoking Node.js (`_run_node_script` pattern from `tests/test_rsdh_tasks_dashboard_ui.py`) so `TEET-HP-02` local-time assertions (`14:23 03/12`, `2026-12-03 14:23:40`) are 100% deterministic across any host timezone!

## Definition of Done

- [ ] `tasks_dashboard.html` renders `[data-epic-timing]` inline right of the `PIC` badge on Row 1 with `Start`, `End` (`Running` or frozen local time), `Duration`, full local tooltip, XSS escaping, and safe `—` fallbacks (V2, V5)
- [ ] `updateEpicExecutionState`, `buildTier2Sig`, and `initDashboard` (`setInterval(updateLiveEpicDurations, 60000)`) preserve Tier 2 signature stability while freezing/restoring `ended_at` optimistically (V2, V5)
- [ ] All 5 assigned scenarios (`TEET-HP-02`, `TEET-EC-03`, `TEET-ST-02`, `TEET-AR-02`, `TEET-FR-02`) pass in `tests/test_teet_dashboard_timing_ui.py` with JUnit XML written to `build/test-results/teet_task_02.xml` (V2, V5)
- [ ] Existing dashboard UI regression suites pass without regressions (V3)
- [ ] `ruff check`, `ruff format --check`, `mypy`, and `scripts/verify.sh --static-only --quiet` pass with exit 0 (V4)

## Dependencies & Blockers

- None (Wave 1 root task, parallel with Task 01).

## References & Rollback

- Reference HLD: [tasks_epic_execution_timing.md](tasks_epic_execution_timing.md)
- Rollback: Revert changes to `skills/check-tasks/resources/dashboard/tasks_dashboard.html` and delete `tests/test_teet_dashboard_timing_ui.py`.
