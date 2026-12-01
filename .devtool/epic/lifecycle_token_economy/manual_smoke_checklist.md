# Manual Smoke Walkthrough Checklist: Lifecycle Token Economy

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | `python3 scripts/token_report.py --epic demo --root repo --projects-dir <tree>` | "python3 scripts/token_report.py --epic demo --root repo --projects-dir <tree>" runs | the exit code is 0 and "repo/.devtool/epic/demo/token_report.json" has "schema_version" 1 |
| 2 | CLI / Workspace Root | both calls return and the token report runs for epic "demo" over a projects tree holding one session with cwd "repo/.worktrees/demo-slot-1" whose first timestamp lies between the first record's ts_start and ts_end | "repo/.devtool/logs/dispatch_demo.jsonl" has exactly 2 lines, each with keys "ts_start", "ts_end", "epic", "task", "slot", "persona", "cli", "mode", "cwd", "status" and "exit_code" |
| 3 | `python3 scripts/resume_context.py` | "python3 scripts/resume_context.py" runs there, then again with "--compact", then again with "--full" | the first two stdout values are identical and shorter than 2500 bytes |
| 4 | CLI / Workspace Root | resume_context.py runs in turn with "--state --epic demo --status S", "--gate 1 --epic demo --approved A", "--checkpoint subagent_returned --epic demo", "--pending-decision D --decision-kind blocker --epic demo" and "--clear-decision --epic demo" | every invocation exits 0 and its stdout has exactly 1 line |
| 5 | CLI / Workspace Root | the byte sizes of "skills/task-observer/SKILL.md" and "skills/subagent-driven-development/SKILL.md" are read | the first is at most 6144 and the second at most 20480 |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________
