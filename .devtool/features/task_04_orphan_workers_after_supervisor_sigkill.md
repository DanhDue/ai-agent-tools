---
id: "task_04_orphan_workers_after_supervisor_sigkill"
status: "done"
priority: "medium"
assignee: null
epic: "dispatch_supervision_pool_and_full_auto_safety_followups"
dueDate: null
created: "2026-12-19T01:15:00+07:00"
modified: "2026-12-25T03:04:18+07:00"
completedAt: "2026-12-25T03:04:18+07:00"
labels: ["dispatch", "supervision", "process_lifecycle"]
order: "a04"
---

# Follow-up 04: Workers Survive A SIGKILL Of Their Supervisor

Source epic: [dispatch_supervision_pool_and_full_auto_safety](../epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md) (Done, merged as `e410deee`).
Recorded as residual `R1` in [fix_plan_round2.md](../epic/dispatch_supervision_pool_and_full_auto_safety/fix_plan_round2.md).

This is a backlog card, not a task contract. It has no Verification table yet. Route it through
`writing-plans` or `dev-brainstorming` before anyone implements it. Line numbers are as of `e410deee`.

## Problem

Workers start in their own session, and the supervisor ends them when it receives SIGTERM, SIGHUP or SIGINT. SIGKILL
cannot be handled, so when the supervisor is killed that way (by hand, or by the system under memory pressure) its
workers keep running. A later run may then start a second worker beside the orphan:

- the pool lease of the dead supervisor is purged on the next acquire, and the profile is skipped only if the resident
  process check matches the orphan;
- the direct-host lock is free at once, and nothing detects the orphan;
- the orphan can keep writing to its slot and keep using quota.

The slot itself is protected: `--resume` judges a runner-stamped slot by its git state and does not wipe work.

## Evidence

- [fix_plan_round2.md](../epic/dispatch_supervision_pool_and_full_auto_safety/fix_plan_round2.md), residual `R1` (L1595-1600): known, accepted for the epic, "No new
  mechanism is built for this."
- [`agy_dispatch.py`](../../scripts/agy_dispatch.py#L1293-L1307) and
  [`dev_config.py`](../../scripts/dev_config.py#L2604-L2613): workers start with `start_new_session=True`.

Established by reading the code and the fix plan. It was not reproduced.

## Decision Needed From Role 1.0

1. **Detect on the next start:** record each worker's process id and start time in the lease or heartbeat. The next
   dispatch or `--resume` finds live workers whose supervisor is gone, then reports or ends them.
2. **End them at once:** give each worker a small watchdog that exits when its supervisor disappears.

Option 1 is simpler and covers the collision, which is the main harm. Neither may match processes by name alone, and
only workers recorded by the kit may be ended.

## Resolution

Closed on 2026-12-25 by the epic [dispatch_truthfulness](../epic/dispatch_truthfulness/dispatch_truthfulness.md) (merge `5b2269a1` on local `main`). Role 1.0 chose option 1: each running
worker has a record with the process id and start time of the worker and of its supervisor. The next write
dispatch, slot reset or pool start on the same checkout ends a worker whose supervisor is gone, and only when
the recorded start time matches. Known rest: a supervisor killed between the start of a worker and the write of
its record leaves a worker without a record.
