---
id: "task_05_verify_section57_and_e2e_acceptance"
status: "done"
priority: "high"
assignee: null
epic: "readiness_packaging_and_contract_parser_hardening"
dueDate: null
created: "2026-12-21T20:45:00+07:00"
modified: "2026-12-21T16:37:48Z"
completedAt: "2026-12-21T16:37:48Z"
labels: ["feature", "integration", "verify"]
order: "a05"
review_tier: "full"
---

# Task 05: Section 57 Registration and End-to-End Integration Acceptance Suite

Epic: [readiness_packaging_and_contract_parser_hardening](../../epic/readiness_packaging_and_contract_parser_hardening/readiness_packaging_and_contract_parser_hardening.md)

## Requirement Analysis

Register all five Batch 2A-1 integration suites under Section `"57"` of `scripts/verify.sh` and add the end-to-end acceptance suite proving readiness, queued packaging, Gate 1 confirmation, dispatch `--print-env`, and strict module isolation across the full pipeline.

## Files

Allowed files:
- `scripts/verify.sh`
- `tests/test_rpcph_e2e_acceptance_integration.py` (new)

Read-only context:
- `.devtool/epic/readiness_packaging_and_contract_parser_hardening/readiness_packaging_and_contract_parser_hardening.md`
- `.devtool/epic/readiness_packaging_and_contract_parser_hardening/bdd_scenarios.md`
- `tests/test_rpcph_parser_and_cli_flags_integration.py` (new)
- `tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py` (new)
- `tests/test_rpcph_design_gates_and_rust_grammar_integration.py` (new)
- `tests/test_rpcph_readiness_traceability_and_baseline_integration.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Placing Section `"57"` strictly between Section `"56"` and Section `"58"` in `scripts/verify.sh` preserves zero conflict with `Batch 2B` (`"58"`) and `Batch 2C` (`"59"`).
- Running Level 2 blast-radius regression across all five Section `"57"` suites plus `check_bdd_traceability.py plan` validates epic-wide convergence before Pre-Review Gate.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/verify.sh` (`989` lines): `SUITES` list (`L855-L885`, inserting Section `"57"` between Section `"56"` and Section `"58"`).
- **Downstream Callers**: `tests/test_rpcph_parser_and_cli_flags_integration.py`, `tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py`, `tests/test_rpcph_design_gates_and_rust_grammar_integration.py`, `tests/test_rpcph_readiness_traceability_and_baseline_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: RPCPH-HP-05, RPCPH-EC-05, RPCPH-ST-05, RPCPH-AR-05, RPCPH-FR-05

```gherkin
Scenario: [RPCPH-HP-05] [Tier C - Integration] scripts/verify.sh registers all five Section 57 suites and end-to-end readiness, packaging, and dispatch --print-env succeed together
Given the repository's "scripts/verify.sh" and a temporary end-to-end epic exercising backticked R6 roots, a Queued HLD status, valid kit-script CLI flags, and "dev_config.py dispatch --print-env"
When Section "57" entries in "scripts/verify.sh" are inspected and the full readiness -> package_epic -> post-packaging readiness -> dispatch --print-env workflow runs
Then Section "57" lists all five "tests/test_rpcph_*_integration.py" files on disk, readiness and packaging both exit 0 with R7 PASS, and "dispatch --print-env" exits 0 returning valid JSON containing "CARGO_BUILD_JOBS"

Scenario: [RPCPH-EC-05] [Tier C - Integration] Existing pinned test fixtures for Rust RED exit 101 and readiness 0 WARN remain green across the full epic contract
Given the amended Rust RED fixtures in "tests/test_phase2a_validator_parity.py" and "tests/test_v142_task_contract_and_dispatch.py" and a clean baseline epic without spec IDs or quiet-script mismatches
When "check_task_contract.py --design" and "check_epic_readiness.py" evaluate the clean epic
Then both validators exit 0 with "0 problems" and "0 FAIL, 0 WARN — PASS"

Scenario: [RPCPH-ST-05] [Tier C - Integration] Gate 1 confirmation lifecycle rejects compound fillers and succeeds on explicit approval
Given a temporary git repository running "resume_context.py --gate 1 --epic demo --approved 'Spec approved'"
When invoked first with "--confirm-text 'okay, continue'" and then with "--confirm-text 'Approve Gate 1 spec'"
Then the first invocation exits 2 with "AMBIGUOUS_GATE1_CONFIRMATION" without writing the ledger, and the second invocation exits 0 and records Gate 1 in the ledger

