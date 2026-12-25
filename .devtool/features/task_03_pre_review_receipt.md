---
id: "task_03_pre_review_receipt"
status: "todo"
priority: "high"
assignee: null
epic: "gate_parity_round2"
dueDate: null
created: "2026-12-25T00:00:00Z"
modified: "2026-12-25T00:00:00Z"
completedAt: null
labels: ["feature", "contract"]
order: "a03"
review_tier: "full"
---

# Task 03: Pre-Review Receipt

Epic: [gate_parity_round2](../epic/gate_parity_round2/gate_parity_round2.md)

## Requirement Analysis

The gate before the review runs the smaller profile today, so its receipt can neither admit a review on full checks nor be reused afterwards (Unit 2 of the spec). This task changes the receipt and the entry of the review:

1. **A mark of its own**: `--mark-pre-review-complete` sets `pre_review_complete: true` after the same checks as `--mark-gate4-complete`, and leaves `gate4_complete` false (`[SE-01]`).
2. **Rebind after the review**: `--rebind-if-code-unchanged` accepts a receipt with either mark and sets `gate4_complete` when it was not set.
3. **Entry of the review**: round 1 of an epic's code review needs an `epic` receipt for HEAD. A `pr` receipt is refused with the command to run.

## Files

Allowed files:
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `tests/test_g4t_pre_review_gate.py` (amend) — `test_g4t_st_06_code_review_starts_only_on_a_sha_with_a_quality_receipt` admits a review with a `pr` receipt, which decision D2 ends
- `tests/test_erif_e2e_acceptance_integration.py` (amend) — `test_erif_hp_07_developer_note_all_5_modes_and_agy_plan_mode_effort_hygiene` writes three `pr` receipts to admit its reviews
- `tests/test_gpr_pre_review_receipt_integration.py` (new)

Read-only context:
- `.devtool/epic/gate_parity_round2/gate_parity_round2.md`
- `.devtool/epic/gate_parity_round2/bdd_scenarios.md`
- `.devtool/epic/gate_parity_round2/2026-12-25-gate-parity-round2-design.md`
- `tests/gpr_support.py` (new)
- `tests/vint_support.py`
- `skills/dev-implementation/resources/scripts/sync_task_status.py`
- `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Three readers take `gate4_complete: true` as "reviewed": `_is_gate4_receipt_certified_for_head` in `sync_task_status.py`, `_has_valid_post_rebase_receipt` in `integrate_branch.py` and the receipt check in `lifecycle_runner.py`. They do not change, and they must refuse the receipt until the rebind (`LCD-3`).
- The rebind does not look at the review itself. The runner checks the review record and the audit before it (`task_05`), and the texts give the same order (`task_07`).
- `skills/dev-implementation/resources/scripts/run_external_review.py` is not formatted on `main`. Do not run `ruff format` on it.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `0689f829`; an earlier task may have moved them, the symbol names stay):
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py`: `mark_gate4_complete_on_receipt` (`L1622-L1726`), `rebind_gate4_receipt_if_code_unchanged` (`L1796-L1985`), `main` (`L4496-L4778`, mode group).
  - `skills/dev-implementation/resources/scripts/run_external_review.py`: `_has_passing_receipt` (`L7253-L7268`), `run` (`L7628-L8130`, receipt refusal), `main` (`L10602-L10811`, help of `--no-receipt-check`).
  - `tests/test_g4t_pre_review_gate.py`: `test_g4t_st_06_code_review_starts_only_on_a_sha_with_a_quality_receipt` (`L180-L218`).
  - `tests/test_erif_e2e_acceptance_integration.py`: `test_erif_hp_07_developer_note_all_5_modes_and_agy_plan_mode_effort_hygiene` (`L595-L800`, receipts at `L626`, `L684` and `L733`).
