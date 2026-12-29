---
id: "task_08_verify_sh_registration_and_e2e_acceptance"
status: "done"
priority: "high"
assignee: null
epic: "multi-epic-landing-queue"
dueDate: null
created: "2026-12-29T15:45:00+07:00"
modified: "2026-12-29T12:58:49Z"
completedAt: "2026-12-29T12:58:49Z"
labels: ["integration", "acceptance", "ci"]
order: "08"
review_tier: "full"
---

# Task 08: Register Suites in scripts/verify.sh and Verify End-to-End Acceptance

## Epic Reference

- **HLD**: [multi_epic_landing_queue.md](../../epic/multi_epic_landing_queue/multi_epic_landing_queue.md)
- **Source Spec**: [2026-12-29-multi-epic-landing-queue-design.md](../../epic/multi_epic_landing_queue/2026-12-29-multi-epic-landing-queue-design.md)
- **BDD Suite**: [bdd_scenarios.md](../../epic/multi_epic_landing_queue/bdd_scenarios.md)

## Requirement Analysis

1. Register section `# 74. Multi-Epic Verification Turn and Landing Queue suites` inside `SUITES` in `scripts/verify.sh` (`L1045-L1050`) covering all 9 new test files (`test_mlq_landing_queue_unit.py`, `test_mlq_landing_queue_integration.py`, `test_mlq_gate_turn_and_preflight_integration.py`, `test_mlq_pinned_base_and_cache_integration.py`, `test_mlq_land_turn_integration.py`, `test_mlq_sync_contracts_integration.py`, `test_mlq_impact_hot_docs_integration.py`, `test_mlq_skills_contract_integration.py`, `test_mlq_end_to_end_acceptance_integration.py`).
2. Author `tests/test_mlq_end_to_end_acceptance_integration.py` proving `MLQ-HP-09` in an isolated temporary git repository with simulated `develop`, `epic-1`, and `epic-2`, exercising:
   - `pin-base` and pinned Pre-Review receipts (`base_mode: "pinned"`, `landing_certified: false`)
   - concurrent enqueue across linked worktrees / simulated profile `HOME`s
   - `epic-1` claiming -> `AWAITING_OWNER` -> 56-minute clock advance -> auto-park to `PARKED_READY`
   - `epic-2` claiming -> verifying on live `develop` -> landing cleanly (incrementing no false penalty on parked `epic-1`)
   - `epic-1` resuming at queue front, detecting moved `develop`, re-verifying on live `develop`, and landing cleanly.
3. Run contract-gate regression suites (`test_asdl_sync_contracts_integration.py`, `test_ohk_docs_and_acceptance.py`, `test_v142_review_contracts_and_title.py`, `test_lte_skill_mass.py`), `check_bdd_traceability.py plan`, and `check-exposure`.

## Impact Analysis & Blast Radius

- `scripts/verify.sh` (`L1045-L1050`: append section `# 74` inside `SUITES`, matching `charter.json` `load_bearing_paths` -> `review_tier: "full"`).
- `tests/test_mlq_end_to_end_acceptance_integration.py` (new acceptance suite).
- Contract-gate regression suites: `tests/test_asdl_sync_contracts_integration.py`, `tests/test_ohk_docs_and_acceptance.py`, `tests/test_v142_review_contracts_and_title.py`, `tests/test_lte_skill_mass.py`.

## Files

Allowed files:
- `scripts/verify.sh`
- `tests/test_mlq_end_to_end_acceptance_integration.py` (new)

Read-only context:
- `scripts/landing_queue.py`
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py`
- `skills/sync-shared-contracts/resources/scripts/sync_contracts.py`

## Decisions Already Made

- **Source (`scripts/verify.sh:1045-1050`)**: Latest section is `# 73. Batch 3 Observations: Targeted Code Fixes suites`; append section `# 74` immediately below it using matching 5-tuple format `(group, "pytest", path, timeout_weight, in_quick)`.
- **Source (`.agents/config/charter.json`)**: `scripts/verify.sh` is a `load_bearing_paths` entry, so `review_tier: "full"` is required.
- **New contract (`test_mlq_end_to_end_acceptance_integration.py`)**: All git repos, `D3NEXUS_LOCK_DIR`, and simulated `HOME`/`REAL_HOME` directories live under pytest `tmp_path`; zero host stores touched.

### BDD SCENARIOS

Covers: MLQ-HP-09

