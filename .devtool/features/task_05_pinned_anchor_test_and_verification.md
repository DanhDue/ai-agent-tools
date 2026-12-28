---
id: "task_05_pinned_anchor_test_and_verification"
status: "todo"
priority: "high"
assignee: null
epic: "obs_batch2_docs_hygiene"
dueDate: null
created: "2026-12-28T11:36:00+07:00"
modified: "2026-12-28T11:36:00+07:00"
completedAt: null
labels: ["docs", "tests", "verification"]
order: "a05"
review_tier: "full"
depends_on:
  - "task_01_ui_and_test_lessons_reference"
  - "task_02_lifecycle_packaging_and_review_skills"
  - "task_03_worktree_finishing_and_context_skills"
  - "task_04_design_impl_skills_and_group_b_pointers"
---

# Task 05: Pinned Anchor Test Amendment and OB2 Tier C1 Verification Suite

## Epic Reference

- **Epic**: [obs_batch2_docs_hygiene](../epic/obs_batch2_docs_hygiene/obs_batch2_docs_hygiene.md)
- **Source Spec**: [2026-12-28-obs-batch2-docs-hygiene-design.md](../epic/obs_batch2_docs_hygiene/2026-12-28-obs-batch2-docs-hygiene-design.md)
- **BDD Suite**: [bdd_scenarios.md](../epic/obs_batch2_docs_hygiene/bdd_scenarios.md)

## Requirement Analysis

Amend line 240 of `tests/test_tto_docs_and_slimming.py` to assert the real `rules/CRITICAL_RULES.md` heading anchor (`#2-commit-message-format-universal-standard`, approved at Gate 1 for `#2617`), and add `tests/integration/test_ob2_docs_hygiene_integration.py` covering every scenario in `bdd_scenarios.md` (`OB2-HP-01`, `OB2-HP-02`, `OB2-EC-01`, `OB2-ST-01`, `OB2-AR-01`, `OB2-FR-01`) with unique scenario ID tags (`LCD-3`). Run all skill-contract tests covering touched files and `check_bdd_traceability.py`.

## Files

Allowed files:
- `tests/test_tto_docs_and_slimming.py` (amend) — line 240 `#2617` stale commit-format anchor assertion must match real `rules/CRITICAL_RULES.md` heading `#2-commit-message-format-universal-standard`
- `tests/integration/test_ob2_docs_hygiene_integration.py` (new)

Read-only context:
- `rules/CRITICAL_RULES.md`
- `skills/dev-implementation/references/ui-and-test-lessons.md`
- `skills/dev-implementation/references/worker-execution-rules.md`
- `skills/dev-lifecycle/SKILL.md`
- `skills/principal-review/SKILL.md`
- `skills/doc_quality_check/SKILL.md`
- `skills/quality_check/SKILL.md`
- `skills/quality_check/references/provider-registry-contract.md`
- `skills/flutter-quality-check/SKILL.md`
- `skills/verification-before-completion/SKILL.md`
- `skills/using-git-worktrees/SKILL.md`
- `skills/finishing-a-development-branch/SKILL.md`
- `skills/save-context/SKILL.md`
- `skills/check-tasks/SKILL.md`
- `skills/sync-shared-contracts/SKILL.md`
- `skills/dev-brainstorming/SKILL.md`
- `skills/dev-brainstorming/references/grounding-and-self-review.md`
- `skills/dev-designer/SKILL.md`
- `skills/dev-implementation/SKILL.md`
- `skills/doc-brainstorming/SKILL.md`
- `skills/writing-plans/SKILL.md`
- `skills/test-driven-development/SKILL.md`
- `skills/systematic-debugging/SKILL.md`
- `skills/flutter-ui-audit/SKILL.md`

## Design Rationale & Applicable Skills

