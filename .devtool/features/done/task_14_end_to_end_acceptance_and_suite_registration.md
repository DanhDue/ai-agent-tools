---
id: "task_14_end_to_end_acceptance_and_suite_registration"
status: "done"
priority: "high"
assignee: null
epic: "verification_integrity"
dueDate: null
created: "2026-12-13T14:30:00+07:00"
modified: "2026-12-13T12:13:17Z"
completedAt: "2026-12-13T12:13:17Z"
labels: ["acceptance", "quality_gate"]
order: "a14"
review_tier: "full"
---

# Task 14: Certify the Full Chain on a Fixture Epic in Both Modes and Register the Suites

Epic: [verification_integrity](../../epic/verification_integrity/verification_integrity.md)

## Requirement Analysis

Each earlier task tests one script. This task runs the chain a Gate 4 verifier runs — proof, audit, certification — on one fixture epic, in `enforce` and in `report` mode, registers every new suite in `scripts/verify.sh`, and produces the epic's integration result with all 52 scenarios.

## Files

Allowed files:
- `tests/test_vint_e2e_acceptance.py` (new)
- `scripts/verify.sh`

Read-only context:
- `.devtool/epic/verification_integrity/verification_integrity.md`
- `.devtool/epic/verification_integrity/bdd_scenarios.md`
- `tests/vint_support.py` (new)
- `tests/test_vint_runner_fixtures.py` (new)
- `tests/test_vint_registry_signals.py` (new)
- `tests/test_vint_amend_and_test_lock_integration.py` (new)
- `tests/test_vint_task_checks_integration.py` (new)
- `tests/test_vint_proof_revert_integration.py` (new)
- `tests/test_vint_proof_workspace_integration.py` (new)
- `tests/test_vint_prove_classification_integration.py` (new)
- `tests/test_vint_prove_reuse_and_faults_integration.py` (new)
- `tests/test_vint_gate4_binding_integration.py` (new)
- `tests/test_vint_audit_and_flag_integration.py` (new)
- `tests/test_vint_reports_and_briefs_integration.py` (new)
- `tests/test_vint_rust_routing_globs_integration.py` (new)
- `skills/dev-implementation/resources/scripts/prove_epic_tests.py` (new)
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:verification-before-completion`.
- The acceptance test calls the scripts as subprocesses in the order the Gate 4 brief names, so a mismatch between one script's output and the next script's input fails here.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/verify.sh` (726 lines): `SUITES` (L384-L647), new section 46 after the section 45 entries (L642-L646).
  - `tests/test_vint_e2e_acceptance.py` (new).
- **Downstream Callers**: `tests/test_g4t_verify_flags.py`, `tests/test_lte_docs_and_rules.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: 100% of the 52 `VINT-*` scenarios appear in the JUnit report.

### BDD SCENARIOS

Covers: VINT-ST-03, VINT-ST-04

```gherkin
Scenario: [VINT-ST-03] [Tier C - Integration] Report mode discloses a failed proof without blocking certification
Given ".agents/quality/check_quality.json" contains "verification_integrity": "report"
And the fixture epic contains the vacuous test of VINT-EC-01
When "prove_epic_tests.py", "audit_epic.py --require-proof" and "verify_polyglot_registry.py --mark-gate4-complete" run in that order
Then the proof exits with code 0 and its last line contains "status=FAIL mode=report"
And the audit prints "Result: PASS" and "HUMAN_READ_REQUIRED: yes reasons=integrity-report-mode"
And the Gate 4 receipt has "gate4_complete" true

