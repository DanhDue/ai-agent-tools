---
id: "task_07_skills_and_references_updates"
status: "done"
priority: "medium"
assignee: null
epic: "multi-epic-landing-queue"
dueDate: null
created: "2026-12-29T15:45:00+07:00"
modified: "2026-12-29T12:51:21Z"
completedAt: "2026-12-29T12:51:21Z"
labels: ["documentation", "workflow", "governance"]
order: "07"
review_tier: "full"
---

# Task 07: Update Seven Skills and References for Landing Queue and Two-Phase Ack

## Epic Reference

- **HLD**: [multi_epic_landing_queue.md](../../epic/multi_epic_landing_queue/multi_epic_landing_queue.md)
- **Source Spec**: [2026-12-29-multi-epic-landing-queue-design.md](../../epic/multi_epic_landing_queue/2026-12-29-multi-epic-landing-queue-design.md)
- **BDD Suite**: [bdd_scenarios.md](../../epic/multi_epic_landing_queue/bdd_scenarios.md)
- **Observations**: `#2538`, `#2629`, `#2619`

## Requirement Analysis

Update all seven skill surfaces concisely (putting bulky procedure text in `references/` so `SKILL.md` files stay within pinned caps enforced by `tests/test_ob2_docs_hygiene_integration.py` and `tests/test_tto_docs_and_slimming.py`), keeping frontmatter strictly `name` + `description`, English-only prose, modern Mermaid syntax (`flowchart`), and valid relative links:

