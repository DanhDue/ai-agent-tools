# BDD Scenarios: Tasks Dashboard Parallel Telemetry, Side-Worktree Reviews, SDD Plans, and Timing

## Table of Contents

- [Happy Path (HP)](#happy-path-hp)
- [Edge Cases (EC)](#edge-cases-ec)
- [State Transitions (ST)](#state-transitions-st)
- [Access and Architecture Rules (AR)](#access-and-architecture-rules-ar)
- [Failure and Recovery (FR)](#failure-and-recovery-fr)

## Happy Path (HP)

### [TDPT-HP-01] Parallel QualityRunCoordinator Mirroring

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
```

### [TDPT-HP-02] Scheduled Profile in Heartbeat Estimator

```gherkin
Scenario: [TDPT-HP-02] [Tier C - Integration] Heartbeat estimator accepts scheduled profile matching release baseline and all canonical registry profiles
  Given scripts/estimate_heartbeat.py and the 4 canonical quality_check profiles ("pr", "epic", "scheduled", "release")
  When estimate_heartbeat.py is invoked with "--quality-profile scheduled --json"
  Then the command exits with code 0
  And the JSON payload reports "quality_profile" == "scheduled" and "estimated_sec" == 250 (base 5s + scheduled 245s) matching "--quality-profile release --json"
  And invoking estimate_heartbeat.py for every profile in ("pr", "epic", "scheduled", "release") exits with code 0
  And "verify_polyglot_registry.py --help" mentions "scheduled" in the "--profile" help text
```

### [TDPT-HP-03] Side-Worktree Review Discovery and Latest Verdicted Round

```gherkin
Scenario: [TDPT-HP-03] [Tier C - Integration] Side-worktree review files are discovered and parse_review_results defaults to the latest verdicted round
  Given a git repository with a detached side worktree ".worktrees/beta_epic_review_side" holding ".devtool/epic/beta_epic/principal_review.md"
  And the side-worktree "principal_review.md" contains "## Round 1" with verdict "🔴 REVISE" and "## Round 2" with verdict "🟢 LGTM"
  And the main checkout does not yet contain "principal_review.md"
  When tasks_server.parse_review_results(repo, active_epic="beta_epic", kind="principal") is called without target_round
  Then result["present"] is True
  And result["round"] == 2
  And result["available_rounds"] == [1, 2]
  And "LGTM" is in result["verdict"]
  And check_tasks.build_epic_pipeline_telemetry locates the same side-worktree review file
```

### [TDPT-HP-04] 100%-Complete SDD Standalone Plans and Legacy .en Lookup

```gherkin
Scenario: [TDPT-HP-04] [Tier C - Integration] 100%-complete standalone SDD plans including legacy .en progress directories are classified as done
  Given a repository with standalone plan "docs/superpowers/plans/2026-10-02-voca-catalog.md" (2 tasks) and ".superpowers/sdd/2026-10-02-voca-catalog/progress.md" marking both tasks complete
  And a legacy standalone plan "docs/superpowers/plans/2026-10-05-legacy-flow.en.md" (2 tasks) with ".superpowers/sdd/2026-10-05-legacy-flow.en/progress.md" marking both tasks complete
  And neither plan has an entry in ".devtool/PROJECT_LEDGER.md"
  When check_tasks.harvest_epics_overview(repo) and check_tasks.extract_task_progress(repo, None) run
  Then both "voca-catalog" and "legacy-flow" have status == "done" in epics_summary.epics
  And neither plan contributes any active tasks to task_progress.tasks
  And their completed tasks appear in task_progress.completed_tasks
```

### [TDPT-HP-05] Stage 1 Spec Harvesting and Relocated Spec Git-Add Inception

```gherkin
Scenario: [TDPT-HP-05] [Tier C - Integration] Stage 1 spec-only epic is harvested and relocated spec retains original git-add author timestamp after rebase
  Given a git repository with an active Stage 1 spec "docs/superpowers/specs/2026-12-10-gamma-epic-design.md" plus ".devtool/state/gamma_epic.md" committed with author date "2026-12-10T08:00:00+00:00"
  And an orphan historical spec "docs/superpowers/specs/2026-09-16-orphan-spec-design.md" with no Stage 1+ event, heartbeat, or state file
  And a second epic "delta_epic" whose design spec was initially committed with author date "2026-12-01T09:30:00+00:00" and committer date "2026-12-15T14:00:00+00:00" (simulating Stage 4 rebase) and moved into ".devtool/epic/delta_epic/2026-12-01-delta-epic-design.md"
  When check_tasks.harvest_epics_overview(repo) and check_tasks.compute_epic_timing run
  Then "gamma_epic" appears in epics_summary.epics with source_kind == "spec", status == "in_progress", and started_at == "2026-12-10T08:00:00+00:00"
  And "orphan-spec" appears with source_kind == "spec" and status == "unstarted"
  And "delta_epic" resolves started_at == "2026-12-01T09:30:00+00:00" via git log --follow --diff-filter=A --format=%aI
```

### [TDPT-HP-06] Headless Chrome CDP Dashboard Telemetry and Timing Rendering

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
```

## Edge Cases (EC)

### [TDPT-EC-01] Unverdicted Round 1 Skip, Stale Worktree Copy, and Cache Invalidation

```gherkin
Scenario: [TDPT-EC-01] [Tier C - Integration] Unverdicted Round 1 is skipped, stale checked-out worktree copies do not shadow higher rounds, and side-worktree writes invalidate the parse cache
  Given a repository with ".devtool/epic/ec_rev/principal_review.md" containing "## Round 1" with no verdict line and "## Round 2" with "- **Overall Verdict**: 🟢 LGTM"
  And a freshly created unrelated worktree holding a stale tracked Round 1 copy with a newer filesystem mtime
  And a second epic "ec_empty" with "## Round 1" and "## Round 2" both having no verdict line
  When tasks_server.parse_review_results runs without target_round on both epics
  Then "ec_rev" returns round == 2 and verdict containing "LGTM" despite the unrelated worktree's newer mtime
  And "ec_empty" returns round == 2 and verdict == "UNKNOWN"
  And passing target_round=1 on "ec_rev" still returns round == 1 explicitly
  And after priming the cache from root while a clean non-slug-matching detached worktree already exists, writing a new Round 3 verdict in-place inside that pre-existing detached worktree is returned on the very next parse_review_results call
```

### [TDPT-EC-02] Checkbox-Only Standalone Plan Completion

```gherkin
Scenario: [TDPT-EC-02] [Tier C - Integration] Checkbox-only standalone plan is marked done only when 100% checked with no active worktree
  Given a standalone plan "docs/superpowers/plans/2026-11-28-checked-plan.md" with 2 tasks where every checkbox is "- [x]" and no SDD progress.md or active worktree exists
  And a second standalone plan "docs/superpowers/plans/2026-11-28-partial-plan.md" with 1 "- [x]" checkbox and 1 "- [ ]" checkbox
  When check_tasks.harvest_epics_overview(repo) runs
  Then "checked-plan" has status == "done"
  And "partial-plan" has status == "unstarted"
```

### [TDPT-EC-03] Stage 0 Placeholder Exclusion

```gherkin
Scenario: [TDPT-EC-03] [Tier C - Integration] Stage 0 handoff placeholder events are excluded from compute_epic_timing start_candidates
  Given a repository with ".devtool/logs/events_staged_epic.jsonl" containing a Stage 0 event at "2026-12-01T06:00:00Z" ("Stage 0: Ready for Stage 1") and a Stage 1 event at "2026-12-02T10:00:00Z" ("Stage 1: Brainstorming design spec")
  And a second epic "stage0_only" whose heartbeat and events contain only "Stage 0: Ready for Stage 1" with no Stage 1+ events or spec files
  When check_tasks.compute_epic_timing runs for both epics
  Then "staged_epic" resolves started_at == "2026-12-02T10:00:00+00:00"
  And "stage0_only" resolves started_at == None
```

## State Transitions (ST)

### [TDPT-ST-01] Multi-Threaded Capability Telemetry Transitions

```gherkin
Scenario: [TDPT-ST-01] [Tier C - Integration] Multi-threaded capability lifecycle transitions and out-of-order writes keep parallel telemetry counters monotonic through finalize
  Given a _QualityRunCoordinator with 4 planned steps
  When 2 steps start concurrently, 1 completes as passed (cached=False), 1 completes as passed (cached=True), 1 completes as failed, and an older snapshot_seq write arrives after a newer snapshot_seq write before finalize("failed") is called
  Then the stale lower snapshot_seq write is ignored without regressing completed_checks or resurrecting finished checks into running_checks
  And after finalize("failed") running_checks is empty, completed_checks == 4, cached_checks == 1, failed_checks == 2, and status == "failed"
```

## Access and Architecture Rules (AR)

### [TDPT-AR-01] Archive Skip, Mirror Exclusion, and Process-Level Git-Add Cache

```gherkin
Scenario: [TDPT-AR-01] [Tier C - Integration] Done epic timing preserves TEET-AR-01 archive skip, excludes .vi.md mirrors, and memoizes git-add lookups across scans
  Given a repository with a "done" epic having ".devtool/archive/events_done_epic_20261101.jsonl", a ".vi.md" mirror in "docs/superpowers/specs/", and a committed English spec
  When check_tasks.scan_repo(repo) executes twice sequentially with spies on _read_stream_events and subprocess.run
  Then _read_stream_events is never called on ".devtool/archive/events_done_epic_20261101.jsonl"
  And no ".vi.md" file is harvested as a Stage 1 epic
  And the second scan_repo call makes zero git log subprocess calls due to process-level (repo, rel_path, blob_sha) memoization
```

## Failure and Recovery (FR)

### [TDPT-FR-01] Legacy Quality Payload and Null Timing Graceful Degradation

```gherkin
Scenario: [TDPT-FR-01] [Tier C - Integration] Dashboard degrades cleanly on legacy quality_active payloads and null epic timing without NaN or console errors
  Given tasks_dashboard.html evaluating a legacy quality_active payload with only step_index=1, step_total=3, provider="python-quality", capability="lint", and no running_checks or total_checks fields
  And an epic metadata object with started_at=null, ended_at=null and no active_epic_timing fallback
  When renderLiveTelemetryBanner and resolveEpicTimingMeta run
  Then the progress bar width renders as "33%" without "NaN" or thrown exceptions
  And resolveEpicTimingMeta returns hasValidStart=false and durationText="—"
```
