# Manual Smoke Walkthrough Checklist: Gate Parity Round2

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | CLI / Workspace Root | "base-gate run" runs twice | both runs exit 0 and print exactly "BASE_GATE: PASS", the counter file holds one line, and the store holds one JSON file with "verdict" equal to "PASS", an empty "red" list, "source" equal to "run" and "base_sha" equal to the commit of "main" |
| 2 | `run_task_checks.py verify` | "run_task_checks.py verify" and then "run_task_checks.py status" run | "status" exits with a code other than 0 and prints "condition 6: DEMO-HP-01: duplicate scenario ID tagged on 2 distinct test cases (tests.test_app_integration::test_demo_hp_01_app, tests.test_app_integration::test_demo_hp_01_other)" |
| 3 | CLI / Workspace Root | "--mark-pre-review-complete --base-ref main" runs, a recorded review follows, and "--finalize-pre-review --epic-dir demo --base-ref main" runs | both commands exit 0; after the first the receipt has "pre_review_complete" true, "gate4_complete" false and no "gate4_completed_at"; after the second it has "gate4_complete" true, a "gate4_completed_at", "repository_sha" equal to HEAD and "rebound_from_sha" equal to the commit before the review |
| 4 | `npx --no-install` | "check_task_contract.py --design" checks each variant | no output contains "that no GREEN or TIER-C row repeats" |
| 5 | CLI / Workspace Root | "LifecycleRunner.run" runs | it returns 0 at the stage "awaiting_finish"; the order of events is implementation, one verifier brief with "--critic-not-due", review, audit, ledger entry for Gate 4; the brief contains "--profile epic --execute"; and the receipt has "gate4_complete" and "pre_review_complete" true and a "rebound_from_sha" |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________
