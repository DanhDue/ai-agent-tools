---
id: "task_09_gate4_binding_and_integrity_mode"
status: "todo"
priority: "high"
assignee: null
epic: "verification_integrity"
dueDate: null
created: "2026-12-13T14:30:00+07:00"
modified: "2026-12-13T14:30:00+07:00"
completedAt: null
labels: ["quality_gate", "contract"]
order: "a09"
review_tier: "full"
---

# Task 09: Bind Gate 4 Certification to the Proof Receipt and Add the verification_integrity Switch

Epic: [verification_integrity](../epic/verification_integrity/verification_integrity.md)

## Requirement Analysis

A Gate 4 receipt can be certified today with no evidence that any test was shown to fail without its code. This task makes `--mark-gate4-complete` require a passing proof receipt bound to the same code tree, and adds the project switch that lets an in-flight epic run the new checks in disclosure-only mode.

## Files

Allowed files:
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `skills/quality_check/resources/schemas/check-quality.schema.json`
- `tests/test_vint_gate4_binding.py` (new)
- `tests/test_gfhs_fast_path_and_runner.py`
- `tests/test_gfhs_end_to_end_acceptance.py`
- `tests/test_phase2b_cli_and_stage4.py`

Read-only context:
- `.devtool/epic/verification_integrity/verification_integrity.md`
- `.devtool/epic/verification_integrity/bdd_scenarios.md`
- `tests/vint_support.py` (new)
- `tests/test_polyglot_gate4.py`
- `tests/test_slqr_registry_and_schemas.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The binding is on at the command line and off by default in the function (HLD SE-12), so library callers and their existing tests keep their behaviour while every lifecycle entry point fails closed.
- The receipt is keyed by the code-tree fingerprint, not the commit SHA, so the existing rebind fast path keeps working after a metadata-only commit.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (3002 lines): `compute_code_tree_fingerprint` (L1002-L1036, read only), `mark_gate4_complete_on_receipt` (L1224-L1324), the `--mark-gate4-complete` branch of `main` (L2911-L2919); new `read_integrity_mode`.
  - `skills/quality_check/resources/schemas/check-quality.schema.json`: top-level `properties`.
  - `tests/test_vint_gate4_binding.py` (new).
  - `tests/test_gfhs_fast_path_and_runner.py` (L225-L245), `tests/test_gfhs_end_to_end_acceptance.py` (L180-L295), `tests/test_phase2b_cli_and_stage4.py` (L885-L905): fixtures that certify through the command line.
- **Downstream Callers**: `tests/test_polyglot_gate4.py`, `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_gfhs_end_to_end_acceptance.py`, `tests/test_phase2b_cli_and_stage4.py`, `tests/test_slqr_registry_and_schemas.py`, `tests/test_g4t_pre_review_gate.py`, `tests/test_dwpc_clean_tree_and_headless_env.py`, `tests/test_v142_review_contracts_and_title.py`.
- **Cross-Platform Bridges**: `.agents/quality/check_quality.json` in every consuming project (new optional key).
- **Target Coverage Threshold**: each of the three failure reasons, the `report` bypass and the default-off keyword have a test.

### BDD SCENARIOS

Covers: VINT-HP-05, VINT-ST-01, VINT-FR-08, VINT-FR-10

```gherkin
Scenario: [VINT-HP-05] [Tier C - Integration] Gate 4 certification accepts a proof receipt bound to the same code tree
Given "build/quality/gate4_receipt.json" is a PASS epic receipt for HEAD
And "build/quality/negative_proof.json" has status "PASS" and a "code_tree_sha" equal to compute_code_tree_fingerprint at HEAD
When "verify_polyglot_registry.py --mark-gate4-complete" runs at HEAD
Then it exits with code 0, its JSON output has "gate4_complete" true and the Gate 4 receipt on disk has "gate4_complete" true
And calling "mark_gate4_complete_on_receipt" without "require_negative_proof" on a copy of the fixture that has no proof receipt still returns "gate4_complete" true

Scenario: [VINT-ST-01] [Tier C - Integration] A code change after the proof invalidates the receipt
Given a PASS proof receipt bound to the code tree of commit C1
And commit C2 changes "src/calc.py" on the epic branch and a PASS Gate 4 receipt exists for C2
When "verify_polyglot_registry.py --mark-gate4-complete" runs at C2
Then it exits with code 1 and its JSON output has status "FAIL" with a "reason" that starts with "negative_proof_stale"
And the Gate 4 receipt on disk does not have "gate4_complete" true

Scenario: [VINT-FR-08] [Tier C - Integration] A corrupt receipt is treated as absent
Given "build/quality/negative_proof.json" contains the text "{not json"
When "verify_polyglot_registry.py --mark-gate4-complete" runs at HEAD with a PASS Gate 4 receipt
Then it exits with code 1 and its JSON output has status "FAIL" with "reason" equal to "negative_proof_missing"

