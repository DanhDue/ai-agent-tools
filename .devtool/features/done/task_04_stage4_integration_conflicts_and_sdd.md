---
id: "task_04_stage4_integration_conflicts_and_sdd"
status: "done"
priority: "high"
assignee: null
epic: "quality_providers_bootstrap_and_stage4_integration"
dueDate: null
created: "2026-12-21T13:25:00+07:00"
modified: "2026-12-21T07:59:01Z"
completedAt: "2026-12-21T07:59:01Z"
labels: ["feature", "architecture"]
order: "a04"
review_tier: "full"
---

# Task 04: Stage 4 Integration Safety, Multi-Surface Conflict Audit & SDD Anchoring

Epic: [quality_providers_bootstrap_and_stage4_integration](../../epic/quality_providers_bootstrap_and_stage4_integration/quality_providers_bootstrap_and_stage4_integration.md)

## Requirement Analysis

Resolve six Stage 4 integration, conflict-checker, and SDD worktree-anchoring defects (`#2212`, `#2345`, `#2132`, `#2187`, `#2188`, `#2178`; `LCD-3`):

1. **SHA-pinned preflight warnings, merge-base-into-branch mode & hyphenated `[SCOPE]` titles (`#2212`, `LCD-3`)**:
   - In `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py`, update `TITLE_RE` (`L55`) to `re.compile(r"^\[[A-Z0-9_-]+\] \S(.*[^.\s])?$")`.
   - In `cmd_preflight`, scan `.devtool/GATE_LEDGER.md` and `.devtool/epic/*/handoff.md` (excluding `*.vi.md`) for full or abbreviated (`>= 7`-char) SHAs of commits in `since..head`, returning `"sha_pinned_refs"` and appending a warning recommending `--strategy merge`.
   - Add `--strategy` (`choices=("rebase", "merge")`, default `"rebase"`) to `rebase` subcommand: `--strategy merge` records `backup/<branch>` and runs `git merge --no-ff --no-edit <base>` without rewriting branch SHAs; `--continue` and `--abort` handle `merge_in_progress()` cleanly alongside `rebase_in_progress()`.
2. **Post-rebase `changed_test_files` collection proof (`#2345`)**:
   - In `integrate_branch.py:cmd_verify_tier`, compute and emit `"changed_test_files"` (sorted `ACMR` test files changed in `onto..head`) so post-rebase verification confirms every branch test file was collected.
3. **Multi-surface conflict audit (`#2132`, `#2187`, `#2188`, `LCD-3`)**:
   - Preserve `check_epic_file_conflicts(root, epic_dir) -> dict[str, list[str]]` in `skills/dev-implementation/resources/scripts/sync_task_status.py`.
   - Add `analyze_epic_conflicts(root, epic_dir) -> dict[str, Any]` returning `"active_conflicts"`, `"off_board_overlaps"` (scanning `docs/superpowers/plans/*.md` and `.devtool/state/*.md` excluding `*.vi.md`, `quality_active.json`, `review_runtime.json`, and `*.lock`), `"skipped_backlog_epics"`, `"sibling_ordering_notes"` (sibling `.devtool/epic/*/<sibling>.md` Status & ordering lines mentioning `epic_dir`/`target_slug`), and `"runtime_surface_warnings"` (same-screen/shared-surface + singular-ownership contract phrases). Add `--json` to `check-conflicts` CLI while keeping exit `1` on `active_conflicts` and exit `0` otherwise.
4. **SDD worktree anchoring (`#2178`)**:
   - In `skills/subagent-driven-development/scripts/sdd-workspace`, honor non-empty `SDD_WORKSPACE` env override, and otherwise anchor `root` to `dirname "$(git rev-parse --path-format=absolute --git-common-dir)"` (fallback to `--show-toplevel`) so main checkouts and linked worktrees share one workspace. Update `skills/subagent-driven-development/SKILL.md` to document `SDD_WORKSPACE` anchoring and Finish cleanup across worktrees.

## Files

