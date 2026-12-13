---
id: "task_09_gate4_binding_and_integrity_mode"
status: "done"
priority: "high"
assignee: null
epic: "verification_integrity"
dueDate: null
created: "2026-12-13T14:30:00+07:00"
modified: "2026-12-13T07:16:12Z"
completedAt: "2026-12-13T07:16:12Z"
labels: ["quality_gate", "contract"]
order: "a09"
review_tier: "full"
---

# Task 09: Bind Gate 4 Certification to the Proof Receipt and Add the verification_integrity Switch

Epic: [verification_integrity](../../epic/verification_integrity/verification_integrity.md)

## Requirement Analysis

A Gate 4 receipt can be certified today with no evidence that any test was shown to fail without its code. This task makes `--mark-gate4-complete` and `--rebind-if-code-unchanged` require a passing proof receipt bound to the same code tree, and adds the project switch that lets an in-flight epic run the new checks in disclosure-only mode, to the schema and to the validator that enforces it.

## Files

Allowed files:
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `skills/quality_check/resources/scripts/validate_quality_contract.py`
- `skills/quality_check/resources/schemas/check-quality.schema.json`
- `tests/test_vint_gate4_binding_integration.py` (new)
- `tests/test_gfhs_fast_path_and_runner.py`
- `tests/test_gfhs_end_to_end_acceptance.py`
- `tests/test_phase2b_cli_and_stage4.py`

