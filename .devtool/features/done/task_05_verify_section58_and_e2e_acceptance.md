---
id: "task_05_verify_section58_and_e2e_acceptance"
status: "done"
priority: "high"
assignee: null
epic: "quality_providers_bootstrap_and_stage4_integration"
dueDate: null
created: "2026-12-21T13:25:00+07:00"
modified: "2026-12-21T09:02:24Z"
completedAt: "2026-12-21T09:02:24Z"
labels: ["feature", "integration"]
order: "a05"
review_tier: "full"
---

# Task 05: Section 58 Verification Registration & End-to-End Acceptance

Epic: [quality_providers_bootstrap_and_stage4_integration](../../epic/quality_providers_bootstrap_and_stage4_integration/quality_providers_bootstrap_and_stage4_integration.md)

## Requirement Analysis

Register all five Batch 2B integration test suites under **Section `"58"`** of `scripts/verify.sh` and implement the end-to-end cross-subsystem acceptance suite (`tests/test_qpbs_e2e_acceptance_integration.py`) covering `QPBS-HP-05`, `QPBS-EC-05`, `QPBS-ST-05`, `QPBS-AR-05`, and `QPBS-FR-05`:

1. **Section `"58"` registration**: Append the five `tests/test_qpbs_*_integration.py` entries to `scripts/verify.sh` under Section `"58"` (`("58", "pytest", "tests/test_qpbs_...", 20..25, False/True)`), marking `tests/test_qpbs_e2e_acceptance_integration.py` smoke-eligible (`True`), without modifying any other section (`"54"`, `"55"`, `"56"`, `"57"`, `"59"`).
2. **End-to-End Acceptance**: Verify Section `"58"` registration, `env VERIFY_SH_ACTIVE=1 bash scripts/verify.sh --static-only --quiet`, cross-subsystem flows (Playwright harness `--` stripping, mobile pool mounts, multi-value `--rfc`, `integrate_branch --strategy merge`, `check-conflicts` sibling ordering + runtime-surface warnings, `sdd-workspace` override + fallback/error exits), and `check_document.py` on modified skill docs.

## Files

Allowed files:
- `scripts/verify.sh`
- `tests/test_qpbs_e2e_acceptance_integration.py` (new)

Read-only context:
- `.devtool/epic/quality_providers_bootstrap_and_stage4_integration/quality_providers_bootstrap_and_stage4_integration.md`
- `.devtool/epic/quality_providers_bootstrap_and_stage4_integration/bdd_scenarios.md`
- `tests/test_qpbs_web_harness_and_ui_audit_integration.py` (new)
- `tests/test_qpbs_pool_mounts_and_mobile_providers_integration.py` (new)
- `tests/test_qpbs_storage_bootstrap_and_rfc_cli_integration.py` (new)
- `tests/test_qpbs_stage4_conflicts_and_sdd_integration.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Reserving Section `"58"` cleanly isolates Batch 2B's verification entries from sibling batches (`"54"`, `"57"`, `"59"`).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/verify.sh` (`900+` lines): suite registration table after Section `"56"` (`L855-L865`).
- **Downstream Callers**: `.agents/quality/python-quality.json` (`test` and `architecture` capabilities).
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: QPBS-HP-05, QPBS-EC-05, QPBS-ST-05, QPBS-AR-05, QPBS-FR-05