Allowed files:
- `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py`
- `skills/finishing-a-development-branch/SKILL.md`
- `skills/dev-implementation/resources/scripts/sync_task_status.py`
- `skills/subagent-driven-development/scripts/sdd-workspace`
- `skills/subagent-driven-development/SKILL.md`
- `tests/test_qpbs_stage4_conflicts_and_sdd_integration.py` (new)

Read-only context:
- `.devtool/epic/quality_providers_bootstrap_and_stage4_integration/quality_providers_bootstrap_and_stage4_integration.md`
- `.devtool/epic/quality_providers_bootstrap_and_stage4_integration/bdd_scenarios.md`
- `skills/finishing-a-development-branch/resources/scripts/test_integrate_branch.py`
- `tests/test_phase3_watchdog_se12_and_c7.py`
- `tests/test_multi_epic_governance_acceptance.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:python-quality-check`, and `d3nexus:doc_quality_check`.
- Keeping `check_epic_file_conflicts()` untouched in return shape guarantees zero regression in `promote_epic_tasks()` and pinned regression suites, while `analyze_epic_conflicts()` surfaces off-board, ordering, and runtime-surface risks cleanly (`LCD-3`).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py` (`693` lines): `TITLE_RE` (`L55`), `cmd_preflight` (`L319-L349`), `cmd_rebase` (`L366-L393`), `cmd_verify_tier` (`L456-L480`), `build_parser` (`L655-L678`), plus new `_find_sha_pinned_refs`, `_changed_test_files`.
  - `skills/dev-implementation/resources/scripts/sync_task_status.py` (`2341` lines): `check_epic_file_conflicts` (`L1921-L1990`), `conflicts_parser` (`L2172-L2176`), `check-conflicts` handler (`L2311-L2324`), plus new `analyze_epic_conflicts`.
  - `skills/subagent-driven-development/scripts/sdd-workspace` (`40` lines): workspace resolution (`L30-L40`).
  - `skills/subagent-driven-development/SKILL.md` (`303` lines): `## Setup` and `## Finish`.
- **Downstream Callers**: `skills/finishing-a-development-branch/resources/scripts/test_integrate_branch.py`, `tests/test_phase3_watchdog_se12_and_c7.py`, `tests/test_multi_epic_governance_acceptance.py`, `tests/test_slqr_receipt_coverage_and_scaffolder.py`, `tests/test_rsdh_orchestration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: QPBS-HP-04, QPBS-EC-04, QPBS-ST-04, QPBS-AR-04, QPBS-FR-04

```gherkin
Scenario: [QPBS-HP-04] [Tier C - Integration] integrate_branch accepts hyphenated scope titles and emits changed_test_files while sdd-workspace anchors main and linked worktrees to one directory
Given a temporary git repository with a linked worktree ".worktrees/epic-b", an epic branch adding "tests/test_new_feature.py" and "src/mod.py", and a plan file "docs/plans/demo.md"
When "integrate_branch.py verify-tier --base main --format json" and "integrate_branch.py land --base main --verified <sha> --title '[BATCH-2B] Land feature'" execute, and "sdd-workspace docs/plans/demo.md" runs from both the main checkout and ".worktrees/epic-b"
Then "verify-tier" returns "changed_test_files == ['tests/test_new_feature.py']", "land" exits 0 creating a two-parent merge commit with title "'[BATCH-2B] Land feature'", and both "sdd-workspace" invocations print the exact same canonical path under the primary checkout root

Scenario: [QPBS-EC-04] [Tier C - Integration] integrate_branch preflight warns on abbreviated and full SHA-pinned refs in GATE_LEDGER.md and handoff.md while ignoring *.vi.md mirrors
Given a temporary git repository on an epic branch ahead of "main" by 2 commits whose 8-char and 40-char SHAs appear in ".devtool/GATE_LEDGER.md" and ".devtool/epic/demo/handoff.md", plus a ".devtool/epic/demo/handoff.vi.md" file containing another SHA
When "integrate_branch.py preflight --base main --format json" executes
Then "sha_pinned_refs" lists the matched SHAs from ".devtool/GATE_LEDGER.md" and ".devtool/epic/demo/handoff.md" (and excludes "handoff.vi.md"), and "warnings" includes a recommendation to use "--strategy merge"

