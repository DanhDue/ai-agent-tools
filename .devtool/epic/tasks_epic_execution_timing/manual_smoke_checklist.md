# Manual Smoke Walkthrough Checklist: Tasks Epic Execution Timing

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | CLI / Workspace Root | check_tasks.scan_repo(repo_path, now_utc=datetime(2026, 12, 3, 9, 23, 40, tzinfo=timezone.utc)) harvests the repository | the matching entry in epics_summary.epics has started_at equal to "2026-12-03T07:23:40+00:00", ended_at equal to None, and duration_seconds equal to 7200 |
| 2 | Web Preview UI | renderExecutionEpics(repo) renders the Doing tab in a deterministic timezone environment ("Asia/Ho_Chi_Minh", UTC+7) at wall-clock epoch "2026-12-03T22:37:40Z" | the ".epic-execution-item" card for "alpha_epic" contains a "[data-epic-timing='alpha_epic']" span placed immediately after the "@danhdue" PIC badge inside Row 1 |
| 3 | Web Preview UI | Headless Chrome navigates to TasksServer at viewport 1440x900 and renders "#tier2-execution-epics-wrapper-ai-agent-tools" | zero uncaught page errors or console errors are emitted, GET "/api/tasks" includes started_at and duration_seconds on both epics in epics_summary.epics plus active_epic_timing, and getBoundingClientRect() confirms "[data-epic-timing='handoff_epic']" renders on Row 1 to the right of the PIC badge without overlapping the right-aligned stage badge |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________