Scenario: [VINT-FR-10] [Tier C - Integration] The integrity mode is validated and defaults to enforce
Given three registries: one without the key, one with "verification_integrity": "report" and one with "verification_integrity": "audit"
When the quality registry is validated and "read_integrity_mode" is called for each
Then the modes are "enforce" and "report" for the first two
And validation of the third fails with a message naming "verification_integrity"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_gate4_binding.py::test_vint_st_01_code_change_after_proof_invalidates_receipt` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_gate4_binding.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_polyglot_gate4.py tests/test_gfhs_fast_path_and_runner.py tests/test_gfhs_end_to_end_acceptance.py tests/test_phase2b_cli_and_stage4.py tests/test_slqr_registry_and_schemas.py tests/test_g4t_pre_review_gate.py tests/test_dwpc_clean_tree_and_headless_env.py tests/test_v142_review_contracts_and_title.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_vint_gate4_binding.py tests/test_gfhs_fast_path_and_runner.py tests/test_gfhs_end_to_end_acceptance.py tests/test_phase2b_cli_and_stage4.py && ruff format --check skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_vint_gate4_binding.py tests/test_gfhs_fast_path_and_runner.py tests/test_gfhs_end_to_end_acceptance.py tests/test_phase2b_cli_and_stage4.py && mypy skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_vint_gate4_binding.py tests/test_gfhs_fast_path_and_runner.py tests/test_gfhs_end_to_end_acceptance.py tests/test_phase2b_cli_and_stage4.py --ignore-missing-imports --follow-imports=silent && python3 -m json.tool skills/quality_check/resources/schemas/check-quality.schema.json` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/vint-task-09.xml tests/test_vint_gate4_binding.py` | exit 0; results build/test-results/vint-task-09.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/quality_check/resources/scripts/verify_polyglot_registry.py`)**: `mark_gate4_complete_on_receipt(repo_root, *, sha="", base_ref="")` returns `{"status": "FAIL", "gate4_complete": False, "reason": <text>}` through its inner `_fail`, and the command line exits 0 only when the status is `PASS`. `skills/quality_check/resources/schemas/check-quality.schema.json` has `additionalProperties: false` at the top level with the keys `schema_version`, `providers`, `host_heavy_concurrency`, `test_state_isolation` and `pool_mounts`.
- **New contract — schema**: add the top-level property `"verification_integrity": {"type": "string", "enum": ["enforce", "report"]}`. Registry validation rejects any other value with a message that names `verification_integrity`. The key is optional.
- **New contract — `read_integrity_mode(repo_root: Path) -> str`**: returns `"report"` only when `.agents/quality/check_quality.json` holds exactly that value; a missing file, unreadable JSON or any other value returns `"enforce"`.
- **New contract — binding**: `mark_gate4_complete_on_receipt(repo_root, *, sha="", base_ref="", require_negative_proof: bool = False)`. When the keyword is true and the mode is `enforce`, after every existing check has passed and before the receipt is rewritten, read `build/quality/negative_proof.json` and fail with: `negative_proof_missing` when the file is absent, unreadable or not a JSON object; `negative_proof_stale: receipt=<code_tree_sha> head=<fingerprint>` when its `code_tree_sha` differs from `compute_code_tree_fingerprint(root)`; `negative_proof_status_<status>` when its `status` is not `PASS`. In `report` mode, or when the keyword is false, the receipt is not read. The `--mark-gate4-complete` branch of `main` passes `require_negative_proof=True`.
- **Existing tests**: run the REGRESSION row after the change. For each existing test that now fails only because its fixture certifies through the command line without a proof receipt, add a receipt to the fixture with `vint_support.write_proof_receipt(<repo>)` before the certifying call. Change no assertion, delete no test and add no skip marker. If a failure cannot be fixed this way, stop and report.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_vint_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID, for example `[VINT-EC-05] [Tier A - Unit]`. Build every repository inside `tmp_path` with the helpers in `tests/vint_support.py`; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [ ] `--mark-gate4-complete` certifies with a `PASS` receipt bound to the same code tree and refuses a missing, corrupt, stale, `FAIL` or `BLOCKED` receipt in `enforce` mode (V2)
- [ ] `report` mode certifies without reading the proof receipt (V2)
- [ ] Calling the function without `require_negative_proof` behaves as before (V2, V3)
- [ ] The schema accepts `enforce` and `report` and rejects other values (V2)
- [ ] Existing Gate 4 suites pass with fixture-only changes and no changed assertion (V3)
- [ ] Lint, format and type checks pass, and the schema file parses as JSON (V4)
- [ ] The assigned scenarios pass with a fresh JUnit report (V5)

## Dependencies & Blockers

- Blocked by [Task 01](../epic/verification_integrity/task_01_runner_output_fixtures_and_test_support.md).

## References & Rollback

- Reference HLD: [verification_integrity.md](../epic/verification_integrity/verification_integrity.md)
- Rollback: Revert `skills/quality_check/resources/scripts/verify_polyglot_registry.py`, `skills/quality_check/resources/schemas/check-quality.schema.json` and the three existing test files, and delete `tests/test_vint_gate4_binding.py`.
