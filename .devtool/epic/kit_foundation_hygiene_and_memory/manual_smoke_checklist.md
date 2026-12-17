# Manual Smoke Walkthrough Checklist: Kit Foundation Hygiene And Memory

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | `project_charter.py init --repo <repo>` | "project_charter.py init --repo <repo>" executes | ".agents/config/charter.json" is written with "tier" equal to "client-production" and exit code 0 |
| 2 | `project_charter.py init --repo <repo>` | "project_charter.py init --repo <repo>" executes | ".agents/config/charter.json" is written with "tier" equal to "client-production" and exit code 0 |
| 3 | `observation_log_tools.py search shared` | "observation_log_tools.py search shared" and "observation_log_tools.py next-id" run from inside the temporary repository with "D3NEXUS_OBS_DIR" set to "<pinned>" | "search" exits with code 0, prints "#0042 [open]", and omits "#0010" |
| 4 | `resume_context.py --compact --no-sync-title --epic demo_epic` | "resume_context.py --compact --no-sync-title --epic demo_epic" runs against the repository | the command exits with code 0 and encoded UTF-8 stdout length is <= 4096 bytes |
| 5 | `resume_context.py --complete-standalone wrap_epic 'Completed wrapped status test' --no-sync-title` | "resume_context.py --complete-standalone wrap_epic 'Completed wrapped status test' --no-sync-title" runs | the command exits with code 0, rewrites the status bullet in "docs/superpowers/specs/2026-12-17-wrap-epic-design.md" to start with "- **Status**: Done (", removes the indented continuation line "upstream contract review before commit)", and preserves both "  - sub note preserved" and "- **PIC**: trananh" on the immediately following lines |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________
