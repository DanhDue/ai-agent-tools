---
id: "task_02_slot_window_title_and_review_vscode_restore"
status: "todo"
priority: "high"
assignee: null
epic: "gate4_fast_path_and_host_semaphore"
dueDate: null
created: "2026-11-28T14:26:30+07:00"
modified: "2026-11-28T14:26:30+07:00"
completedAt: null
labels: ["architecture", "contract", "review", "worktree"]
order: "a02"
review_tier: "full"
---

# Task 02: Worker-Slot Window-Title Isolation and Mandatory External-Review VS Code Settings Restore

Epic: [gate4_fast_path_and_host_semaphore](gate4_fast_path_and_host_semaphore.md)

## Requirement Analysis

Update `scripts/resume_context.py::sync_window_title()` to skip ephemeral `-slot-<N>` pool worktrees so tracked `.vscode/settings.json` files inside worker slots never dirty verification fingerprints, and update `skills/dev-implementation/resources/scripts/run_external_review.py` across all three review execution paths (`cmd_principal`, `cmd_diff`, `run_round`) to snapshot `before_vscode_settings` and **mandatorily restore `.vscode/settings.json` on disk** when a concurrent hook mutates solely `"window.title"`, keeping `git status --porcelain -uno` clean for downstream fast-path receipt re-binding while still discarding non-`"window.title"` mutations (`#2035`, `[SE-01]`).

## Files

Allowed files:
- `scripts/resume_context.py`
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `tests/test_gfhs_vscode_settings_guard.py` (new)

Read-only context:
- `.devtool/epic/gate4_fast_path_and_host_semaphore/gate4_fast_path_and_host_semaphore.md`
- `.devtool/epic/gate4_fast_path_and_host_semaphore/bdd_scenarios.md`
- `scripts/test_resume_context.py`
- `skills/dev-implementation/resources/scripts/test_run_external_review.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Per `[SE-01]` (Role 1.0 Gate 1 constraint), merely ignoring `.vscode/settings.json` in `tree_changes()` is forbidden because leaving `.vscode/settings.json` dirty in the working tree causes `verify_polyglot_registry.py --rebind-if-code-unchanged` (`git status --porcelain -uno` empty check) to fail closed immediately after review. Restoring `before_vscode_settings` bytes on disk before re-computing `status_lines(root)` solves both the false review discard and the clean-tree precondition atomically.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/resume_context.py` (`L649-L710`): add `_is_pool_slot_worktree(root: Path) -> bool` and guard `sync_window_title()` to return immediately when `_is_pool_slot_worktree(root)` is `True`.
  - `skills/dev-implementation/resources/scripts/run_external_review.py` (`L1500-L1525`, `L1890-L1915`, `L2195-L2250`): add `snapshot_vscode_settings(root: Path) -> bytes | None` and `restore_benign_vscode_window_title(root: Path, before_bytes: bytes | None) -> bool`; pass `before_vscode_settings=snapshot_vscode_settings(root)` into `tree_changes(root, before, sha, before_vscode_settings=...)` in `cmd_principal`, `cmd_diff`, and `run_round` (keeping `before_vscode_settings: bytes | None = None` optional default on `tree_changes` so existing direct unit-test callers of `tree_changes(root, before, sha)` remain 100% compatible).
  - `tests/test_gfhs_vscode_settings_guard.py` (new): Tier A + Tier C1 tests covering `GFHS-HP-03`, `GFHS-EC-03`, `GFHS-ST-01`.
- **Downstream Callers**: `scripts/test_resume_context.py`, `skills/dev-implementation/resources/scripts/test_run_external_review.py`, `tests/test_tto_external_review.py`, `tests/test_urc_external_review_integration.py`.
- **Cross-Platform Bridges**: None.
- **Target Coverage Threshold**: >= 95% across `_is_pool_slot_worktree`, `snapshot_vscode_settings`, `restore_benign_vscode_window_title`, and `tree_changes`.

### BDD SCENARIOS

Covers: GFHS-HP-03, GFHS-EC-03, GFHS-ST-01