```gherkin
Scenario: [QPBS-HP-05] [Tier C - Integration] End-to-end Batch 2B acceptance verifies Section 58 registration in scripts/verify.sh, static kit checks, and cross-subsystem provider/bootstrap/Stage 4 flows
Given the live repository "scripts/verify.sh" and isolated "tmp_path" fixtures exercising Playwright harness forwarding, mobile pool_mounts validation, sync_contracts multi-value "--rfc", integrate_branch "--strategy merge", and "sdd-workspace" anchoring
When "scripts/verify.sh" Section "58" registration is audited, "env VERIFY_SH_ACTIVE=1 bash scripts/verify.sh --static-only --quiet" runs, and the cross-subsystem workflow executes
Then Section "58" registers all 5 "tests/test_qpbs_*_integration.py" suites with "test_qpbs_e2e_acceptance_integration.py" smoke-eligible, "--static-only --quiet" exits 0, and every cross-subsystem check exits 0

Scenario: [QPBS-EC-05] [Tier C - Integration] Cross-subsystem edge check confirms SDD_WORKSPACE per-slug override, leading -- stripping in Playwright harness, and off-board plan/state overlap excluding sentinel and ledger files
Given "SDD_WORKSPACE" set to a custom temporary base directory, "run_playwright_harness.main()" called with "--test-cmd -- <python> -c ... --flag", and a temporary repo with an off-board plan in "docs/superpowers/plans/p1.md" touching "src/shared.py" alongside ".devtool/state/quality_active.json", ".devtool/state/run.lock", ".devtool/state/gate_ledger.jsonl", and ".devtool/state/<epic_dir>.md" (each mentioning "src/shared.py")
When "sdd-workspace", "run_playwright_harness.main()", and "sync_task_status.analyze_epic_conflicts()" execute
Then "sdd-workspace" prints "<SDD_WORKSPACE>/<slug>" (preserving per-plan isolation), "run_playwright_harness.main()" strips the leading "--" and exits 0, and "analyze_epic_conflicts()" reports "docs/superpowers/plans/p1.md" in "off_board_overlaps" while ignoring "quality_active.json", "run.lock", "gate_ledger.jsonl", and "<epic_dir>.md"

Scenario: [QPBS-ST-05] [Tier C - Integration] check-conflicts transitions from clean active status to reporting sibling HLD ordering notes, skipped backlog epics, and shared runtime-surface warnings
Given a temporary repository with target "epic_a" (touching "lib/features/player/player_sheet.dart" with contract "dismiss the open sheet"), a sibling "epic_b" in "backlog" whose HLD Status is "Packaged (queued)" and contains "epic_a must rebase on epic_b", and a sibling "epic_c" touching "lib/features/player/player_header.dart" referencing "navigator" and "the current modal"
When "sync_task_status.py check-conflicts epic_a --json" runs
Then exit code is 0 (0 active task overlaps), "skipped_backlog_epics" contains "epic_b", "sibling_ordering_notes" surfaces the "epic_a must rebase on epic_b" note with "epic_b"'s Status, and "runtime_surface_warnings" flags the shared player navigator/sheet surface interaction with "epic_c"

Scenario: [QPBS-AR-05] [Tier C - Integration] Batch 2B isolation boundary leaves sibling-owned files untouched and passes check_document across all modified skill docs
Given the modified skill documentation files "skills/sync-shared-contracts/SKILL.md" and "skills/subagent-driven-development/SKILL.md"
When "check_document.py" runs on both files and git diff is inspected against Batch 2B's owned module list
Then "check_document.py" exits 0 with 0 findings and no sibling-owned file ("verify_polyglot_registry.py", "package_epic.py", "scripts/dev_config.py", "scripts/resume_context.py") is modified

Scenario: [QPBS-FR-05] [Tier C - Integration] sdd-workspace falls back safely outside a worktree and fails with exit 2 on missing plan files
Given a missing plan path "/nonexistent/plan.md" and a valid plan file inside a non-worktree git repository
When "sdd-workspace" executes on both inputs
Then the missing plan path exits 2 with "'no such plan file'" on stderr, and the valid plan resolves cleanly to "<repo_root>/.superpowers/sdd/<slug>" with a self-ignoring ".gitignore"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qpbs_e2e_acceptance_integration.py::test_qpbs_hp_05_verify_section58_and_e2e_acceptance` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qpbs_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qpbs_web_harness_and_ui_audit_integration.py tests/test_qpbs_pool_mounts_and_mobile_providers_integration.py tests/test_qpbs_storage_bootstrap_and_rfc_cli_integration.py tests/test_qpbs_stage4_conflicts_and_sdd_integration.py tests/test_qpbs_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check tests/test_qpbs_e2e_acceptance_integration.py && ruff format --check tests/test_qpbs_e2e_acceptance_integration.py && mypy tests/test_qpbs_e2e_acceptance_integration.py --ignore-missing-imports --follow-imports=silent && bash -n scripts/verify.sh && env VERIFY_SH_ACTIVE=1 bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/qpbs-integration.xml tests/test_qpbs_web_harness_and_ui_audit_integration.py tests/test_qpbs_pool_mounts_and_mobile_providers_integration.py tests/test_qpbs_storage_bootstrap_and_rfc_cli_integration.py tests/test_qpbs_stage4_conflicts_and_sdd_integration.py tests/test_qpbs_e2e_acceptance_integration.py` | exit 0; results build/test-results/qpbs-integration.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/verify.sh:855-865`)**:
  - Add Section `"58"` block registering all five `tests/test_qpbs_*_integration.py` suites with `test_qpbs_e2e_acceptance_integration.py` marked smoke-eligible (`True`), preserving all existing sections untouched.

## Definition of Done

- [x] Section `"58"` in `scripts/verify.sh` registers all five `tests/test_qpbs_*_integration.py` suites and passes `bash -n` and `--static-only --quiet` (V2, V4) — exit 0, 5 passed (V2) & bash -n + verify.sh --static-only --quiet PASS (V4)
- [x] All 25 BDD integration scenarios across the 5 Batch 2B suites pass with a fresh JUnit XML report at `build/test-results/qpbs-integration.xml` (V3, V5) — exit 0, 30 passed (25/25 BDD scenarios covered), fresh XML at build/test-results/qpbs-integration.xml
- [x] `ruff check`, `ruff format --check`, and `mypy` pass on `tests/test_qpbs_e2e_acceptance_integration.py` (V4) — exit 0, 0 findings across ruff check, ruff format --check, and mypy

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/quality_providers_bootstrap_and_stage4_integration/task_01_web_harness_and_ui_audit.md), [Task 02](../../epic/quality_providers_bootstrap_and_stage4_integration/task_02_pool_mounts_and_mobile_providers.md), [Task 03](../../epic/quality_providers_bootstrap_and_stage4_integration/task_03_rust_sweep_ffi_bootstrap_and_rfc_cli.md), [Task 04](../../epic/quality_providers_bootstrap_and_stage4_integration/task_04_stage4_integration_conflicts_and_sdd.md).

## References & Rollback

- Reference HLD: [quality_providers_bootstrap_and_stage4_integration.md](../../epic/quality_providers_bootstrap_and_stage4_integration/quality_providers_bootstrap_and_stage4_integration.md)
