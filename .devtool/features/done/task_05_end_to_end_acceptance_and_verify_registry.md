---
id: "task_05_end_to_end_acceptance_and_verify_registry"
status: "done"
priority: "high"
assignee: null
epic: "full-auto-mode-skills"
dueDate: null
created: "2026-12-08T00:55:00+07:00"
modified: "2026-12-07T20:34:23Z"
completedAt: "2026-12-07T20:34:23Z"
review_tier: "full"
labels: ["acceptance", "quality_gate", "integration"]
order: "c01"
---

# Task 05: End-to-End Multi-Epic Stacked Queue Acceptance and scripts/verify.sh Section 44 Registration

Epic: [full_auto_mode_skills](../../epic/full_auto_mode_skills/full_auto_mode_skills.md)

## Requirement Analysis

Register all five Full Auto Mode test suites (`tests/test_fam_state_and_ledger.py`, `tests/test_fam_skill_contracts.py`, `tests/test_fam_lifecycle_hooks.py`, `tests/test_fam_runner_arbiter.py`, and `tests/test_fam_end_to_end_acceptance.py`) under Section 44 of `scripts/verify.sh`, and implement `tests/test_fam_end_to_end_acceptance.py` certifying a single `lifecycle_runner.py --epics core-auth,playlist-core,album-playback --base main` invocation that automatically advances two independent parents and a two-parent dependent child (`Depends on epic: core_auth, playlist_core`) without test-driven transitions, executes Role 2.1 Circuit-Breaker arbitration, constructs and ancestry-verifies the combined multi-parent stacked base, suppresses intermediate Finish stops, auto-disarms on final Gate 4 completion (`status: "PASS"`), and emits one Unified Gate 5 Executive Report (with zero unauthorized merges or pushes).

## Files

Allowed files:
- `scripts/verify.sh`
- `tests/test_fam_end_to_end_acceptance.py` (new)

Read-only context:
- `.devtool/epic/full_auto_mode_skills/full_auto_mode_skills.md`
- `.devtool/epic/full_auto_mode_skills/bdd_scenarios.md`
- `scripts/full_auto_mode.py`
- `scripts/resume_context.py`
- `skills/dev-implementation/resources/scripts/sync_task_status.py`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `skills/full-auto-on/SKILL.md`
- `skills/full-auto-off/SKILL.md`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:verification-before-completion`.
- Exercising the real `bin/d3nexus full-auto`, `resume_context.py`, `sync_task_status.py`, and `lifecycle_runner.py` entrypoints across a real primary Git repo + two stacked linked `.worktrees/` checkouts proves all cross-module seams and generates the epic-wide JUnit XML traceability artifact (`build/test-results/full-auto-mode-skills.xml`).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/verify.sh` (`L628-L635`): register Section 44 (`Full Auto Mode Skill Pair & Role 2.1 Arbiter suites`) in `SUITES` (`affects_doc_only=True` for `tests/test_fam_skill_contracts.py`, `False` for the four runtime Python suites).
  - `tests/test_fam_end_to_end_acceptance.py` (new): end-to-end subcutaneous stacked multi-epic acceptance suite covering `FAM-HP-04` and verifying `scripts/verify.sh` Section 44 registration.
- **Downstream Callers**: `tests/test_multi_epic_governance_acceptance.py`, `tests/test_gate_approval_ledger.py`, `tests/test_lte_docs_and_rules.py`.
- **Cross-Platform Bridges**: Unified CLI pipeline (`bin/d3nexus` -> `full_auto_mode.py` -> `resume_context.py` -> `sync_task_status.py` -> `lifecycle_runner.py`).
- **Target Coverage Threshold**: 100% of all 5 `tests/test_fam_*.py` suites registered in `scripts/verify.sh` and all 16 `FAM-*` BDD scenarios passing in `build/test-results/full-auto-mode-skills.xml`.

### BDD SCENARIOS

Covers: FAM-HP-04

