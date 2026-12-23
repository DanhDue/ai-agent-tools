---
id: "task_06_verify_section60_and_e2e_acceptance"
status: "done"
priority: "high"
assignee: null
epic: "tierc_provenance_done_gate_and_shift_left_replay"
dueDate: null
created: "2026-12-22T08:10:00+07:00"
modified: "2026-12-22T15:02:58Z"
completedAt: "2026-12-22T15:02:58Z"
labels: ["feature", "integration"]
order: "a06"
review_tier: "full"
---

# Task 06: Register `scripts/verify.sh` Section `"60"` & Full E2E Acceptance Suite

Epic: [tierc_provenance_done_gate_and_shift_left_replay](tierc_provenance_done_gate_and_shift_left_replay.md)

## Requirement Analysis

Register all six TPDR integration test suites under Section `"60"` of `scripts/verify.sh` and implement `tests/test_tpdr_e2e_acceptance_integration.py` covering end-to-end cross-track acceptance across all 27 observations:

1. **Register Section `"60"` in `scripts/verify.sh` (`L876-L885`)**:
   - Append Section `"60"` entries to `SUITES` for:
     - `tests/test_tpdr_provenance_and_c2_integration.py`
     - `tests/test_tpdr_done_gate_and_scope_integration.py`
     - `tests/test_tpdr_revise_links_and_readiness_integration.py`
     - `tests/test_tpdr_resolver_and_prereview_integration.py`
     - `tests/test_tpdr_replay_engine_integration.py`
     - `tests/test_tpdr_e2e_acceptance_integration.py` (`smoke=True`)
2. **End-to-End Acceptance Suite (`tests/test_tpdr_e2e_acceptance_integration.py`)**:
   - Verify Section `"60"` registration and file existence (`TPDR-HP-06`).
   - Verify `replay_proof.json` staleness detection in `package_epic.py --check-only` when `HEAD` advances on an `Allowed file` (`TPDR-EC-06`).
   - Verify end-to-end Stage 2 -> Stage 3 flow (provenance, C2 `Needs:`, `.devtool/`-only Condition 5 amendment, verify, finalize-slot) (`TPDR-ST-06`).
   - Verify `.vscode/settings.json` and `skills/check-quota/resources/dashboard/quota_dashboard.html` remain unmodified and zero `*.vi.md` files are created (`TPDR-AR-06`).
   - Verify `check_bdd_traceability.py plan` (`30/30 covered — PASS`) and `check_epic_readiness.py` (`0 FAIL`) on this epic (`TPDR-FR-06`).

## Files

Allowed files:
- `scripts/verify.sh`
- `tests/test_fpg_persona_config.py` (amend) — Role 1.0 authorized: reconcile pre-epic 3e8cadcc/237b82f4 --settings plan-mode argv assertion with test_obs2491_2492_reviewer_plan_mode_and_fallback.py
- `skills/dev-implementation/resources/scripts/test_run_external_review.py` (amend) — Role 1.0 authorized: pass AGY_READ_ONLY_PLAN_SETTINGS_JSON --settings allowlist in agy headless plan-mode reviews (L272, L287, L800)
- `tests/test_tpdr_e2e_acceptance_integration.py` (new)

Read-only context:
- `.devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/tierc_provenance_done_gate_and_shift_left_replay.md`
- `.devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/bdd_scenarios.md`
- `tests/test_tpdr_provenance_and_c2_integration.py` (new)
- `tests/test_tpdr_done_gate_and_scope_integration.py` (new)
- `tests/test_tpdr_revise_links_and_readiness_integration.py` (new)
- `tests/test_tpdr_resolver_and_prereview_integration.py` (new)
- `tests/test_tpdr_replay_engine_integration.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Registering all six suites under Section `"60"` guarantees `scripts/verify.sh` continuously exercises every regression guard delivered by this epic.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/verify.sh` (`930+` lines): `SUITES` (`L876-L885`).
- **Downstream Callers**: `tests/test_tpdr_provenance_and_c2_integration.py`, `tests/test_tpdr_done_gate_and_scope_integration.py`, `tests/test_tpdr_revise_links_and_readiness_integration.py`, `tests/test_tpdr_resolver_and_prereview_integration.py`, `tests/test_tpdr_replay_engine_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: TPDR-HP-06, TPDR-EC-06, TPDR-ST-06, TPDR-AR-06, TPDR-FR-06

```gherkin
Scenario: [TPDR-HP-06] [Tier C - Integration] scripts/verify.sh Section 60 registers all six TPDR integration suites and runs E2E acceptance cleanly
Given the repository "scripts/verify.sh" with Section "60" containing all six "tests/test_tpdr_*_integration.py" suites
When Section "60" entries are parsed and verified against files on disk
Then every registered Section "60" suite path exists, carries a unique TPDR integration filename, and executes cleanly under pytest