Scenario: [RPCPH-AR-05] [Tier C - Integration] Batch 2A-1 edits remain strictly within owned modules with zero overlap against Batch 2B and Batch 2C files
Given the epic's five task contracts in ".devtool/epic/readiness_packaging_and_contract_parser_hardening/"
When all "Allowed files" entries across the five tasks are unioned
Then none of "sync_task_status.py", "bootstrap_worktree.sh", "verify_polyglot_registry.py", ".vscode/settings.json", or "quota_dashboard.html" appears in any task's Allowed files

Scenario: [RPCPH-FR-05] [Tier C - Integration] package_epic restores prior HLD and handoff state on post-packaging R7 validation failure so a subsequent retry succeeds
Given a temporary git repository with a task epic where post-packaging R7 validation fails during "package_epic.package_epic()"
When "package_epic.package_epic()" raises RuntimeError on the failed run and is then retried after fixing the injected failure
Then the failed run restores the prior HLD content, deletes the newly written "handoff.md" (or restores prior "handoff.md" on revise), skips heartbeat/pending-decision mutation, and the subsequent retry of "package_epic.package_epic()" succeeds cleanly without hitting an existing-handoff error
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rpcph_e2e_acceptance_integration.py::test_rpcph_hp_05_verify_section57_and_e2e_pipeline` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rpcph_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rpcph_parser_and_cli_flags_integration.py tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py tests/test_rpcph_design_gates_and_rust_grammar_integration.py tests/test_rpcph_readiness_traceability_and_baseline_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `bash -n scripts/verify.sh && ruff check tests/test_rpcph_e2e_acceptance_integration.py && ruff format --check tests/test_rpcph_e2e_acceptance_integration.py && mypy tests/test_rpcph_e2e_acceptance_integration.py --ignore-missing-imports --follow-imports=silent && python3 skills/dev-implementation/resources/scripts/check_bdd_traceability.py plan --scenarios .devtool/epic/readiness_packaging_and_contract_parser_hardening/bdd_scenarios.md --tasks .devtool/epic/readiness_packaging_and_contract_parser_hardening/task_01_parser_builtin_and_kit_cli_flags.md .devtool/epic/readiness_packaging_and_contract_parser_hardening/task_02_packaging_gate1_and_dispatch_env.md .devtool/epic/readiness_packaging_and_contract_parser_hardening/task_03_design_gates_manifests_and_rust_grammar.md .devtool/epic/readiness_packaging_and_contract_parser_hardening/task_04_readiness_links_baseline_and_traceability.md .devtool/epic/readiness_packaging_and_contract_parser_hardening/task_05_verify_section57_and_e2e_acceptance.md` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/rpcph-task-05.xml tests/test_rpcph_e2e_acceptance_integration.py` | exit 0; results build/test-results/rpcph-task-05.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/verify.sh:855-885`)**:
  - Insert Section `"57"` comment and five tuples between Section `"56"` and Section `"58"` in `SUITES`:
    - `("57", "pytest", "tests/test_rpcph_parser_and_cli_flags_integration.py", 20, False)`
    - `("57", "pytest", "tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py", 20, False)`
    - `("57", "pytest", "tests/test_rpcph_design_gates_and_rust_grammar_integration.py", 25, False)`
    - `("57", "pytest", "tests/test_rpcph_readiness_traceability_and_baseline_integration.py", 25, False)`
    - `("57", "pytest", "tests/test_rpcph_e2e_acceptance_integration.py", 20, True)`

## Definition of Done

- [x] `scripts/verify.sh` registers all five `tests/test_rpcph_*_integration.py` suites under Section `"57"` and passes `bash -n` (V2, V4) — V2 exit 0, 5 passed; V4 `bash -n` exit 0
- [x] All five Section `"57"` integration suites and `check_bdd_traceability.py plan` pass cleanly (V2, V3, V4) — V2 exit 0, 5 passed; V3 exit 0, 67 passed; V4 plan exit 0
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4) — exit 0, ruff clean, mypy 0 issues
- [x] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/rpcph-task-05.xml` (V5) — exit 0, 5 tests, 0 failures

## Dependencies & Blockers

- Blocked by: [Task 03](../../epic/readiness_packaging_and_contract_parser_hardening/task_03_design_gates_manifests_and_rust_grammar.md), [Task 04](../../epic/readiness_packaging_and_contract_parser_hardening/task_04_readiness_links_baseline_and_traceability.md)

## References & Rollback

- Reference HLD: [readiness_packaging_and_contract_parser_hardening.md](../../epic/readiness_packaging_and_contract_parser_hardening/readiness_packaging_and_contract_parser_hardening.md)
