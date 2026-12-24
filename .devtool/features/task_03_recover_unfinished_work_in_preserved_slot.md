---
id: "task_03_recover_unfinished_work_in_preserved_slot"
status: "done"
priority: "medium"
assignee: null
epic: "dispatch_supervision_pool_and_full_auto_safety_followups"
dueDate: null
created: "2026-12-19T01:15:00+07:00"
modified: "2026-12-25T03:04:18+07:00"
completedAt: "2026-12-25T03:04:18+07:00"
labels: ["worker_pool", "lifecycle_runner", "recovery"]
order: "a03"
---

# Follow-up 03: No Supported Way To Keep Unfinished Work In A Preserved Slot

Source epic: [dispatch_supervision_pool_and_full_auto_safety](../epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md) (Done, merged as `e410deee`).
Recorded as `RC-5` in [fix_plan_round2.md](../epic/dispatch_supervision_pool_and_full_auto_safety/fix_plan_round2.md) (L849).

This is a backlog card, not a task contract. It has no Verification table yet. Route it through
`writing-plans` or `dev-brainstorming` before anyone implements it. Line numbers are as of `e410deee`.

## Problem

When the lifecycle runner is stopped while a worker has uncommitted changes, `--resume` halts with
`SLOT_PRESERVED_FAILED`. The halt is deliberate: it protects the work. But no command continues from there without
losing it:

- `sync --slot <n> --status idle --force-reset` wipes the changes. The halt message names only this command.
- `finalize-slot --resume-merge` refuses a slot that is not clean (`RESUME_MERGE_DIRTY_SLOT`) and a task that is not
  `done` (`RESUME_MERGE_TASK_NOT_DONE`). It only helps when the worker had finished and committed.

Someone who wants to keep half-finished work must save it by hand before the forced reset.

## Evidence

- Halt: [`sync_slot`](../../skills/dev-implementation/resources/scripts/manage_worker_pool.py#L1417-L1430), [`init_slots`](../../skills/dev-implementation/resources/scripts/manage_worker_pool.py#L1137-L1152) and
  [`_init_pool_slots`](../../skills/dev-lifecycle/resources/scripts/lifecycle_runner.py#L4875-L4909) in the runner.
- Refusals: [`finalize_slot`](../../skills/dev-implementation/resources/scripts/manage_worker_pool.py#L2682-L2703).
- The round 2 fix plan lists both commands as "the way out" ([fix_plan_round2.md](../epic/dispatch_supervision_pool_and_full_auto_safety/fix_plan_round2.md), L3301).
  That is incomplete for uncommitted work.

Established by reading the code. The sequence was not run end to end.

## Decision Needed From Role 1.0

1. **Document it:** the halt message and
   [worker-execution-rules.md](../../skills/dev-implementation/references/worker-execution-rules.md) explain how to
   save the changes (for example a patch file) before `--force-reset`.
2. **Add a resume path:** `--resume` dispatches the same task into the preserved slot, so the worker continues from the
   files already there. This needs rules for a slot whose content is broken.

Option 1 is small and fixes the misleading message. Option 2 saves more work but changes the runner's contract.

## Resolution

Closed on 2026-12-25 by the epic [dispatch_truthfulness](../epic/dispatch_truthfulness/dispatch_truthfulness.md) (merge `5b2269a1` on local `main`). Role 1.0 chose a third option at
Gate 1: every slot reset first saves the commits, changes and new files of the slot under
`refs/d3nexus/saved/<epic>/<task>/<time>` and prints `saved: <ref>`. `git merge --squash <ref>` brings the work
back, and the halt message names this path. There is no `--resume` into a preserved slot.
