# Tasks UI Epic Execution Timing (Start, End, Duration) — Adversarial BDD Scenarios

- **Epic**: `tasks_epic_execution_timing`
- **Prefix**: `TEET`
- **Dimensions**: Happy Path (`HP`), Edge Cases (`EC`), State Transitions (`ST`), Architecture and Isolation (`AR`), Fault Resilience (`FR`)

## Table of Contents

- [Dimension 1 Happy Path Scenarios](#dimension-1-happy-path-scenarios)
- [Dimension 2 Edge Cases and Boundary Conditions](#dimension-2-edge-cases-and-boundary-conditions)
- [Dimension 3 State Transitions and Idempotency](#dimension-3-state-transitions-and-idempotency)
- [Dimension 4 Architecture Isolation and Zero-Bloat Boundaries](#dimension-4-architecture-isolation-and-zero-bloat-boundaries)
- [Dimension 5 Fault Resilience and Fail-Closed Contract Guards](#dimension-5-fault-resilience-and-fail-closed-contract-guards)

## Dimension 1 Happy Path Scenarios

```gherkin
Scenario: [TEET-HP-01] [Tier C - Integration] Harvester resolves earliest UTC lifecycle started_at and live doing duration across stream, Gate Ledger, and Spec files
Given a Git repository containing epic "alpha_epic" in status "in_progress" and execution_state "doing" with a Gate 1 ledger timestamp "2026-12-03T07:31:26+00:00", an earlier JSONL stream event with non-empty message and timestamp "2026-12-03T07:23:40Z", and a design spec file modified at "2026-12-03T08:00:00+00:00"
When check_tasks.scan_repo(repo_path, now_utc=datetime(2026, 12, 3, 9, 23, 40, tzinfo=timezone.utc)) harvests the repository
Then the matching entry in epics_summary.epics has started_at equal to "2026-12-03T07:23:40+00:00", ended_at equal to None, and duration_seconds equal to 7200
And repo_meta.active_epic_timing for active epic "alpha_epic" has started_at equal to "2026-12-03T07:23:40+00:00" and ended_at equal to None

Scenario: [TEET-HP-02] [Tier C - Integration] Dashboard renders Start, End Running, and live Duration inline to the right of PIC on Doing epic cards
Given a repository payload in tasks_dashboard.html with Doing epic "alpha_epic" assigned to PIC "danhdue", started_at "2026-12-03T07:23:40+00:00", ended_at null, and duration_seconds 54840
When renderExecutionEpics(repo) renders the Doing tab in a deterministic timezone environment ("Asia/Ho_Chi_Minh", UTC+7) at wall-clock epoch "2026-12-03T22:37:40Z"
Then the ".epic-execution-item" card for "alpha_epic" contains a "[data-epic-timing='alpha_epic']" span placed immediately after the "@danhdue" PIC badge inside Row 1
And the timing span text contains "Start: 14:23 03/12", "End: Running", and "15h 14m", carries a "[data-epic-live-duration='2026-12-03T07:23:40+00:00']" element, and exposes local tooltip text containing "Start: 2026-12-03 14:23:40" and "End: Running"

Scenario: [TEET-HP-03] [Tier C - Integration] End-to-end TasksServer and Headless Chrome render inline timing right of PIC with zero console errors
Given a temporary workspace served by TasksServer with active Doing epic "handoff_epic" (PIC "danhdue", Gate 1 timestamp "2026-12-03T07:23:40+00:00") and pre-handoff Doing epic "stage1_epic" (having ".devtool/epic/stage1_epic/stage1_epic.md" so both appear in epics_summary.epics while active_epic_timing reflects "handoff_epic")
When Headless Chrome navigates to TasksServer at viewport 1440x900 and renders "#tier2-execution-epics-wrapper-ai-agent-tools"
Then zero uncaught page errors or console errors are emitted, GET "/api/tasks" includes started_at and duration_seconds on both epics in epics_summary.epics plus active_epic_timing, and getBoundingClientRect() confirms "[data-epic-timing='handoff_epic']" renders on Row 1 to the right of the PIC badge without overlapping the right-aligned stage badge
```

## Dimension 2 Edge Cases and Boundary Conditions

```gherkin
Scenario: [TEET-EC-01] [Tier C - Integration] Harvester resolves active_epic_timing for a Stage 1 Gate-1-only epic before .devtool/epic/<slug> exists
Given a Git repository whose active_epic is "stage1_only_epic" recorded via Gate 1 in gate_ledger.jsonl at "2026-12-03T10:00:00+00:00" and pending_decision.json, with no ".devtool/epic/stage1_only_epic" directory on disk
When check_tasks.scan_repo(repo_path, now_utc=datetime(2026, 12, 3, 10, 45, 0, tzinfo=timezone.utc)) harvests the repository
Then repo_meta.active_epic equals "stage1_only_epic" and repo_meta.active_epic_timing equals {"started_at": "2026-12-03T10:00:00+00:00", "ended_at": None, "duration_seconds": 2700}

Scenario: [TEET-EC-02] [Tier C - Integration] Harvester clamps negative clock skew to 0 seconds when ended_at precedes started_at
Given a Git repository containing paused epic "skew_epic" with Gate 1 started_at "2026-12-03T12:00:00+00:00" and epic_execution_state.json state "pending" with updated_at "2026-12-03T11:55:00+00:00"
When check_tasks.scan_repo(repo_path) harvests the repository
Then the matching epic entry has started_at "2026-12-03T12:00:00+00:00", ended_at clamped to "2026-12-03T12:00:00+00:00", and duration_seconds equal to 0

Scenario: [TEET-EC-03] [Tier C - Integration] Duration formatter handles sub-minute, minute, multi-hour, multi-day, and negative spans deterministically
Given duration spans of -15, 0, 59, 60, 2520, 54000, 54840, and 184320 seconds in tasks_dashboard.html
When formatEpicDurationSeconds(seconds) formats each span
Then the returned strings equal "<1m", "<1m", "<1m", "1m", "42m", "15h", "15h 14m", and "2d 3h 12m" respectively
```

## Dimension 3 State Transitions and Idempotency

```gherkin
Scenario: [TEET-ST-01] [Tier C - Integration] Pausing, cancelling, resuming, and completing an epic transition ended_at and duration_seconds deterministically
Given epic "lifecycle_epic" starting at "2026-12-03T08:00:00+00:00" in Doing state
When epic_execution_state transitions to "pending" at "2026-12-03T09:30:00+00:00", back to "doing" evaluated at "2026-12-03T10:00:00+00:00", and later reaches status "done" by setting HLD Status to "Done" and recording Gate 5 at "2026-12-03T11:15:00+00:00"
Then in "pending" ended_at equals "2026-12-03T09:30:00+00:00" and duration_seconds equals 5400, upon resume to "doing" ended_at equals None and duration_seconds equals 7200, and in "done" ended_at equals "2026-12-03T11:15:00+00:00" and duration_seconds equals 11700

Scenario: [TEET-ST-02] [Tier C - Integration] Optimistic Pending, Cancel, and Resume transitions freeze and unfreeze End time immediately and roll back on server error
Given a rendered Doing epic "alpha_epic" in tasks_dashboard.html with started_at "2026-12-03T07:00:00+00:00" and ended_at null
When updateEpicExecutionState("ai-agent-tools", "alpha_epic", "pending", "Wait for API") runs optimistically before fetch resolves, and a second call fails with HTTP 500
Then the optimistic Pending render sets targetEp.ended_at to a non-null ISO timestamp, replaces "End: Running" with a formatted local timestamp, and omits "[data-epic-live-duration]", while the failed HTTP 500 transition restores targetEp.execution_state and targetEp.ended_at to their prior values

Scenario: [TEET-ST-03] [Tier C - Integration] Headless Chrome 1-minute live duration ticker updates Doing durations in place without mutating Tier 2 DOM signature
Given Headless Chrome rendering Doing epic "handoff_epic" with "[data-epic-live-duration]" and wrapper signature "dataset.sig"
When page Date.now is advanced by 120000 milliseconds via CDP Runtime.evaluate, a 5-second fetchTasks() poll runs with incremented duration_seconds and unchanged started_at and ended_at, and updateLiveEpicDurations() fires (registered on a 60000ms setInterval in initDashboard)
Then the displayed duration text advances by 2 minutes in place while "#tier2-execution-epics-wrapper-ai-agent-tools" preserves the exact same "dataset.sig" string without rebuilding innerHTML
```

## Dimension 4 Architecture Isolation and Zero-Bloat Boundaries

```gherkin
Scenario: [TEET-AR-01] [Tier C - Integration] Harvester excludes naive local activity log timestamps and avoids reading archived JSONL streams for historical done epics
Given epic "tz_epic" with UTC Gate 1 timestamp "2026-12-03T07:30:00+00:00" and a naive local entry "[2026-12-03 05:00:00] local note" in ".devtool/logs/activity_tz_epic.log", alongside a completed epic "old_done_epic" in PROJECT_LEDGER.md with an archived ".devtool/archive/events_old_done_epic_20261101_1200.jsonl"
When check_tasks.scan_repo(repo_path) harvests the repository
Then "tz_epic" resolves started_at to "2026-12-03T07:30:00+00:00" (ignoring the naive activity log line) and harvesting "old_done_epic" completes without calling _read_stream_events on "events_old_done_epic_20261101_1200.jsonl"

Scenario: [TEET-AR-02] [Tier C - Integration] buildTier2Sig includes started_at and ended_at boundaries while excluding volatile duration_seconds
Given two repository snapshots in tasks_dashboard.html identical in all fields except epic duration_seconds (3600 vs 3605), and a third snapshot where ended_at changes from null to "2026-12-03T09:00:00+00:00"
When buildTier2Sig(repo) computes signatures for all three snapshots
Then snapshot 1 and snapshot 2 produce the exact same signature string, while snapshot 3 produces a distinct signature string
```

## Dimension 5 Fault Resilience and Fail-Closed Contract Guards

```gherkin
Scenario: [TEET-FR-01] [Tier C - Integration] Harvester tolerates corrupt stream lines and malformed timestamps without raising exceptions
Given an epic whose events JSONL file contains truncated JSON lines and an invalid timestamp "not-a-timestamp" alongside a valid Spec file on disk
When check_tasks.scan_repo(repo_path) harvests the repository
Then scan_repo() completes without raising an exception and resolves started_at from the valid Spec file timestamp

Scenario: [TEET-FR-02] [Tier C - Integration] Dashboard renders safe placeholder dashes and escapes untrusted strings when started_at is null or unparseable
Given an epic entry in tasks_dashboard.html with started_at null (or unparseable "<img src=x onerror=alert(1)>") and ended_at null
When renderExecutionEpics(repo) renders the epic card
Then the timing span renders "Start: —", "End: —", and "⏱ —" with zero "NaN" or "Invalid Date" substrings, omits "[data-epic-live-duration]", and escapes all HTML special characters
```
