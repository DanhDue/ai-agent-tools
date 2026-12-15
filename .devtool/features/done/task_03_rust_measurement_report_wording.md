---
id: "task_03_rust_measurement_report_wording"
status: "done"
priority: "low"
assignee: null
epic: "verification_and_ledger_hardening"
dueDate: null
created: "2026-12-16T03:30:00+07:00"
modified: "2026-12-15T21:39:39Z"
completedAt: "2026-12-15T21:39:39Z"
labels: ["documentation", "quality_gate"]
order: "a03"
review_tier: "full"
---

# Task 03: Correct and Anonymize Rust Negative-Proof Measurement Reports

Epic: [verification_and_ledger_hardening](../../epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md)

## Requirement Analysis

Two sentences in `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md` inaccurately describe withheld input values and `null` field semantics (`revert_compiling` is `[]` when no revert run occurs, and `control_exit` / `revert_exit` are `null` on timeout), and both Rust proof measurement documents directly name `D3Nexus (a private Rust workspace)`. This task corrects the prose in `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md`, anonymizes the measured repository line in both Markdown files to `a private Rust workspace`, keeps `evidence/rust_proof_measure.json` untouched, and verifies both documents via `check_document.py` and an automated integration test suite.

## Files

Allowed files:
- `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md`
- `.devtool/epic/verification_integrity/rust_proof_measurement.md`
- `tests/test_vlh_rust_report_docs_integration.py` (new)

Read-only context:
- `.devtool/epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md`
- `.devtool/epic/verification_and_ledger_hardening/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/prove_epic_tests.py`
- `.devtool/epic/verification_integrity/evidence/rust_proof_measure.json`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:doc_quality_check`, and `d3nexus:python-quality-check`.
- `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md` sits outside `.devtool/`, so `proof_revert.compute_revert_set` reverts it during Gate 4 negative-test proving (`d3nexus prove-tests`). Asserting on `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md` in the `RED` test ensures the test fails before the prose edit (and on revert) and passes at `HEAD` (`PROVEN`).
- `audit_epic.py` binds `.devtool/epic/verification_integrity/evidence/rust_proof_measure.json`, not the prose summary, so leaving the JSON evidence untouched preserves historical audit integrity.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md` (80 lines): `L6` (`Measured repository`), below `L8` (dated erratum note), `L14` (input disclosure sentence), `L24` (missing-run `[]` vs `null` and timeout `null` sentence), `L34-L35` (`control_exit` and `revert_exit` table rows), `L42` (`revert_compiling` table row).
  - `.devtool/epic/verification_integrity/rust_proof_measurement.md` (55 lines): `L5` (`Measured repository`).
  - `tests/test_vlh_rust_report_docs_integration.py` (new): integration tests checking report accuracy, anonymization, `check_document.py` pass, and untouched `evidence/rust_proof_measure.json`.
- **Downstream Callers**: `check_document.py`, `tests/test_vint_reports_and_briefs_integration.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: every updated fact (`VINT_RUST_REPO` withheld, `[]` for `revert_compiling`, timeout `null` on `control_exit`/`revert_exit`, anonymization in both files, and clean git status on `rust_proof_measure.json`) asserted explicitly.

### BDD SCENARIOS

Covers: VLH-HP-03, VLH-AR-02

```gherkin
Scenario: [VLH-HP-03] [Tier C - Integration] Rust proof measurement reports state exact empty-list, null-timeout, and withheld-path facts with anonymized workspace metadata
Given the tracked documents "docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md" and ".devtool/epic/verification_integrity/rust_proof_measurement.md"
When both documents are read and checked with "check_document.py"
Then "check_document.py" exits with code 0
And both documents contain the line "- **Measured repository**: a private Rust workspace" and neither contains "D3Nexus (a private Rust workspace)"
And "docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md" states that the report withholds "VINT_RUST_REPO" while stating "VINT_RUST_TEST_CMD" and the merge base from "VINT_RUST_BASE", that "revert_compiling" is "[]" when no revert run happened, and that "control_exit" and "revert_exit" are "null" when their run timed out

