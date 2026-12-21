---
id: "task_04_stage1_epic_timing_anchoring"
status: "done"
priority: "high"
assignee: null
epic: "tasks_dashboard_parallel_telemetry_and_timing"
dueDate: null
created: "2026-12-21T13:30:00+07:00"
modified: "2026-12-21T08:24:58Z"
completedAt: "2026-12-21T08:24:58Z"
labels: ["architecture", "telemetry"]
order: "a4"
review_tier: "full"
---

# Task 4: Stage 1 Epic Start-Time Anchoring, `Stage 0` Exclusion, and Bounded Git-Add Fallback

Epic: [tasks_dashboard_parallel_telemetry_and_timing](../../epic/tasks_dashboard_parallel_telemetry_and_timing/tasks_dashboard_parallel_telemetry_and_timing.md)

## Requirement Analysis

Close observation `#2340` (backend + doc note, `LCD-3`):

1. Extend `harvest_epics_overview` in `skills/check-tasks/resources/scripts/check_tasks.py` to discover Stage 1 spec-only epics under `docs/superpowers/specs/*-design.md` (excluding `*.vi.md` and dotfiles) and non-Stage-0 `.devtool/state/<slug>.md` epics, marking spec-only entries `in_progress` only when a Stage 1+ event, heartbeat, or `.devtool/state/<slug>.md` exists (otherwise `unstarted`), deduplicating against already-discovered epics/plans and attaching `started_at`.
2. Update `compute_epic_timing` to exclude `Stage 0` (`^\s*Stage\s*0\b` / `^\s*Ready\s+for\s+Stage\s*1\b`) placeholder events and heartbeats from `start_candidates`, and include Stage 1+ events from active non-archived `.devtool/logs/events_<slug>.jsonl` while keeping `.devtool/archive/events_*.jsonl` unread for `done` epics (`TEET-AR-01`).
3. Extend `_collect_epic_timing_file_candidates` with a process-level memoized `git log --follow --diff-filter=A --format=%aI` lookup keyed by `(repo, rel_path, blob_sha)` (`<= 2` spec files per epic, `2.0s` subprocess timeout, skipped when an earlier Gate Ledger timestamp already exists) so specs relocated into `.devtool/epic/<slug>/` preserve their original Stage 1 author inception timestamp even after Stage 4 rebases (`LCD-3`).
4. Add a 1-line Stage 1 inception state-stamp instruction to `skills/dev-brainstorming/SKILL.md` (Checklist step 1).

## Files

Allowed files:
- `skills/check-tasks/resources/scripts/check_tasks.py`
- `skills/dev-brainstorming/SKILL.md`
- `tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py` (new)

Read-only context:
- `.devtool/epic/tasks_dashboard_parallel_telemetry_and_timing/tasks_dashboard_parallel_telemetry_and_timing.md`
- `.devtool/epic/tasks_dashboard_parallel_telemetry_and_timing/bdd_scenarios.md`
- `tests/test_teet_harvester_timing.py`

## Design Rationale & Applicable Skills

- Applicable skills: `d3nexus:python-quality-check`, `d3nexus:test-driven-development`, `d3nexus:verification-before-completion`.
- Preserves `TEET-AR-01` (zero reads of `.devtool/archive/events_*.jsonl` for historical `done` epics) while solving relocated-spec `mtime` resets via cached `git log --follow --diff-filter=A` (`LCD-3`).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/check-tasks/resources/scripts/check_tasks.py`: `harvest_epics_overview` (`L1937-L2220`), `_collect_epic_timing_file_candidates` (`L4973-L5031`), `compute_epic_timing` (`L5034-L5155`)
  - `skills/dev-brainstorming/SKILL.md`: Checklist step 1 (`L25-L38`)
- **Downstream Callers**: `tests/test_teet_harvester_timing.py`, `tests/test_check_tasks_harvester.py`, `tests/test_ltsp_harvester_pipeline.py`
- **Cross-Platform Bridges**: None
- **Target Coverage Threshold**: >= 85% on modified functions

### BDD SCENARIOS

Covers: TDPT-HP-05, TDPT-EC-03, TDPT-AR-01


```gherkin
Scenario: [TDPT-HP-05] [Tier C - Integration] Stage 1 spec-only epic is harvested and relocated spec retains original git-add author timestamp after rebase
  Given a git repository with an active Stage 1 spec "docs/superpowers/specs/2026-12-10-gamma-epic-design.md" plus ".devtool/state/gamma_epic.md" committed with author date "2026-12-10T08:00:00+00:00"
  And an orphan historical spec "docs/superpowers/specs/2026-09-16-orphan-spec-design.md" with no Stage 1+ event, heartbeat, or state file
  And a second epic "delta_epic" whose design spec was initially committed with author date "2026-12-01T09:30:00+00:00" and committer date "2026-12-15T14:00:00+00:00" (simulating Stage 4 rebase) and moved into ".devtool/epic/delta_epic/2026-12-01-delta-epic-design.md"
  When check_tasks.harvest_epics_overview(repo) and check_tasks.compute_epic_timing run
  Then "gamma_epic" appears in epics_summary.epics with source_kind == "spec", status == "in_progress", and started_at == "2026-12-10T08:00:00+00:00"
  And "orphan-spec" appears with source_kind == "spec" and status == "unstarted"
  And "delta_epic" resolves started_at == "2026-12-01T09:30:00+00:00" via git log --follow --diff-filter=A --format=%aI