- **Applicable Skills**: `test-driven-development`, `python-quality-check`, `verification-before-completion`.
- Only line 240 of `tests/test_tto_docs_and_slimming.py` is amended (no word/byte cap lines are touched).
- Consolidating all 6 BDD scenario assertions into `tests/integration/test_ob2_docs_hygiene_integration.py` verifies real repository files with zero mocks and satisfies Tier C1 result-based provenance.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `tests/test_tto_docs_and_slimming.py` (`test_tto_st_05_pre_finish_bilingual_sync_hook`, L224-L241).
  - `tests/integration/test_ob2_docs_hygiene_integration.py` (new): 6 scenario test functions tagged `[OB2-HP-01]`, `[OB2-HP-02]`, `[OB2-EC-01]`, `[OB2-ST-01]`, `[OB2-AR-01]`, `[OB2-FR-01]`.
- **Downstream Callers**: `scripts/verify.sh` Section 11 runs `tests/test_tto_docs_and_slimming.py`; Gate 4 `Integration results:` runs `tests/integration/test_ob2_docs_hygiene_integration.py`.
- **Cross-Platform Bridges**: None.

### BDD SCENARIOS

Covers: OB2-HP-01, OB2-HP-02, OB2-EC-01, OB2-ST-01, OB2-AR-01, OB2-FR-01


```gherkin
Scenario: [OB2-HP-01] [Tier C - Integration] Consolidated UI/test reference and Group A workflow skills carry all required rules
Given the completed obs_batch2_docs_hygiene documentation edits across skills/
When tests/integration/test_ob2_docs_hygiene_integration.py inspects skills/dev-implementation/references/ui-and-test-lessons.md, skills/dev-implementation/references/worker-execution-rules.md, and every edited Group A SKILL.md
Then ui-and-test-lessons.md contains a valid linked Table of Contents and all 10 lesson IDs (2448, 2556, 2562, 2572, 2597, 2600, 2602, 2605, 2608, 2627), worker-execution-rules.md documents gated host concurrency checks (2476), no hardcoded sha256: contract literals (2532), Phase 4 .agents/contract_sync.json inclusion (2536), recovery for regressions outside Allowed files (2544), and checking commits outside tasks before disposing review notes (2631), and each Group A skill contains its mandated rule text (2477, 2519, 2521, 2532, 2535, 2536, 2565, 2567, 2583, 2588, 2591, 2606)

Scenario: [OB2-HP-02] [Tier C - Integration] Every Group B skill pointer uses the exact relative directory depth and resolves on disk
Given the single-line pointers added to skills/dev-implementation/SKILL.md, skills/dev-brainstorming/references/grounding-and-self-review.md, and all sibling skills/<name>/SKILL.md files listed in the epic plan
When tests/integration/test_ob2_docs_hygiene_integration.py parses every Markdown link targeting ui-and-test-lessons.md
Then skills/dev-implementation/SKILL.md links references/ui-and-test-lessons.md, skills/dev-brainstorming/references/grounding-and-self-review.md links ../../dev-implementation/references/ui-and-test-lessons.md, and every other listed sibling SKILL.md links ../dev-implementation/references/ui-and-test-lessons.md with every resolved path and heading anchor existing on disk

Scenario: [OB2-EC-01] [Tier C - Integration] All stale #commit-message-format links in skills and the pinned test resolve to the real heading
Given rules/CRITICAL_RULES.md defines heading "## 2. Commit Message Format (Universal Standard)" with anchor #2-commit-message-format-universal-standard
When tests/integration/test_ob2_docs_hygiene_integration.py scans skills/dev-designer/SKILL.md, skills/finishing-a-development-branch/SKILL.md, skills/doc-brainstorming/SKILL.md, and tests/test_tto_docs_and_slimming.py
Then zero occurrences of CRITICAL_RULES.md#commit-message-format) remain in any of those four files, and all four files reference ../../rules/CRITICAL_RULES.md#2-commit-message-format-universal-standard

Scenario: [OB2-ST-01] [Tier C - Integration] Packaging, worktree cleanup, and base-merge docs reflect actual script transitions
Given the updated skills/dev-lifecycle/SKILL.md, skills/principal-review/SKILL.md, skills/using-git-worktrees/SKILL.md, skills/finishing-a-development-branch/SKILL.md, skills/save-context/SKILL.md, and skills/check-tasks/SKILL.md
When tests/integration/test_ob2_docs_hygiene_integration.py verifies transition rules
Then dev-lifecycle/SKILL.md omits the obsolete manual "sync_task_status.py epic <epic_dir> Packaged" command and describes package_epic.py dated status rewrite plus R7 rollback, finishing-a-development-branch/SKILL.md documents native-worktree-isolated exit (2583), post-base-merge prove-tests plus audit_epic.py --require-proof plus traceability plus quality plus --mark-gate4-complete sequence (2588), uncarded follow-up scan (2565), and standalone done-judgement question (2591), and save-context/SKILL.md documents linked-worktree --gate writes (2536) and the 4-item session-close temp-folder checklist (2567)

Scenario: [OB2-AR-01] [Tier C - Integration] Edited skills respect all existing word/byte caps and portable CLI command rules
Given the existing caps (dev-lifecycle/SKILL.md <= 2500 words, dev-implementation/SKILL.md <= 4470 words, dev-designer/SKILL.md <= 22528 bytes, rules/CRITICAL_RULES.md <= 8192 bytes)
When tests/integration/test_ob2_docs_hygiene_integration.py measures every capped file and checks CLI references
Then every capped file stays within its unmodified threshold, and skills/dev-brainstorming/SKILL.md, skills/dev-designer/SKILL.md, and skills/dev-implementation/SKILL.md contain zero bare "python3 scripts/resume_context.py" or "python3 scripts/dev_config.py" commands while preserving "dev_config.py resolve" prose in dev-implementation/SKILL.md

Scenario: [OB2-FR-01] [Tier C - Integration] Recovery guidance for blocked regressions, partial doc re-audits, and unverified notes is explicit
Given the updated skills/dev-implementation/references/worker-execution-rules.md, skills/doc_quality_check/SKILL.md, and skills/quality_check/SKILL.md
When tests/integration/test_ob2_docs_hygiene_integration.py checks recovery instructions
Then worker-execution-rules.md defines "A Task Blocked by a Regression Outside Its Allowed Files" with standing fix-planner questions ("product code, test double, or both?") and notes that a passing revert identifies a trigger, not a cause (2544), doc_quality_check/SKILL.md permits a Check 3 diff-only second pass with verdict "PASSED at <state>; N corrections applied after, not re-audited" and requires source verification before editing (2519), and quality_check/SKILL.md, provider-registry-contract.md, and flutter-quality-check/SKILL.md require checking known Satellite manifests before releasing new BLOCKED rules (2521)
```