- **Downstream Callers**: `lifecycle_runner.py` calls `mark_gate4_complete_on_receipt` and starts the rebind; nothing else calls `_has_passing_receipt`. Suites: the ones in the rows V3 to V5. Suites that name a changed symbol: `tests/test_dwpc_clean_tree_and_headless_env.py`, `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_phase2b_cli_and_stage4.py`, `tests/test_v142_review_contracts_and_title.py`, `tests/test_vint_e2e_acceptance.py`, `tests/test_vint_gate4_binding_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: GPR-HP-03, GPR-EC-03, GPR-ST-03, GPR-AR-03, GPR-FR-03

```gherkin
Scenario: [GPR-HP-03] [Tier C - Integration] the full gate before the review is completed by the rebind after it
Given the epic branch with a changed "src/app.py", a passing epic run and the proof
When "--mark-pre-review-complete --base-ref main" runs, a commit adds ".devtool/epic/demo/review_results.md", and "--rebind-if-code-unchanged --profile epic --base-ref main" runs
Then both commands exit 0; after the first the receipt has "pre_review_complete" true, "gate4_complete" false and no "gate4_completed_at"; after the second it has "gate4_complete" true, "repository_sha" equal to HEAD and "rebound_from_sha" equal to the commit before

Scenario: [GPR-EC-03] [Tier C - Integration] only the full profile admits the first review round
Given the epic branch with a passing receipt for HEAD, first of the profile "pr" and then of the profile "epic"
When "run_external_review.py run --epic-dir demo --base main" runs with a stub reviewer in each case
Then the first run exits 2, starts no reviewer, and stderr contains "no passing epic quality receipt for HEAD" and "--profile epic --execute --base-ref main"; the second run starts the reviewer

Scenario: [GPR-ST-03] [Tier C - Integration] nobody takes the gate before the review for the final one
Given the epic branch with a passing epic run and the proof
When "--mark-pre-review-complete" runs, a commit adds ".devtool/epic/demo/review_results.md", and "--rebind-if-code-unchanged" runs
Then "_is_gate4_receipt_certified_for_head" of "sync_task_status.py" and "_has_valid_post_rebase_receipt" of "integrate_branch.py" return False after the mark and True after the rebind

Scenario: [GPR-AR-03] [Tier C - Integration] a receipt is not rebound over changed code or without a mark
Given the epic branch with a passing epic run and the proof, first without any mark, and then marked with "--mark-pre-review-complete" and followed by a commit that changes "src/app.py"
When "--rebind-if-code-unchanged --profile epic --base-ref main" runs in each case
Then both exit 1 with the status "REBIND_INELIGIBLE", the reasons are "gate4_incomplete" and "non_metadata_paths_changed: src/app.py", and the receipt is byte-identical after each of the two calls

