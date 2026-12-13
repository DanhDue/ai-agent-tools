---
id: "task_16_repair_suites_broken_by_the_new_gates"
status: "done"
priority: "high"
assignee: null
epic: "verification_integrity"
dueDate: null
created: "2026-12-13T19:00:00+07:00"
modified: "2026-12-13T12:04:16Z"
completedAt: "2026-12-13T12:04:16Z"
labels: ["quality_gate", "regression", "tests"]
order: "a16"
review_tier: "full"
---

# Task 16: Repair the Suites the New Gates Broke and Record the Gate 4 Rejection Reason

Epic: [verification_integrity](../../epic/verification_integrity/verification_integrity.md)

## Requirement Analysis

A diagnostic run of the full `scripts/verify.sh` at the epic head `f04c5f19` exits 1. Three groups of pre-existing tests pass at the base commit `81040e19` and fail on the epic branch, because each task ran the suites of its own blast radius and not the full suite (HLD SE-27). Three fixtures copy `task_contract.py` into a scratch repository without `_stack_lifecycle_registry.py`, which it imports since Task 03; a review fixture asserts a clean tree that the audit receipt of Task 10 now dirties; and a fake Gate 4 verifier writes no proof receipt, which `run_gate4` requires since Task 11. In all three the fixture no longer models the product. This task repairs each fixture with inserted lines only, and makes `run_gate4` record its last rejection reason in `last_error`, which stayed empty when every certification attempt was rejected and so hid the cause of the third group. The fourth failure of the diagnostic, the unregistered `tests/test_vint_*.py` files, is Task 14's.

## Files

Allowed files:
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `tests/test_vint_reports_and_briefs_integration.py`
- `tests/test_fpg_runner_personas.py`
- `tests/test_fpg_acceptance.py`
- `tests/test_trc_runner_and_acceptance.py`
- `tests/test_rpe_review_exhaustion.py`
- `tests/test_fam_end_to_end_acceptance.py`