Scenario: [OB2-HP-01] [Tier C - Integration] Consolidated UI/test reference and Group A workflow skills carry all required rules
- **Given** the completed `obs_batch2_docs_hygiene` documentation edits across `skills/`
- **When** `tests/integration/test_ob2_docs_hygiene_integration.py` inspects `skills/dev-implementation/references/ui-and-test-lessons.md`, `skills/dev-implementation/references/worker-execution-rules.md`, and every edited Group A `SKILL.md`
- **Then** `ui-and-test-lessons.md` contains a valid linked Table of Contents and all 10 lesson IDs (`2448`, `2556`, `2562`, `2572`, `2597`, `2600`, `2602`, `2605`, `2608`, `2627`)
- **And** `worker-execution-rules.md` documents gated host concurrency checks (`2476`), no hardcoded `sha256:` contract literals (`2532`), Phase 4 `.agents/contract_sync.json` inclusion (`2536`), recovery for regressions outside `Allowed files` (`2544`), and checking commits outside tasks before disposing review notes (`2631`)
- **And** each Group A skill contains its mandated rule text (`2477`, `2519`, `2521`, `2532`, `2535`, `2536`, `2565`, `2567`, `2583`, `2588`, `2591`, `2606`)

Scenario: [OB2-HP-02] [Tier C - Integration] Every Group B skill pointer uses the exact relative directory depth and resolves on disk
- **Given** the single-line pointers added to `skills/dev-implementation/SKILL.md`, `skills/dev-brainstorming/references/grounding-and-self-review.md`, and all sibling `skills/<name>/SKILL.md` files listed in the epic plan
- **When** `tests/integration/test_ob2_docs_hygiene_integration.py` parses every Markdown link targeting `ui-and-test-lessons.md`
- **Then** `skills/dev-implementation/SKILL.md` links `references/ui-and-test-lessons.md`
- **And** `skills/dev-brainstorming/references/grounding-and-self-review.md` links `../../dev-implementation/references/ui-and-test-lessons.md`
- **And** every other listed sibling `SKILL.md` links `../dev-implementation/references/ui-and-test-lessons.md`, and every resolved path exists on disk with a matching heading anchor inside `ui-and-test-lessons.md`