Scenario: [GPR-FR-03] [Tier C - Integration] the mark before the review is as strict as the final one
Given the epic branch with a passing epic run, and three cases: no proof; the proof and an uncommitted change of "src/app.py"; and the proof with a receipt of the profile "pr"
When "--mark-pre-review-complete --base-ref main" runs in each case
Then each exits 1 and names "negative_proof_missing", "dirty_working_tree: src/app.py" and "receipt_profile_not_epic", and the receipt has no key "pre_review_complete"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gpr_pre_review_receipt_integration.py::test_gpr_hp_03_the_gate_before_the_review_is_completed_by_the_rebind` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gpr_pre_review_receipt_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_pre_review_gate.py tests/test_vint_gate4_binding_integration.py tests/test_vlh_rebind_critic_metadata_integration.py tests/test_gfhs_fast_path_and_runner.py tests/test_dtf_receipt_reuse_integration.py tests/test_polyglot_gate4.py tests/test_qgcch_polyglot_runner_integration.py tests/test_dwpc_clean_tree_and_headless_env.py tests/test_phase2b_cli_and_stage4.py tests/test_v142_review_contracts_and_title.py tests/test_vint_e2e_acceptance.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_erif_e2e_acceptance_integration.py tests/test_vlh_review_dirty_check_integration.py tests/test_rpe_review_exhaustion.py tests/test_mrtr_cross_family_routing_integration.py tests/test_erif_scope_and_revision_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_run_external_review.py` | exit 0; contains "passed" | — |
| V6 | TIER-B | `ruff check skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/dev-implementation/resources/scripts/run_external_review.py tests/test_g4t_pre_review_gate.py tests/test_erif_e2e_acceptance_integration.py tests/test_gpr_pre_review_receipt_integration.py && ruff format --check skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_g4t_pre_review_gate.py tests/test_erif_e2e_acceptance_integration.py tests/test_gpr_pre_review_receipt_integration.py && mypy skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/dev-implementation/resources/scripts/run_external_review.py tests/test_g4t_pre_review_gate.py tests/test_erif_e2e_acceptance_integration.py tests/test_gpr_pre_review_receipt_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gpr-task-03.xml tests/test_gpr_pre_review_receipt_integration.py` | exit 0; results build/test-results/gpr-task-03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`verify_polyglot_registry.py:1622`)**: `mark_gate4_complete_on_receipt` gains the last keyword `pre_review: bool = False`. All checks and refusal reasons stay in place for both values. With `pre_review` the function sets `updated["pre_review_complete"] = True`, does not touch `gate4_complete` and `gate4_completed_at`, and returns `"gate4_complete": False`. Without it nothing changes.
- **New contract (command line)**: `--mark-pre-review-complete` joins the exclusive group of `--mark-gate4-complete`. Both take the same path in `main`, with `require_negative_proof=True` and `pre_review` set from the new option. Exit code and JSON on stdout are those of today.
- **Source (`rebind_gate4_receipt_if_code_unchanged`, reason `gate4_incomplete`)**: the function refuses with `gate4_incomplete` only when neither `gate4_complete` nor `pre_review_complete` is `True`. All later checks stay (profile, proof, clean tree, base, metadata paths). Before it writes the receipt it sets `gate4_complete` to `True` and `gate4_completed_at` to the current time when `gate4_complete` was not `True`; `pre_review_complete` stays in the receipt.
- **Source (`run_external_review.py:7253`)**: `_has_passing_receipt` accepts the profile `epic` only. The place and the conditions of the check do not change: round 1 of an epic's code review, unless `--no-receipt-check` is given.
- **New contract (refusal text, exit code `2`)**: ``no passing epic quality receipt for HEAD; run `python3 skills/quality_check/resources/scripts/verify_polyglot_registry.py .agents/quality/check_quality.json --profile epic --execute --base-ref <base>`, or pass --no-receipt-check`` with the value of `--base`, or the text `<base>` when it is not given. The help text of `--no-receipt-check` says `no passing epic quality receipt`.
- **Amended test (`test_g4t_st_06_...`)**: the function keeps its name. The case "`pr` receipt for HEAD" now expects exit `2`, `quality receipt` on stderr and no reviewer; a new case with an `epic` receipt for HEAD follows and admits the reviewer. The rest of the function stays.
- **Amended test (`test_erif_hp_07_...`)**: the three receipts change `"profile": "pr"` to `"profile": "epic"`. No assertion changes.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_gpr_hp_03_...`) and in its docstring (`[GPR-HP-03] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario are parametrised or run in a loop inside it. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`). Repositories, epic runs and receipts come from `tests/gpr_support.py`, the stub reviewer from `_review` of `tests/test_g4t_pre_review_gate.py`.

## Definition of Done

- [ ] `--mark-pre-review-complete` sets only its own key, and a rebind after a metadata commit completes the receipt (V2)
- [ ] The readers of `sync_task_status.py` and `integrate_branch.py` refuse the receipt before the rebind and accept it after (V2)
- [ ] A receipt without a mark, or with changed code behind it, is not rebound and stays byte-identical (V2)
- [ ] The new mark refuses a missing proof, an uncommitted change and a `pr` receipt with the reasons of the old one (V2)
- [ ] A `pr` receipt no longer admits a review, and the refusal names the command (V2, V3)
- [ ] The suites of the callers pass (V3, V4, V5)
- [ ] The static checks pass on the files of this task (V6)
- [ ] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/gpr-task-03.xml` (V7)

## Dependencies & Blockers

- Blocked by: [Task 01](../epic/gate_parity_round2/task_01_base_gate.md)

## References & Rollback

- Reference HLD: [gate_parity_round2.md](../epic/gate_parity_round2/gate_parity_round2.md)
- Reference BDD: [bdd_scenarios.md](../epic/gate_parity_round2/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.
