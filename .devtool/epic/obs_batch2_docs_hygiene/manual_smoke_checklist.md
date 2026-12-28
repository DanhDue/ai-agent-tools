# Manual Smoke Walkthrough Checklist: Obs Batch2 Docs Hygiene

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | CLI / Workspace Root | tests/test_ob2_docs_hygiene_integration.py inspects skills/dev-implementation/references/ui-and-test-lessons.md, skills/dev-implementation/references/worker-execution-rules.md, and every edited Group A SKILL.md | ui-and-test-lessons.md contains a valid linked Table of Contents and all 10 lesson IDs (2448, 2556, 2562, 2572, 2597, 2600, 2602, 2605, 2608, 2627), worker-execution-rules.md documents gated host concurrency checks (2476), no hardcoded sha256: contract literals (2532), Phase 4 .agents/contract_sync.json inclusion (2536), recovery for regressions outside Allowed files (2544), and checking commits outside tasks before disposing review notes (2631), and each Group A skill contains its mandated rule text (2477, 2519, 2521, 2532, 2535, 2536, 2565, 2567, 2583, 2588, 2591, 2606) |
| 2 | CLI / Workspace Root | tests/test_ob2_docs_hygiene_integration.py parses every Markdown link targeting ui-and-test-lessons.md | skills/dev-implementation/SKILL.md links references/ui-and-test-lessons.md, skills/dev-brainstorming/references/grounding-and-self-review.md links ../../dev-implementation/references/ui-and-test-lessons.md, and every other listed sibling SKILL.md links ../dev-implementation/references/ui-and-test-lessons.md with every resolved path and heading anchor existing on disk |
| 3 | CLI / Workspace Root | Verify state after tests/test_ob2_docs_hygiene_integration.py inspects skills/dev-implementation/references/ui-and-test-lessons.md, skills/dev-implementation/references/worker-execution-rules.md, and every edited Group A SKILL.md | Confirm outcome: ui-and-test-lessons.md contains a valid linked Table of Contents and all 10 lesson IDs (2448, 2556, 2562, 2572, 2597, 2600, 2602, 2605, 2608, 2627), worker-execution-rules.md documents gated host concurrency checks (2476), no hardcoded sha256: contract literals (2532), Phase 4 .agents/contract_sync.json inclusion (2536), recovery for regressions outside Allowed files (2544), and checking commits outside tasks before disposing review notes (2631), and each Group A skill contains its mandated rule text (2477, 2519, 2521, 2532, 2535, 2536, 2565, 2567, 2583, 2588, 2591, 2606) |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________