Scenario: [TDPT-EC-03] [Tier C - Integration] Stage 0 handoff placeholder events are excluded from compute_epic_timing start_candidates
  Given a repository with ".devtool/logs/events_staged_epic.jsonl" containing a Stage 0 event at "2026-12-01T06:00:00Z" ("Stage 0: Ready for Stage 1") and a Stage 1 event at "2026-12-02T10:00:00Z" ("Stage 1: Brainstorming design spec")
  And a second epic "stage0_only" whose heartbeat and events contain only "Stage 0: Ready for Stage 1" with no Stage 1+ events or spec files
  When check_tasks.compute_epic_timing runs for both epics
  Then "staged_epic" resolves started_at == "2026-12-02T10:00:00+00:00"
  And "stage0_only" resolves started_at == None

Scenario: [TDPT-AR-01] [Tier C - Integration] Done epic timing preserves TEET-AR-01 archive skip, excludes .vi.md mirrors, and memoizes git-add lookups across scans
  Given a repository with a "done" epic having ".devtool/archive/events_done_epic_20261101.jsonl", a ".vi.md" mirror in "docs/superpowers/specs/", and a committed English spec
  When check_tasks.scan_repo(repo) executes twice sequentially with spies on _read_stream_events and subprocess.run
  Then _read_stream_events is never called on ".devtool/archive/events_done_epic_20261101.jsonl"
  And no ".vi.md" file is harvested as a Stage 1 epic
  And the second scan_repo call makes zero git log subprocess calls due to process-level (repo, rel_path, blob_sha) memoization