Read-only context:
- `.devtool/epic/verification_integrity/verification_integrity.md`
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `skills/dev-implementation/resources/scripts/sync_task_status.py`
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `tests/vint_support.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:systematic-debugging`, `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Each fixture repair makes the fixture model the product as Tasks 03, 10 and 11 left it; none changes what those tasks were approved with. No assertion is deleted, weakened or reflowed and no test is skipped. The existing-test lock counts an added line as a modification only when it disables a test, so no bullet needs `(amend)`.
- The repaired tests pass at the merge base. The negative-test proof keeps test paths at HEAD and restores production code to the merge base, so a RED row on any of them would pass in the revert run and be `NOT_PROVEN` at Gate 4. They run in the REGRESSION row. The only RED row is the test of the one production change, which fails before the change and at the merge base alike.
- `run_gate4` already computes the rejection reason and returns it, and both of its callers drop it. Recording it at the one exit of `run_gate4` that returns `last_detail` covers both profiles and both callers with a single change.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (7544 lines): `LifecycleRunner.run_gate4` (L4412-L4593), its last statement `return False, last_detail` (L4593); its callers (L1982, L5793) and `save_state` (L1814) are read, not changed.
  - `tests/test_vint_reports_and_briefs_integration.py` (643 lines): one new test after `test_vint_st_08_run_gate4_requires_the_proof_before_certifying` (L466-L490); it uses `make_runner` (L92), `certified_epic` (L394-L414) and `gate4_pass_payload` (L455-L463).
  - `tests/test_fpg_runner_personas.py` (2490 lines), `tests/test_fpg_acceptance.py` (950 lines) and `tests/test_trc_runner_and_acceptance.py` (935 lines): `_copy_dev_impl_scripts` (L113-L126, L173-L186 and L111-L124), one entry inserted after `"_epic_docs.py",` (L117, L177 and L115).
  - `tests/test_rpe_review_exhaustion.py` (1023 lines): `_init_epic_repo` (L46-L82), two lines inserted after the `.gitignore` write (L52-L54).
  - `tests/test_fam_end_to_end_acceptance.py` (784 lines): `_write_producer_gate4_receipt` (L193-L224), lines inserted before `return receipt_path` (L224).
- **Downstream Callers**:
  - `run_gate4`: `tests/test_lifecycle_runner.py`, `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_urc_lifecycle_runner_review_config.py`, `tests/test_fpg_runner_personas.py`, `tests/test_vint_reports_and_briefs_integration.py`; through `LifecycleRunner.run`: `tests/test_fam_end_to_end_acceptance.py`, `tests/test_trc_runner_and_acceptance.py`, `tests/test_fpg_acceptance.py`.
  - The repaired fixtures are local to their files.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: every test of the three failure groups passes, and the recorded rejection reason has one test.

### BDD SCENARIOS

No scenario is assigned to this task; it repairs fixtures of pre-existing suites and adds a diagnostic that no scenario pins (HLD SE-27).

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_reports_and_briefs_integration.py::test_vint_se_27_run_gate4_records_the_rejection_reason_in_last_error` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_reports_and_briefs_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_runner_personas.py && python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_acceptance.py && python3 -m pytest -q --tb=short --maxfail=3 tests/test_trc_runner_and_acceptance.py && python3 -m pytest -q --tb=short --maxfail=3 tests/test_rpe_review_exhaustion.py && python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_end_to_end_acceptance.py && python3 -m pytest -q --tb=short --maxfail=3 tests/test_lifecycle_runner.py tests/test_gfhs_fast_path_and_runner.py && python3 -m pytest -q --tb=short --maxfail=3 tests/test_urc_lifecycle_runner_review_config.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_vint_reports_and_briefs_integration.py tests/test_fpg_runner_personas.py tests/test_fpg_acceptance.py tests/test_trc_runner_and_acceptance.py tests/test_rpe_review_exhaustion.py tests/test_fam_end_to_end_acceptance.py && ruff format --check skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_vint_reports_and_briefs_integration.py tests/test_fpg_runner_personas.py tests/test_fpg_acceptance.py tests/test_trc_runner_and_acceptance.py tests/test_rpe_review_exhaustion.py tests/test_fam_end_to_end_acceptance.py && mypy skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_vint_reports_and_briefs_integration.py tests/test_fpg_acceptance.py tests/test_trc_runner_and_acceptance.py tests/test_rpe_review_exhaustion.py tests/test_fam_end_to_end_acceptance.py --ignore-missing-imports --follow-imports=silent && mypy skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_vint_reports_and_briefs_integration.py tests/test_fpg_runner_personas.py tests/test_fpg_acceptance.py tests/test_trc_runner_and_acceptance.py tests/test_rpe_review_exhaustion.py tests/test_fam_end_to_end_acceptance.py --ignore-missing-imports --follow-imports=silent --disable-error-code=func-returns-value --disable-error-code=dict-item` | exit 0 | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.
- A repair cannot be made with inserted lines only, or a repaired test still fails after its repair for a reason other than the one this task names for its group.

## Decisions Already Made

- **Group 1 — fixture: the scratch-repository script lists**: `skills/dev-implementation/resources/scripts/task_contract.py` imports the registry at module top since Task 03 (`import _stack_lifecycle_registry as registry`, L28), part of the approved test-path classifier (HLD SE-13). `_copy_dev_impl_scripts` in `tests/test_fpg_runner_personas.py` (L113-L126), `tests/test_fpg_acceptance.py` (L173-L186) and `tests/test_trc_runner_and_acceptance.py` (L111-L124) copies eight kit scripts into a scratch repository, among them `task_contract.py` and `sync_task_status.py`, but not the registry, so `sync_task_status.py` dies there with `ModuleNotFoundError` (first bad commit `4d001463`, the Task 03 merge). The fixture no longer models the kit. In each of the three lists, insert the line `        "_stack_lifecycle_registry.py",` directly after `        "_epic_docs.py",` (L117, L177 and L115), the same repair HLD SE-24 made in `tests/test_lifecycle_runner.py`. No other module is missing: the other imports of `task_contract.py` and `sync_task_status.py` are unchanged since the base, and the registry loads `_worktree_storage.py` lazily and returns `None` when it is absent.
- **Group 2 — fixture: the review fixture's ignore list**: `tests/test_rpe_review_exhaustion.py::test_all_candidates_exhausted_exits_3_with_clean_tree_and_structured_ledger` asserts `_git(repo, "status", "--porcelain") == ""` (L540) after `run_external_review.py run`. The review's `collect_facts` runs `audit_epic.py`, which since Task 10 writes `build/quality/epic_audit.json` on every run (HLD SE-07; first bad commit `3b612051`, the Task 10 merge). `_init_epic_repo` (L46-L82) ignores only `build/reviews/`, `.devtool/state/` and `.devtool/logs/` (L52-L54), so the porcelain shows `?? build/quality/`. That directory is where the kit writes its Gate 4, proof and audit receipts, and the review's own dirty check skips it (HLD SE-24); the fixture models a consumer repository that does not ignore it. The `status_lines()` gap a Task 11 reviewer noted, `?? build/` for a wholly untracked, non-ignored `build/`, is not the cause here: the fixture commits `build/demo.xml`, so git reports `?? build/quality/`, which `status_lines()` already skips, and the failing assertion calls `git status` itself. Insert these two lines directly after the `.gitignore` write that ends on L54, before the `README.md` write:

  ```python
      with (repo / ".gitignore").open("a", encoding="utf-8") as ignore:
          ignore.write("build/quality/\n")
  ```

  Do not add the entry to the string literal on L53: `ruff format` joins two adjacent literals into one line, which changes an existing line.
- **Group 3 — fixture: the fake Gate 4 verifier of the full-auto acceptance test**: since Task 11, `run_gate4` certifies the epic receipt through `mark_gate4_complete_on_receipt(..., require_negative_proof=True)` (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` L4495-L4500). In `enforce` mode, the default when `.agents/quality/check_quality.json` is absent, that call fails with `negative_proof_missing` unless `build/quality/negative_proof.json` has status `PASS` and the code tree at HEAD (`_negative_proof_failure`, `skills/quality_check/resources/scripts/verify_polyglot_registry.py` L1240-L1257). HLD SE-12 states that existing tests that certify through `run_gate4` get a proof receipt added to their fixture with no assertion change; `tests/test_fam_end_to_end_acceptance.py` was missed (first bad commit `053aaf69`, Task 11). Its fake dispatch (L593-L613) writes only the Gate 4 receipt, through `_write_producer_gate4_receipt` (L193-L224), so every attempt is rejected and the runner ends in `RUNNER_STEP_FAILED`. In `_write_producer_gate4_receipt`, insert directly before `return receipt_path` (L224):

  ```python
      # Gate 4 certifies only beside a PASS proof receipt for the same code tree (SE-12).
      proof = {
          "schema": 1,
          "status": "PASS",
          "mode": "enforce",
          "head_sha": head_sha,
          "code_tree_sha": code_tree_sha,
          "merge_base_sha": merge_base_sha,
      }
      (receipt_path.parent / "negative_proof.json").write_text(
          json.dumps(proof, indent=2) + "\n", encoding="utf-8"
      )
  ```

  `code_tree_sha` is the fingerprint the helper already computes for `head_sha`, which is HEAD when the fake verifier runs, so the proof check sees the same tree. Do not switch the fixture to `report` mode, which would stop it modelling the default.
