# Manual Smoke Walkthrough Checklist: Gate4 Throughput

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | CLI / Workspace Root | auto_triage_section(2, rounds, latest_round_2_rows) runs | the joined output contains "AUTO_FIX_ELIGIBLE" and does not contain "FIX_LOOP" |
| 2 | CLI / Workspace Root | update_quality_run(stand_in, "run-1", epic_slug="demo", profile="epic", status="passed") and update_epic_heartbeat(stand_in, "demo", stage="Stage 3", sub_step="quality_check") run | neither call raises |
| 3 | CLI / Workspace Root | update_quality_run(consumer, "run-1", epic_slug="demo", profile="epic", status="passed") and update_epic_heartbeat(consumer, "demo", stage="Stage 3") run | "consumer/.devtool/state/quality_active.json" has a "runs" entry "run-1" with status "passed" |
| 4 | `bash scripts/verify.sh --static-only` | "bash scripts/verify.sh --static-only" runs | the exit code is 0 and stdout contains "== 10." and "PASS — safe to publish" |
| 5 | `scripts/verify.sh` | "bash scripts/verify.sh --suites-only --full" runs there | the exit code is 0 and stdout contains "Ran 1 test suites" and "PASS — safe to publish" |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________