```gherkin
Scenario: [MLQ-HP-09] [Tier C - Integration] End-to-end multi-epic lifecycle runs parallel pinned reviews, serial turns, 55m park, resume, and landing
  Given a temporary git repository with develop, epic-1, and epic-2 sharing a hot file and registered landing-queue + integrate_branch.py + verify_polyglot_registry.py
  When epic-1 and epic-2 pin base_pin_sha, run pinned Pre-Review checks, enqueue, epic-1 claims and enters AWAITING_OWNER, clock advances 56 minutes so epic-1 auto-parks to PARKED_READY, epic-2 claims/verifies/lands on develop, and epic-1 resumes at queue front
  Then epic-1 retains its verified_head_sha, sees develop moved while parked, re-verifies on the live develop tip without merging out of turn, and lands cleanly after owner-turn release
```

## Verification

| ID | Phase | Command | Expect | Needs |
|---|---|---|---|---|
| V1 | RED | `python3 -m pytest -q --tb=short tests/test_mlq_end_to_end_acceptance_integration.py::test_mlq_hp_09_multi_epic_full_lifecycle` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short tests/test_mlq_end_to_end_acceptance_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short tests/test_asdl_sync_contracts_integration.py tests/test_v142_review_contracts_and_title.py tests/test_lte_skill_mass.py && env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short tests/test_ohk_docs_and_acceptance.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff format --check tests/test_mlq_end_to_end_acceptance_integration.py && ruff check tests/test_mlq_end_to_end_acceptance_integration.py && mypy --ignore-missing-imports tests/test_mlq_end_to_end_acceptance_integration.py && bash -n scripts/verify.sh && python3 "$D3NEXUS_KIT/skills/dev-implementation/resources/scripts/check_bdd_traceability.py" plan --scenarios .devtool/epic/multi_epic_landing_queue/bdd_scenarios.md --tasks .devtool/epic/multi_epic_landing_queue/task_*.md && python3 scripts/check_exposure.py --base main` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mlq_end_to_end_acceptance_integration.py --junitxml=build/test-results/task_08_mlq.xml` | exit 0; results build/test-results/task_08_mlq.xml | — |

## Stop and Report If

- Any file outside `Allowed files` needs to be edited to make tests pass.
- Any `verify.sh` suite-parity check reports an unregistered or missing `test_mlq_*.py` file.
- Any contract-gate regression suite fails.
- Verification requires raising a size cap or weakening an existing assertion.

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/multi_epic_landing_queue/task_01_landing_queue_core_cli_and_hooks.md), [Task 02](../../epic/multi_epic_landing_queue/task_02_heavy_gate_turn_and_disk_preflight.md), [Task 03](../../epic/multi_epic_landing_queue/task_03_verify_runner_pin_mode_and_cache_diag.md), [Task 04](../../epic/multi_epic_landing_queue/task_04_integrate_branch_turn_enforcement.md), [Task 05](../../epic/multi_epic_landing_queue/task_05_sync_contracts_two_phase_and_guards.md), [Task 06](../../epic/multi_epic_landing_queue/task_06_impact_analysis_base_mode_and_hot_docs.md), [Task 07](../../epic/multi_epic_landing_queue/task_07_skills_and_references_updates.md)

## Definition of Done

- [x] All 9 `tests/test_mlq_*.py` suites are registered in `scripts/verify.sh` section `# 74` (V4) — exit 0, `test_verify_sh_section_74_registers_all_mlq_suites` passed (9/9 matched on disk, `test_mlq_skills_contract_integration.py` marked doc-only `True`)
- [x] `MLQ-HP-09` end-to-end multi-epic test passes cleanly with pinned Pre-Review, 55m auto-park, live Gate 4, and exclusive landing (V1, V2, V5) — V1 RED exit 1, V2 exit 0 (2 passed in 8.22s), V5 exit 0 (2 passed in 9.45s, `build/test-results/task_08_mlq.xml` fresh), BDD `tests` 1/1 covered
- [x] Contract-gate regression suites, `test_lte_skill_mass.py`, `ruff`, `mypy`, `bash -n scripts/verify.sh`, and BDD plan check pass cleanly (V3, V4) — V3 exit 0 (19 + 6 passed), V4 exit 0 (`30/30 covered — PASS`, `check-exposure: ok (58 files)`)
- [ ] Human review of `task_08` diff completes (Gate 5)