Scenario: [TPDR-EC-06] [Tier C - Integration] E2E cross-track check verifies replay_proof.json staleness warning when base commit advances on an Allowed file
Given a temporary git repository with a packaged epic holding "replay_proof.json" bound to commit C1 and a subsequent commit C2 modifying a file listed in Task 01's Allowed files
When "package_epic.py --check-only" runs at commit C2
Then packaging warns that "replay_proof.json" is stale for the modified Allowed file and prompts a fresh replay on C2

Scenario: [TPDR-ST-06] [Tier C - Integration] End-to-end Stage 2-to-Stage-3 transition verifies provenance, C2 Needs, Condition 5 amendment, and replay proof together
Given a temporary git repository simulating a two-task epic from Stage 2 readiness through packaging, RED recording, a ".devtool/"-only amendment commit, verify, and finalize-slot
When the full lifecycle script chain executes
Then every gate transitions cleanly to PASS with 0 false-positive blocks

Scenario: [TPDR-AR-06] [Tier C - Integration] Protected kit files (.vscode/settings.json and quota_dashboard.html) remain untouched across all TPDR verification suites
Given the active repository checkout with baseline hashes of ".vscode/settings.json" and "skills/check-quota/resources/dashboard/quota_dashboard.html"
When the TPDR E2E acceptance suite executes
Then neither protected file is modified and no "*.vi.md" file is created or read

Scenario: [TPDR-FR-06] [Tier C - Integration] Full TPDR readiness gate passes with 0 FAIL and 30/30 BDD scenarios covered across all 6 tasks
Given the complete "tierc_provenance_done_gate_and_shift_left_replay" epic directory with HLD, 30 BDD scenarios, and 6 task contracts
When "check_bdd_traceability.py plan" and "check_epic_readiness.py" execute
Then traceability reports "30/30 covered — PASS" and readiness reports "0 FAIL"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_tpdr_e2e_acceptance_integration.py::test_tpdr_hp_06_verify_sh_section_60_registered` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_tpdr_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_tpdr_provenance_and_c2_integration.py tests/test_tpdr_done_gate_and_scope_integration.py tests/test_tpdr_revise_links_and_readiness_integration.py tests/test_tpdr_resolver_and_prereview_integration.py tests/test_tpdr_replay_engine_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `bash -n scripts/verify.sh && ruff check tests/test_tpdr_e2e_acceptance_integration.py && ruff format --check tests/test_tpdr_e2e_acceptance_integration.py && mypy tests/test_tpdr_e2e_acceptance_integration.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/dev-implementation/resources/scripts/check_bdd_traceability.py" plan --scenarios .devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/bdd_scenarios.md --tasks .devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/task_*.md` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/tpdr-integration.xml tests/test_tpdr_provenance_and_c2_integration.py tests/test_tpdr_done_gate_and_scope_integration.py tests/test_tpdr_revise_links_and_readiness_integration.py tests/test_tpdr_resolver_and_prereview_integration.py tests/test_tpdr_replay_engine_integration.py tests/test_tpdr_e2e_acceptance_integration.py` | exit 0; results build/test-results/tpdr-integration.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/verify.sh:876-885`)**:
  - Append Section `"60"` (`# 60. Tier C Provenance, Done-Gate Integrity & Shift-Left Replay Hardening suites`) immediately after Section `"59"` in `SUITES`, marking `tests/test_tpdr_e2e_acceptance_integration.py` with `smoke=True`.

## Definition of Done

- [x] `scripts/verify.sh` Section `"60"` registers all six `tests/test_tpdr_*_integration.py` suites and passes `bash -n` (V2, V4, V5) — exit 0, 6 suites registered
- [x] Full TPDR E2E acceptance suite passes all 5 scenarios (`TPDR-HP-06`..`TPDR-FR-06`) and all sibling TPDR suites pass (V2, V3, V5) — exit 0, 5 passed (V2), 76 passed (V3), 81 passed (V5)
- [x] `ruff check`, `ruff format --check`, `mypy`, and `check_bdd_traceability.py plan` pass (V4) — exit 0, 0 issues, 30/30 covered — PASS

## Dependencies & Blockers

- Blocked by: [Task 05](task_05_replay_engine_bootstrap_run_and_skill_docs.md)

## References & Rollback

- Rollback: revert the Task 06 commit.