Scenario: [VLH-AR-02] [Tier C - Integration] Rust proof measurement evidence JSON remains untouched while measurement Markdown files pass check_document.py
Given the tracked file ".devtool/epic/verification_integrity/evidence/rust_proof_measure.json"
When "git status --porcelain -- .devtool/epic/verification_integrity/evidence/rust_proof_measure.json" runs and its JSON payload is parsed
Then git status output for the evidence JSON file is empty
And the evidence JSON still parses with "status" equal to "PROVEN" and "revert_set_size" equal to 103
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vlh_rust_report_docs_integration.py::test_vlh_hp_03_rust_proof_measurement_reports_state_exact_facts_and_anonymize_workspace` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vlh_rust_report_docs_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_reports_and_briefs_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check tests/test_vlh_rust_report_docs_integration.py && ruff format --check tests/test_vlh_rust_report_docs_integration.py && mypy tests/test_vlh_rust_report_docs_integration.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md .devtool/epic/verification_integrity/rust_proof_measurement.md` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/vlh-task-03.xml tests/test_vlh_rust_report_docs_integration.py` | exit 0; results build/test-results/vlh-task-03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md`)**:
  - `L6`: change `- **Measured repository**: D3Nexus (a private Rust workspace)` to `- **Measured repository**: a private Rust workspace`.
  - Below `L8` (which states the report `"is not changed afterwards"`), add a one-line dated erratum note separated by blank lines: `*Erratum (2026-12-16): Anonymized the measured repository header and corrected the prose descriptions of input-value disclosure and \`[]\` / timeout-\`null\` field semantics below; all measured numbers and the run-of-record evidence JSON remain unchanged.*` (line numbers `L14`, `L24`, `L34-L35`, and `L42` below refer to the pre-erratum 80-line baseline).
  - `L14`: change `"Three inputs, set by Role 1.0, select what is measured; the report names them and never gives their values:"` to `"Three inputs, set by Role 1.0, select what is measured; the report withholds the repository path (\`VINT_RUST_REPO\`) while stating the test command (\`VINT_RUST_TEST_CMD\`) and the merge base resolved from \`VINT_RUST_BASE\`:"`.
  - `L24`: change `"Its keys are the following; a field that belongs to a run that did not happen is \`null\`."` to `"Its keys are the following; when no revert run happened, scalar fields of the revert run (\`revert_exit\`, \`revert_seconds\`) are \`null\` while \`revert_compiling\` is an empty list \`[]\`, and \`control_exit\` or \`revert_exit\` is also \`null\` when its run timed out."`.
  - `L34`: change `control_exit` description to `"Exit code of the control run; \`null\` when the control run timed out."`.
  - `L35`: change `revert_exit` description to `"Exit code of the revert run; \`null\` when no revert run was made or when the revert run timed out."`.
  - `L42`: change `revert_compiling` description to `"The same for the revert run; \`[]\` when no revert run was made."`.
- **Source (`.devtool/epic/verification_integrity/rust_proof_measurement.md`)**:
  - `L5`: change `- **Measured repository**: D3Nexus (a private Rust workspace)` to `- **Measured repository**: a private Rust workspace`.
- **Proving requirement for `V1`**: in `test_vlh_hp_03_rust_proof_measurement_reports_state_exact_facts_and_anonymize_workspace`, assert the updated lines of `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md` first so `d3nexus prove-tests` observes `FAILED` when `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md` is reverted to `main`.

## Definition of Done

- [x] Both Rust measurement Markdown documents anonymize `- **Measured repository**: a private Rust workspace` and contain zero occurrences of `D3Nexus (a private Rust workspace)` (V2) — exit 0, 3 passed
- [x] `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md` accurately states withheld `VINT_RUST_REPO`, `[]` on `revert_compiling` when no revert run occurs, and `null` on `control_exit` / `revert_exit` timeouts (V2) — exit 0, 3 passed
- [x] `.devtool/epic/verification_integrity/evidence/rust_proof_measure.json` remains clean and unaltered (V2) — exit 0, 3 passed
- [x] `test_vint_reports_and_briefs_integration.py` passes unchanged (V3) — exit 0, 58 passed
- [x] `ruff`, `mypy`, and `check_document.py` pass on all Allowed files (V4) — exit 0, ruff/mypy clean, checked 2 documents, 0 findings
- [x] Assigned scenarios pass with a fresh JUnit XML report at `build/test-results/vlh-task-03.xml` (V5) — exit 0, 3 passed, 2/2 BDD covered

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [verification_and_ledger_hardening.md](../../epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md)
- Rollback: Revert `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md` and `.devtool/epic/verification_integrity/rust_proof_measurement.md`; delete `tests/test_vlh_rust_report_docs_integration.py`.
