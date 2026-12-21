---
id: "task_03_sdd_standalone_plan_completion_and_en_lookup"
status: "done"
priority: "high"
assignee: null
epic: "tasks_dashboard_parallel_telemetry_and_timing"
dueDate: null
created: "2026-12-21T13:30:00+07:00"
modified: "2026-12-21T08:09:19Z"
completedAt: "2026-12-21T08:09:19Z"
labels: ["feature", "telemetry"]
order: "a3"
review_tier: "standard"
---

# Task 3: 100%-Complete SDD Standalone Plan Classification and Legacy `.en` Progress Lookup

Epic: [tasks_dashboard_parallel_telemetry_and_timing](../../epic/tasks_dashboard_parallel_telemetry_and_timing/tasks_dashboard_parallel_telemetry_and_timing.md)

## Requirement Analysis

Close observations `#2059` and `#2063`:

1. Update `_parse_sdd_progress` and `_discover_standalone_plans` in `skills/check-tasks/resources/scripts/check_tasks.py` to probe both `.superpowers/sdd/<plan_stem>/progress.md` and `.superpowers/sdd/<plan_stem>.en/progress.md` across root and worktrees (deduplicated by resolved path, picking highest `mtime`).
2. Classify standalone plans as `done` in `harvest_epics_overview` (and route their tasks to `completed_tasks` in `extract_task_progress` / `get_completed_epic_slugs`) when `plan["tasks"]` is non-empty and either (a) every task has `status == "done"` via SDD `progress.md`, or (b) no active worktree exists and every task checkbox in the plan markdown is `- [x]` (at least one checkbox present, zero `- [ ]`).
3. Add concise 1–2 line completion & stem-normalization reminders to `skills/subagent-driven-development/SKILL.md` and `skills/executing-plans/SKILL.md`.

## Files

Allowed files:
- `skills/check-tasks/resources/scripts/check_tasks.py`
- `skills/subagent-driven-development/SKILL.md`
- `skills/executing-plans/SKILL.md`
- `tests/test_tdpt_review_worktree_and_sdd_plans_integration.py`

Read-only context:
- `.devtool/epic/tasks_dashboard_parallel_telemetry_and_timing/tasks_dashboard_parallel_telemetry_and_timing.md`
- `.devtool/epic/tasks_dashboard_parallel_telemetry_and_timing/bdd_scenarios.md`
- `tests/test_check_tasks_standalone_plans.py`

## Design Rationale & Applicable Skills

- Applicable skills: `d3nexus:python-quality-check`, `d3nexus:test-driven-development`, `d3nexus:verification-before-completion`.
- Keeps `.superpowers/sdd/` dual-stem probing centralized in a single helper `_iter_sdd_progress_paths` used by both `_parse_sdd_progress` and `effective_mtime`, preventing drift between status parsing and mtime sorting.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/check-tasks/resources/scripts/check_tasks.py`: `_parse_sdd_progress` (`L1681-L1711`), `_discover_standalone_plans` (`L1714-L1925`), `harvest_epics_overview` (`L2115-L2175`), `get_completed_epic_slugs` (`L720-L790`), `extract_task_progress` (`L2341-L2500`)
  - `skills/subagent-driven-development/SKILL.md`: Step 5 (`L240-L255`)
  - `skills/executing-plans/SKILL.md`: Step 3 (`L35-L45`)
- **Downstream Callers**: `tests/test_check_tasks_standalone_plans.py`, `tests/test_check_tasks_harvester.py`
- **Cross-Platform Bridges**: None
- **Target Coverage Threshold**: >= 85% on modified functions

### BDD SCENARIOS

Covers: TDPT-HP-04, TDPT-EC-02


```gherkin
Scenario: [TDPT-HP-04] [Tier C - Integration] 100%-complete standalone SDD plans including legacy .en progress directories are classified as done
  Given a repository with standalone plan "docs/superpowers/plans/2026-10-02-voca-catalog.md" (2 tasks) and ".superpowers/sdd/2026-10-02-voca-catalog/progress.md" marking both tasks complete
  And a legacy standalone plan "docs/superpowers/plans/2026-10-05-legacy-flow.en.md" (2 tasks) with ".superpowers/sdd/2026-10-05-legacy-flow.en/progress.md" marking both tasks complete
  And neither plan has an entry in ".devtool/PROJECT_LEDGER.md"
  When check_tasks.harvest_epics_overview(repo) and check_tasks.extract_task_progress(repo, None) run
  Then both "voca-catalog" and "legacy-flow" have status == "done" in epics_summary.epics
  And neither plan contributes any active tasks to task_progress.tasks
  And their completed tasks appear in task_progress.completed_tasks

Scenario: [TDPT-EC-02] [Tier C - Integration] Checkbox-only standalone plan is marked done only when 100% checked with no active worktree
  Given a standalone plan "docs/superpowers/plans/2026-11-28-checked-plan.md" with 2 tasks where every checkbox is "- [x]" and no SDD progress.md or active worktree exists
  And a second standalone plan "docs/superpowers/plans/2026-11-28-partial-plan.md" with 1 "- [x]" checkbox and 1 "- [ ]" checkbox
  When check_tasks.harvest_epics_overview(repo) runs
  Then "checked-plan" has status == "done"
  And "partial-plan" has status == "unstarted"
