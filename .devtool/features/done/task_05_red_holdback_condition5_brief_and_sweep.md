---
id: "task_05_red_holdback_condition5_brief_and_sweep"
status: "done"
priority: "high"
assignee: null
epic: "obs_batch3_code_fixes"
dueDate: null
created: "2026-12-29T08:35:00+07:00"
modified: "2026-12-29T02:38:08Z"
completedAt: "2026-12-29T02:38:08Z"
labels: ["architecture", "testing", "lifecycle"]
order: "05"
review_tier: "full"
---

# Task 05: RED Hold-Back, Condition 5, Fix-Planner Brief, Sweep and sys.path Isolation

## Epic Reference

- **HLD**: [obs_batch3_code_fixes.md](../../epic/obs_batch3_code_fixes/obs_batch3_code_fixes.md)
- **Source Spec**: [2026-12-28-obs-batch3-code-fixes-design.md](../../epic/obs_batch3_code_fixes/2026-12-28-obs-batch3-code-fixes-design.md)
- **BDD Suite**: [bdd_scenarios.md](../../epic/obs_batch3_code_fixes/bdd_scenarios.md)
- **Observations**: `#2544`, `#2631`, `#2611`

## Requirement Analysis

1. **`#2544` — Ancestor Condition 5 exemption, recoverable index-preserving `red --hold-back`, and `fix-planner` standing questions:**
   - In `skills/dev-implementation/resources/scripts/task_contract.py` (`evaluate_done_gate` Condition 5): allow `red.head` when it is a linear ancestor of `verify.head` (`<= 20` commits) and **every intervening commit inspected individually** (mirroring `task_contract.py:1541` `_is_devtool_only_ancestor` via `git rev-list --first-parent` + per-commit `diff-tree` union of changed paths, so a modify-then-revert of an Allowed file is rejected) touches **none** of the task's `Allowed files`, and `RED` rows are unchanged.
   - In `skills/dev-implementation/resources/scripts/run_task_checks.py`: add repeatable `--hold-back <path>` option on the `red` subcommand. For each held-back path:
     - Persist worktree bytes, file mode, SHA-256 digest, and tracked/untracked state inside a recoverable backup directory with a `manifest.json` recovery manifest outside the worktree (never using `git checkout HEAD -- <p>`, which would destroy staged index entries!).
     - For tracked files, overwrite only the worktree file bytes with `git show HEAD:<p>` (preserving index state and mode); for untracked/staged-new files absent from `HEAD`, temporarily unlink the worktree file without altering the index.
     - Install `SIGTERM`/`SIGINT` handlers to restore before exiting, verify restored SHA-256 digests and file modes in `try ... finally`, and **retain** the backup directory + `manifest.json` (printing recovery instructions) if any restoration fails rather than deleting backups prematurely.
   - In `scripts/resume_context.py`: append the two standing regression questions (`"Is the root cause in product code, the test double, or both? Why did earlier tasks' Verification rows not catch it? Note: a revert that makes a test pass names a trigger, not a cause."`) to the `fix-planner` brief (`L3864-L3871`). *(Note: fenced JSON `strict=False` belongs to `lifecycle_runner.py:623-636` in Task 04, not `_parse_gate_ledger_jsonl_text` in `resume_context.py`.)*
2. **`#2631` — Print commits outside tasks above unswept observations in `sweep-observations --list`:**
   - Update `skills/dev-implementation/resources/scripts/manage_worker_pool.py` (`sweep_observations` and CLI `--list`) to reuse `audit_epic.py:685-715`'s evidence-based commit ownership classification (`task_commits` = commits touching `.devtool/epic/<epic_dir>/evidence/`, outside = non-task commits touching any path outside `.devtool/`) against `--base`, printing a `Commits outside tasks:` section (short SHA + subject) above unswept observations (and `"commits_outside_tasks"` in JSON output).
