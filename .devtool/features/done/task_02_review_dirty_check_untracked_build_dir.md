---
id: "task_02_review_dirty_check_untracked_build_dir"
status: "done"
priority: "medium"
assignee: null
epic: "verification_and_ledger_hardening"
dueDate: null
created: "2026-12-16T03:30:00+07:00"
modified: "2026-12-15T21:27:33Z"
completedAt: "2026-12-15T21:27:33Z"
labels: ["review", "tooling"]
order: "a02"
review_tier: "full"
---

# Task 02: Parse NUL-Delimited Untracked Build Paths in External Review Dirty Checks

Epic: [verification_and_ledger_hardening](../../epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md)

## Requirement Analysis

`run_external_review.py:status_lines()` runs `git status --porcelain` without `--untracked-files=all`. In a repository with no tracked file under `build/` and no `.gitignore` rule for `build/`, git collapses `build/quality/` and `build/reviews/` receipts into `?? build/`, causing `blocking_changes()` to refuse review admission. This task switches `status_lines()` to NUL-delimited `git status --porcelain -z --untracked-files=all`, checks every path of each status record (including both destination and origin for staged renames/copies), re-emits non-exempt records in canonical `f"{status} {path}"` form, and amends `tests/test_gfhs_vscode_settings_guard.py` per Spec Erratum `SE-01`. This task carries `LCD-1`.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `tests/test_gfhs_vscode_settings_guard.py` (amend) — status_lines --untracked-files=all reports exact untracked sibling file '?? .vscode/other.json' instead of collapsed directory '?? .vscode/'
- `tests/test_vlh_review_dirty_check_integration.py` (new)

Read-only context:
- `.devtool/epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md`
- `.devtool/epic/verification_and_ledger_hardening/bdd_scenarios.md`
- `scripts/_bookkeeping_paths.py`
- `skills/dev-implementation/resources/scripts/prove_epic_tests.py`
- `tests/test_bookkeeping_paths.py`
- `tests/test_vint_reports_and_briefs_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- NUL-delimited `git status --porcelain -z --untracked-files=all` matches `prove_epic_tests.py` and `verify_polyglot_registry.py`, avoiding C-escaped quoting bugs on paths containing spaces, quotes, or non-ASCII characters while expanding untracked directories into exact file paths.
- `LCD-1`: existing callers (`blocking_changes` and `tree_changes`) read `line[3:]` on `status_lines()` output. Re-emitting `f"{status} {path}"` (and `f"{status} {orig_path} -> {path}"` for renames/copies) keeps downstream consumers identical except where `tests/test_gfhs_vscode_settings_guard.py:357` pinned collapsed `"?? .vscode/"` (`SE-01`). If any other existing test expects collapsed untracked directories, stop and report instead of editing outside `Allowed files`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/run_external_review.py` (6739 lines): `status_lines` (`L933-L948`), `blocking_changes` (`L1000-L1015`), `tree_changes` (`L5266-L5290`).
  - `tests/test_gfhs_vscode_settings_guard.py` (727 lines): `TestGfhsVscodeSettingsGuard.test_gfhs_ec_05_vscode_window_title_restored_after_review` (`L338-L358`, specifically `L357`).
  - `tests/test_vlh_review_dirty_check_integration.py` (new): integration tests for untracked `build/quality/` and `build/reviews/`, quoted filenames, staged renames into `build/quality/`, and rogue files under `build/`.
- **Downstream Callers**: `blocking_changes`, `tree_changes`, `skills/dev-implementation/resources/scripts/test_run_external_review.py`, `tests/test_bookkeeping_paths.py`, `tests/test_vint_reports_and_briefs_integration.py`, `tests/test_gfhs_vscode_settings_guard.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: 100% branch coverage on `_is_exempt_review_status_path` and `status_lines` NUL record parsing (normal entries, rename/copy pairs, exempt vs non-exempt paths).

### BDD SCENARIOS

Covers: VLH-HP-02, VLH-EC-02, VLH-FR-01

```gherkin
Scenario: [VLH-HP-02] [Tier C - Integration] Wholly untracked build/quality and build/reviews files do not block external review admission
Given a git repository with no ".gitignore" file and no tracked files under "build/"
And untracked files exist at "build/quality/gate4_receipt.json", "build/quality/epic_audit.json", "build/reviews/round1.raw.log" and ".devtool/logs/dispatch.log"
When "run_external_review.status_lines" and "run_external_review.blocking_changes" run for the repository
Then "status_lines" returns []
And "blocking_changes" returns []

Scenario: [VLH-EC-02] [Tier C - Integration] NUL-delimited status_lines preserves paths with spaces and quotes and checks both sides of staged renames
Given a git repository tracking "src/old_name.py" and ".vscode/settings.json"
When an untracked file "docs/my \"quoted\" notes.txt" is created and "git mv src/old_name.py build/quality/sneaky_moved.py" is staged
And "run_external_review.status_lines" runs for the repository
Then "status_lines" contains '?? docs/my "quoted" notes.txt'
And "status_lines" contains "R  src/old_name.py -> build/quality/sneaky_moved.py" because the rename origin "src/old_name.py" is not an exempt path