- **Defect — the Gate 4 rejection reason is lost**: when every attempt ends in a rejection, `run_gate4` returns `(False, last_detail)` from its last statement (L4593), and both callers drop the detail (`gate4_ok, _ = self.run_gate4(profile="pr")` at L1982 and `gate4_ok, _ = self.run_gate4()` at L5793). The runner therefore stops with an empty `last_error`, and its halt record says only that a step exited non-zero. The defect predates this epic and hid the cause of group 3.
- **New contract — source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`)**: directly before the last statement of `run_gate4`, `return False, last_detail` (L4593), insert `self.state.last_error = last_detail` and `self.save_state()`. The other returns of `run_gate4` already return `halt_reason` or `last_error` and do not change; neither caller changes; no message text changes.
- **New contract — test (`tests/test_vint_reports_and_briefs_integration.py`)**: insert one test directly after `test_vint_st_08_run_gate4_requires_the_proof_before_certifying` (L466-L490), named `test_vint_se_27_run_gate4_records_the_rejection_reason_in_last_error`, whose docstring starts with `[SE-27] [Tier C - Integration]`, as the SE-24 test of the same file starts with `[SE-24]`. It builds the fixture with `certified_epic(tmp_path, complete=False)`, creates the runner with `make_runner`, patches `sync_gate_ledger` and `runner.dispatcher.dispatch` as the ST-08 test does, with `gate4_pass_payload`, calls `refused, detail = runner.run_gate4()` with no proof receipt, and asserts `(refused, runner.state.last_error) == (False, detail)` and then `"negative_proof_missing" in detail`. Before the change `last_error` is `None`, so the first assertion fails as an assertion. The test file imports only modules that exist at the merge base, and the base certifies without a proof, so the test also fails in the proof's revert run and the row can be `PROVEN`. The test carries no scenario ID and no scenario is added: the change adds a diagnostic and no behaviour a scenario must pin.
- **Inserted lines only**: every change to an existing test file in this task is new lines. Do not change, remove or reflow an existing line, and add no `skip` or `xfail` marker.
- **Sessions and type check**: V3 runs each repaired file in its own pytest session, as `scripts/verify.sh` runs suites, so that module state one file leaves behind cannot fail another; `tests/test_lifecycle_runner.py` and `tests/test_gfhs_fast_path_and_runner.py` share one session, as in Task 11's REGRESSION row. `tests/test_fpg_runner_personas.py` has 11 mypy errors at HEAD and at the base, all in lines this task does not touch (8 `func-returns-value`, 3 `dict-item`), so V4 runs `mypy` twice: first on the other six files with no code disabled, then on all seven Allowed Python files with exactly those two codes disabled. The second call is the one that covers every Allowed Python file, which the contract check requires of a single type-check command.
- **Scope**: the fourth failure of the diagnostic, `tests/test_g4t_verify_flags.py::test_g4t_ec_05_every_test_file_is_registered_exactly_once`, comes from the unregistered `tests/test_vint_*.py` files and belongs to Task 14. This task adds no test file, so Task 14's thirteen suites are unchanged.
- Test conventions for this epic: import existing modules at module top and reference behaviour inside test bodies, so the RED row fails as a test failure and not as a collection error. Build every repository inside `tmp_path` with the helpers already in the file.

## Definition of Done

- [x] `run_gate4` records its last rejection reason in `last_error`; the new test fails before the change and passes after it (V1, V2) — V1 exit 1 (assertion `None != 'Gate 4 receipt certification rejected (negative_proof_missing)'`), V2 exit 0, 58 passed
- [x] The three scratch-repository script lists include `_stack_lifecycle_registry.py` and every test of the three files passes (V3) — exit 0, 56 passed (fpg_runner_personas), 5 passed (fpg_acceptance), 8 passed (trc)
- [x] The review exhaustion test passes with its clean-tree assertion unchanged (V3) — exit 0, 11 passed
- [x] The full-auto acceptance test passes with a proof receipt beside its fake Gate 4 receipt (V3) — exit 0, 2 passed
- [x] The runner suites pass (V3) — exit 0, 46 passed (lifecycle_runner + gfhs), 6 passed (urc)
- [x] Lint, format and type checks pass on the seven Python files (V4) — exit 0, ruff check clean, 7 files already formatted, mypy no issues in 6 and 7 source files

## Dependencies & Blockers

- Blocked by [Task 03](../../epic/verification_integrity/task_03_amend_grammar_and_existing_test_detector.md), [Task 10](../../epic/verification_integrity/task_10_audit_existing_tests_proof_and_flag.md) and [Task 11](../../epic/verification_integrity/task_11_runner_report_and_cold_diff_briefs.md).

## References & Rollback

- Reference HLD: [verification_integrity.md](../../epic/verification_integrity/verification_integrity.md)
- Rollback: Revert `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, `tests/test_vint_reports_and_briefs_integration.py`, `tests/test_fpg_runner_personas.py`, `tests/test_fpg_acceptance.py`, `tests/test_trc_runner_and_acceptance.py`, `tests/test_rpe_review_exhaustion.py` and `tests/test_fam_end_to_end_acceptance.py`.
