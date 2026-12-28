# Batch 2 Observations: Documentation and Skill Hygiene (HLD)

## Meta Data

- **Epic name**: `obs_batch2_docs_hygiene`
- **Status**: Draft — awaiting Gate 2 approval
- **Change kind**: `feature`
- **Design model**: `gemini-4-helium-xhigh`
- **PIC**: role-2.1-architect (host profile identifier omitted per session privacy rules)
- **Platform**: `python` (d3nexus agent kit Markdown skills and doc-contract tests)
- **Base commit**: `73ae8386` (local `main`)
- **Depends on epic**: None
- **Source Spec**: [2026-12-28-obs-batch2-docs-hygiene-design.md](2026-12-28-obs-batch2-docs-hygiene-design.md)

## Table of Contents

- [Meta Data](#meta-data)
- [Background](#background)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Architecture](#architecture)
- [Feature Maintenance Map](#feature-maintenance-map)
- [Shared Contract Impact](#shared-contract-impact)
- [Observations Addressed](#observations-addressed)
- [Least-Confident Decisions](#least-confident-decisions)
- [Verification Environment](#verification-environment)
- [Integration Test Plan](#integration-test-plan)
- [Rollout Strategy](#rollout-strategy)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Background

Twenty-five open observations from Batch 2 target documentation accuracy and recurring UI/test lessons across the d3nexus skill library (`skills/`). Twelve Group A workflow items are pure prose corrections, three Group A items (`2544`, `2617`, `2631`) have prose parts deliverable now plus code parts deferred to Batch 3, and ten Group B UI/test lessons belong in a single on-demand reference linked from each relevant skill without raising any skill word or byte cap.

## Goals and Non-Goals

- **Goals**:
  - Update all Group A workflow rules and remove stale packaging/link prose across the affected skills and references.
  - Consolidate all ten Group B UI/test lessons into `skills/dev-implementation/references/ui-and-test-lessons.md` with one-line load-triggered pointers using exact per-file relative depths.
  - Keep every `SKILL.md` file within existing word/byte caps (`dev-lifecycle/SKILL.md <= 2500` words, `dev-implementation/SKILL.md <= 4470` words, `dev-designer/SKILL.md <= 22528` bytes).
  - Amend the single pinned anchor assertion in `tests/test_tto_docs_and_slimming.py:240` (`#2617`).
  - Add a Tier C1 doc-contract integration test (`tests/test_ob2_docs_hygiene_integration.py`, registered in `scripts/verify.sh` section 72) certifying every scenario in `bdd_scenarios.md`.
- **Non-Goals**:
  - No edits to production scripts (defer `#2544` script changes, `#2617` cross-file anchor checker in `scripts/verify.sh`, and `#2631` commit listing in `manage_worker_pool.py` to Batch 3).
  - No raising of any word-cap or byte-cap test assertion.
  - No edits to `.vscode/settings.json`, `*.vi.md`, or historical plan `docs/superpowers/plans/2026-10-09-finishing-branch-rebase.en.md`.
  - No changes to observations `2522` or `2528`, and no Cargo measurement work on D3Nexus.

## Architecture

```mermaid
flowchart TD
    T1["Task 01: ui-and-test-lessons.md & worker-execution-rules.md"] --> T2["Task 02: lifecycle, review, doc_quality_check, quality_check, verification"]
    T1 --> T3["Task 03: worktrees, finishing, save-context, check-tasks, sync-shared-contracts"]
    T1 --> T4["Task 04: brainstorming, designer, implementation, doc-brainstorming, plans, TDD, debug, flutter-ui-audit"]
    T2 --> T5["Task 05: Amend #2617 test pin & OB2 Tier C1 doc-contract suite"]
    T3 --> T5
    T4 --> T5
```

Wave plan (2-slot pool, disjoint `Allowed files` within every parallel wave):

- **Wave 1**: `task_01` (creates `ui-and-test-lessons.md` first so every downstream relative link resolves).
- **Wave 2**: `task_02` and `task_03` (disjoint skill sets, parallel).
- **Wave 3**: `task_04` (disjoint skill set; includes word/byte trimming for `dev-designer` and `dev-implementation`).
- **Wave 4**: `task_05` (new `tests/test_ob2_docs_hygiene_integration.py`, single section 72 registry line in `scripts/verify.sh`, full doc/cap/link verification). `task_03` owns the line 240 `(amend)` of `tests/test_tto_docs_and_slimming.py` in the same commit as the `#2617` anchor change.

## Feature Maintenance Map

| Area | Primary File(s) | Key Invariant |
| --- | --- | --- |
| Consolidated UI & test lessons | `skills/dev-implementation/references/ui-and-test-lessons.md` | Contains all 10 Group B lessons (`2448`, `2556`, `2562`, `2572`, `2597`, `2600`, `2602`, `2605`, `2608`, `2627`) with linked ToC |
| Worker recovery & contract rules | `skills/dev-implementation/references/worker-execution-rules.md` | Holds `#2476`, `#2532`, `#2536` (Phase 4 note), `#2544` (doc path), `#2631` (doc check) |
| Relative pointer depths | `skills/dev-implementation/SKILL.md`, `skills/dev-brainstorming/references/grounding-and-self-review.md`, sibling `skills/*/SKILL.md` | `references/...` inside `dev-implementation`, `../../dev-implementation/references/...` inside `dev-brainstorming/references/`, `../dev-implementation/references/...` inside sibling `SKILL.md` |
| Packaging & lifecycle docs | `skills/dev-lifecycle/SKILL.md`, `skills/principal-review/SKILL.md` | Match `package_epic.py` dated `Packaged (<date>)` rewrite & R7 rollback; no manual `sync_task_status.py epic ... Packaged` step |
| Commit-format anchor | `skills/dev-designer/SKILL.md`, `skills/finishing-a-development-branch/SKILL.md`, `skills/doc-brainstorming/SKILL.md`, `tests/test_tto_docs_and_slimming.py` | All point to `../../rules/CRITICAL_RULES.md#2-commit-message-format-universal-standard` |
| Portable kit CLI commands | `skills/dev-brainstorming/SKILL.md`, `skills/dev-designer/SKILL.md`, `skills/dev-implementation/SKILL.md` | Use `d3nexus resume-context` / `d3nexus dev-config` (preserving `dev_config.py resolve` prose token for `test_tto_docs_and_slimming.py`) |

## Shared Contract Impact

None — self-contained feature (`ai-agent-tools` has no `shared-contracts/` directory or `.agents/contract_map.json`).

## Observations Addressed

| Observation | Outcome | Still open |
| --- | --- | --- |
| 2476 | resolved | |
| 2477 | resolved | |
| 2519 | resolved | |
| 2521 | resolved | |
| 2532 | resolved | |
| 2535 | resolved | |
| 2536 | resolved | |
| 2544 | partial | Code items moved to Batch 3: `run_task_checks.py red --hold-back` or Condition 5 rule, `resume_context.py` `fix-planner` brief questions, and `strict=False` JSON parsing in runner. |
| 2565 | resolved | |
| 2583 | resolved | |
| 2588 | resolved | |
| 2591 | resolved | |
| 2606 | resolved | |
| 2617 | partial | Code item moved to Batch 3: cross-file `path.md#anchor` check in `scripts/verify.sh`. |
| 2631 | partial | Code item moved to Batch 3: printing commits outside tasks in `manage_worker_pool.py sweep-observations --list`. |
| 2448 | resolved | |
| 2556 | resolved | |
| 2562 | resolved | |
| 2572 | resolved | |
| 2597 | resolved | |
| 2600 | resolved | |
| 2602 | resolved | |
| 2605 | resolved | |
| 2608 | resolved | |
| 2627 | resolved | |

## Least-Confident Decisions

### LCD-1: Fitting `skills/dev-designer/SKILL.md` under 22528 bytes without losing pinned keywords

- **Assumption**: `#2617` adds `+21` bytes (`#2-commit-message-format-universal-standard` vs `#commit-message-format`), and replacing the 3 `python3 scripts/resume_context.py` invocations saves `33` bytes, leaving only `~28` bytes before the ~95-byte `ui-and-test-lessons.md` pointer. Relocating non-pinned prose verbatim to `skills/dev-designer/references/design-grounding-checklists.md` is **required** (not optional) to stay `<= 22528` bytes without dropping any keyword checked by `tests/test_tto_docs_and_slimming.py`, `tests/test_workflow_anti_rationalization.py`, `tests/test_ohk2_skill_docs.py`, or `tests/test_dtrp_design_risk_consumers_integration.py`.
- **If wrong**: Either the byte cap check (`<= 22528`) or a pinned-keyword test fails in Stage 3; fix must relocate additional non-pinned prose to `design-grounding-checklists.md` rather than raising any cap.
- **Tasks**: `task_04_design_impl_skills_and_group_b_pointers.md`

### LCD-2: Fitting `skills/dev-implementation/SKILL.md` under 4470 words while keeping mandatory pointers

- **Assumption**: Replacing `python3 scripts/resume_context.py` / `dev_config.py` saves zero words (2 tokens -> 2 tokens), and `skills/dev-implementation/SKILL.md` has only `11` words free (`4459/4470`). `task_04` therefore includes `skills/dev-implementation/references/entry-point-and-resume.md` in `Allowed files` as an explicit offload target, keeps `#2536` Phase 4 details in `worker-execution-rules.md`, drops redundant repetition where `worker-execution-rules.md` / `finishing-a-development-branch` already hold the rules, and budgets every addition so `dev-implementation/SKILL.md` remains `<= 4470` words (`tests/test_erif_e2e_acceptance_integration.py:1260`) with `dev_config.py resolve` and all `MANDATORY: read ...` pointers preserved.
- **If wrong**: `test_erif_e2e_acceptance_integration.py` or `test_fpg_governance_text.py` fails on word count or pointer phrasing; fix must offload prose to `entry-point-and-resume.md` rather than raising the cap.
- **Tasks**: `task_04_design_impl_skills_and_group_b_pointers.md`

### LCD-3: Relative link resolution and `#2606` grep coverage across all touched skills

- **Assumption**: Exact per-file relative paths (`references/...`, `../../dev-implementation/references/...`, `../dev-implementation/references/...`) pass `scripts/verify.sh` `sec_3`, and no test outside `tests/test_tto_docs_and_slimming.py` pins `python3 scripts/resume_context.py` or `python3 scripts/dev_config.py` inside the edited `SKILL.md` files (note `tests/test_dtrp_docs_contract_integration.py:256` pins `skills/dev-designer/references/design-risk-sections.md`, which is untouched).
- **If wrong**: A skill-contract test in `scripts/verify.sh` fails on an unexpected text assertion or link path; `task_05` surfaces it immediately before Gate 4.
- **Tasks**: `task_01_ui_and_test_lessons_reference.md`, `task_05_pinned_anchor_test_and_verification.md`

## Verification Environment

- **Isolation**: Runs inside an isolated git worktree branched from local `main` (`73ae8386`). No database, network, simulator, or live LLM credentials are required (`Needs: —` for every task).
- **Forbidden live stores**: Never mutate `.vscode/settings.json`, `skill-observations/observation-log/` (during Stage 3), or `*.vi.md`.
- **Host load**: Run `scripts/verify.sh` with `VERIFY_SH_WORKERS=5` if host is busy; run pytest per file where command guard applies.

## Integration Test Plan

Integration test roots: tests/
Protected paths: .agents/quality/**, .devtool/epic/obs_batch2_docs_hygiene/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 tests/test_ob2_docs_hygiene_integration.py --junitxml=build/test-results/task_05_ob2.xml -> build/test-results/task_05_ob2.xml

Additional repo-level verification executed at Gate 4:

- `python3 -m unittest scripts/test_lifecycle_signals.py scripts/test_lifecycle_document_contract.py`
- `python3 -m pytest -q --tb=short tests/test_tto_docs_and_slimming.py tests/test_erif_e2e_acceptance_integration.py tests/test_dtrp_docs_contract_integration.py tests/test_dtrp_design_risk_consumers_integration.py tests/test_fpg_governance_text.py tests/test_workflow_anti_rationalization.py tests/test_mrtr_docs_and_stage1_pointer_integration.py tests/test_gfhs_end_to_end_acceptance.py tests/test_fam_skill_contracts.py`
- `python3 skills/doc_quality_check/resources/scripts/check_document.py --require-toc skills/dev-implementation/references/ui-and-test-lessons.md`
- `VERIFY_SH_WORKERS=5 bash scripts/verify.sh`

## Rollout Strategy

1. Package after Gate 2 + `/principal-review` convergence.
2. Execute Waves 1–4 inside `.worktrees/obs_batch2_docs_hygiene` using `d3nexus:dev-implementation` with a 2-slot worker pool.
3. Run Pre-Review Gate, cross-family `/cross-model-review`, and Gate 4.
4. Stop before merging to local `main` for Role 1.0 Gate 5 sign-off; after landing, run `./bin/d3nexus obs-close-epic obs_batch2_docs_hygiene --base main` (confirming `2544`, `2617`, and `2631` remain open for Batch 3).

## Kanban Tasks Breakdown

- [Task 01: Consolidated UI/Test Lessons Reference and Worker Execution Rules](task_01_ui_and_test_lessons_reference.md)
- [Task 02: Lifecycle, Packaging, Review, and Quality-Check Skills](task_02_lifecycle_packaging_and_review_skills.md)
- [Task 03: Worktree, Finishing, Context, Tasks, and Contract Skills](task_03_worktree_finishing_and_context_skills.md)
- [Task 04: Brainstorming, Designer, Implementation, and Group B Pointer Skills](task_04_design_impl_skills_and_group_b_pointers.md)
- [Task 05: Pinned Anchor Test Amendment and OB2 Tier C1 Verification Suite](task_05_pinned_anchor_test_and_verification.md)

## Spec Errata

None.