Scenario: [VLH-FR-01] [Tier C - Integration] Non-exempt untracked files inside an un-ignored build/ directory fail closed in status_lines and blocking_changes
Given a git repository with no ".gitignore" file and no tracked files under "build/"
And untracked files exist at "build/quality/gate4_receipt.json", "build/reviews/round1.raw.log", and "build/rogue.txt"
When "run_external_review.status_lines" and "run_external_review.blocking_changes" run for the repository
Then "status_lines" returns ["?? build/rogue.txt"]
And "blocking_changes" returns ["?? build/rogue.txt"]
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vlh_review_dirty_check_integration.py::test_vlh_hp_02_wholly_untracked_build_quality_and_reviews_do_not_block` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vlh_review_dirty_check_integration.py tests/test_gfhs_vscode_settings_guard.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_bookkeeping_paths.py tests/test_vint_reports_and_briefs_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/run_external_review.py tests/test_gfhs_vscode_settings_guard.py tests/test_vlh_review_dirty_check_integration.py && ruff format --check tests/test_gfhs_vscode_settings_guard.py tests/test_vlh_review_dirty_check_integration.py && mypy skills/dev-implementation/resources/scripts/run_external_review.py tests/test_gfhs_vscode_settings_guard.py tests/test_vlh_review_dirty_check_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/vlh-task-02.xml tests/test_vlh_review_dirty_check_integration.py` | exit 0; results build/test-results/vlh-task-02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`run_external_review.py`, `status_lines`, L933-L948)**: replace `git_run(root, "status", "--porcelain")` with `git_run(root, "status", "--porcelain", "-z", "--untracked-files=all").decode("utf-8", "replace")`. Do not reformat unrelated lines of `run_external_review.py`.
- **New contract — NUL porcelain parser in `status_lines`**:
  - Split decoded output on `"\0"` into `tokens`; walk with index `idx = 0`. Skip empty tokens.
  - Read `record = tokens[idx]`, `idx += 1`; extract `status = record[:2]` and `path = record[3:]`.
  - When `("R" in status or "C" in status)` and `idx < len(tokens)` and `tokens[idx]`: consume `orig_path = tokens[idx]`, `idx += 1`; set `paths = (path, orig_path)` and `display = f"{status} {orig_path} -> {path}"`. Otherwise `paths = (path,)` and `display = f"{status} {path}"`.
  - Helper `_is_exempt_review_status_path(rel_path: str, active_epic: str | None, bookkeeping: Any) -> bool`: compute `clean = rel_path.strip().rstrip("/")`; return `True` when `clean in ("build/reviews", "build/quality", ".devtool/logs")` or `clean.startswith(("build/reviews/", "build/quality/", ".devtool/logs/"))` or `bookkeeping.is_bookkeeping_path(rel_path, active_epic)` is `True`.
  - Skip the record only when `all(_is_exempt_review_status_path(p, active_epic, bookkeeping) for p in paths)`; otherwise append `display` to `result`.
- **Amended test (`tests/test_gfhs_vscode_settings_guard.py:357`, `SE-01`)**: update `assert changed == ["?? .vscode/"]` to `assert changed == ["?? .vscode/other.json"]`. Touch no other assertion in `tests/test_gfhs_vscode_settings_guard.py`.
- **Test conventions**: build every scratch repository inside `tmp_path` with `GIT_CONFIG_GLOBAL="/dev/null"` and `HOME`/`REAL_HOME` inside `tmp_path`; start every scenario test docstring with `[VLH-<DIM>-<NN>] [Tier C - Integration]`.

## Definition of Done

- [x] `status_lines` and `blocking_changes` return `[]` on an un-ignored `build/` directory holding only `build/quality/` and `build/reviews/` artifacts (V2) — exit 0, 38 passed
- [x] `status_lines` preserves filenames with spaces and quotes without C-escaped wrapping and flags staged renames when either origin or destination is non-exempt (V2) — exit 0, 38 passed
- [x] Non-exempt untracked files inside `build/` (such as `build/rogue.txt`) fail closed in `status_lines` and `blocking_changes` (V2) — exit 0, 38 passed
- [x] Existing external-review, bookkeeping,receipt-state, and amended `.vscode/settings.json` guard suites pass cleanly (V2, V3) — exit 0, 38 passed (V2), 143 passed / 3 subtests passed (V3)
- [x] Lint, format, and type checks pass across Allowed files (V4) — exit 0, ruff check/format and mypy clean (3 files)
- [x] Assigned scenarios pass with a fresh JUnit XML report at `build/test-results/vlh-task-02.xml` (V5) — exit 0, 27 passed, 3/3 BDD covered

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [verification_and_ledger_hardening.md](../../epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/run_external_review.py` and `tests/test_gfhs_vscode_settings_guard.py`; delete `tests/test_vlh_review_dirty_check_integration.py`.