Scenario: [OB2-EC-01] [Tier C - Integration] All stale `#commit-message-format` links in skills and the pinned test resolve to the real heading
- **Given** `rules/CRITICAL_RULES.md` defines heading `## 2. Commit Message Format (Universal Standard)` with anchor `#2-commit-message-format-universal-standard`
- **When** `tests/integration/test_ob2_docs_hygiene_integration.py` scans `skills/dev-designer/SKILL.md`, `skills/finishing-a-development-branch/SKILL.md`, `skills/doc-brainstorming/SKILL.md`, and `tests/test_tto_docs_and_slimming.py`
- **Then** zero occurrences of `CRITICAL_RULES.md#commit-message-format)` remain in any of those four files
- **And** all three skill files and `tests/test_tto_docs_and_slimming.py` reference `../../rules/CRITICAL_RULES.md#2-commit-message-format-universal-standard`

Scenario: [OB2-ST-01] [Tier C - Integration] Packaging, worktree cleanup, and base-merge docs reflect actual script transitions
- **Given** the updated `skills/dev-lifecycle/SKILL.md`, `skills/principal-review/SKILL.md`, `skills/using-git-worktrees/SKILL.md`, `skills/finishing-a-development-branch/SKILL.md`, `skills/save-context/SKILL.md`, and `skills/check-tasks/SKILL.md`
- **When** `tests/integration/test_ob2_docs_hygiene_integration.py` verifies transition rules
- **Then** `dev-lifecycle/SKILL.md` no longer contains the obsolete manual `sync_task_status.py epic <epic_dir> Packaged` command and describes `package_epic.py` dated status rewrite plus `R7` rollback
- **And** `finishing-a-development-branch/SKILL.md` documents native-worktree-isolated exit (`2583`), the post-base-merge `prove-tests` + `audit_epic.py --require-proof` + traceability + quality + `--mark-gate4-complete` sequence (`2588`), uncarded follow-up scan (`2565`), and standalone done-judgement question (`2591`)
- **And** `save-context/SKILL.md` documents linked-worktree `--gate` writes (`2536`) and the 4-item session-close temp-folder checklist (`2567`)

Scenario: [OB2-AR-01] [Tier C - Integration] Edited skills respect all existing word/byte caps and portable CLI command rules
- **Given** the existing caps (`dev-lifecycle/SKILL.md <= 2500` words, `dev-implementation/SKILL.md <= 4470` words, `dev-designer/SKILL.md <= 22528` bytes, `rules/CRITICAL_RULES.md <= 8192` bytes)
- **When** `tests/integration/test_ob2_docs_hygiene_integration.py` measures every capped file and checks CLI references
- **Then** every capped file stays within its unmodified threshold
- **And** `skills/dev-brainstorming/SKILL.md`, `skills/dev-designer/SKILL.md`, and `skills/dev-implementation/SKILL.md` contain zero bare `python3 scripts/resume_context.py` or `python3 scripts/dev_config.py` commands (while preserving `dev_config.py resolve` prose in `dev-implementation/SKILL.md`)