Scenario: [QPBS-ST-04] [Tier C - Integration] integrate_branch rebase --strategy merge preserves branch commit SHAs across merge, verify-tier, and land
Given a temporary git repository where "main" advances by 1 non-conflicting commit after an epic branch records commit SHA "<orig_sha>" and pins "<orig_sha>" in ".devtool/epic/demo/handoff.md"
When "integrate_branch.py rebase --base main --strategy merge", "integrate_branch.py verify-tier --base main --format json", and "integrate_branch.py land --base main --verified <merged_head> --title '[BATCH-2B] Merge preserving SHAs'" execute
Then "<orig_sha>" remains an ancestor of "<merged_head>" (zero history rewrite), "verify-tier" returns "tier == 'clean'" with "changed_test_files", and "land" exits 0 updating "main" to the verified tree

Scenario: [QPBS-AR-04] [Tier C - Integration] check_epic_file_conflicts preserves its exact dict[str, list[str]] contract while analyze_epic_conflicts isolates extended diagnostics
Given a temporary repository with active overlapping tasks in "epic_other" and an off-board plan in "docs/superpowers/plans/p2.md"
When "sync_task_status.check_epic_file_conflicts()" and "sync_task_status.analyze_epic_conflicts()" execute
Then "check_epic_file_conflicts()" returns strictly "{'epic_other': ['src/app.py']}" (matching pinned regression suites), while "analyze_epic_conflicts()" wraps it under "'active_conflicts'" alongside "'off_board_overlaps'", "'skipped_backlog_epics'", "'sibling_ordering_notes'", and "'runtime_surface_warnings'"

Scenario: [QPBS-FR-04] [Tier C - Integration] integrate_branch rebase --strategy merge stops with exit 2 on merge conflicts, refuses verify-tier mid-merge, and restores backup cleanly on --abort
Given a temporary git repository where both "main" and the epic branch modify the same line of "src/conflict.py"
When "integrate_branch.py rebase --base main --strategy merge" runs, then "integrate_branch.py verify-tier --base main" runs mid-merge, and then "integrate_branch.py rebase --base main --abort" runs
Then the merge command exits 2 reporting "'src/conflict.py'" in "conflicts", "verify-tier" refuses with exit 3 while the merge is unresolved, and "--abort" exits 0 restoring "HEAD" to "backup/<branch>" with a clean working tree
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qpbs_stage4_conflicts_and_sdd_integration.py::test_qpbs_hp_04_hyphen_title_changed_tests_and_sdd_anchoring` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qpbs_stage4_conflicts_and_sdd_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/finishing-a-development-branch/resources/scripts/test_integrate_branch.py tests/test_phase3_watchdog_se12_and_c7.py tests/test_multi_epic_governance_acceptance.py tests/test_slqr_receipt_coverage_and_scaffolder.py tests/test_rsdh_orchestration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/finishing-a-development-branch/resources/scripts/integrate_branch.py skills/dev-implementation/resources/scripts/sync_task_status.py tests/test_qpbs_stage4_conflicts_and_sdd_integration.py && ruff format --check skills/finishing-a-development-branch/resources/scripts/integrate_branch.py skills/dev-implementation/resources/scripts/sync_task_status.py tests/test_qpbs_stage4_conflicts_and_sdd_integration.py && mypy skills/finishing-a-development-branch/resources/scripts/integrate_branch.py skills/dev-implementation/resources/scripts/sync_task_status.py tests/test_qpbs_stage4_conflicts_and_sdd_integration.py --ignore-missing-imports --follow-imports=silent && bash -n skills/subagent-driven-development/scripts/sdd-workspace && d3nexus check-doc skills/subagent-driven-development/SKILL.md skills/finishing-a-development-branch/SKILL.md` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/qpbs-task-04.xml tests/test_qpbs_stage4_conflicts_and_sdd_integration.py` | exit 0; results build/test-results/qpbs-task-04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/finishing-a-development-branch/resources/scripts/integrate_branch.py:55, 319-485` & `SKILL.md`, `LCD-3`)**:
  - `TITLE_RE = re.compile(r"^\[[A-Z0-9_-]+\] \S(.*[^.\s])?$")`.
  - `_find_sha_pinned_refs(since, head)`: collect commit SHAs via `git rev-list <since>..<head>`, scan `.devtool/GATE_LEDGER.md` and `.devtool/epic/*/handoff.md` (skipping `*.vi.md`) for `\b[0-9a-f]{7,40}\b` tokens where any branch SHA starts with the token.
  - `rebase --strategy merge`: uses `git merge --no-ff --no-edit <base>` after recording `backup/<branch>`; `--abort` checks `merge_in_progress()` (`git merge --abort`) and `rebase_in_progress()` (`git rebase --abort`); `--continue` runs `git commit --no-edit` when `merge_in_progress()`. Guard `cmd_verify_tier` and `cmd_land` with `if merge_in_progress(): raise Refusal("a merge is in progress; finish or abort it first")`, report `"merge-in-progress"` in `cmd_preflight`, and document `--strategy merge` in `skills/finishing-a-development-branch/SKILL.md`.
  - `_changed_test_files(since, head)`: filters `git diff --name-only --no-renames --diff-filter=ACMR <since> <head>` for canonical test paths.
