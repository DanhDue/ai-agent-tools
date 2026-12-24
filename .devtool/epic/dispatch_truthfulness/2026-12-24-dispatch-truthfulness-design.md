# Dispatch Truthfulness Design

- **Date**: 2026-12-24
- **PIC**: danhdue
- **Epic name**: `dispatch_truthfulness`
- **Scope**: Make the result of a worker dispatch say what really happened, before, during and after the run.
- **Source**: Epic B in section 4 of [the kit open-work checklist](../../../docs/reports/2026-12-23-kit-open-work-checklist.md); observations 2495, 2494, 2459, 2455 and 2499; backlog cards [task_03](../../features/task_03_recover_unfinished_work_in_preserved_slot.md) and [task_04](../../features/task_04_orphan_workers_after_supervisor_sigkill.md); the decision of 2026-12-23 on the agy permission flag in section 2 of the checklist.
- **Status**: Approved at Gate 1 on 2026-12-24 with D1 = 3, D2 = 1, D3 = 2

## Table of Contents

- [Premises Checked Against the Repository](#premises-checked-against-the-repository)
- [Problem](#problem)
- [Decisions for Role 1.0 at Gate 1](#decisions-for-role-10-at-gate-1)
- [Evaluated Approaches](#evaluated-approaches)
- [Design](#design)
- [Error Handling](#error-handling)
- [Testing](#testing)
- [Existing Tests That Change](#existing-tests-that-change)
- [Observations Addressed](#observations-addressed)
- [Dependencies and Risks](#dependencies-and-risks)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Non-Goals](#non-goals)
- [Shipped Announcement](#shipped-announcement)

## Premises Checked Against the Repository

Checked on 2026-12-24 at `3e48897a`. "Read" means the code was read; "run" means it was reproduced or measured.

| Claim | Result | Evidence |
|---|---|---|
| A run that exits 0 without an answer is reported as `ok` (2495) | True, read | `scripts/agy_dispatch.py`: both `if rc == 0` branches (`_run_leased_attempt`, `_dispatch_direct_non_pool`) return `status="ok"` and never look at `out`. |
| It happens in practice | True, measured | 802 dispatch logs on this host: 793 exit 0. In two of them agy was refused a permission and answered nothing. |
| A missing JSON summary could be the test for failure | False, measured | 43 of the 793 hold no JSON. Two are the refusals. The other 41 are answers in prose, and most of them are complete reports. |
| The shell prohibition does not reach the external review (2494) | True, measured | `_AGY_PLAN_MODE_STATIC_NOTE` in `run_external_review.py` is advice inside the diff section. Five review logs on this host show the same refusal. Three of them record only `completed exit 0 output missing Verdict line`. |
| No code reads `permission_denied_plan_mode` | True, read | `lifecycle_runner.py:3303-3326` writes it. The review loop reads only `mechanical_ok`, `verdict`, `blockers`, `observations`, `coerced` and `retry_note`. |
| A reviewer that answers nothing costs an implementer run | True, read; not in any observation | The loop at `lifecycle_runner.py:3449` starts each pass with a `programmer` dispatch. A failed reviewer reply therefore sends the implementer back to work and uses up a review pass. |
| A wave reports only at its end (2459) | True, read | `cmd_dispatch_wave` prints one JSON document after every child is reaped. |
| A quota failover repeats finished work (2455) | True, read | `run_on_pool` rotates when the git snapshot is unchanged and sends the same prompt. A verifier writes only git-ignored files, so its snapshot never changes. |
| Nothing checks the disk before a wave (2499) | Half true, read | `lifecycle_runner.py` calls `check_disk_budget` before each wave, with one floor of 5 GiB for every stack. `dispatch-wave` calls nothing. |
| The build cache of the main checkout predicts the size of a slot | Plausible, one data point | Observation 2499 reports 14 GB in a Rust slot. The same project's `target` holds 11.6 GiB today. Measuring it took 0.3 seconds. |
| Work in a preserved slot has no supported way out (card 03) | True, read | The halt message at `manage_worker_pool.py:1145-1150` names only `--force-reset`, which runs `git reset --hard` and `git clean -fd`. |
| Workers survive a `SIGKILL` of their supervisor (card 04) | True, run | A stub worker in a temporary home kept running with parent 1, and wrote a file into the checkout about nine seconds after its supervisor was killed. |
| Nothing checks `Allowed files` after a run | Half true, read | The `SCOPE` row of `run_task_checks.py verify` checks uncommitted paths, and the worker itself starts it. A worker that commits first, a review fixer, and a worker that never runs `verify` are not checked. |

## Problem

The orchestrator acts on what a dispatch reports. Today that report can be wrong or late in seven ways:

1. A worker that did nothing is reported as `ok`.
2. A reviewer that was refused a tool is reported as a bad review, and the implementer is sent back to work for it.
3. A finished slot stays hidden until the slowest slot of the wave ends.
4. After a quota limit, the next profile repeats steps that already passed, and a repeat can fail.
5. A wave starts on a disk that cannot hold what it will build.
6. The only command offered for a halted slot destroys the work the halt protected.
7. A worker whose supervisor was killed keeps writing to a slot, and nothing notices.

An eighth gap comes from the decision to keep `--dangerously-skip-permissions` for agy write mode: no check after the run compares the changed files with `Allowed files`.

## Decisions for Role 1.0 at Gate 1

Role 1.0 approved the recommendation in each row on 2026-12-24.

| # | Question | Options | Recommendation (approved) |
|---|---|---|---|
| D1 | Card 03: what happens to unfinished work in a preserved slot? | (1) Document how to save it by hand before `--force-reset`. (2) `--resume` continues inside the preserved slot. (3) `--force-reset` saves the work first, and the next worker on that task is told where it is. | **3**. It keeps the runner contract of option 1 and recovers the work as option 2 does, without starting a worker in a slot whose content may be broken. |
| D2 | Card 04: what happens to a worker whose supervisor is gone? | (1) The next dispatch or `--resume` finds it and ends it. (2) Each worker gets a watchdog that ends it at once. | **1**. It needs no extra process, and covers the collision, which is the main harm. The kit ends only a worker that it recorded, whose process id and start time both match, and whose supervisor is dead. |
| D3 | When does a low disk stop a wave? | (1) Only below the fixed floor; the estimate is a warning. (2) Refuse when one slot does not fit, and warn when not all slots fit. (3) Refuse when not all slots fit. | **2**. The estimate leans high, because a copied cache is shared until it is rebuilt, so option 3 could stop waves that would have finished. Option 1 repeats the case of observation 2499. |

## Evaluated Approaches

### How to recognise a worker that did nothing

Scenario: agy is refused `read_file`, prints the reason to stderr, leaves stdout empty and exits 0.

| Approach | In this scenario | On the 793 successful logs of this host | Verdict |
|---|---|---|---|
| A. Match the refusal text | Caught. A new wording is missed | No false alarm | Too narrow alone |
| B. Empty stdout is a failure; the refusal text only names the reason | Caught, whatever the wording | No false alarm | **Chosen** |
| C. Missing JSON is a failure for every dispatch | Caught | 41 false alarms | Rejected as a rule; offered as an option of the caller |

C still helps where the caller asked for JSON. One log on this host shows a fixer whose whole answer was that it was waiting for its test run. B accepts that answer and C does not.

### How to stop repeated work after a quota limit

| Approach | Effect | Verdict |
|---|---|---|
| A. Never rotate once an attempt has run for some minutes | Nothing is repeated, but the orchestrator must act on every limit | Rejected: it gives up the pool's main benefit |
| B. Rotate, and tell the next worker what the earlier attempt did and which receipt counts | Finished gates are kept; unfinished steps run | **Chosen** |
| C. Cache every gate result by commit | Also affects new verifications, which must run on a fresh context | Rejected: a new verifier must not inherit an old pass |

## Design

### Structural Inventory

New: one status, `no_output`; one status, `scope_violation`; one status, `no_summary`; two options, `--require-json` and `--allowed`, on `dispatch` and `dispatch-wave`; one option, `--reuse-receipt-since`, on the quality runner; one folder of small records, `~/.d3nexus/workers/`; one kind of git ref, `refs/d3nexus/saved/`. No new service, queue, scheduled job or command.

```mermaid
flowchart TD
    A["dispatch or dispatch-wave"] --> B["Unit 5: disk estimate"]
    B --> C["Unit 7: end orphan workers of this checkout"]
    C --> D["Snapshot the tree and start the worker"]
    D --> E{"Exit 0?"}
    E -->|"quota limit, nothing changed"| F["Unit 4: next profile with a resume note"]
    F --> D
    E -->|"yes"| G{"Unit 1: any answer?"}
    G -->|"no"| H["no_output"]
    G -->|"yes"| I{"Unit 8: inside Allowed files?"}
    I -->|"no"| J["scope_violation"]
    I -->|"yes"| K["ok"]
    H --> L["Unit 3: one line per finished slot"]
    J --> L
    K --> L
```

### Unit 1: An Empty Answer Is a Failure

- In both places that return `ok`, a run with exit 0 and a blank stdout returns `status: "no_output"` and `exit_code: 1`. The `reason` is `permission_denied` when stderr holds the refusal line of agy, else `empty_reply`. The report quotes the stderr tail. The rule covers every CLI.
- The profile is not rotated and the task is not retried, because a worker that answered nothing may still have changed files.
- `--require-json` makes an answer without a JSON object return `status: "no_summary"` and exit 1. The dispatch commands in the skills pass it for the roles whose brief demands JSON.
- One function recognises the refusal text. The dispatcher, the lifecycle runner and the external review all use it.

### Unit 2: The Reviewer Is Asked Again, Not the Implementer

- When a task reviewer returns no usable review (no output, a refusal, or no JSON), the runner dispatches the reviewer once more with the same brief. No implementer runs and no review pass is used. A second failure stops the task with the reason. This is the first reader of `permission_denied_plan_mode`.
- `run_external_review.py` puts a hard prohibition of shell tools at the top of every prompt for agy, at the one place where the attempt is launched. It names the read-only tools that work. The wording is shared with the runner.
- The review attempt is classified `permission_denied_plan_mode`. Under `--auto-quota` the run goes on to the next candidate, as it does after a timeout.

### Unit 3: A Wave Reports Each Slot When It Ends

`dispatch-wave` writes one line to stderr as each child ends, and flushes it:

```text
[dispatch-wave] slot=1 task=task_02_example exit=0 status=ok elapsed=812s log=build/dispatch/task_02.log
```

Stdout stays one JSON document. The implementation skill tells the orchestrator to start the review of a slot at its line, and keeps the rule that nothing is finalized or merged while another slot works.

### Unit 4: A Failover Keeps What Has Passed

- After a quota rotation, the next prompt starts with a note: an earlier attempt ran from one time to another, its output is in the log file, and results recorded since its start for the current commit count.
- `verify_polyglot_registry.py --reuse-receipt-since <time>` ends at once with the recorded pass, only if the receipt says `PASS`, is not older than the given time, matches the requested profile, the commit, the base and the code tree, and the working tree is clean. In any other case the run goes ahead as usual.
- The note names this option. A normal brief never does, so a new verifier still starts from nothing.

### Unit 5: The Disk Is Checked Against What the Wave Will Build

- The need of one slot is the size of the caches that the pool copies into a slot (`cow_copy` mounts), measured in the epic worktree, times 1.25. On the project of observation 2499 that gives 11.6 x 1.25 = 14.5 GiB for a slot that was seen at 14 GB.
- With option 2 of D3, the wave is refused when free space is below floor + one slot. It is warned when free space is below floor + all slots. The floor stays `D3NEXUS_DISK_MIN_GB` (5 GiB). With 17 GiB free, as in the observation, the wave is refused, since 5 + 14.5 = 19.5.
- `dispatch-wave` and the lifecycle runner call the same function. `D3NEXUS_DISK_SLOT_GB` replaces the estimate, and `0` turns it off.

### Unit 6: A Forced Reset Saves the Work First

- Before the reset, `sync --force-reset` stores the slot's commits, changes and untracked files as a commit under `refs/d3nexus/saved/<epic>/<task>/<time>`, using the temporary-index method of `capture_slot_tree_sha`. That function leaves out the evidence files and the review notes; the saved commit includes them. A slot without work saves nothing.
- The command prints the ref and the one command that brings the work back: `git merge --squash <ref>`. Both halt messages explain this.
- When a saved ref exists for a task, its next brief names the ref and says: inspect it, reuse what is right, and do not assume that it works.
- Files that git ignores are not saved, and the message says so. A normal push does not publish these refs.

### Unit 7: Orphan Workers Are Found and Ended

- When a worker starts, the kit writes one record: process id and start time of the worker and of its supervisor, checkout path, epic, task and slot. It holds no profile name. The record is removed when the worker's process tree is gone.
- Every write dispatch, and `--resume`, first reads the records for its checkout. If the supervisor is dead and the worker is alive with the recorded start time, the kit ends that process tree with the existing `terminate_process_tree` and reports it. If the start time differs, the id belongs to another program: the record is dropped and nothing is ended.
- An orphan that cannot be ended stops the dispatch with `slot_busy`.
- The read, the ending and the start of the new worker happen under one lock per checkout. `dispatch` holds such a lock today, the runner does not, so the runner takes it too.
- One gap stays: a supervisor killed between the start of a worker and the write of its record leaves an orphan that nobody knows. The record is written directly after the start to keep that gap short.

### Unit 8: Changed Files Are Compared With Allowed Files

- A write dispatch takes a tree snapshot before and after the run and lists the paths that differ. Committed, uncommitted and untracked files all count, and changes that were there before the run do not.
- The allowed list comes from the task file named by `--epic` and `--task`, or from repeated `--allowed <glob>` options for a fixer. Paths under `.devtool/` are skipped, as the `SCOPE` row does, except protected paths.
- A path outside the list gives `status: "scope_violation"` and exit 1, and the report names the paths. Nothing is reverted, because the files may be wanted.
- Without a task file or `--allowed`, the result says `scope: "not_checked"`. It never claims a check that did not run.

## Error Handling

| Condition | Behaviour |
|---|---|
| The refusal text changes in a later agy release | The run is still `no_output`; only the reason becomes `empty_reply`. |
| The cache size cannot be measured | The wave goes on with the fixed floor and prints one warning. |
| The work of a slot cannot be saved | The reset is refused with `SLOT_SAVE_FAILED`. Nothing is wiped. |
| A worker record is unreadable | It is ignored with one warning. No process is ended because of it. |
| The tree snapshot fails | `scope: "not_checked"` with the reason. The status of the run stays. |
| Both an empty answer and changed files outside the list | `no_output` is the status, and the report also names the paths. |
| A receipt was written by a run that is not this dispatch | It is older than the start time or has another key, so it is not reused. |

## Testing

- Each unit gets failing tests first. The worker is a stub executable on `PATH` or the existing `launcher` parameter. No test starts a real agent.
- Each test runs with `HOME` and `REAL_HOME` set to a temporary folder. None may read the host's `~/.d3nexus/` or profile folders.
- Unit 7 is tested with a real supervisor process that the test kills with `SIGKILL`, and with a record whose start time does not match, where the process must survive.
- Unit 5 uses an injected disk reader. No test fills a disk.
- Unit 6 checks that commits, changes and untracked files all come back after `git merge --squash`.
- Unit 1 is checked once against the logs of this host, by count only: no log with an answer may be reported as `no_output`.

## Existing Tests That Change

The rule of Unit 1 was tried on a scratch clone against the 21 test files that touch the dispatcher. 19 passed unchanged. Five cases in the other two failed, and they pass again without the rule.

| Test | Why it changes |
|---|---|
| `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`: `test_explicit_zero_disk_floor_stays_off_for_the_whole_run_despite_the_environment_floor` (three cases) and `test_running_worker_survives_a_single_failed_disk_check` | The stub worker exits 0 and prints nothing. It must print one line. |
| `tests/test_fpg_agy_dispatch.py`: `test_fpg_hp_12_profiles_cli_and_dispatch_with_stub_clis` | The same reason. |

The assertions of these tests stay as they are. Only the stubs change, and each change needs an `(amend)` entry in its task.

The other units were checked by searching the tests, not by a trial. No test pins the plan-mode note, the text of the halt message or the reason for a missing verdict line. Two files use `--force-reset`: `tests/test_dspf_pool_slug_and_observations_integration.py` and `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`. The reset still empties the slot, so they are expected to pass. The design stage must confirm this for each unit. It did, on a scratch prototype; the full list of tests that change is in the Spec Errata of the [HLD](dispatch_truthfulness.md#spec-errata).

## Observations Addressed

| Observation | Outcome | Still open |
|---|---|---|
| 2495 | resolved | |
| 2494 | resolved | |
| 2459 | resolved | |
| 2455 | resolved | |
| 2499 | resolved | |

The epic also closes backlog cards `task_03_recover_unfinished_work_in_preserved_slot` and `task_04_orphan_workers_after_supervisor_sigkill`, the checklist item on the `permission_denied_plan_mode` key, and the open part of the decision on the agy permission flag.

## Dependencies and Risks

- **Order**: Epic C changes some of the same scripts, so it starts after this epic lands.
- **Size**: eight units in five large scripts. They share the dispatch path, so most tasks run one after another and few in parallel.
- **The estimate for Unit 5 rests on one project.** The override exists for that reason. The ledger of dispatches can hold real numbers later.
- **Ending a process is the most dangerous step here.** Two conditions guard it: the record was written by the kit, and the start time matches. Names are never matched.
- **A task whose `Allowed files` list is incomplete now fails at dispatch**, not only at the worker's own `verify`. That is the intent, and the report names the missing path.
- **The epic runs on the code it changes.** The installed kit dispatches the workers, so a new rule takes effect only after the plugin is updated.

## Shared Contract Warnings

None. The repository has no `shared-contracts/` directory.

## Non-Goals

- No off switch for the agy permission flag. The decision of 2026-12-23 keeps it.
- No detection of writes outside the slot. Other sessions and the owner edit the main checkout at the same time, so a comparison there would raise false alarms.
- No resume inside a preserved slot, and no watchdog process (D1 and D2).
- No project-specific host checks before a wave (observation 2551), and no detection of a worker that waits on a login error (observation 2522).
- No change to the `SCOPE` row of `run_task_checks.py`.
- No change to `--min-free-disk`, which stays optional.

## Shipped Announcement

When a worker did nothing, you are told so, with the reason, and it no longer counts as done. You see each slot the moment it ends, a wave does not start on a disk that is too full for it, and a run that hits a quota limit goes on from what has already passed. Unfinished work is saved before a slot is wiped. A worker that was left behind is stopped before it can touch your next run, and changes outside the agreed files are reported by name.
