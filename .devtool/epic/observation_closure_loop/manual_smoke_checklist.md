# Manual Smoke Walkthrough Checklist: Observation Closure Loop

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | `observation_log_tools.py close 2600 --status declined --resolution 'Not a kit defect'` | "observation_log_tools.py close 2600 --status declined --resolution 'Not a kit defect'" runs | the command exits 0, "2600-open-entry.md" is absent from the log directory, "archive/2600-open-entry.md" contains "status: declined", "resolved: <today>" and 'resolution: "Not a kit defect"', and every path printed on stdout starts with the temporary directory |
| 2 | `observation_log_tools.py close-epic demo --base main` | "observation_log_tools.py close-epic demo --base main" runs | the command exits 0, "archive/2600-*.md" contains "status: actioned" and a resolution that starts with "Resolved by epic demo, on main at ", entry 2601 stays in the log directory with "status: open", and its body ends with a paragraph that starts with "**Status note (" and contains "epic demo" and "Partly delivered. Still open: The check runs for Python tasks only." |
| 3 | `observation_log_tools.py obs-check` | "observation_log_tools.py obs-check" runs from the repository root | stdout contains the line "  WARN landed epic demo lists #2600 as resolved but it is open: run d3nexus obs-close-epic demo", stdout contains "ok   checked 1 active observation files", and the command exits 0 |
| 4 | `check_epic_readiness.py demo` | "check_epic_readiness.py demo" and "audit_epic.py --epic-dir demo --base main" run | readiness prints no line that contains "observations addressed" and exits 0, the audit prints "OBSERVATIONS_ADDRESSED: resolved=2600 partial=2601" on the line directly before the line that starts with "Result:", the last two audit lines start with "HUMAN_READ_REQUIRED:" and "EPIC_AUDIT:", and "build/quality/epic_audit.json" holds "observations_addressed" equal to {"state": "declared", "resolved": [2600], "partial": [2601]} |
| 5 | CLI / Workspace Root | the section "## Archival" of the first file and the section "## Archival on Write" of the second file are read | each section contains "d3nexus obs-close --status", each section contains the sentence "The entry is in `archive/` when the command returns.", each section contains the sentence "A resolved entry never stays in `observation-log/`.", and each section contains the sentence "On every write, first move any already-resolved file that a hand edit left in `observation-log/` to `archive/`." |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________