- **Source (`skills/dev-implementation/resources/scripts/sync_task_status.py:1921-1990, 2311-2324`, `LCD-3`)**:
  - `analyze_epic_conflicts(root, epic_dir)` scans `docs/superpowers/plans/*.md` and direct text files under `.devtool/state/`, explicitly excluding `*.vi.md`, `quality_active.json`, `review_runtime.json`, `pending_decision.json`, `full_auto_mode.json`, `*.jsonl`, `*.heartbeat.json`, `*.pipeline.json`, `*.lock`, `*.tmp`, `.tmp-*`, and `<epic_dir>.md` / on-board epic state files.
- **Source (`skills/subagent-driven-development/scripts/sdd-workspace:30-40` & `SKILL.md`)**:
  - When `[ -n "${SDD_WORKSPACE:-}" ]`, treat `SDD_WORKSPACE` as the base directory and append `/$slug` (`base="$SDD_WORKSPACE"; dir="$base/$slug"`) so per-plan ledger isolation is preserved; else resolve `git_common=$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)` and `root=$(dirname "$git_common")` (fallback `git rev-parse --show-toplevel`). Note in `SKILL.md` that writes anchored in the primary checkout fall outside a linked worktree's cwd.

## Definition of Done

- [x] `integrate_branch.py` accepts hyphenated `[SCOPE]` titles, warns on SHA-pinned `GATE_LEDGER.md`/`handoff.md` refs, supports `rebase --strategy merge` (with `--abort`/`--continue`), and emits `changed_test_files` in `verify-tier` (V2, V3) — exit 0, 9 passed (V2) & 107 passed (V3)
- [x] `sync_task_status.py` preserves `check_epic_file_conflicts()` and adds `analyze_epic_conflicts()` / `check-conflicts --json` covering off-board plans, `.devtool/state/` (excluding sentinels), sibling HLD ordering notes, skipped `backlog` epics, and runtime-surface warnings (V2, V3) — exit 0, 9 passed (V2) & 107 passed (V3)
- [x] `sdd-workspace` honors `SDD_WORKSPACE` and `--git-common-dir` anchoring across main and linked worktrees, and `SKILL.md` passes `d3nexus check-doc` (V2, V4) — exit 0, 9 passed (V2) & 2 documents checked, 0 findings (V4)
- [x] `ruff check`, `ruff format --check`, `mypy`, and `bash -n` pass across all Allowed files (V4) — exit 0, ruff check/format/mypy/bash -n/check-doc 0 findings
- [x] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/qpbs-task-04.xml` (V5) — exit 0, 9 passed (5 BDD scenarios matched), fresh XML at build/test-results/qpbs-task-04.xml

## Dependencies & Blockers

- Blocked by: None (Wave 2).

## References & Rollback

- Reference HLD: [quality_providers_bootstrap_and_stage4_integration.md](../../epic/quality_providers_bootstrap_and_stage4_integration/quality_providers_bootstrap_and_stage4_integration.md)