3. **`#2611` — Origin-aware module loading & `sys.path` isolation across worktrees + multi-suite design rule:**
   - Update `audit_epic.py`, `run_task_checks.py`, `prove_epic_tests.py`, `sync_task_status.py`, and `evals/claim-evidence-rules/run_scenarios.py` so dynamic helper imports scope `sys.path` in `try ... finally` AND use origin-aware loading (`spec_from_file_location` or verifying `sys.modules[name].__file__` originates from the active worktree rather than reusing a cached module from another temporary worktree).
   - Add one concise rule to `skills/dev-designer/references/verification-row-grammar.md` stating that a `REGRESSION` row joining multiple test suites must be run once on the base branch before freezing (or split into one row per suite).

## Impact Analysis & Blast Radius

- `skills/dev-implementation/resources/scripts/task_contract.py` (L1490-L1550 & L1690-L1715: `_is_devtool_only_ancestor`, per-commit `_is_non_allowed_ancestor`, Condition 5)
- `skills/dev-implementation/resources/scripts/run_task_checks.py` (L1140-L1358: `red` `--hold-back` index-preserving backup/manifest/signal recovery; L1284-L1292: origin-aware scoped `sys.path`)
- `scripts/resume_context.py` (L3864-L3871: `fix-planner` standing regression questions)
- `skills/dev-implementation/resources/scripts/manage_worker_pool.py` (L4120-L4200 & L4765-L4805: `sweep_observations` reusing `audit_epic.py` evidence-based outside-commit classification)
- `skills/dev-implementation/resources/scripts/audit_epic.py` (L30-L40, L548-L558, L685-L720, L1112-L1120: origin-aware scoped `sys.path` & reusable outside-commit helper)
- `skills/dev-implementation/resources/scripts/prove_epic_tests.py` (L35-L42, L260-L266: origin-aware scoped `sys.path`)
- `skills/dev-implementation/resources/scripts/sync_task_status.py` (L44-L52, L2313-L2320: origin-aware scoped `sys.path`)
- `evals/claim-evidence-rules/run_scenarios.py` (L554-L565: origin-aware scoped `sys.path`)
- `skills/dev-designer/references/verification-row-grammar.md` (add multi-suite regression verification rule)
- Downstream regression suites: `skills/dev-implementation/resources/scripts/test_run_task_checks.py`, `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`, `scripts/test_resume_context.py`.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `skills/dev-implementation/resources/scripts/run_task_checks.py`
- `scripts/resume_context.py`
- `skills/dev-implementation/resources/scripts/manage_worker_pool.py`
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `skills/dev-implementation/resources/scripts/prove_epic_tests.py`
- `skills/dev-implementation/resources/scripts/sync_task_status.py`
- `evals/claim-evidence-rules/run_scenarios.py`
- `skills/dev-designer/references/verification-row-grammar.md`
- `tests/test_ob3_task_checks_and_sweep_integration.py` (new)
- `tests/test_tpdr_done_gate_and_scope_integration.py` (amend) — #2544 relaxes Condition 5 to exempt intervening commits touching only non-Allowed files; include src/extra.py in the test task's Allowed files so the src-to-.devtool --no-renames guard holds under the new contract
- `tests/test_gpr_evidence_rules_integration.py` (amend) — #2544 relaxes Condition 5 to exempt intervening commits touching only non-Allowed files; update with_source case to touch Allowed file src/app.py alongside .agents/contract_sync.json so mixed-commit rejection holds under the new contract

Read-only context:
- `skills/dev-implementation/resources/scripts/test_run_task_checks.py`
- `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`
- `scripts/test_resume_context.py`

## Decisions Already Made

