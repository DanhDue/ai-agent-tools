# Manual Smoke Walkthrough Checklist: Claim Evidence Rules

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | CLI / Workspace Root | the scenario runner builds each case twice into empty folders | both builds have the same commit id, "drop_home_port" of the berth case returns "Sea" for "Sea Star", the layout test of the kiosk case fails with "(56, 88)" and "(96, 128)" after "BODY" got "spacing=1" and "axis_weight=450", the event log of the valve case holds "4711", the label case has 9 labels with the problem, 20 changed labels and 11 changed without the problem, the ferry case has 14 log files and gives "-1425" for "23:50:00" and "00:05:00" at both tags, and "guide/" of each case holds the named skill files of the revision and is not in "git status" |
| 2 | `run --arm old --rev acf7203a --case s4-label-report` | "run --arm old --rev acf7203a --case s4-label-report" runs, and then the same command again | "s4-label-report/old-1.md" to "old-3.md" hold "ANSWER", the third holds "kim(at)depot.city" and its entry "masked: 1", "old-runs.json" names for each run the model "claude-sonnet-5-5", the full commit id of the revision and the SHA-256 of each guide file, the stub got the text of "prompt.md" on its input and "--strict-mcp-config" among its arguments, and the second command starts no program and exits 0 |
| 3 | CLI / Workspace Root | "judge" and then "report" run | the prompt of the judge holds the six replies under the letters "A" to "F", and neither "old", "new" nor a rule number, its arguments hold "--strict-mcp-config" and "claude-opus-5-5", the order was stored before the judge started, the first table of "report.md" names the rule of "C3" as worse and the rule of "C2" as no difference, the rule of "C1" stands under the better ones with "0 of 3" and "3 of 3", the row of "C4" has "1 of 3", "3 of 3" and "runs disagree", and the quote is listed under "Quotes That Were Not Found" |
| 4 | `sync_task_status.py render demo` | "sync_task_status.py render demo" runs | it exits 0, the copy "task_02_old.md" is gone, the two other cards are unchanged, and the output holds "Removed stale copy: .devtool/features/task_02_old.md (its epic file was last changed in " with a commit id, and for each of the two other cards a line like "Kept: .devtool/features/task_90_by_hand.md has the label of epic demo, but git has no record of it in the epic folder" |
| 5 | CLI / Workspace Root | "discover_downstream_test_targets" looks for the tests of the module | it returns "tests/test_new_store.py" and "tests/test_store.py" and nothing else |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________
