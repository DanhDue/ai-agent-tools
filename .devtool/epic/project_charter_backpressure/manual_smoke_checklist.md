# Manual Smoke Walkthrough Checklist: Project Charter Backpressure

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | CLI / Workspace Root | "project_charter.parse_charter" reads it | the result has tier "greenfield", empty "load_bearing_paths", empty "behaviour_doc_paths" and "max_epics_awaiting_finish" equal to 3 |
| 2 | `check_epic_readiness.py demo` | "check_epic_readiness.py demo" runs | it exits with code 0 and stdout contains the lines "R10 PASS" and "R10 NOTE charter: tier=oss load_bearing_paths=2 behaviour_doc_paths=1 max_epics_awaiting_finish=3" |
| 3 | `check_epic_readiness.py demo` | "check_epic_readiness.py demo" runs | stdout contains "R10 PASS" and no line that begins "R10 FAIL" |
| 4 | `audit_epic.py --epic-dir demo --base main --critic-not-due` | "audit_epic.py --epic-dir demo --base main --critic-not-due" runs | it exits with code 0 and prints "Result: PASS" |
| 5 | `audit_epic.py --epic-dir demo --base main` | "critic_review.production_paths_changed" runs for the merge base of "main" and "HEAD" "audit_epic.py --epic-dir demo --base main" runs | it returns ["skills/demo/SKILL.md"] the "Critic" section holds the line "missing — required: 1 production paths changed" and the "HUMAN_READ_REQUIRED:" line names "critic-missing" |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________