Read-only context:
- `.devtool/epic/verification_integrity/verification_integrity.md`
- `.devtool/epic/verification_integrity/bdd_scenarios.md`
- `tests/vint_support.py` (new)
- `tests/test_polyglot_gate4.py`
- `tests/test_slqr_registry_and_schemas.py`
- `tests/test_plq_quality_contracts_and_scaffolder.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The binding is on at the command line and off by default in the function (HLD SE-12), so library callers and their existing tests keep their behaviour while every lifecycle entry point fails closed.
- Certification and rebind are the two ways a receipt becomes valid for a HEAD. Binding only the first would let a receipt certified before this release be rebound with no proof (HLD SE-18).
- The receipt is keyed by the code-tree fingerprint, not the commit SHA, so the existing rebind fast path keeps working after a metadata-only commit.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (3002 lines): `compute_code_tree_fingerprint` (L1002-L1036, read only), `mark_gate4_complete_on_receipt` (L1224-L1324), `rebind_gate4_receipt_if_code_unchanged` (L1325-L1510), the `--mark-gate4-complete` and `--rebind-if-code-unchanged` branches of `main` (L2911-L2933); new `read_integrity_mode`.
  - `skills/quality_check/resources/scripts/validate_quality_contract.py` (1101 lines): `validate_registry` (L68-L115).
  - `skills/quality_check/resources/schemas/check-quality.schema.json`: top-level `properties`.
  - `tests/test_vint_gate4_binding_integration.py` (new).
  - `tests/test_gfhs_fast_path_and_runner.py` (L225-L245, L380-L800, L1150-L1250), `tests/test_gfhs_end_to_end_acceptance.py` (L180-L295), `tests/test_phase2b_cli_and_stage4.py` (L885-L980): fixtures that certify or rebind through the command line.
- **Downstream Callers**: `tests/test_polyglot_gate4.py`, `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_gfhs_end_to_end_acceptance.py`, `tests/test_phase2b_cli_and_stage4.py`, `tests/test_slqr_registry_and_schemas.py`, `tests/test_g4t_pre_review_gate.py`, `tests/test_dwpc_clean_tree_and_headless_env.py`, `tests/test_v142_review_contracts_and_title.py`, `tests/test_plq_quality_contracts_and_scaffolder.py`, `tests/test_awso_pool_mounts_and_bootstrap.py`.
- **Cross-Platform Bridges**: `.agents/quality/check_quality.json` in every consuming project (new optional key).
- **Target Coverage Threshold**: each of the three failure reasons on both entry points, the `report` bypass, the default-off keyword and the validator finding have a test.

### BDD SCENARIOS

Covers: VINT-HP-05, VINT-ST-01, VINT-FR-08, VINT-FR-10, VINT-FR-11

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
When "validate_quality_contract.validate_registry" validates each and "read_integrity_mode" is called for each
Then the modes are "enforce", "report" and "enforce"
And validation of the first two reports no finding whose field is "verification_integrity"
And validation of the third reports a finding with code "invalid_verification_integrity"

Scenario: [VINT-FR-11] [Tier C - Integration] A certified receipt cannot be rebound without a proof
Given a Gate 4 receipt with "gate4_complete" true bound to commit C1, as an earlier release would have certified it, and no "build/quality/negative_proof.json"
And commit C2 changes only ".devtool/epic/demo/review_results.md"
When "verify_polyglot_registry.py --rebind-if-code-unchanged --base-ref main" runs at C2
Then it exits with code 1, its JSON output has "rebound" false and "reason" "negative_proof_missing", and the receipt's "repository_sha" is still C1
And after a PASS proof receipt bound to the same code tree is written, the same command exits with code 0 and the receipt's "repository_sha" is C2
And in a copy of the fixture whose registry sets "verification_integrity": "report" and that has no proof receipt, the command exits with code 0
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_gate4_binding_integration.py::test_vint_st_01_code_change_after_proof_invalidates_receipt` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_gate4_binding_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_polyglot_gate4.py tests/test_gfhs_fast_path_and_runner.py tests/test_gfhs_end_to_end_acceptance.py tests/test_phase2b_cli_and_stage4.py tests/test_slqr_registry_and_schemas.py tests/test_g4t_pre_review_gate.py tests/test_dwpc_clean_tree_and_headless_env.py tests/test_v142_review_contracts_and_title.py tests/test_plq_quality_contracts_and_scaffolder.py tests/test_awso_pool_mounts_and_bootstrap.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/quality_check/resources/scripts/validate_quality_contract.py tests/test_vint_gate4_binding_integration.py tests/test_gfhs_fast_path_and_runner.py tests/test_gfhs_end_to_end_acceptance.py tests/test_phase2b_cli_and_stage4.py && ruff format --check skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/quality_check/resources/scripts/validate_quality_contract.py tests/test_vint_gate4_binding_integration.py tests/test_gfhs_fast_path_and_runner.py tests/test_gfhs_end_to_end_acceptance.py tests/test_phase2b_cli_and_stage4.py && mypy skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/quality_check/resources/scripts/validate_quality_contract.py tests/test_vint_gate4_binding_integration.py tests/test_gfhs_fast_path_and_runner.py tests/test_gfhs_end_to_end_acceptance.py tests/test_phase2b_cli_and_stage4.py --ignore-missing-imports --follow-imports=silent && python3 -m json.tool skills/quality_check/resources/schemas/check-quality.schema.json` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/vint-task-09.xml tests/test_vint_gate4_binding_integration.py` | exit 0; results build/test-results/vint-task-09.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/quality_check/resources/scripts/verify_polyglot_registry.py`)**: `mark_gate4_complete_on_receipt(repo_root, *, sha="", base_ref="")` returns `{"status": "FAIL", "gate4_complete": False, "reason": <text>}` through its inner `_fail`, and the command line exits 0 only when the status is `PASS`. `skills/quality_check/resources/schemas/check-quality.schema.json` has `additionalProperties: false` at the top level with the keys `schema_version`, `providers`, `host_heavy_concurrency`, `test_state_isolation` and `pool_mounts`. `rebind_gate4_receipt_if_code_unchanged(repo_root, *, profile="epic", base_ref="develop", target_sha="")` returns `{"status": "REBIND_INELIGIBLE", "rebound": False, "reason": <text>}` through its inner `_ineligible`.
- **Source (`skills/quality_check/resources/scripts/validate_quality_contract.py`)**: `validate_registry` holds its own set `allowed_top` (L77-L83) and reports `unknown_field` for any other top-level key, which blocks the registry; it validates `test_state_isolation` with the finding code `invalid_test_state_isolation` (L104-L112). The schema file alone therefore does not make the new key usable.
- **New contract — schema and validator**: add the top-level property `"verification_integrity": {"type": "string", "enum": ["enforce", "report"]}` to the schema. In `validate_registry`, add `verification_integrity` to `allowed_top` and, when the key is present with a value other than `"enforce"` or `"report"`, append `_finding("invalid_verification_integrity", "Optional 'verification_integrity' must be 'enforce' or 'report'", field="verification_integrity")`. The key is optional.
- **New contract — `read_integrity_mode(repo_root: Path) -> str`**: returns `"report"` only when `.agents/quality/check_quality.json` holds exactly that value; a missing file, unreadable JSON or any other value returns `"enforce"`.
- **New contract — binding**: `mark_gate4_complete_on_receipt(repo_root, *, sha="", base_ref="", require_negative_proof: bool = False)`. When the keyword is true and the mode is `enforce`, after every existing check has passed and before the receipt is rewritten, read `build/quality/negative_proof.json` and fail with: `negative_proof_missing` when the file is absent, unreadable or not a JSON object; `negative_proof_stale: receipt=<code_tree_sha> head=<fingerprint>` when its `code_tree_sha` differs from `compute_code_tree_fingerprint(root)`; `negative_proof_status_<status>` when its `status` is not `PASS`. In `report` mode, or when the keyword is false, the receipt is not read. The `--mark-gate4-complete` branch of `main` passes `require_negative_proof=True`. Put the three checks in one private helper that returns the reason or `None`.
- **New contract — rebind**: `rebind_gate4_receipt_if_code_unchanged(repo_root, *, profile="epic", base_ref="develop", target_sha="", require_negative_proof: bool = False)`. When the keyword is true and the mode is `enforce`, call the same helper after every existing eligibility check has passed and before the receipt is rewritten, and return `_ineligible(<reason>)` when it returns a reason. The `--rebind-if-code-unchanged` branch of `main` passes `require_negative_proof=True`. A receipt certified by an earlier release has no proof receipt beside it, so it is refused with `negative_proof_missing` until the proof has run.
- **Existing tests**: run the REGRESSION row after the change. For each existing test that now fails only because its fixture certifies or rebinds through the command line without a proof receipt, add a receipt to the fixture with `vint_support.write_proof_receipt(<repo>, base=<the fixture's base ref>)` before the certifying or rebinding call; when a commit changes the code tree between two such calls, write the receipt again after that commit. Change no assertion, delete no test and add no skip marker. If a failure cannot be fixed this way, stop and report.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_vint_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID, for example `[VINT-EC-05] [Tier A - Unit]`. Build every repository inside `tmp_path` with the helpers in `tests/vint_support.py`; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [x] `--mark-gate4-complete` certifies with a `PASS` receipt bound to the same code tree and refuses a missing, corrupt, stale, `FAIL` or `BLOCKED` receipt in `enforce` mode (V2) — exit 0, 32 passed
- [x] `--rebind-if-code-unchanged` refuses a certified receipt with a missing, stale or non-`PASS` proof receipt in `enforce` mode and rebinds with a matching `PASS` one (V2) — exit 0, 32 passed
- [x] `report` mode certifies and rebinds without reading the proof receipt (V2) — exit 0, 32 passed
- [x] Calling either function without `require_negative_proof` behaves as before (V2, V3) — exit 0, 32 passed (V2); exit 0, 139 passed (V3)
- [x] The schema and `validate_registry` accept `enforce` and `report`, and the validator reports `invalid_verification_integrity` for any other value (V2) — exit 0, 32 passed
- [x] Existing Gate 4 suites pass with fixture-only changes and no changed assertion (V3) — exit 0, 139 passed
- [x] Lint, format and type checks pass, and the schema file parses as JSON (V4) — exit 0 (ruff check, ruff format --check, mypy, json.tool)
- [x] The assigned scenarios pass with a fresh JUnit report (V5) — exit 0, 32 passed, build/test-results/vint-task-09.xml

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/verification_integrity/task_01_runner_output_fixtures_and_test_support.md).

## References & Rollback

- Reference HLD: [verification_integrity.md](../../epic/verification_integrity/verification_integrity.md)
- Rollback: Revert `skills/quality_check/resources/scripts/verify_polyglot_registry.py`, `skills/quality_check/resources/scripts/validate_quality_contract.py`, `skills/quality_check/resources/schemas/check-quality.schema.json` and the three existing test files, and delete `tests/test_vint_gate4_binding_integration.py`.