Scenario: [VINT-ST-04] [Tier C - Integration] Enforce mode certifies a sound epic and rejects it after an unauthorised test edit
Given the fixture epic of VINT-HP-01 in enforce mode with a PASS Gate 4 receipt
When the proof, the audit with "--require-proof" and "verify_polyglot_registry.py --mark-gate4-complete" run in that order
Then all three succeed and the Gate 4 receipt has "gate4_complete" true
And when a new commit changes an assertion in pre-existing "tests/test_legacy.py" with no (amend) bullet, the audit exits with code 1 and lists "tests/test_legacy.py — unauthorised (changed-lines)"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_e2e_acceptance.py::test_vint_suites_are_registered_in_verify_script` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_e2e_acceptance.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_verify_flags.py tests/test_lte_docs_and_rules.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check tests/test_vint_e2e_acceptance.py && ruff format --check tests/test_vint_e2e_acceptance.py && mypy tests/test_vint_e2e_acceptance.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/dev-implementation/resources/scripts/check_bdd_traceability.py" plan --scenarios .devtool/epic/verification_integrity/bdd_scenarios.md --tasks .devtool/epic/verification_integrity/task_*.md && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/verification-integrity.xml tests/test_vint_runner_fixtures.py tests/test_vint_registry_signals.py tests/test_vint_amend_and_test_lock_integration.py tests/test_vint_task_checks_integration.py tests/test_vint_proof_revert_integration.py tests/test_vint_proof_workspace_integration.py tests/test_vint_prove_classification_integration.py tests/test_vint_prove_reuse_and_faults_integration.py tests/test_vint_gate4_binding_integration.py tests/test_vint_audit_and_flag_integration.py tests/test_vint_reports_and_briefs_integration.py tests/test_vint_rust_routing_globs_integration.py tests/test_vint_e2e_acceptance.py` | exit 0; results build/test-results/verification-integrity.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/verify.sh`)**: `SUITES` entries are `(section, runner, path, estimated seconds, in quick mode)`; section 45 is the last one and ends at L646.
- **New contract — acceptance tests**: both tests build one fixture epic with `make_fixture_epic` (a source file, a new test file, and a pre-existing test file committed on `main`), write a `PASS` epic Gate 4 receipt for HEAD in the shape `mark_gate4_complete_on_receipt` expects, and then run, as subprocesses inside the fixture worktree: `prove_epic_tests.py --epic-dir demo --base main`, `audit_epic.py --epic-dir demo --base main --require-proof`, `verify_polyglot_registry.py --mark-gate4-complete --base-ref main`. VINT-ST-04 runs the chain in `enforce` mode, then adds a commit that changes an assertion of the pre-existing test and asserts the audit's exit code 1 and its `unauthorised (changed-lines)` item. VINT-ST-03 sets `verification_integrity` to `report` through the `registry` argument and uses a vacuous new test.
- **New contract — RED target**: `test_vint_suites_are_registered_in_verify_script` reads `scripts/verify.sh` from the kit root and asserts that each of the thirteen suite paths of the TIER-C row occurs in a line that starts, after indentation, with `("46", "pytest", "<path>"`. Write it first: it fails until section 46 exists, and `scripts/verify.sh` is the only non-test file this task changes, so it is also the row the negative-test proof can prove. The two scenario tests exercise behaviour that Tasks 04 to 11 already delivered; they are expected to pass as soon as they are written and belong to the GREEN and TIER-C rows, not to RED.
- **New contract — suite registration**: add after the section 45 entries the comment `# 46. Verification Integrity suites` and one entry `("46", "pytest", "<path>", 20, <quick>)` per file in the TIER-C row, in that row's order. `<quick>` is `True` for `tests/test_vint_registry_signals.py`, `tests/test_vint_amend_and_test_lock_integration.py` and `tests/test_vint_gate4_binding_integration.py`, and `False` for the others.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_vint_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID, for example `[VINT-EC-05] [Tier A - Unit]`. Build every repository inside `tmp_path` with the helpers in `tests/vint_support.py`; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [x] In `enforce` mode the chain certifies a sound epic and the audit rejects an unauthorised edit of a pre-existing test (V2) — exit 0, 3 passed (VINT-ST-04: proof, audit and certification succeed; the audit then exits 1 on `tests/test_legacy.py — unauthorised (changed-lines)`)
- [x] In `report` mode a failed proof is disclosed, the flag is `yes` with `integrity-report-mode`, and certification succeeds (V2) — exit 0, 3 passed (VINT-ST-03: proof exit 0 with `status=FAIL mode=report`, audit `Result: PASS`, `gate4_complete` true)
- [x] All thirteen suites are registered in section 46 of `scripts/verify.sh`, the registration test fails before the entry exists and passes after, and the static suite passes (V1, V2, V4) — V1 exit 1 before section 46 existed, V2 exit 0, V4 exit 0 incl. `verify.sh --static-only --quiet`
- [x] Every scenario is assigned to exactly one task (V4) — exit 0, `check_bdd_traceability.py plan` passed
- [x] The epic's JUnit report is fresh and all thirteen suites pass (V5) — exit 0, 518 passed, 0 failed, `build/test-results/verification-integrity.xml` written, all 52 scenarios present

## Dependencies & Blockers

- Blocked by [Task 04](../../epic/verification_integrity/task_04_task_checks_fail_closed_and_scope_lock.md), [Task 08](../../epic/verification_integrity/task_08_prove_reuse_faults_and_cli.md), [Task 09](../../epic/verification_integrity/task_09_gate4_binding_and_integrity_mode.md), [Task 10](../../epic/verification_integrity/task_10_audit_existing_tests_proof_and_flag.md), [Task 11](../../epic/verification_integrity/task_11_runner_report_and_cold_diff_briefs.md), [Task 12](../../epic/verification_integrity/task_12_lifecycle_docs_and_changelog.md), [Task 13](../../epic/verification_integrity/task_13_measure_proof_cost_on_real_rust_repo.md), [Task 15](../../epic/verification_integrity/task_15_rust_sources_are_not_test_paths_by_routing_globs.md) and [Task 16](../../epic/verification_integrity/task_16_repair_suites_broken_by_the_new_gates.md).

## References & Rollback

- Reference HLD: [verification_integrity.md](../../epic/verification_integrity/verification_integrity.md)
- Rollback: Revert `scripts/verify.sh` and delete `tests/test_vint_e2e_acceptance.py`.
