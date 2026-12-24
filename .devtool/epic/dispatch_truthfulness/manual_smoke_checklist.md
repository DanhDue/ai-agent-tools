# Manual Smoke Walkthrough Checklist: Dispatch Truthfulness

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | `dev_config.py dispatch` | "dev_config.py dispatch" runs with "--require-json" in the first two cases and without it in the third | each command exits 0 and its stdout parses to an object with "status" equal to "ok", "exit_code" equal to 0 and "reason" equal to null |
| 2 | `run_external_review.py run --kind principal` | "run_external_review.py run --kind principal" runs once with "--cli agy" and once with "--cli codex" | the stored "agy" prompt starts with the value of "_dispatch_answer.AGY_READ_ONLY_RULE", which contains "NEVER invoke shell/command tools", "read_file" and "grep", and the stored "codex" prompt does not contain "NEVER invoke shell/command tools" |
| 3 | CLI / Workspace Root | "LifecycleRunner._execute_single_task" runs the task | it returns True, one implementer prompt and two reviewer prompts were sent, the two reviewer prompts are equal, and stdout contains "task-reviewer gave no usable review (permission_denied_plan_mode); asking it again" |
| 4 | `dev_config.py dispatch --mode write --epic demo_epic --task task_01_a --slot 1` | "dev_config.py dispatch --mode write --epic demo_epic --task task_01_a --slot 1" runs in the checkout, and the test reads the workers folder before it creates the marker file and after the command ended | the first read finds one JSON file whose keys are "cwd", "epic", "pid", "slot", "started", "supervisor_pid", "supervisor_started" and "task", with "cwd" equal to the real path of the checkout and "task" equal to "task_01_a"; the second read finds no file; the command exits 0 |
| 5 | `manage_worker_pool.py sync --slot 1 --status idle --force-reset` | "manage_worker_pool.py sync --slot 1 --status idle --force-reset" runs, and then "git merge --squash" runs in the slot with the printed ref | the command exits 0, its output contains "saved: refs/d3nexus/saved/demo_epic/task_02_x/" and "git merge --squash refs/d3nexus/saved/demo_epic/task_02_x/", the slot is clean and at the epic branch before the merge, and after it the slot holds the five changes with their content |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________
