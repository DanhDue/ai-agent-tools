# Batch 2 Observations: Documentation and Skill Hygiene — BDD Scenarios

## Table of Contents

- [Happy Path (HP)](#happy-path-hp)
- [Edge Cases and Boundary Conditions (EC)](#edge-cases-and-boundary-conditions-ec)
- [State Transitions and Multi-Step Flows (ST)](#state-transitions-and-multi-step-flows-st)
- [Architectural and Boundary Rules (AR)](#architectural-and-boundary-rules-ar)
- [Fault Injection and Rejection Paths (FR)](#fault-injection-and-rejection-paths-fr)

## Happy Path (HP)

```gherkin
Scenario: [OB2-HP-01] [Tier C - Integration] Consolidated UI/test reference and Group A workflow skills carry all required rules
Given the completed obs_batch2_docs_hygiene documentation edits across skills/
When tests/integration/test_ob2_docs_hygiene_integration.py inspects skills/dev-implementation/references/ui-and-test-lessons.md, skills/dev-implementation/references/worker-execution-rules.md, and every edited Group A SKILL.md
Then ui-and-test-lessons.md contains a valid linked Table of Contents and all 10 lesson IDs (2448, 2556, 2562, 2572, 2597, 2600, 2602, 2605, 2608, 2627), worker-execution-rules.md documents gated host concurrency checks (2476), no hardcoded sha256: contract literals (2532), Phase 4 .agents/contract_sync.json inclusion (2536), recovery for regressions outside Allowed files (2544), and checking commits outside tasks before disposing review notes (2631), and each Group A skill contains its mandated rule text (2477, 2519, 2521, 2532, 2535, 2536, 2565, 2567, 2583, 2588, 2591, 2606)

Scenario: [OB2-HP-02] [Tier C - Integration] Every Group B skill pointer uses the exact relative directory depth and resolves on disk
Given the single-line pointers added to skills/dev-implementation/SKILL.md, skills/dev-brainstorming/references/grounding-and-self-review.md, and all sibling skills/<name>/SKILL.md files listed in the epic plan
When tests/integration/test_ob2_docs_hygiene_integration.py parses every Markdown link targeting ui-and-test-lessons.md
Then skills/dev-implementation/SKILL.md links references/ui-and-test-lessons.md, skills/dev-brainstorming/references/grounding-and-self-review.md links ../../dev-implementation/references/ui-and-test-lessons.md, and every other listed sibling SKILL.md links ../dev-implementation/references/ui-and-test-lessons.md with every resolved path and heading anchor existing on disk
```

## Edge Cases and Boundary Conditions (EC)

```gherkin
Scenario: [OB2-EC-01] [Tier C - Integration] All stale #commit-message-format links in skills and the pinned test resolve to the real heading
Given rules/CRITICAL_RULES.md defines heading "## 2. Commit Message Format (Universal Standard)" with anchor #2-commit-message-format-universal-standard
When tests/integration/test_ob2_docs_hygiene_integration.py scans skills/dev-designer/SKILL.md, skills/finishing-a-development-branch/SKILL.md, skills/doc-brainstorming/SKILL.md, and tests/test_tto_docs_and_slimming.py
Then zero occurrences of CRITICAL_RULES.md#commit-message-format) remain in any of those four files, and all four files reference ../../rules/CRITICAL_RULES.md#2-commit-message-format-universal-standard
```

## State Transitions and Multi-Step Flows (ST)

```gherkin
Scenario: [OB2-ST-01] [Tier C - Integration] Packaging, worktree cleanup, and base-merge docs reflect actual script transitions
Given the updated skills/dev-lifecycle/SKILL.md, skills/principal-review/SKILL.md, skills/using-git-worktrees/SKILL.md, skills/finishing-a-development-branch/SKILL.md, skills/save-context/SKILL.md, and skills/check-tasks/SKILL.md
When tests/integration/test_ob2_docs_hygiene_integration.py verifies transition rules
Then dev-lifecycle/SKILL.md omits the obsolete manual "sync_task_status.py epic <epic_dir> Packaged" command and describes package_epic.py dated status rewrite plus R7 rollback, finishing-a-development-branch/SKILL.md documents native-worktree-isolated exit (2583), post-base-merge prove-tests plus audit_epic.py --require-proof plus traceability plus quality plus --mark-gate4-complete sequence (2588), uncarded follow-up scan (2565), and standalone done-judgement question (2591), and save-context/SKILL.md documents linked-worktree --gate writes (2536) and the 4-item session-close temp-folder checklist (2567)
```

## Architectural and Boundary Rules (AR)

```gherkin
Scenario: [OB2-AR-01] [Tier C - Integration] Edited skills respect all existing word/byte caps and portable CLI command rules
Given the existing caps (dev-lifecycle/SKILL.md <= 2500 words, dev-implementation/SKILL.md <= 4470 words, dev-designer/SKILL.md <= 22528 bytes, rules/CRITICAL_RULES.md <= 8192 bytes)
When tests/integration/test_ob2_docs_hygiene_integration.py measures every capped file and checks CLI references
Then every capped file stays within its unmodified threshold, and skills/dev-brainstorming/SKILL.md, skills/dev-designer/SKILL.md, and skills/dev-implementation/SKILL.md contain zero bare "python3 scripts/resume_context.py" or "python3 scripts/dev_config.py" commands while preserving "dev_config.py resolve" prose in dev-implementation/SKILL.md
```

## Fault Injection and Rejection Paths (FR)

```gherkin
Scenario: [OB2-FR-01] [Tier C - Integration] Recovery guidance for blocked regressions, partial doc re-audits, and unverified notes is explicit
Given the updated skills/dev-implementation/references/worker-execution-rules.md, skills/doc_quality_check/SKILL.md, and skills/quality_check/SKILL.md
When tests/integration/test_ob2_docs_hygiene_integration.py checks recovery instructions
Then worker-execution-rules.md defines "A Task Blocked by a Regression Outside Its Allowed Files" with standing fix-planner questions ("product code, test double, or both?") and notes that a passing revert identifies a trigger, not a cause (2544), doc_quality_check/SKILL.md permits a Check 3 diff-only second pass with verdict "PASSED at <state>; N corrections applied after, not re-audited" and requires source verification before editing (2519), and quality_check/SKILL.md, provider-registry-contract.md, and flutter-quality-check/SKILL.md require checking known Satellite manifests before releasing new BLOCKED rules (2521)
```