```

#### Scenario: [TDPT-HP-05] [Tier C - Integration] Stage 1 spec-only epic is harvested and relocated spec retains original git-add author timestamp after rebase

```gherkin
Given a git repository with an active Stage 1 spec "docs/superpowers/specs/2026-12-10-gamma-epic-design.md" plus ".devtool/state/gamma_epic.md" committed with author date "2026-12-10T08:00:00+00:00"
And an orphan historical spec "docs/superpowers/specs/2026-09-16-orphan-spec-design.md" with no Stage 1+ event, heartbeat, or state file
And a second epic "delta_epic" whose design spec was initially committed with author date "2026-12-01T09:30:00+00:00" and committer date "2026-12-15T14:00:00+00:00" (simulating Stage 4 rebase) and moved into ".devtool/epic/delta_epic/2026-12-01-delta-epic-design.md"
When check_tasks.harvest_epics_overview(repo) and check_tasks.compute_epic_timing run
Then "gamma_epic" appears in epics_summary.epics with source_kind == "spec", status == "in_progress", and started_at == "2026-12-10T08:00:00+00:00"
And "orphan-spec" appears with source_kind == "spec" and status == "unstarted"
And "delta_epic" resolves started_at == "2026-12-01T09:30:00+00:00" via git log --follow --diff-filter=A --format=%aI
```

#### Scenario: [TDPT-EC-03] [Tier C - Integration] Stage 0 handoff placeholder events are excluded from compute_epic_timing start_candidates

```gherkin
Given a repository with ".devtool/logs/events_staged_epic.jsonl" containing a Stage 0 event at "2026-12-01T06:00:00Z" ("Stage 0: Ready for Stage 1") and a Stage 1 event at "2026-12-02T10:00:00Z" ("Stage 1: Brainstorming design spec")
And a second epic "stage0_only" whose heartbeat and events contain only "Stage 0: Ready for Stage 1" with no Stage 1+ events or spec files
When check_tasks.compute_epic_timing runs for both epics
Then "staged_epic" resolves started_at == "2026-12-02T10:00:00+00:00"
And "stage0_only" resolves started_at == None
```

#### Scenario: [TDPT-AR-01] [Tier C - Integration] Done epic timing preserves TEET-AR-01 archive skip, excludes .vi.md mirrors, and memoizes git-add lookups across scans

```gherkin
Given a repository with a "done" epic having ".devtool/archive/events_done_epic_20261101.jsonl", a ".vi.md" mirror in "docs/superpowers/specs/", and a committed English spec
When check_tasks.scan_repo(repo) executes twice sequentially with spies on _read_stream_events and subprocess.run
Then _read_stream_events is never called on ".devtool/archive/events_done_epic_20261101.jsonl"
And no ".vi.md" file is harvested as a Stage 1 epic
And the second scan_repo call makes zero git log subprocess calls due to process-level (repo, rel_path, blob_sha) memoization
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `pytest -q --tb=short tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py::test_tdpt_hp_05_stage1_spec_harvest_and_git_add_inception` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `pytest -q --tb=short tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short tests/test_teet_harvester_timing.py tests/test_check_tasks_harvester.py tests/test_ltsp_harvester_pipeline.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff format --check skills/check-tasks/resources/scripts/check_tasks.py tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py && ruff check skills/check-tasks/resources/scripts/check_tasks.py tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py && mypy skills/check-tasks/resources/scripts/check_tasks.py tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `pytest -q --tb=short tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py --junitxml=build/test-results/task_04.xml` | exit 0; results build/test-results/task_04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or
  Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source** (`check_tasks.py:L5077-L5095`): `compute_epic_timing` currently reads `_merge_epic_heartbeats` only when `norm_status not in ("done", "completed")` and includes all event timestamps without filtering Stage 0 placeholders.
- **Source** (`tests/test_teet_harvester_timing.py:L364-L437`): `TEET-AR-01` explicitly asserts `_read_stream_events` is never called on `.devtool/archive/events_<slug>_*.jsonl` for `done` epics.
- **New contract (`LCD-3`)**:
  - `_is_stage0_placeholder_text(text)` uses start-anchored regex `(?i)^\s*(?:stage\s*0\b|ready\s+for\s+stage\s*1\b)` so Stage 2+ messages mentioning "Stage 0" mid-sentence are never dropped. Skip matching stream events and Stage-0-only heartbeat `updated_at` in `compute_epic_timing`.
  - Add `_git_first_added_utc(repo_path, file_path)` running per-file `git -C <repo> log --follow --diff-filter=A --format=%aI -n 1 -- <rel_path>` (author date `%aI` survives Stage 4 rebases) with `timeout=2.0`, memoized in a process-level cache `_GIT_FIRST_ADDED_CACHE` keyed by `(str(repo_path.resolve()), rel_path, blob_sha)` (where `blob_sha` comes from a single cached `git ls-tree -r HEAD -- .devtool/epic docs/superpowers/specs` per scan), skipped when `start_candidates` already contains an earlier Gate Ledger timestamp, and called on at most 2 spec/design files per epic inside `_collect_epic_timing_file_candidates`.
  - Discover Stage 1 `docs/superpowers/specs/*-design.md` (excluding `*.vi.md` and dotfiles) in `harvest_epics_overview` with `source_kind: "spec"`, setting `status: "in_progress"` only when a Stage 1+ event, heartbeat, or `.devtool/state/<slug>.md` exists (otherwise `status: "unstarted"`), and attaching computed `started_at`.

## Definition of Done

- [x] Stage 1 spec-only epics are harvested with `source_kind == "spec"` and `started_at` (V2, V5) — V2 exit 0, 12 passed; V5 exit 0, build/test-results/task_04.xml
- [x] `Stage 0` placeholders are excluded and relocated specs retain original `git log --follow --diff-filter=A` inception timestamps (V2, V5) — V2 exit 0, 12 passed; V5 exit 0, build/test-results/task_04.xml
- [x] `TEET-AR-01` archive-skip and `*.vi.md` exclusion invariants pass all regression suites (V3) — V3 exit 0, 43 passed (teet 23, harvester 12, ltsp 8)
- [x] `ruff`, `mypy`, and static skill verification (`verify.sh --static-only`) pass (V4) — V4 exit 0; ruff format/check clean, mypy no issues in 2 files

## Dependencies & Blockers

- Blocked by [Task 3](../../epic/tasks_dashboard_parallel_telemetry_and_timing/task_03_sdd_standalone_plan_completion_and_en_lookup.md) (shared `check_tasks.py`).

## References & Rollback

- Spec: `.devtool/epic/tasks_dashboard_parallel_telemetry_and_timing/2026-12-21-tasks-dashboard-parallel-telemetry-and-timing-design.md`
- Rollback: Revert this task's commit cleanly; timing falls back to prior Gate Ledger + filesystem creation time logic.