Scenario: [OB2-FR-01] [Tier C - Integration] Recovery guidance for blocked regressions, partial doc re-audits, and unverified notes is explicit
- **Given** the updated `skills/dev-implementation/references/worker-execution-rules.md`, `skills/doc_quality_check/SKILL.md`, and `skills/quality_check/SKILL.md`
- **When** `tests/integration/test_ob2_docs_hygiene_integration.py` checks recovery instructions
- **Then** `worker-execution-rules.md` defines `"A Task Blocked by a Regression Outside Its Allowed Files"` with standing `fix-planner` questions (`"product code, test double, or both?"`) and notes that a passing revert identifies a trigger, not a cause (`2544`)
- **And** `doc_quality_check/SKILL.md` permits a Check 3 diff-only second pass, defines `"PASSED at <state>; N corrections applied after, not re-audited"`, and requires verifying findings against source before editing (`2519`)
- **And** `quality_check/SKILL.md`, `provider-registry-contract.md`, and `flutter-quality-check/SKILL.md` require checking known Satellite manifests before releasing new `BLOCKED` rules (`2521`)

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_tto_docs_and_slimming.py tests/integration/test_ob2_docs_hygiene_integration.py` | exit 0; contains "passed" | — |
| V2 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_erif_e2e_acceptance_integration.py tests/test_dtrp_docs_contract_integration.py tests/test_dtrp_design_risk_consumers_integration.py tests/test_fpg_governance_text.py tests/test_workflow_anti_rationalization.py tests/test_mrtr_docs_and_stage1_pointer_integration.py tests/test_gfhs_end_to_end_acceptance.py tests/test_fam_skill_contracts.py tests/test_ohk2_skill_docs.py tests/test_rpe_lifecycle_and_docs.py tests/test_urc_end_to_end_acceptance.py` | exit 0; contains "passed" | — |
| V3 | TIER-B | `ruff format --check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py tests/test_tto_docs_and_slimming.py tests/integration/test_ob2_docs_hygiene_integration.py && ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py tests/test_tto_docs_and_slimming.py tests/integration/test_ob2_docs_hygiene_integration.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/web-quality-check/resources/scripts/run_safe_node_test.py skills/web-quality-check/resources/scripts/check_test_memory_hygiene.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py tests/test_tto_docs_and_slimming.py tests/integration/test_ob2_docs_hygiene_integration.py` | exit 0 | — |
| V4 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/integration/test_ob2_docs_hygiene_integration.py --junitxml=build/test-results/task_05_ob2.xml` | exit 0; results build/test-results/task_05_ob2.xml | — |

RED: n/a — pure documentation verification suite and single pinned-anchor test amendment (`#2617`); no runtime production code changes exist in this epic.

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done, Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`tests/test_tto_docs_and_slimming.py:240`)**: Replace only `"../../rules/CRITICAL_RULES.md#commit-message-format"` with `"../../rules/CRITICAL_RULES.md#2-commit-message-format-universal-standard"`. Do NOT alter any byte/word cap assertion.
- **New contract (`tests/integration/test_ob2_docs_hygiene_integration.py`)**: Tag exactly one test function per scenario ID (`[OB2-HP-01]`, `[OB2-HP-02]`, `[OB2-EC-01]`, `[OB2-ST-01]`, `[OB2-AR-01]`, `[OB2-FR-01]`) in the function docstring/name so `check_bdd_traceability.py tests --results` sees unique 1:1 coverage in `build/test-results/task_05_ob2.xml`. Parse headings in `ui-and-test-lessons.md` using the same slug rule as `scripts/verify.sh` `sec_4` so anchor verification matches real Markdown links.
- **`LCD-3` check**: Fail if any Markdown link targeting `ui-and-test-lessons.md` in the listed skills has the wrong relative directory depth or misses its target heading, or if any other file unexpectedly pins `python3 scripts/resume_context.py` / `dev_config.py` inside the edited skills.

## Definition of Done

- [ ] `tests/test_tto_docs_and_slimming.py:240` asserts `#2-commit-message-format-universal-standard` with zero cap changes (V1)
- [ ] `tests/integration/test_ob2_docs_hygiene_integration.py` passes all 6 unique BDD scenarios and writes `build/test-results/task_05_ob2.xml` (V1, V4)
- [ ] Regression suite across all affected skill-contract tests passes without raising any cap (V2)
- [ ] `ruff format --check`, `ruff check`, and `mypy` pass across the registered Python scope and both test files (V3)
- [ ] Human review of Batch 2 doc hygiene completes (Gate 5)

## Dependencies & Blockers

- Blocked by: [Task 01](../epic/obs_batch2_docs_hygiene/task_01_ui_and_test_lessons_reference.md), [Task 02](../epic/obs_batch2_docs_hygiene/task_02_lifecycle_packaging_and_review_skills.md), [Task 03](../epic/obs_batch2_docs_hygiene/task_03_worktree_finishing_and_context_skills.md), [Task 04](../epic/obs_batch2_docs_hygiene/task_04_design_impl_skills_and_group_b_pointers.md)