```

#### Scenario: [TDPT-HP-04] [Tier C - Integration] 100%-complete standalone SDD plans including legacy .en progress directories are classified as done

```gherkin
Given a repository with standalone plan "docs/superpowers/plans/2026-10-02-voca-catalog.md" (2 tasks) and ".superpowers/sdd/2026-10-02-voca-catalog/progress.md" marking both tasks complete
And a legacy standalone plan "docs/superpowers/plans/2026-10-05-legacy-flow.en.md" (2 tasks) with ".superpowers/sdd/2026-10-05-legacy-flow.en/progress.md" marking both tasks complete
And neither plan has an entry in ".devtool/PROJECT_LEDGER.md"
When check_tasks.harvest_epics_overview(repo) and check_tasks.extract_task_progress(repo, None) run
Then both "voca-catalog" and "legacy-flow" have status == "done" in epics_summary.epics
And neither plan contributes any active tasks to task_progress.tasks
And their completed tasks appear in task_progress.completed_tasks
```

#### Scenario: [TDPT-EC-02] [Tier C - Integration] Checkbox-only standalone plan is marked done only when 100% checked with no active worktree

```gherkin
Given a standalone plan "docs/superpowers/plans/2026-11-28-checked-plan.md" with 2 tasks where every checkbox is "- [x]" and no SDD progress.md or active worktree exists
And a second standalone plan "docs/superpowers/plans/2026-11-28-partial-plan.md" with 1 "- [x]" checkbox and 1 "- [ ]" checkbox
When check_tasks.harvest_epics_overview(repo) runs
Then "checked-plan" has status == "done"
And "partial-plan" has status == "unstarted"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `pytest -q --tb=short tests/test_tdpt_review_worktree_and_sdd_plans_integration.py::test_tdpt_hp_04_all_complete_sdd_and_legacy_en_plans_marked_done` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `pytest -q --tb=short tests/test_tdpt_review_worktree_and_sdd_plans_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short tests/test_check_tasks_standalone_plans.py tests/test_check_tasks_harvester.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff format --check skills/check-tasks/resources/scripts/check_tasks.py tests/test_tdpt_review_worktree_and_sdd_plans_integration.py && ruff check skills/check-tasks/resources/scripts/check_tasks.py tests/test_tdpt_review_worktree_and_sdd_plans_integration.py && mypy skills/check-tasks/resources/scripts/check_tasks.py tests/test_tdpt_review_worktree_and_sdd_plans_integration.py && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `pytest -q --tb=short tests/test_tdpt_review_worktree_and_sdd_plans_integration.py --junitxml=build/test-results/task_03.xml` | exit 0; results build/test-results/task_03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or
  Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source** (`check_tasks.py:L1681-L1711`, `L1746-L1751`, `L1861-L1871`): `_discover_standalone_plans` strips `.en.md` to `plan_stem`, then `_parse_sdd_progress` and `effective_mtime` check only `root / ".superpowers" / "sdd" / plan_stem / "progress.md"`.
- **Source** (`check_tasks.py:L2136-L2145`): `harvest_epics_overview` classifies standalone plans as `in_progress` whenever `has_sdd_progress` is True without checking whether all tasks are `done`.
- **New contract**:
  - Add `_iter_sdd_progress_paths(roots, plan_stem)` probing both `plan_stem` and `f"{plan_stem}.en"` (if not already ending with `.en`), deduplicated by resolved path.
  - Parse markdown `- [x]` / `- [ ]` checkboxes per parsed task section in `_discover_standalone_plans`; set `all_checkboxes_done = True` only when `raw_tasks` is non-empty and **every** parsed task section contains at least one `- [x]` checkbox and zero `- [ ]` checkboxes.
  - Add `_is_standalone_plan_all_done(plan, *, has_active_wt)` returning True when `plan["tasks"]` is non-empty and either all tasks have `status == "done"` or (`not has_active_wt` and `plan.get("all_checkboxes_done") is True`).
  - When `_is_standalone_plan_all_done` is True, set `status = "done"` in `harvest_epics_overview` and mark all plan tasks `done` / route them to `completed_tasks` in `extract_task_progress`.

## Definition of Done

- [x] Dual-stem `.superpowers/sdd/<stem>[.en]/progress.md` lookup resolves legacy `.en.md` plans (V2, V5) — V2 exit 0, 31 passed; V5 exit 0, 31 passed
- [x] 100%-complete SDD plans and 100%-checked non-worktree standalone plans classify as `done` and route tasks to `completed_tasks` (V2, V5) — V2 exit 0, 31 passed; V5 exit 0, 31 passed; V1 RED exit 1 (1 failed) on pre-implementation source
- [x] Regression suites (`test_check_tasks_standalone_plans.py`, `test_check_tasks_harvester.py`) pass cleanly (V3) — V3 exit 0, 17 passed, 15 subtests passed
- [x] `ruff`, `mypy`, and static skill verification (`verify.sh --static-only`) pass (V4) — V4 exit 0, verify.sh "PASS — safe to publish"

## Dependencies & Blockers

- Blocked by [Task 2](../../epic/tasks_dashboard_parallel_telemetry_and_timing/task_02_side_worktree_review_discovery_and_verdict_round.md) (shared `check_tasks.py` and `tests/test_tdpt_review_worktree_and_sdd_plans_integration.py`).

## References & Rollback

- Spec: `.devtool/epic/tasks_dashboard_parallel_telemetry_and_timing/2026-12-21-tasks-dashboard-parallel-telemetry-and-timing-design.md`
- Rollback: Revert this task's commit cleanly; standalone plan discovery falls back to prior ledger-only completion rules.