1. `skills/dev-lifecycle/SKILL.md` (+ `references/governance-checklists.md`, `references/orchestration-roles.md`): add landing-queue turn between cross-model review convergence and Stage 4 Finish; distinguish `d3nexus back-pressure` (WIP cap on starting new epics) from `d3nexus landing-queue` (turn order for finishing epics); forbid peer-chat merge-order coordination.
2. `skills/dev-designer/SKILL.md` (+ `references/task-template-examples.md`): require `## Shared & Hot Surfaces` in HLDs; plan shared contracts, interfaces, and migrations as small **Unit 0** landed first on `develop`; ban feature-branch contract `Version:` bumps outside Unit 0.
3. `skills/dev-implementation/SKILL.md` (+ `references/worker-execution-rules.md`, `references/entry-point-and-resume.md`): pin `base_pin_sha` at Phase 1; use `base_pin_sha` for intermediate checks and Pre-Review Gate; enqueue after cross-model review; run the landing-turn loop (`claim` -> merge `develop` -> inspect contract delta -> Gate 4 on live `develop` -> owner yes -> `land`); note Obs `2619` boundary (never mutate sibling epics' worktree task copies).
4. `skills/quality_check/SKILL.md` (+ `references/gate4-speed-guide.md`): document machine-wide `heavy_gate_turn.lock`, unconditional `20.0 GiB` disk floor (`D3NEXUS_GATE_MIN_FREE_DISK_GB`), `base_pin_sha` (Pre-Review only), split `coverage` (no `{base_ref}`) vs `diff_coverage` (`{base_ref}`) manifest pattern, `base_ref_moved` cache diagnostics, and `BASE_MOVED_DURING_RUN` (Obs `2538`).
5. `skills/impact-analysis/SKILL.md`: document pinned-base Check 1/2 during parallel work vs live-base Check 2 in the landing turn and `hot_shared_doc` vs `code` classification.
6. `skills/sync-shared-contracts/SKILL.md`: document Unit 0 contract-first landing, two-phase ack (scoped check during parallel work, single owner-approved scoped `ack` + read-diff + regenerated brief at landing turn per Obs `2629`), `--allow-on-base`, and explicitly forbid `--all-rfcs`.
7. `skills/finishing-a-development-branch/SKILL.md`: document `landing-queue` turn enforcement in `cmd_land`, `park` / `55 min` `AWAITING_OWNER` auto-park, and opt-in `install-hook`.

## Impact Analysis & Blast Radius

- All listed skill paths match charter `behaviour_doc_paths: ["skills/**/*.md"]`, so `review_tier: "full"` applies.
- Anchors for modified files `> 200` lines:
  - `skills/dev-designer/references/task-template-examples.md` (`L87-L109`: Shared-Contract Templates, `L185-L209`: HLD Document Structure)
  - `skills/dev-implementation/SKILL.md` (`L105-L250`: Phase 1–2 workflow and integration)
  - `skills/quality_check/references/gate4-speed-guide.md` (`L95-L133`: How heavy steps share the host, `L134-L222`: Host load gate and worktree tokens)
  - `skills/sync-shared-contracts/SKILL.md` (`L60-L130`: Orchestrated bridge and CLI reference)
  - `skills/finishing-a-development-branch/SKILL.md` (`L120-L200`: Pre-Finish Hook and Update onto Base)
- Pinned cap, phrase, and link-check suites: `tests/test_ob2_docs_hygiene_integration.py`, `tests/test_tto_docs_and_slimming.py`, `tests/test_g4t_pre_review_gate.py` (`test_g4t_ar_07`), `tests/test_ohk_docs_and_acceptance.py` (`-k "not verify_sh"`), `tests/test_lte_skill_mass.py` (checks `task-observer` and `subagent-driven-development` only), `skills/doc_quality_check/resources/scripts/check_document.py`, and new contract suite `tests/test_mlq_skills_contract_integration.py`.

## Files

Allowed files:
- `skills/dev-lifecycle/SKILL.md`
- `skills/dev-lifecycle/references/governance-checklists.md`
- `skills/dev-lifecycle/references/orchestration-roles.md`
- `skills/dev-designer/SKILL.md`
- `skills/dev-designer/references/task-template-examples.md`
- `skills/dev-implementation/SKILL.md`
- `skills/dev-implementation/references/worker-execution-rules.md`
- `skills/dev-implementation/references/entry-point-and-resume.md`
- `skills/quality_check/SKILL.md`
- `skills/quality_check/references/gate4-speed-guide.md`
- `skills/impact-analysis/SKILL.md`
- `skills/sync-shared-contracts/SKILL.md`
- `skills/finishing-a-development-branch/SKILL.md`
- `tests/test_mlq_skills_contract_integration.py` (new)

Read-only context:
- `scripts/landing_queue.py`
- `skills/quality_check/resources/scripts/_host_heavy_semaphore.py`
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `skills/sync-shared-contracts/resources/scripts/sync_contracts.py`
- `skills/impact-analysis/resources/scripts/check_code_impact.py`
- `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py`

## Decisions Already Made

- **Source (`AGENTS.md`)**: Every `SKILL.md` frontmatter holds strictly `name` + `description`; internal cross-references use `d3nexus:`; all markdown links resolve and headings match anchors.
- **Source (`skills/sync-shared-contracts/SKILL.md`)**: Remove any guidance recommending `--all-rfcs` and state explicitly that `--all-rfcs` is forbidden in lifecycle workflows.
- **Source (`skills/dev-designer/SKILL.md`)**: Require `## Shared & Hot Surfaces` and Unit 0 contract-first landing in HLDs.
- **Source (`docs/superpowers/specs` / Gate 1 decision)**: Document the `55 min` `AWAITING_OWNER` hold window and `20.0 GiB` heavy-gate disk floor verbatim.
- **Pinned caps & invariants (`tests/test_ob2_docs_hygiene_integration.py:76-77,191-388`, `tests/test_tto_docs_and_slimming.py:61,94,104`)**:
  - `skills/dev-designer/SKILL.md` <= `22528` UTF-8 bytes
  - `skills/dev-implementation/SKILL.md` <= `4470` words (stricter than `test_tto`'s `4500`)
  - `skills/dev-lifecycle/SKILL.md` <= `2500` words
  - Preserve pinned `test_ob2` transition phrases and directives (e.g., `dated \`Packaged (<date>)\` Status`, `R7`, `rolls back on failure`, `dev_config.py resolve` prose, `d3nexus resume-context`, `d3nexus dev-config`, `base moved during run`, `quiet`, `sha256:`, `WATERMARK_PINNING_TESTS_DETECTED`, `.agents/contract_sync.json`, `commit before init`).
  - `tests/test_lte_skill_mass.py` checks `task-observer` and `subagent-driven-development` only; `task_07`'s caps are enforced by `test_ob2_docs_hygiene_integration.py`, `test_tto_docs_and_slimming.py`, `test_g4t_pre_review_gate.py`, and `test_ohk_docs_and_acceptance.py`.

### BDD SCENARIOS

Covers: MLQ-FR-05

```gherkin
Scenario: [MLQ-FR-05] [Tier A - Unit] Updated skill files satisfy markdown lint, links, and byte-cap suite
  Given all seven updated skills and reference files
  When check_document.py and pytest tests/test_lte_skill_mass.py run
  Then check_document.py reports 0 findings, test_lte_skill_mass.py exits 0, and skills/sync-shared-contracts/SKILL.md forbids --all-rfcs while skills/dev-designer/SKILL.md requires ## Shared & Hot Surfaces and Unit 0
```

## Verification

| ID | Phase | Command | Expect | Needs |
|---|---|---|---|---|
| V1 | GREEN | `python3 skills/doc_quality_check/resources/scripts/check_document.py skills/dev-lifecycle/SKILL.md skills/dev-lifecycle/references/governance-checklists.md skills/dev-lifecycle/references/orchestration-roles.md skills/dev-designer/SKILL.md skills/dev-designer/references/task-template-examples.md skills/dev-implementation/SKILL.md skills/dev-implementation/references/worker-execution-rules.md skills/dev-implementation/references/entry-point-and-resume.md skills/quality_check/SKILL.md skills/quality_check/references/gate4-speed-guide.md skills/impact-analysis/SKILL.md skills/sync-shared-contracts/SKILL.md skills/finishing-a-development-branch/SKILL.md` | exit 0; contains "0 findings" | — |
| V2 | REGRESSION | `python3 -m pytest -q --tb=short tests/test_ob2_docs_hygiene_integration.py tests/test_tto_docs_and_slimming.py tests/test_lte_skill_mass.py && python3 -m pytest -q --tb=short tests/test_g4t_pre_review_gate.py -k test_g4t_ar_07 && env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short tests/test_ohk_docs_and_acceptance.py -k "not verify_sh"` | exit 0; contains "passed" | — |
| V3 | TIER-B | `ruff format --check tests/test_mlq_skills_contract_integration.py && ruff check tests/test_mlq_skills_contract_integration.py && mypy --ignore-missing-imports tests/test_mlq_skills_contract_integration.py` | exit 0 | — |
| V4 | TIER-C | `python3 -m pytest -q --tb=short tests/test_mlq_skills_contract_integration.py --junitxml=build/test-results/task_07_mlq.xml` | exit 0; results build/test-results/task_07_mlq.xml | — |

RED: n/a — documentation-only skill updates paired with a non-runtime contract test verifying markdown lint, byte caps, and required policy clauses

## Stop and Report If

- Any `SKILL.md` frontmatter gains a key other than `name` or `description`.
- `tests/test_ob2_docs_hygiene_integration.py`, `tests/test_tto_docs_and_slimming.py`, `tests/test_g4t_pre_review_gate.py`, `tests/test_ohk_docs_and_acceptance.py`, or `tests/test_lte_skill_mass.py` fails a size cap, phrase, or link assertion.
- Any file outside `Allowed files` needs to be edited to make tests pass.
- Any skill text weakens an existing check or recommends `--all-rfcs`.

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/multi_epic_landing_queue/task_01_landing_queue_core_cli_and_hooks.md), [Task 02](../../epic/multi_epic_landing_queue/task_02_heavy_gate_turn_and_disk_preflight.md), [Task 03](../../epic/multi_epic_landing_queue/task_03_verify_runner_pin_mode_and_cache_diag.md), [Task 04](../../epic/multi_epic_landing_queue/task_04_integrate_branch_turn_enforcement.md), [Task 05](../../epic/multi_epic_landing_queue/task_05_sync_contracts_two_phase_and_guards.md), [Task 06](../../epic/multi_epic_landing_queue/task_06_impact_analysis_base_mode_and_hot_docs.md)

## Definition of Done

- [x] All seven skills and listed reference files document Option A, `55 min` auto-park, `20.0 GiB` disk floor, Unit 0, two-phase ack, pinned Pre-Review base, and split coverage cache cleanly (V1, V4) — exit 0, 13 documents 0 findings, 14 passed
- [x] `check_document.py` reports `0 findings` across all 13 modified Markdown files (V1) — exit 0, checked 13 documents, 0 findings
- [x] `tests/test_ob2_docs_hygiene_integration.py`, `tests/test_tto_docs_and_slimming.py`, `test_g4t_ar_07`, `test_ohk_docs_and_acceptance.py -k "not verify_sh"`, `tests/test_lte_skill_mass.py`, and `TIER-B` checks pass cleanly (V2, V3) — exit 0, 16 passed; 2 passed; 5 passed; ruff/mypy clean
- [x] `tests/test_mlq_skills_contract_integration.py` confirms `skills/sync-shared-contracts/SKILL.md` forbids `--all-rfcs` and `skills/dev-designer/SKILL.md` requires `## Shared & Hot Surfaces` and Unit 0 (V4) — exit 0, 14 passed, build/test-results/task_07_mlq.xml fresh
- [ ] Human review of `task_07` diff completes (Gate 5)
