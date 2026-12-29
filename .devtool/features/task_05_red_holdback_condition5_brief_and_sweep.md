---
id: "task_05_red_holdback_condition5_brief_and_sweep"
status: "todo"
priority: "high"
assignee: null
epic: "obs_batch3_code_fixes"
dueDate: null
created: "2026-12-29T08:35:00+07:00"
modified: "2026-12-29T08:35:00+07:00"
completedAt: null
labels: ["architecture", "testing", "lifecycle"]
order: "05"
review_tier: "full"
---

# Task 05: RED Hold-Back, Condition 5, Fix-Planner Brief, Sweep and sys.path Isolation

## Epic Reference

- **HLD**: [obs_batch3_code_fixes.md](../epic/obs_batch3_code_fixes/obs_batch3_code_fixes.md)
- **Source Spec**: [2026-12-28-obs-batch3-code-fixes-design.md](../epic/obs_batch3_code_fixes/2026-12-28-obs-batch3-code-fixes-design.md)
- **BDD Suite**: [bdd_scenarios.md](../epic/obs_batch3_code_fixes/bdd_scenarios.md)
- **Observations**: `#2544`, `#2631`, `#2611`

## Requirement Analysis

1. **`#2544` — Ancestor Condition 5 exemption, `red --hold-back`, `fix-planner` standing questions, and `strict=False` JSON:**
   - In `skills/dev-implementation/resources/scripts/task_contract.py` (`evaluate_done_gate` Condition 5): allow `red.head` when it is a linear ancestor of `verify.head` (`<= 20` commits), intervening commits touch **none** of the task's `Allowed files`, and `RED` rows are unchanged.
   - In `skills/dev-implementation/resources/scripts/run_task_checks.py`: add repeatable `--hold-back <path>` option on the `red` subcommand. For each held-back path:
     - Compute its pre-run SHA-256 and back up its bytes to a temporary directory outside the repo.
     - If tracked in `HEAD`, restore the `HEAD` version during `RED`; if **untracked** (not in `HEAD`), temporarily remove it from the worktree during `RED`.
     - Inside `try ... finally`, restore every held-back file to its original path and verify the restored SHA-256 matches the pre-run digest (never losing uncommitted edits on failure or exception).
   - In `scripts/resume_context.py`: append the two standing regression questions (`"Is the root cause in product code, the test double, or both? Why did earlier tasks' Verification rows not catch it? Note: a revert that makes a test pass names a trigger, not a cause."`) to the `fix-planner` brief, and pass `strict=False` to `json.loads` in the subagent JSON extractor (`~L633`).
2. **`#2631` — Print commits outside tasks above unswept observations in `sweep-observations --list`:**
   - Update `skills/dev-implementation/resources/scripts/manage_worker_pool.py` (`sweep_observations` and CLI `--list`) to compute commits outside task commits against `--base` (defaulting to main/develop merge-base) and print a `Commits outside tasks:` section (short SHA + subject) above the unswept observations list (and include `"commits_outside_tasks"` in JSON output).
