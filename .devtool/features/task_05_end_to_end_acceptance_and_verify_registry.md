---
id: "task_05_end_to_end_acceptance_and_verify_registry"
status: "todo"
priority: "high"
assignee: null
epic: "full-auto-mode-skills"
dueDate: null
created: "2026-12-08T00:55:00+07:00"
modified: "2026-12-08T00:55:00+07:00"
completedAt: null
review_tier: "full"
labels: ["acceptance", "quality_gate", "integration"]
order: "c01"
---

# Task 05: End-to-End Multi-Epic Stacked Queue Acceptance and scripts/verify.sh Section 44 Registration

Epic: [full_auto_mode_skills](../epic/full_auto_mode_skills/full_auto_mode_skills.md)

## Requirement Analysis

Register all five Full Auto Mode test suites (`tests/test_fam_state_and_ledger.py`, `tests/test_fam_skill_contracts.py`, `tests/test_fam_lifecycle_hooks.py`, `tests/test_fam_runner_arbiter.py`, and `tests/test_fam_end_to_end_acceptance.py`) under Section 44 of `scripts/verify.sh`, and implement `tests/test_fam_end_to_end_acceptance.py` certifying the complete multi-epic stacked queue workflow (`playlist-core -> album-playback`) from `/full-auto-on` arming through Stage 1/2 `--by full-auto` ledger stamping, Role 2.1 Circuit-Breaker arbitration, stacked worktree prerequisite certification (`--allow-gate4-worktree` + `--base-ref epic/playlist-core`), deterministic auto-disarm on final Gate 4 completion, and Unified Gate 5 Executive Report synthesis (with zero unauthorized merges or pushes).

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
Scenario: [FAM-HP-04] [Tier C - Integration] End-to-end multi-epic stacked queue completes both epics to Gate 4, auto-disarms once, and renders Unified Gate 5 landing order
Given Full Auto Mode is armed for ordered target_epics ["playlist-core", "album-playback"] where "album_playback" declares "Depends on epic: playlist_core"
When "playlist-core" completes Stage 3, Role 2.1 arbitrates one first-occurrence FIX_LOOP via root-cause pivot, passes Gate 4 on branch "epic/playlist-core", registers "complete-epic --epic playlist-core --stacked-child album-playback --stacked-base epic/playlist-core", and "album-playback" branches stacked off "epic/playlist-core", passes Gate 4 against "--base-ref epic/playlist-core", and runs "complete-epic --epic album-playback"
Then Full Auto Mode remains armed after "playlist-core" finishes ("completed_epics": ["playlist-core"]), auto-disarms with disarmed_reason "gate5_reached" immediately when "album-playback" finishes, leaves "main" unmerged with zero unauthorized pushes, and renders a Unified Gate 5 report containing topological landing order "epic/playlist-core -> epic/album-playback" plus all Role 2.1 "FAD-01" audit details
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
  - `test_fam_hp_04_multi_epic_stacked_queue_auto_disarm_and_unified_gate5_report` builds a temporary Git repository (`main` base branch) with two epics (`playlist_core` / `playlist-core` and dependent `album_playback` / `album-playback` declaring `- **Depends on epic**: playlist_core`), arms Full Auto Mode via `bin/d3nexus full-auto on --epics playlist-core,album-playback --base main`, stamps Gates 1 & 2 via `--by full-auto`, runs `playlist-core` through Role 2.1 `FIX_LOOP` root-cause pivot arbitration and Gate 4 `epic` receipt certification on `.worktrees/playlist_core` (`epic/playlist-core`), calls `complete-epic --epic playlist-core --stacked-child album-playback --stacked-base epic/playlist-core` (verifying `armed` stays `True`), verifies `sync_task_status.py check-prereqs album_playback --allow-gate4-worktree` exits `0`, creates stacked `.worktrees/album_playback` (`git worktree add .worktrees/album_playback -b epic/album-playback epic/playlist-core`), runs `album-playback` against `--base-ref epic/playlist-core` to Gate 4 PASS, calls `complete-epic --epic album-playback` (verifying automatic disarm with `disarmed_reason == "gate5_reached"` and `main` HEAD unchanged), and verifies `render-report --epics playlist-core,album-playback` includes the topological landing order `epic/playlist-core -> epic/album-playback` and `FAD-01` details.
  - `V5` executes all 5 `tests/test_fam_*.py` suites together to produce `build/test-results/full-auto-mode-skills.xml` matching `Integration results:` in `full_auto_mode_skills.md` and covering all 16 `FAM-*` scenarios for `check_bdd_traceability.py tests --results`.

## Definition of Done

- [ ] `scripts/verify.sh` registers all 5 `tests/test_fam_*.py` suites under Section 44 (V2, V5)
- [ ] `FAM-HP-04` end-to-end stacked multi-epic acceptance passes and `build/test-results/full-auto-mode-skills.xml` covers all 16 `FAM-*` BDD scenarios (V2, V5)
- [ ] Existing multi-epic governance, gate approval ledger, and token-economy doc/rule regression suites pass without regressions (V3)
- [ ] `ruff check`, `ruff format --check`, `mypy`, and `scripts/verify.sh --static-only --quiet` pass with exit 0 (V4)

## Dependencies & Blockers

- Blocked by [Task 01](../epic/full_auto_mode_skills/task_01_full_auto_state_and_decision_ledger.md), [Task 02](../epic/full_auto_mode_skills/task_02_full_auto_skill_pair_and_family_docs.md), [Task 03](../epic/full_auto_mode_skills/task_03_lifecycle_gate_and_stacked_prereq_hooks.md), and [Task 04](../epic/full_auto_mode_skills/task_04_runner_role21_arbiter_and_pivot_caps.md).

## References & Rollback

- Reference HLD: [full_auto_mode_skills.md](../epic/full_auto_mode_skills/full_auto_mode_skills.md)
- Rollback: Revert Section 44 additions in `scripts/verify.sh` and delete `tests/test_fam_end_to_end_acceptance.py`.