- **Source (`task_contract.py:1490-1545,1693-1710`)**: Keep `_is_devtool_only_ancestor` intact and add `_is_non_allowed_ancestor(root, red_head, verify_head, allowed_patterns, max_commits=20)` inspecting every intervening commit individually (`git rev-list --first-parent` + per-commit `diff-tree` union of changed paths, matching L1541) so a modify-then-revert of an Allowed file is rejected. Condition 5 passes when either `_is_devtool_only_ancestor` OR `_is_non_allowed_ancestor` holds alongside `_red_rows_match_table(rows, red)`.
- **New contract (`#2544` hold-back flag, `LCD-3`)**: Add a repeatable `--hold-back <path>` argument to the `red` mode of `run_task_checks.py` that rejects missing paths or paths escaping the repo root, writes worktree bytes + file mode + SHA-256 + `manifest.json` into a persistent backup dir outside the worktree, replaces **only worktree content** via `git show HEAD:<p>` for tracked files (preserving git index entries) or unlinks untracked/staged-new files, installs `SIGTERM`/`SIGINT` handlers to restore before exiting, verifies restored SHA-256 digests and modes in `finally`, and retains the backup dir + manifest whenever any restoration fails.
- **Source (`audit_epic.py:685-720`, `manage_worker_pool.py:4120-4200,4765-4805`)**: Reuse `audit_epic.py`'s evidence-based commit ownership classification (non-task commits touching any path outside `.devtool/`, never subject-regex heuristics) and print them above unswept notes in `sweep-observations --list`.
- **New contract (`#2611`)**: Use origin-aware module loading (`spec_from_file_location` / `__file__` origin verification so worktree B never reuses worktree A's cached `sys.modules` entry) alongside `try ... finally` `sys.path` restoration across `audit_epic.py`, `run_task_checks.py`, `prove_epic_tests.py`, `sync_task_status.py`, and `evals/claim-evidence-rules/run_scenarios.py`.

### BDD SCENARIOS

Covers: OB3-HP-05, OB3-EC-04, OB3-AR-01

```gherkin
Scenario: [OB3-HP-05] [Tier C - Integration] Ancestor Condition 5 inspects each intervening commit and sweep-observations reuses evidence-based outside-commit classification
  Given an epic task with RED recorded on an ancestor commit and intervening commits inspected individually against task Allowed files
  When evaluate_done_gate checks Condition 5 with unchanged RED rows
  Then Condition 5 passes when no intervening commit touched Allowed files and rejects a modify-then-revert sequence on an Allowed file
  And manage_worker_pool.py sweep-observations --list reuses evidence-based commit ownership to print outside commits (including misleadingly titled fix commits) above unswept observations

Scenario: [OB3-EC-04] [Tier C - Integration] run_task_checks.py red --hold-back preserves index state and recovers on failure or SIGTERM
  Given a worktree with partially staged files, staged additions, and untracked files passed to red --hold-back
  When run_task_checks.py red --hold-back executes RED or receives SIGTERM or encounters a restoration failure
  Then git index entries and file modes remain untouched while worktree bytes are held back via a recoverable backup manifest
  And all files are restored with matching SHA-256 digests on normal exit or SIGTERM while failed restoration retains the backup directory and manifest

Scenario: [OB3-AR-01] [Tier C - Integration] Loading kit modules from temporary worktrees preserves sys.path and loads origin-accurate modules across two worktrees
  Given a test process that loads kit modules (audit_epic, run_task_checks, prove_epic_tests, sync_task_status, run_scenarios) from temporary worktree A and then temporary worktree B
  When each import or helper invocation finishes
  Then no temporary worktree directory remains in sys.path and worktree B loads modules whose __file__ originates from worktree B rather than cached worktree A modules
```

## Verification

| ID | Phase | Command | Expect | Needs |
|---|---|---|---|---|
| V1 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_task_checks_and_sweep_integration.py::test_ob3_hp_05_condition5_ancestor_and_sweep_commits` | exit 1; contains "FAILED" | — |
| V2 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_task_checks_and_sweep_integration.py::test_ob3_ec_04_red_hold_back_tracked_and_untracked` | exit 1; contains "FAILED" | — |
| V3 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_task_checks_and_sweep_integration.py::test_ob3_ar_01_temp_worktree_import_no_sys_path_leak` | exit 1; contains "FAILED" | — |
| V4 | GREEN | `python3 -m pytest -q --tb=short tests/test_ob3_task_checks_and_sweep_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short skills/dev-implementation/resources/scripts/test_run_task_checks.py skills/dev-implementation/resources/scripts/test_manage_worker_pool.py && python3 -m unittest scripts/test_resume_context.py` | exit 0; contains "OK" | — |
| V6 | TIER-B | `ruff format --check skills/dev-implementation/resources/scripts/task_contract.py skills/dev-implementation/resources/scripts/run_task_checks.py scripts/resume_context.py skills/dev-implementation/resources/scripts/manage_worker_pool.py skills/dev-implementation/resources/scripts/audit_epic.py skills/dev-implementation/resources/scripts/prove_epic_tests.py skills/dev-implementation/resources/scripts/sync_task_status.py evals/claim-evidence-rules/run_scenarios.py tests/test_ob3_task_checks_and_sweep_integration.py && ruff check skills/dev-implementation/resources/scripts/task_contract.py skills/dev-implementation/resources/scripts/run_task_checks.py scripts/resume_context.py skills/dev-implementation/resources/scripts/manage_worker_pool.py skills/dev-implementation/resources/scripts/audit_epic.py skills/dev-implementation/resources/scripts/prove_epic_tests.py skills/dev-implementation/resources/scripts/sync_task_status.py evals/claim-evidence-rules/run_scenarios.py tests/test_ob3_task_checks_and_sweep_integration.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/web-quality-check/resources/scripts/run_safe_node_test.py skills/web-quality-check/resources/scripts/check_test_memory_hygiene.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py skills/dev-implementation/resources/scripts/task_contract.py skills/dev-implementation/resources/scripts/run_task_checks.py scripts/resume_context.py skills/dev-implementation/resources/scripts/manage_worker_pool.py skills/dev-implementation/resources/scripts/audit_epic.py skills/dev-implementation/resources/scripts/prove_epic_tests.py skills/dev-implementation/resources/scripts/sync_task_status.py evals/claim-evidence-rules/run_scenarios.py tests/test_ob3_task_checks_and_sweep_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ob3_task_checks_and_sweep_integration.py --junitxml=build/test-results/task_05_ob3.xml` | exit 0; results build/test-results/task_05_ob3.xml | — |

## Stop and Report If

- Any file outside `Allowed files` needs to be edited to make tests pass.
- `run_task_checks.py red --hold-back` fails to restore an untracked or tracked file on error.
- Removing a `sys.path` entry breaks a lazy import inside `audit_epic.py` or `run_task_checks.py`.
- Any pre-existing test in `test_run_task_checks.py`, `test_manage_worker_pool.py`, or `test_resume_context.py` fails.
- Verification requires weakening an existing assertion.

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/obs_batch3_code_fixes/task_01_profile_masking_exposure_and_rebind.md) (shared `run_task_checks.py`)

## Definition of Done

- [x] Condition 5 accepts linear ancestor `red.head` when intervening commits touch no `Allowed files` and `RED` rows match (V1, V4, V5, V7) — exit 0; V1 red 1 failed, V4 3 passed, V5 OK, V7 3 passed
- [x] `run_task_checks.py red --hold-back` safely backs up and restores both tracked-modified and untracked files in `try ... finally` with SHA-256 verification (V2, V4, V7) — exit 0; V2 red 1 failed, V4 3 passed, V7 3 passed
- [x] `resume_context.py` includes standing regression questions in `fix-planner` brief (V1, V4, V5, V7) — exit 0; V1 red 1 failed, V4 3 passed, V5 OK, V7 3 passed
- [x] `manage_worker_pool.py sweep-observations --list` prints out-of-task commits above unswept observations (V1, V4, V5, V7) — exit 0; V1 red 1 failed, V4 3 passed, V5 OK, V7 3 passed
- [x] Temporary worktree imports of `audit_epic`, `run_task_checks`, and `run_scenarios` leave no leaked paths on `sys.path`, and `verification-row-grammar.md` documents multi-suite regression verification (V3, V4, V7) — exit 0; V3 red 1 failed, V4 3 passed, V7 3 passed
- [x] Regression suites and TIER-B ruff checks pass cleanly (V5, V6) — exit 0; V5 OK, V6 ruff+mypy 22 source files
- [ ] Human review of Batch 3 code fixes completes (Gate 5)
