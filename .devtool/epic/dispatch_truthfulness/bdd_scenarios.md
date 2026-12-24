# Dispatch Truthfulness — BDD Scenarios

## Table of Contents

- [Happy Path (HP)](#happy-path-hp)
- [Edge Cases and Boundary Conditions (EC)](#edge-cases-and-boundary-conditions-ec)
- [State Transitions and Multi-Step Flows (ST)](#state-transitions-and-multi-step-flows-st)
- [Architectural and Boundary Rules (AR)](#architectural-and-boundary-rules-ar)
- [Fault Injection and Rejection Paths (FR)](#fault-injection-and-rejection-paths-fr)

In every scenario "the temporary home" is a folder under the test's temporary directory that the test sets as "REAL_HOME" and "HOME". "The checkout" is a temporary git repository with one commit. "The workers folder" is the value of "D3NEXUS_WORKER_DIR" in the test, and "the lock folder" the value of "D3NEXUS_LOCK_DIR"; both are under the test's temporary directory. "A stub" is an executable script that the test writes and puts first on "PATH" under the name of a CLI, or the "launcher" argument of the dispatcher; no scenario starts a real agent. "The refusal line" is the text 'jetski: no output produced — a tool required the "read_file" permission that headless mode cannot prompt for, so it was auto-denied.'. "The slot" of an epic "demo_epic" is the git worktree ".worktrees/demo_epic-slot-1" beside the epic worktree ".worktrees/demo_epic".

## Happy Path (HP)

```gherkin
Scenario: [DTF-HP-01] [Tier C - Integration] an answer passes, with and without the JSON requirement
Given a persona bound to "claude" and a stub "claude" that exits 0 and prints a fenced "json" block with {"status": "DONE"} in a first case, the bare text '{"status": "DONE"}' in a second and "All checks passed." in a third
When "dev_config.py dispatch" runs with "--require-json" in the first two cases and without it in the third
Then each command exits 0 and its stdout parses to an object with "status" equal to "ok", "exit_code" equal to 0 and "reason" equal to null

Scenario: [DTF-HP-02] [Tier C - Integration] every agy review prompt starts with the tool prohibition and no other prompt changes
Given an epic repository and a launcher override that stores the prompt of each attempt and answers with a complete "PASS" review
When "run_external_review.py run --kind principal" runs once with "--cli agy" and once with "--cli codex"
Then the stored "agy" prompt starts with the value of "_dispatch_answer.AGY_READ_ONLY_RULE", which contains "NEVER invoke shell/command tools", "read_file" and "grep", and the stored "codex" prompt does not contain "NEVER invoke shell/command tools"

Scenario: [DTF-HP-03] [Tier C - Integration] a refused reviewer is asked again and no implementer runs for it
Given a task that needs review, and a dispatcher that stores each prompt and answers the implementer with a "DONE" summary, the first reviewer call with exit 1 and the refusal line, and the second with an "APPROVED" verdict for the right commit
When "LifecycleRunner._execute_single_task" runs the task
Then it returns True, one implementer prompt and two reviewer prompts were sent, the two reviewer prompts are equal, and stdout contains "task-reviewer gave no usable review (permission_denied_plan_mode); asking it again"

Scenario: [DTF-HP-04] [Tier C - Integration] a running worker has one record and a finished one has none
Given a stub "claude" that waits until a marker file exists, then prints "Done."
When "dev_config.py dispatch --mode write --epic demo_epic --task task_01_a --slot 1" runs in the checkout, and the test reads the workers folder before it creates the marker file and after the command ended
Then the first read finds one JSON file whose keys are "cwd", "epic", "pid", "slot", "started", "supervisor_pid", "supervisor_started" and "task", with "cwd" equal to the real path of the checkout and "task" equal to "task_01_a"; the second read finds no file; the command exits 0

Scenario: [DTF-HP-05] [Tier C - Integration] a forced reset saves commits, changes and new files, and one command brings them back
Given the slot with one commit that adds "a.txt", a staged change of "b.txt", an unstaged change of "c.txt", a deleted "d.txt" and an untracked "e.txt", and the heartbeat status "failed" for the task "task_02_x"
When "manage_worker_pool.py sync --slot 1 --status idle --force-reset" runs, and then "git merge --squash" runs in the slot with the printed ref
Then the command exits 0, its output contains "saved: refs/d3nexus/saved/demo_epic/task_02_x/" and "git merge --squash refs/d3nexus/saved/demo_epic/task_02_x/", the slot is clean and at the epic branch before the merge, and after it the slot holds the five changes with their content

Scenario: [DTF-HP-06] [Tier C - Integration] changes inside the task's Allowed files pass, however they were made
Given a task file with the allowed files "src/a.py" and "tests/**" and the evidence file "build-report.json", and a stub "claude" that commits a change of "src/a.py", stages "tests/test_a.py", leaves "build-report.json" untracked, edits ".devtool/state.md" and ".vscode/settings.json", and prints "Done."
When "dev_config.py dispatch --mode write --epic demo-epic --task task_01" runs in the checkout, whose epic folder is ".devtool/epic/demo_epic" with the one task file "task_01_a.md"
Then the command exits 0 with "status" equal to "ok" and "scope" equal to "ok"

Scenario: [DTF-HP-07] [Tier C - Integration] a wave reports each slot at the moment it ends
Given a wave file with two jobs, where the stub of slot 1 prints "Done." at once and the stub of slot 2 waits until a marker file exists
When "dev_config.py dispatch-wave --epic demo_epic --wave 1" runs, and the test creates the marker file only after it has read a line for slot 1 from stderr
Then that line matches "[dispatch-wave] slot=1 task=task_01_a exit=0 status=ok elapsed=<n>s log=<path>", stderr later holds a line for slot 2, and stdout is one JSON document with two results

Scenario: [DTF-HP-08] [Tier C - Integration] the profile that takes over is told what the earlier attempt did
Given a pool with the profiles "prof_a" and "prof_b", the brief "Verify the epic.", and a launcher that returns a quota error for the first call and "Done." for the second
When "agy_dispatch.run_on_pool" runs in write mode
Then the first prompt is the brief; the second starts with "RESUME NOTE", contains the start and end time of the first attempt, the path of the log file and "--reuse-receipt-since" followed by that start time, and ends with the brief; and the result has "status" equal to "ok" and "attempts" equal to 2

Scenario: [DTF-HP-09] [Tier C - Integration] one wave shows a finished, an empty and an out-of-scope worker as three different results
Given an epic with three tasks, a wave file with three slots, and a stub "claude" that by its prompt either writes an allowed file and prints a JSON summary, prints nothing, or writes a file outside the list and prints a JSON summary
When "dev_config.py dispatch-wave --mode write --require-json --epic demo_epic --wave 1" runs
Then the command exits 1, stderr holds one line per slot with "status=ok", "status=no_output" and "status=scope_violation", and the "results" of the JSON on stdout name the same three statuses in the order of the slots
```

## Edge Cases and Boundary Conditions (EC)

```gherkin
Scenario: [DTF-EC-01] [Tier C - Integration] a blank answer is no_output for every CLI, and the reason names a refusal
Given bindings for "claude", "codex", "kiro" and "agy" with an empty pool, an "agy" binding with a pool of one profile, and a launcher that returns exit 0 with four outputs in turn: stdout " \n\t\n" and stderr "boom detail"; stdout "" and stderr the refusal line; stdout the refusal line and stderr ""; stdout "Done." and stderr the refusal line
When "agy_dispatch.run_on_pool" runs for each binding and each output
Then the first output gives "no_output", exit code 1, the reason "empty_reply" and a report that contains "boom detail"; the second and third give "no_output", exit code 1, the reason "permission_denied" and a report that contains "jetski: no output produced"; the fourth gives "ok" and exit code 0

Scenario: [DTF-EC-02] [Tier C - Integration] a refusal counts only when the reply holds no verdict
Given the refusal line and a complete review text whose last line is "Verdict: PASS"
When "classify_review_attempt" runs on five attempts: exit 0 with empty stdout and the refusal line on stderr; exit 1 with the refusal line on stdout; exit 0 with the complete review and the refusal line on stderr; exit 0 with empty stdout and the refusal line plus "RESOURCE_EXHAUSTED" on stderr; exit 0 with empty stdout and stderr
Then the kinds are "permission_denied_plan_mode", "permission_denied_plan_mode", "verdict", "profile_unusable" and "bad_review" in this order, and the reason of the first two is "agy refused a tool in plan mode"

Scenario: [DTF-EC-03] [Tier C - Integration] a review that holds JSON keeps today's handling
Given a dispatcher whose reviewer answers pass 1 with JSON for another commit and pass 2 with an "APPROVED" verdict for the right commit
When "LifecycleRunner._execute_single_task" runs the task
Then it returns True, two implementer prompts and two reviewer prompts were sent, and the second implementer prompt contains "Reviewer feedback to address:"

Scenario: [DTF-EC-04] [Tier C - Integration] only a recorded worker with a matching start time and a dead supervisor is ended
Given four sleeping processes and one record for each: a start time one hour off with a dead supervisor; the right start time with the test process as supervisor; the right start time with a dead supervisor and another checkout; and the right start time with a dead supervisor and this checkout; and one more file in the workers folder that holds "not json"
When "_worker_records.end_orphans" runs for this checkout
Then the first three processes are alive and the fourth has ended, the first and fourth records are gone, the second and third remain, and stderr contains one warning that names the unreadable file and one that says "dropped worker record", names the first process id and says "start time changed"

Scenario: [DTF-EC-05] [Tier C - Integration] a slot without work saves nothing, and ignored files and shared caches are left out
Given a clean slot in a first case, and in a second a slot with an untracked "e.txt", an ignored "build/out.bin" and a "node_modules" link to the epic worktree
When "manage_worker_pool.py sync --slot 1 --status idle --force-reset" runs in each case
Then the first case creates no ref under "refs/d3nexus/saved/" and prints no "saved:" line; the second creates one ref whose tree holds "e.txt" and neither "build/out.bin" nor "node_modules", and its output contains "files that git ignores were not saved"

Scenario: [DTF-EC-06] [Tier C - Integration] earlier changes do not count, and deletions and protected files do
Given a checkout that already holds an uncommitted change of "docs/x.md", the allowed file "src/a.py", and the protected path ".devtool/epic/demo_epic/bdd_scenarios.md"
When three dispatches run with stubs that print "Done.": one writes "src/a.py" and an ignored file, one deletes "docs/y.md", and one edits the protected file
Then the first has "scope" equal to "ok"; the second has "status" equal to "scope_violation", exit code 1 and a report with the line "outside Allowed files: docs/y.md"; the third has "status" equal to "scope_violation" and a report that names the protected file; and "docs/x.md" is in no report

Scenario: [DTF-EC-07] [Tier C - Integration] the need of a slot is the cache size times 1.25 minus what the slot has built
Given an epic worktree whose ignored folder "target" holds 4000 bytes, a slot 1 with an unchanged copy of it, a slot 2 whose copy holds one more file of 1000 bytes, and a slot 3 without a copy
When "wave_disk.slot_need_bytes" runs for the three slots and for the checkout, then for slot 1 with "D3NEXUS_DISK_SLOT_GB" set to "2", "0" and "many"
Then the needs are 5000, 4000, 5000 and 0 bytes, then 2 GiB, 0 bytes and 5000 bytes, and the last call prints one warning that contains "D3NEXUS_DISK_SLOT_GB"

Scenario: [DTF-EC-08] [Tier C - Integration] a receipt is reused only when every part of it matches
Given a clean checkout with a receipt that says "PASS" for the profile "epic", HEAD, the base "main" and the code tree, and one change at a time: a time after the receipt, the status "FAIL", the profile "pr", another commit, another base commit, another code tree, an uncommitted file, and no receipt
When "verify_polyglot_registry.receipt_reuse_failure" runs with the receipt as it is and with each change
Then it returns None for the receipt as it is, and for the changes "receipt_older_than_requested", "receipt_status_not_pass", "receipt_profile_mismatch", "receipt_sha_mismatch", "base_binding_mismatch", "code_tree_sha_mismatch", "dirty_working_tree" and "missing_receipt" in this order

Scenario: [DTF-EC-09] [Tier C - Integration] the skill texts state the new rules within their limits
Given the files "skills/dev-implementation/SKILL.md", "skills/dev-implementation/references/worker-execution-rules.md", "skills/dev-config/SKILL.md", "skills/dev-lifecycle/references/orchestration-roles.md" and "skills/cross-model-review/SKILL.md", and the prompts that "resume_context.py --emit-prompt" prints for the modes "implement", "cross-review" and "finish"
When the test reads them
Then the first holds at most 4470 words and names "[dispatch-wave] slot=" and "--require-json"; the second names "refs/d3nexus/saved/", "git merge --squash" and "scope_violation"; the third names "no_output", "no_summary", "scope_violation", "--allowed", "D3NEXUS_DISK_SLOT_GB" and "D3NEXUS_WORKER_DIR"; the fourth names "no_output" and "scope_violation"; the fifth names "permission_denied_plan_mode"; each prompt names "--require-json", the first also "--task <task_id> --slot <n>", and the second also "--allowed <glob>"
```

## State Transitions and Multi-Step Flows (ST)

```gherkin
Scenario: [DTF-ST-01] [Tier C - Integration] a blank answer from a pool profile is neither rotated nor retried
Given a pool with the profiles "prof_a" and "prof_b", both with quota, an owner that names the epic "demo_epic", and a launcher that counts its calls and returns exit 0 with empty output
When "agy_dispatch.run_on_pool" runs in write mode
Then the launcher was called once, the result has "attempts" equal to 1 and "status" equal to "no_output", no profile holds a lease afterwards, and the last record of the epic's dispatch ledger has "status" equal to "no_output" and "exit_code" equal to 1

Scenario: [DTF-ST-02] [Tier C - Integration] under --auto-quota a refused reviewer is followed by the next candidate
Given the provider priority "agy,codex", quota for both, an "agy" stub that prints the refusal line on stderr and exits 0, and a "codex" stub that answers with a complete "PASS" review
When "run_external_review.py run --kind principal --auto-quota" runs
Then the command exits 0, the one "*.candidates.log" file under "build/reviews" contains one entry that starts with "agy/" and ends with "FAILED at runtime (permission_denied_plan_mode: agy refused a tool in plan mode)", "principal_review.md" holds exactly one round and its "- **CLI**:" line names "codex", and the raw log of the first attempt contains "permission_denied_plan_mode"

Scenario: [DTF-ST-03] [Tier C - Integration] asking again uses no review pass
Given a dispatcher whose reviewer answers "CHANGES_REQUESTED" with one blocker, then "Looks good to me." without JSON, then "APPROVED"
When "LifecycleRunner._execute_single_task" runs the task with the default limit of two review passes
Then it returns True, two implementer prompts and three reviewer prompts were sent, the second and third reviewer prompts are equal and both contain "Pass 2", and stdout contains "gave no usable review (no JSON verdict); asking it again" once

Scenario: [DTF-ST-04] [Tier C - Integration] a worker whose supervisor was killed is ended by the next dispatch
Given a stub "claude" that sleeps for 5 seconds and then writes "late.txt" into the checkout, started through "dev_config.py dispatch" in write mode, whose process the test ends with SIGKILL while the stub sleeps
When a second "dev_config.py dispatch" in write mode with a stub that prints "Done." runs in the same checkout, and the test then waits until 7 seconds after the start of the first stub
Then the second command exits 0 with "status" equal to "ok", its stderr contains "ended orphan worker" and the process id of the first stub, that process has ended, "late.txt" does not exist, and the workers folder holds no record

Scenario: [DTF-ST-05] [Tier C - Integration] the next brief of the task names the newest saved work
Given two saved refs of the task "task_02_x" and one of the task "task_03_y" in the epic "demo_epic"
When "resume_context.py --emit-prompt brief --brief-role task-implementer" runs for "task_02_x", for "task_02", for "task_04_z", and for "task_02_x" with the role "task-reviewer"
Then the first two outputs contain "SAVED WORK OF AN EARLIER ATTEMPT", the newer ref of "task_02_x" and "do not assume that it works" and not the older ref, and the last two contain no "refs/d3nexus/saved/"

Scenario: [DTF-ST-06] [Tier C - Integration] a committed change outside the list is reported and nothing is undone
Given the allowed file "src/a.py" and a stub "claude" that commits "src/b.py" and prints "Done.", and in a second case one that commits "src/b.py" and prints nothing
When "dev_config.py dispatch" runs in write mode with an owner that names the epic in each case
Then the first exits 1 with "status" equal to "scope_violation" and "scope" equal to "violation"; the second exits 1 with "status" equal to "no_output", "scope" equal to "violation" and a report that contains "outside Allowed files: src/b.py"; the commit of the stub is still HEAD in both; and the ledger records the two statuses

Scenario: [DTF-ST-07] [Tier C - Integration] a slot reset ends an orphan first and refuses a slot in use
Given the slot with a record of a live process whose supervisor is dead, in a second case a slot whose checkout lock is held, and in a third a slot whose orphan "terminate_process_tree" reports as surviving
When "manage_worker_pool.py sync --slot 1 --task task_02_x --status working" runs in each case, and "LifecycleRunner._init_pool_slots" runs in the first case with a fresh orphan
Then the first command exits 0, its stderr contains "ended orphan worker" and the process has ended; the second and third exit 1 with "SLOT_BUSY" and leave the files of the slot as they were; and the orphan has ended after "_init_pool_slots"

Scenario: [DTF-ST-08] [Tier C - Integration] a reused receipt ends the run at once and is left as it was
Given a registry with one provider whose command appends a line to "calls.txt", and one passing run with the profile "epic"
When "verify_polyglot_registry.py --profile epic --base-ref main --compact --reuse-receipt-since <time before the run>" runs, and then again with a time after the run
Then the first command exits 0, prints "GATE_PASS: reused receipt of <first 12 characters of HEAD>", adds no line to "calls.txt" and leaves the receipt file with the same bytes; the second prints "receipt not reused: receipt_older_than_requested" on stderr, adds a line to "calls.txt" and exits 0

Scenario: [DTF-ST-09] [Tier C - Integration] a lost worker's work is saved and handed to the next worker
Given a dispatch in slot 1 for "task_02_x" whose stub wrote "half.txt" and sleeps, and whose dispatch process the test ended with SIGKILL
When "manage_worker_pool.py sync --slot 1 --task task_02_x --status working --force-reset" runs, then "resume_context.py" prints the brief of the task, and then a second dispatch runs in the slot with a stub that prints "Done."
Then the first command ends the stub and prints a "saved:" line, the brief names that ref, "git show <ref>:half.txt" prints the content of the file, and the second dispatch exits 0 with "status" equal to "ok"
```

## Architectural and Boundary Rules (AR)

```gherkin
Scenario: [DTF-AR-01] [Tier C - Integration] one module knows the refusal text and every test has its own lock and worker folder
Given the Python files under "scripts/" and "skills/" that are not test files, and a test that sets neither "D3NEXUS_LOCK_DIR" nor "D3NEXUS_WORKER_DIR"
When the files are searched for "no output produced", a task-reviewer prompt is built for an "agy" binding, and the test reads both variables
Then only "scripts/_dispatch_answer.py" contains the text, the prompt contains the value of "_dispatch_answer.AGY_READ_ONLY_RULE", and both variables name folders under the base temporary directory of the test session

Scenario: [DTF-AR-02] [Tier C - Integration] the critic review reports the refusal and keeps a reply that parses
Given a critic candidate and two replies with exit 0: empty stdout with the refusal line on stderr, and a reply that "critic_review.parse_reply" accepts with the refusal line on stderr
When the "classify" hook of "_critic_hooks" runs on both
Then the first is classified "permission_denied_plan_mode" and the second "verdict"

Scenario: [DTF-AR-03] [Tier C - Integration] both replies of a reviewer stay readable
Given a dispatcher that writes its answer to the log path it is given, and whose reviewer answers "first reply" without JSON and then "APPROVED"
When "LifecycleRunner._execute_single_task" runs the task "task_01_a"
Then ".devtool/logs/tasks/task_01_a.review.log" contains "first reply" and ".devtool/logs/tasks/task_01_a.review.retry.log" contains "APPROVED"

Scenario: [DTF-AR-04] [Tier C - Integration] the runner and the dispatch command share one lock per checkout
Given a test that holds "_worker_records.checkout_guard" for the checkout
When "ModelDispatcher.dispatch" runs once in write mode and once in read-only mode, and "dev_config.py dispatch" runs in write mode
Then the first returns exit code 1 and a stderr that starts with "slot_busy: " and starts no process, the second starts its stub and returns 0, the third exits 1 with "status" equal to "slot_busy" and "reason" equal to "another write-mode dispatch holds this checkout", and the lock folder holds one file whose name starts with "dispatch-write-"

Scenario: [DTF-AR-05] [Tier C - Integration] saved work stays on the machine and both halt messages name the way out
Given a saved ref in a repository whose remote is a bare repository, and a slot that holds failed work
When "git push origin main" runs, and "init_slots" and "sync_slot" without a forced reset both refuse the slot
Then the bare repository has no ref under "refs/d3nexus/", the author address of the saved commit is "d3nexus@example.invalid", and both errors have the code "SLOT_PRESERVED_FAILED" and contain "--force-reset" and "saves the work first under refs/d3nexus/saved/"

Scenario: [DTF-AR-06] [Tier C - Integration] every launch path checks the list, and a caller can pass it
Given the allowed file "src/a.py" for the task, a stub "claude" that writes "src/b.py" and prints "Done.", and a wave file with one job
When "ModelDispatcher.dispatch" runs in write mode for the task, "dev_config.py dispatch" runs without a task and with "--allowed 'src/*.py' --allowed docs/x.md", "dev_config.py dispatch-wave" runs with "--allowed src/a.py", and "dev_config.py dispatch" runs in read-only mode
Then the first returns exit code 1 and a stderr that starts with "scope_violation: " and names "src/b.py"; the second has "scope" equal to "ok"; the result of the job in the third has "status" equal to "scope_violation"; and the fourth has "scope" equal to null

Scenario: [DTF-AR-07] [Tier C - Integration] the wave command and the runner decide with the same function
Given the epic worktree and slot 1 of DTF-EC-07 and a disk reader that reports a free space of 5 GiB plus 4000 bytes
When "wave_disk.check_wave_disk" runs for slot 1, "dev_config.cmd_dispatch_wave" runs with one job in slot 1, and "LifecycleRunner._check_disk_budget_stop" runs with slot 1
Then the function returns the status "BLOCK", the command returns 1 and prints the message of the function as "reason", and the runner halts with "LOW_DISK_SPACE" and a decision that contains the same message

Scenario: [DTF-AR-08] [Tier C - Integration] only a write attempt after a quota limit gets the note
Given a launcher that stores each prompt, and four runs: a single successful attempt, a read-only run with a quota rotation, a write run whose first profile does not offer the model, and a write run with two quota rotations
When "agy_dispatch.run_on_pool" runs for each, and "resume_context.py --emit-prompt brief --brief-role gate4-verifier" prints its brief
Then no prompt of the first three runs and no line of the brief contains "RESUME NOTE" or "--reuse-receipt-since", and the third prompt of the fourth run contains "RESUME NOTE" once and the start time of the first attempt

Scenario: [DTF-AR-09] [Tier C - Integration] the new suites are registered and the change log names every change
Given "scripts/verify.sh" and "CHANGELOG.md" of the repository
When the test reads the suite list and the section "Unreleased"
Then the list holds every tracked file "tests/test_dtf_*.py" once with the section "64", and the section names "no_output", "scope_violation", "--reuse-receipt-since", "refs/d3nexus/saved/", "D3NEXUS_DISK_SLOT_GB" and "permission_denied_plan_mode"
```

## Fault Injection and Rejection Paths (FR)

```gherkin
Scenario: [DTF-FR-01] [Tier C - Integration] the runner's own launch path applies the same rule, and prose is refused only when JSON was required
Given a "ModelDispatcher" whose stub "claude" exits 0 with empty stdout and stderr "boom detail", then a stub that prints "Waiting for the test run." and exits 0
When "ModelDispatcher.dispatch('claude', [], 'brief')" runs with the first stub, and "dev_config.py dispatch" runs with the second stub once with "--require-json" and once without
Then the first call returns exit code 1 and a stderr that starts with "no_output: empty_reply" and contains "boom detail"; the command with "--require-json" exits 1 with "status" equal to "no_summary" and "reason" equal to "no_json_object"; the command without it exits 0 with "status" equal to "ok"

Scenario: [DTF-FR-02] [Tier C - Integration] refused candidates never write a round
Given an "agy" stub that prints the refusal line on stderr and exits 0
When "run_external_review.py run --kind principal" runs once with "--auto-quota" and the provider priority "agy", and once with "--cli agy" and no "--auto-quota"
Then the first command exits 3, the second exits 2 and prints "produced no valid verdict (agy refused a tool in plan mode)" on stderr, and "principal_review.md" does not exist after either

Scenario: [DTF-FR-03] [Tier C - Integration] a second unusable reply stops the task and a halted dispatch is not repeated
Given a dispatcher whose reviewer answers exit 1 and the refusal line every time, and in a second case one whose reviewer dispatch halts the run because no profile is left
When "LifecycleRunner._execute_single_task" runs the task in each case
Then both return False; the first sent one implementer prompt and two reviewer prompts and leaves a "last_error" that contains "permission_denied_plan_mode"; the second sent one implementer prompt and one reviewer prompt and leaves the halt reason "QUOTA_LOW"

Scenario: [DTF-FR-04] [Tier C - Integration] an orphan that cannot be ended stops the dispatch
Given a record of a live process with a dead supervisor for this checkout, and "terminate_process_tree" replaced by a function that reports the process as surviving
When "dev_config.cmd_dispatch" runs in write mode with a launcher that counts its calls
Then it returns 1, prints "status" equal to "slot_busy" and a "reason" that contains "orphan worker" and the process id, the launcher was not called, and the record is still in the workers folder

Scenario: [DTF-FR-05] [Tier C - Integration] work that cannot be saved is not wiped
Given the slot with an untracked "e.txt" and "_slot_snapshot.save_work" replaced by a function that raises "RuntimeError('disk full')"
When "manage_worker_pool.main" runs with "sync --slot 1 --status idle --force-reset"
Then it returns 1, stderr contains "SLOT_SAVE_FAILED" and "disk full", "e.txt" is still in the slot, and the heartbeat status of the slot is unchanged

Scenario: [DTF-FR-06] [Tier C - Integration] a check that did not run is never claimed
Given three write dispatches with a stub that prints "Done.": one without a task and without "--allowed", one whose task has no file, and one with "--allowed src/a.py" in a folder that is not a git repository
When "dev_config.py dispatch" runs for each
Then each exits 0 with "status" equal to "ok" and "scope" equal to "not_checked", and "scope_note" is "no task file and no --allowed", "no task file for task_09" and a text that starts with "git " in this order

Scenario: [DTF-FR-07] [Tier C - Integration] a wave that cannot fit starts nothing, one that fits in part warns, and an unknown size falls back to the floor
Given a wave of two jobs whose slots need 5000 bytes each, and three disk states: free space of the floor plus 4000 bytes, of the floor plus 6000 bytes, and of the floor plus 1 byte with a cache folder that cannot be measured
When "dev_config.cmd_dispatch_wave" runs in each state with a spawn function that counts its calls
Then the first returns 1, spawns nothing and prints one JSON document with "status" equal to "low_disk" and "results" equal to []; the second spawns two children and prints one warning that contains "not all slots fit"; the third spawns two children and prints one warning that contains "could not be measured"

Scenario: [DTF-FR-08] [Tier C - Integration] a time that cannot be read is refused before anything runs
Given the registry of DTF-ST-08 and its passing receipt
When "verify_polyglot_registry.py --reuse-receipt-since yesterday" runs, and "--reuse-receipt-since 2026-12-24T10:00:00+00:00 --plan" runs
Then both exit 2, stderr contains "expects an ISO 8601 time with an offset" in the first case and "not allowed with" in the second, "calls.txt" has no new line, and the receipt file is unchanged

Scenario: [DTF-FR-09] [Tier C - Integration] a takeover after a quota limit is still checked against the list
Given a pool with two profiles, the allowed file "src/a.py", and a launcher that returns a quota error for the first call and writes "src/b.py" and prints "Done." for the second
When "agy_dispatch.run_on_pool" runs in write mode for the task
Then the result has "attempts" equal to 2, "status" equal to "scope_violation", exit code 1 and a report that contains "outside Allowed files: src/b.py", the second prompt starts with "RESUME NOTE", no profile holds a lease, and the workers folder is empty
```