3. **`#2611` — Clean `sys.path` isolation when loading kit modules from temp worktrees & multi-suite design rule:**
   - Ensure helper imports in `audit_epic.py`, `run_task_checks.py`, and `evals/claim-evidence-rules/run_scenarios.py` do not permanently pollute `sys.path` with temporary worktree directories (use a scoped `try ... finally` removal for dynamic sibling `sys.path` insertions so a temporary copy's directories never leak to subsequent test files in the same pytest process).
   - Add one concise rule to `skills/dev-designer/references/verification-row-grammar.md` stating that a `REGRESSION` row joining multiple test suites must be run once on the base branch before freezing (or split into one row per suite).

## Impact Analysis & Blast Radius

- `skills/dev-implementation/resources/scripts/task_contract.py` (L1490-L1535 & L1690-L1715: `_is_devtool_only_ancestor`, Condition 5)
- `skills/dev-implementation/resources/scripts/run_task_checks.py` (L1140-L1358: `red` `--hold-back` CLI arg & `try ... finally` backup/restore/SHA check; L1284-L1292: scoped `sys.path`)
- `scripts/resume_context.py` (L625-L638: JSON block extractor `strict=False`; L3864-L3871: `fix-planner` brief text)
- `skills/dev-implementation/resources/scripts/manage_worker_pool.py` (L4120-L4200 & L4765-L4805: `sweep_observations` out-of-task commits)
- `skills/dev-implementation/resources/scripts/audit_epic.py` (L30-L40, L548-L558, L1112-L1120: scoped `sys.path`)
- `evals/claim-evidence-rules/run_scenarios.py` (L554-L565: scoped `sys.path`)
- `skills/dev-designer/references/verification-row-grammar.md` (add multi-suite regression verification rule)
- Downstream regression suites: `skills/dev-implementation/resources/scripts/test_run_task_checks.py`, `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`, `scripts/test_resume_context.py`.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `skills/dev-implementation/resources/scripts/run_task_checks.py`
- `scripts/resume_context.py`
- `skills/dev-implementation/resources/scripts/manage_worker_pool.py`
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `evals/claim-evidence-rules/run_scenarios.py`
- `skills/dev-designer/references/verification-row-grammar.md`
- `tests/test_ob3_task_checks_and_sweep_integration.py` (new)

Read-only context:
- `skills/dev-implementation/resources/scripts/test_run_task_checks.py`
- `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`
- `scripts/test_resume_context.py`

## Decisions Already Made

- **Source (`task_contract.py:1490-1535,1693-1710`)**: Keep `_is_devtool_only_ancestor` intact and add `_is_non_allowed_ancestor(root, red_head, verify_head, allowed_patterns, max_commits=20)` verifying `red_head` is a linear ancestor within `max_commits` and no path changed in `git diff --name-only red_head..verify_head` matches any task `Allowed files` entry. Condition 5 passes when either `_is_devtool_only_ancestor` OR `_is_non_allowed_ancestor` holds alongside `_red_rows_match_table(rows, red)`.
- **New contract (`#2544` hold-back flag, `LCD-3`)**: Add a repeatable `--hold-back <path>` argument to the `red` mode of `run_task_checks.py` that rejects missing paths or paths escaping the repo root, backs up bytes + SHA-256 into `tempfile.TemporaryDirectory`, restores `HEAD` via `git checkout HEAD -- <p>` for tracked files or `unlink()` for untracked files, runs `RED`, and restores every backed-up file inside `finally` asserting matching SHA-256.
- **Source (`manage_worker_pool.py:4120-4200,4765-4805`)**: Reuse commit-outside-task detection logic (commits on `base..HEAD` whose subject does not match `[EPIC] Complete task_*` / task merge / audit / bookkeeping) and print them above unswept notes in `sweep-observations --list`.
- **New contract (`#2611`)**: Wrap dynamic `sys.path.insert(0, ...)` calls in `audit_epic.py`, `run_task_checks.py`, and `evals/claim-evidence-rules/run_scenarios.py` so any path newly inserted for an import is removed in `finally` when the import completes.

### BDD SCENARIOS

Covers: OB3-HP-05, OB3-EC-04, OB3-AR-01

```gherkin
Scenario: [OB3-HP-05] [Tier C - Integration] Ancestor Condition 5 accepts non-overlapping commits and sweep-observations lists out-of-task commits
  Given an epic task with RED recorded on an ancestor commit and intervening commits touching none of the task Allowed files
  When evaluate_done_gate checks Condition 5 with unchanged RED rows
  Then Condition 5 passes without requiring a redundant RED run
  And manage_worker_pool.py sweep-observations --list prints commits outside tasks with short SHA and subject above unswept observations

Scenario: [OB3-EC-04] [Tier C - Integration] run_task_checks.py red --hold-back handles both tracked-modified and untracked files safely
  Given a worktree with both a modified tracked file and a newly created untracked file passed to red --hold-back
  When run_task_checks.py red --hold-back executes the RED command
  Then the tracked file temporarily reverts to HEAD and the untracked file temporarily moves outside the worktree during RED
  And both files are restored byte-identically with matching SHA-256 digests in try/finally even if RED fails or raises

Scenario: [OB3-AR-01] [Tier C - Integration] Loading kit modules from a temporary worktree does not leak temporary directories on sys.path
  Given a test process that imports kit modules (audit_epic, run_task_checks, run_scenarios) from a temporary worktree copy
  When the import or helper invocation finishes
  Then no temporary worktree directory remains appended or prepended in sys.path for subsequent test files
```

## Verification

| ID | Phase | Command | Expect | Needs |
|---|---|---|---|---|
| V1 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_task_checks_and_sweep_integration.py::test_ob3_hp_05_condition5_ancestor_and_sweep_commits` | exit 1; contains "FAILED" | — |
| V2 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_task_checks_and_sweep_integration.py::test_ob3_ec_04_red_hold_back_tracked_and_untracked` | exit 1; contains "FAILED" | — |
| V3 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_task_checks_and_sweep_integration.py::test_ob3_ar_01_temp_worktree_import_no_sys_path_leak` | exit 1; contains "FAILED" | — |
| V4 | GREEN | `python3 -m pytest -q --tb=short tests/test_ob3_task_checks_and_sweep_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short skills/dev-implementation/resources/scripts/test_run_task_checks.py skills/dev-implementation/resources/scripts/test_manage_worker_pool.py && python3 -m unittest scripts/test_resume_context.py` | exit 0; contains "OK" | — |
| V6 | TIER-B | `ruff format --check skills/dev-implementation/resources/scripts/task_contract.py skills/dev-implementation/resources/scripts/run_task_checks.py scripts/resume_context.py skills/dev-implementation/resources/scripts/manage_worker_pool.py skills/dev-implementation/resources/scripts/audit_epic.py evals/claim-evidence-rules/run_scenarios.py tests/test_ob3_task_checks_and_sweep_integration.py && ruff check skills/dev-implementation/resources/scripts/task_contract.py skills/dev-implementation/resources/scripts/run_task_checks.py scripts/resume_context.py skills/dev-implementation/resources/scripts/manage_worker_pool.py skills/dev-implementation/resources/scripts/audit_epic.py evals/claim-evidence-rules/run_scenarios.py tests/test_ob3_task_checks_and_sweep_integration.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/web-quality-check/resources/scripts/run_safe_node_test.py skills/web-quality-check/resources/scripts/check_test_memory_hygiene.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py skills/dev-implementation/resources/scripts/task_contract.py skills/dev-implementation/resources/scripts/run_task_checks.py scripts/resume_context.py skills/dev-implementation/resources/scripts/manage_worker_pool.py skills/dev-implementation/resources/scripts/audit_epic.py evals/claim-evidence-rules/run_scenarios.py tests/test_ob3_task_checks_and_sweep_integration.py --ignore-missing-imports` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ob3_task_checks_and_sweep_integration.py --junitxml=build/test-results/task_05_ob3.xml` | exit 0; results build/test-results/task_05_ob3.xml | — |

## Stop and Report If

- Any file outside `Allowed files` needs to be edited to make tests pass.
- `run_task_checks.py red --hold-back` fails to restore an untracked or tracked file on error.
- Removing a `sys.path` entry breaks a lazy import inside `audit_epic.py` or `run_task_checks.py`.
- Any pre-existing test in `test_run_task_checks.py`, `test_manage_worker_pool.py`, or `test_resume_context.py` fails.
- Verification requires weakening an existing assertion.

## Dependencies & Blockers

- Blocked by: [Task 01](../epic/obs_batch3_code_fixes/task_01_profile_masking_exposure_and_rebind.md) (shared `run_task_checks.py`)

## Definition of Done

- [ ] Condition 5 accepts linear ancestor `red.head` when intervening commits touch no `Allowed files` and `RED` rows match (V1, V4, V5, V7)
- [ ] `run_task_checks.py red --hold-back` safely backs up and restores both tracked-modified and untracked files in `try ... finally` with SHA-256 verification (V2, V4, V7)
- [ ] `resume_context.py` includes standing regression questions in `fix-planner` brief and parses subagent JSON with `strict=False` (V1, V4, V5, V7)
- [ ] `manage_worker_pool.py sweep-observations --list` prints out-of-task commits above unswept observations (V1, V4, V5, V7)
- [ ] Temporary worktree imports of `audit_epic`, `run_task_checks`, and `run_scenarios` leave no leaked paths on `sys.path`, and `verification-row-grammar.md` documents multi-suite regression verification (V3, V4, V7)
- [ ] Regression suites and TIER-B ruff checks pass cleanly (V5, V6)
- [ ] Human review of Batch 3 code fixes completes (Gate 5)