```gherkin
Scenario: [GFHS-HP-03] [Tier C - Integration] Worker-slot sync_window_title skips -slot-N checkouts and run_external_review restores benign window.title edits
Given a tracked ".vscode/settings.json" containing {"editor.formatOnSave": true, "window.title": "Original"} in both a "-slot-1" pool worktree and an epic review worktree
When resume_context.py::sync_window_title() runs against the "-slot-1" worktree and a fake review CLI mutates only "window.title" to "Updated By Hook" during run_external_review.py
Then the "-slot-1/.vscode/settings.json" file remains byte-for-byte unchanged
And run_external_review.py restores ".vscode/settings.json" to exact before_vscode_settings bytes, records round status "completed" with verdict "PASS", and leaves "git status --porcelain -uno" empty

Scenario: [GFHS-EC-03] [Tier C - Integration] run_external_review unlinks newly created window.title-only .vscode/settings.json when absent before review
Given a clean git repository where ".vscode/settings.json" does not exist prior to launching run_external_review.py
When a concurrent hook creates ".vscode/settings.json" containing solely {"window.title": "Transient Title"} during the review CLI execution
Then restore_benign_vscode_window_title() unlinks ".vscode/settings.json" (and removes the empty ".vscode" directory), reports 0 tree_changes, and keeps the review round status "completed"

Scenario: [GFHS-ST-01] [Tier C - Integration] Non-window.title mutation in .vscode/settings.json is never overwritten and discards the review round
Given a tracked ".vscode/settings.json" containing {"editor.tabSize": 2, "window.title": "Original"}
When a rogue review subprocess modifies ".vscode/settings.json" to {"editor.tabSize": 4, "window.title": "Updated"}
Then run_external_review.py does NOT overwrite the modified ".vscode/settings.json", records round status containing "discarded: tree modified (.vscode/settings.json)", and leaves the dirty file visible to git status
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gfhs_vscode_settings_guard.py::test_gfhs_hp_03_slot_skip_and_mandatory_vscode_restore` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gfhs_vscode_settings_guard.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m unittest scripts/test_resume_context.py skills/dev-implementation/resources/scripts/test_run_external_review.py && python3 -m pytest -q --tb=short --maxfail=3 tests/test_tto_external_review.py tests/test_urc_external_review_integration.py` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/resume_context.py skills/dev-implementation/resources/scripts/run_external_review.py tests/test_gfhs_vscode_settings_guard.py && ruff format --check scripts/resume_context.py skills/dev-implementation/resources/scripts/run_external_review.py tests/test_gfhs_vscode_settings_guard.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/resume_context.py skills/dev-implementation/resources/scripts/run_external_review.py tests/test_gfhs_vscode_settings_guard.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gfhs_vscode_settings_guard.py --junitxml=build/test-results/gfhs_task_02.xml` | exit 0; results build/test-results/gfhs_task_02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/resume_context.py` `L649-L710`, `skills/dev-implementation/resources/scripts/run_external_review.py` `L1505-L1517`, `L1896-L1908`, `L2195-L2247`)**: `sync_window_title` unconditionally writes `root / ".vscode" / "settings.json"`; `tree_changes(root, before, sha)` returns `sorted(set(status_lines(root)) ^ set(before))` plus `"HEAD"` when `head_of(root) != sha`.
- **New contract**:
  - `_is_pool_slot_worktree(root: Path) -> bool`: checks `bool(re.search(r"-slot-\d+$", root.resolve().name))` OR, when `(root / ".git").is_file()`, reads the `gitdir:` line and checks `bool(re.search(r"-slot-\d+(/|$)", gitdir_text))`. When `True`, `sync_window_title()` returns immediately before `mkdir` or file writes.
  - `snapshot_vscode_settings(root: Path) -> tuple[bool, bytes | None]`: returns `(True, settings_path.read_bytes())` if `(root / ".vscode" / "settings.json").is_file()`, else `(False, None)` (also recording whether `(root / ".vscode").exists()` before review so an existing empty `.vscode/` directory is not deleted if it existed beforehand, whereas a newly created `.vscode/` is cleaned up when unlinking a transient `settings.json`).
  - `tree_changes(root: Path, before: list[str], sha: str, before_vscode_settings: tuple[bool, bytes | None, bool] | bytes | None = ...)` uses sentinel `_UNSET` default: when `before_vscode_settings` was captured and `head_of(root) == sha`, if `.vscode/settings.json` appears in `set(status_lines(root)) ^ set(before)`, `restore_benign_vscode_window_title` inspects current `.vscode/settings.json`:
    1. Must currently exist on disk and parse via `json.loads` as `dict` (`cur_obj`).
    2. If `existed_before` is `True` (`before_bytes is not None`): `before_bytes` must also parse as `dict` (`prev_obj`), and `{k: v for k, v in cur_obj.items() if k != "window.title"} == {k: v for k, v in prev_obj.items() if k != "window.title"}` -> write exact `before_bytes` back to `.vscode/settings.json`.
    3. If `existed_before` is `False` (`before_bytes is None`): `set(cur_obj.keys()) <= {"window.title"}` -> unlink `.vscode/settings.json`, and if `.vscode` did not exist before review and is now empty, `rmdir()` it.
    4. Recompute `sorted(set(status_lines(root)) ^ set(before))` after restoration. If any other key changed (e.g. `editor.tabSize`), `settings.json` was deleted, or JSON is invalid, do NOT touch `.vscode/settings.json` on disk so `changed` reports it and the round is discarded.
  - Note: verify whether `scripts/resume_context.py` or `run_external_review.py` has any pre-existing ruff lint issues before editing; keep edits surgical and ensure `ruff check`, `ruff format --check`, and `mypy` pass cleanly across all 3 Allowed files in `V4`.

## Definition of Done

- [ ] `scripts/resume_context.py::sync_window_title()` skips `-slot-<N>` pool worktrees without creating or mutating `.vscode/settings.json` (V2, V3, V5)
- [ ] `run_external_review.py` snapshots `.vscode/settings.json` across `cmd_principal`, `cmd_diff`, and `run_round` and mandatorily restores `before_vscode_settings` (or unlinks newly created title-only file) on benign `"window.title"`-only mutations so `git status --porcelain -uno` is empty, while preserving dirty files and discarding non-`"window.title"` mutations (V2, V3, V5)
- [ ] All 3 assigned scenarios (`GFHS-HP-03`, `GFHS-EC-03`, `GFHS-ST-01`) pass with JUnit XML written to `build/test-results/gfhs_task_02.xml` (V2, V5)
- [ ] Existing `test_resume_context.py`, `test_run_external_review.py`, and `test_urc_external_review_integration.py` regression suites pass (V3)
- [ ] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed Python files (V4)

## Dependencies & Blockers

- None (Wave 1 root task, parallel with Task 01).

## References & Rollback

- Reference HLD: [gate4_fast_path_and_host_semaphore.md](gate4_fast_path_and_host_semaphore.md)
- Rollback: Revert changes to `scripts/resume_context.py` and `skills/dev-implementation/resources/scripts/run_external_review.py`, and delete `tests/test_gfhs_vscode_settings_guard.py`.
