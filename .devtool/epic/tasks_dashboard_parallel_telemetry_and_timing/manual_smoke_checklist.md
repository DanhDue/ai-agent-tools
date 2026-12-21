# Manual Smoke Walkthrough Checklist: Tasks Dashboard Parallel Telemetry And Timing

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | CLI / Workspace Root | thread 1 calls start_step("rust-core", "lint") and thread 2 calls start_step("python-quality", "test") concurrently | the primary repository ".devtool/state/quality_active.json" contains the run entry with "worktree" matching the worktree path |
| 2 | CLI / Workspace Root | estimate_heartbeat.py is invoked with "--quality-profile scheduled --json" | the command exits with code 0 |
| 3 | CLI / Workspace Root | tasks_server.parse_review_results(repo, active_epic="beta_epic", kind="principal") is called without target_round | result["present"] is True |
| 4 | CLI / Workspace Root | check_tasks.harvest_epics_overview(repo) and check_tasks.extract_task_progress(repo, None) run | both "voca-catalog" and "legacy-flow" have status == "done" in epics_summary.epics |
| 5 | CLI / Workspace Root | check_tasks.harvest_epics_overview(repo) and check_tasks.compute_epic_timing run | "gamma_epic" appears in epics_summary.epics with source_kind == "spec", status == "in_progress", and started_at == "2026-12-10T08:00:00+00:00" |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________
