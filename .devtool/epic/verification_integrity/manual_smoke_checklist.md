# Manual Smoke Walkthrough Checklist: Verification Integrity

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | `prove_epic_tests.py --epic-dir demo --base main` | "prove_epic_tests.py --epic-dir demo --base main" runs in the epic worktree | it exits with code 0 and stdout contains the line "task_01_calc V1 PROVEN" |
| 2 | `prove_epic_tests.py --epic-dir demo --base main` | "prove_epic_tests.py --epic-dir demo --base main" runs again | it exits with code 0 and the last stdout line ends with "cached=yes" |
| 3 | `audit_epic.py --epic-dir demo --base main` | "audit_epic.py --epic-dir demo --base main" runs | the "### Existing tests" section contains "tests/test_legacy.py — amended, authorised by task_02_status: BDD-7 changes the status from 500 to 401" |
| 4 | `audit_epic.py --epic-dir demo --base main --require-proof` | "audit_epic.py --epic-dir demo --base main --require-proof" runs | it exits with code 0 and the "### Existing tests" section body is "None" |
| 5 | `verify_polyglot_registry.py --mark-gate4-complete` | "verify_polyglot_registry.py --mark-gate4-complete" runs at HEAD | it exits with code 0, its JSON output has "gate4_complete" true and the Gate 4 receipt on disk has "gate4_complete" true |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________