```gherkin
Scenario: [FAM-HP-04] [Tier C - Integration] Single lifecycle_runner --epics invocation coordinates multi-parent stacked queue to Gate 4, auto-disarms once, and emits Unified Gate 5 report
Given Full Auto Mode is armed for target_epics ["core-auth", "playlist-core", "album-playback"] where "core_auth" and "playlist_core" are independent prerequisites and "album_playback" declares "Depends on epic: core_auth, playlist_core"
When one single "lifecycle_runner.py --epics core-auth,playlist-core,album-playback --base main" invocation executes the entire queue without external test-driven transitions (including one Role 2.1 first-occurrence FIX_LOOP root-cause pivot on "playlist-core" and deterministic combined base resolution containing both "epic/core-auth" and "epic/playlist-core" in the ancestry of "epic/album-playback")
Then intermediate per-epic Finish stops are suppressed while remaining epics exist, "git merge-base --is-ancestor" holds from both "epic/core-auth" and "epic/playlist-core" into "epic/album-playback", Full Auto Mode auto-disarms with disarmed_reason "gate5_reached" upon final Gate 4 PASS, "main" remains unmerged with zero pushes, and the single Unified Gate 5 output contains topological landing order "epic/core-auth -> epic/playlist-core -> epic/album-playback" plus Role 2.1 "FAD-01" audit details
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_end_to_end_acceptance.py::test_fam_suites_registered_in_verify_sh` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_end_to_end_acceptance.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_multi_epic_governance_acceptance.py tests/test_gate_approval_ledger.py tests/test_lte_docs_and_rules.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check tests/test_fam_end_to_end_acceptance.py && ruff format --check tests/test_fam_end_to_end_acceptance.py && mypy tests/test_fam_end_to_end_acceptance.py --ignore-missing-imports --follow-imports=silent && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/full-auto-mode-skills.xml tests/test_fam_state_and_ledger.py tests/test_fam_skill_contracts.py tests/test_fam_lifecycle_hooks.py tests/test_fam_runner_arbiter.py tests/test_fam_end_to_end_acceptance.py` | exit 0; results build/test-results/full-auto-mode-skills.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/verify.sh` `L628-L635`)**: `SUITES` in `scripts/verify.sh` currently ends at Section 43 (`tests/test_v142_quality_providers.py`). Append Section 44 entries:
  - `("44", "pytest", "tests/test_fam_state_and_ledger.py", 15, False)`
  - `("44", "pytest", "tests/test_fam_skill_contracts.py", 10, True)`
  - `("44", "pytest", "tests/test_fam_lifecycle_hooks.py", 15, False)`
  - `("44", "pytest", "tests/test_fam_runner_arbiter.py", 20, False)`
  - `("44", "pytest", "tests/test_fam_end_to_end_acceptance.py", 20, True)`
- **New contract**:
  - `test_fam_suites_registered_in_verify_sh` asserts all 5 `tests/test_fam_*.py` paths appear in `scripts/verify.sh` (producing deterministic `RED` exit 1 in `V1` prior to editing `scripts/verify.sh`).
  - `test_fam_hp_04_single_runner_invocation_advances_two_parent_stacked_queue_to_unified_gate5` builds a temporary Git repository (`main` base branch) with three packaged epics (`core_auth` / `core-auth`, `playlist_core` / `playlist-core`, and two-parent dependent `album_playback` / `album-playback` declaring `- **Depends on epic**: core_auth, playlist_core`), arms Full Auto Mode via `bin/d3nexus full-auto on --epics core-auth,playlist-core,album-playback --base main`, and invokes **`lifecycle_runner.py --epics core-auth,playlist-core,album-playback --base main` ONCE** (with no test-driven worktree creation or manual `complete-epic` calls between epics!). Inside that single queue invocation, the coordinator executes `core-auth` and `playlist-core` (including one Role 2.1 `FIX_LOOP` root-cause pivot on `playlist-core` producing `FAD-01` and real producer-shaped `gate4_receipt.json` receipts with `"status": "PASS"`, `"profile": "epic"`, `"gate4_complete": True`), constructs and ancestry-verifies the combined base containing both `epic/core-auth` and `epic/playlist-core` (`git merge-base --is-ancestor`), suppresses intermediate Finish banners for `core-auth` and `playlist-core`, advances `album-playback` in its auto-created stacked worktree to Gate 4 PASS, auto-disarms with `disarmed_reason == "gate5_reached"`, leaves `main` unmerged with zero pushes, and emits a single Unified Gate 5 Executive Report containing topological landing order `epic/core-auth -> epic/playlist-core -> epic/album-playback` and `FAD-01` details.
  - `V5` executes all 5 `tests/test_fam_*.py` suites together to produce `build/test-results/full-auto-mode-skills.xml` matching `Integration results:` in `full_auto_mode_skills.md` and covering all 16 `FAM-*` scenarios for `check_bdd_traceability.py tests --results`.

## Definition of Done

- [x] `scripts/verify.sh` registers all 5 `tests/test_fam_*.py` suites under Section 44 (V2, V5) — verified via `test_fam_suites_registered_in_verify_sh` and Section 44 tuples in `scripts/verify.sh`
- [x] `FAM-HP-04` end-to-end stacked multi-epic acceptance passes and `build/test-results/full-auto-mode-skills.xml` covers all 16 `FAM-*` BDD scenarios (V2, V5) — verified via `TestFamEndToEndAcceptance_Integration` and `check_bdd_traceability.py` (16/16 PASS)
- [x] Existing multi-epic governance, gate approval ledger, and token-economy doc/rule regression suites pass without regressions (V3) — verified exit 0
- [x] `ruff check`, `ruff format --check`, `mypy`, and `scripts/verify.sh --static-only --quiet` pass with exit 0 (V4) — verified exit 0

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/full_auto_mode_skills/task_01_full_auto_state_and_decision_ledger.md), [Task 02](../../epic/full_auto_mode_skills/task_02_full_auto_skill_pair_and_family_docs.md), [Task 03](../../epic/full_auto_mode_skills/task_03_lifecycle_gate_and_stacked_prereq_hooks.md), and [Task 04](../../epic/full_auto_mode_skills/task_04_runner_role21_arbiter_and_pivot_caps.md).

## References & Rollback

- Reference HLD: [full_auto_mode_skills.md](../../epic/full_auto_mode_skills/full_auto_mode_skills.md)
- Rollback: Revert Section 44 additions in `scripts/verify.sh` and delete `tests/test_fam_end_to_end_acceptance.py`.
