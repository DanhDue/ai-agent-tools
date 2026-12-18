---
id: "task_02_review_signal_handler_unbounded_wait"
status: "backlog"
priority: "low"
assignee: null
epic: "dispatch_supervision_pool_and_full_auto_safety_followups"
dueDate: null
created: "2026-12-19T01:15:00+07:00"
modified: "2026-12-19T01:15:00+07:00"
completedAt: null
labels: ["external_review", "signals", "python_3_15"]
order: "a02"
---

# Follow-up 02: Review Signal Handler Can Hang On Python 3.15

Source epic: [dispatch_supervision_pool_and_full_auto_safety](../epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md) (Done, merged as `e410deee`).
Found while the round 1 to 3 findings on signal handling were fixed; the file was outside the epic's scope.

This is a backlog card, not a task contract. It has no Verification table yet. Route it through
`writing-plans` or `dev-brainstorming` before anyone implements it. Line numbers are as of `e410deee`.

## Problem

The SIGTERM and SIGHUP handler of `run_external_review.py` calls `_terminate_process_group()`, which ends with
`process.wait(timeout=2.0)`. On Python 3.15 that call takes the `Popen` wait lock with a blocking acquire. If the
signal interrupts the main thread while it already holds the lock in an unbounded `wait()`, the handler never returns
and the runner hangs until it is killed.

## Evidence

- [`_review_signal_teardown_guard`](../../skills/dev-implementation/resources/scripts/run_external_review.py#L1499-L1537) and [`_terminate_process_group`](../../skills/dev-implementation/resources/scripts/run_external_review.py#L1410-L1468).
- Probe on 2026-12-19 with Python 3.15.2, using the real guard around a `sleep` child and one SIGTERM per run:

| Main thread is in | Hung |
|---|---|
| `wait()` with no timeout | 6 of 6 |
| `wait(timeout=0.25)` loop, as in `_execute_streaming` | 0 of 6 |
| `communicate(input, timeout=1800)`, pipes open | 0 of 6 |
| `communicate(input, timeout=1800)`, pipes closed by the child | 0 of 6 |

So the normal review paths stop correctly. The exposed calls are the two `communicate()` calls without a timeout that
drain output after a timeout kill ([L2196](../../skills/dev-implementation/resources/scripts/run_external_review.py#L2196) and [L4686](../../skills/dev-implementation/resources/scripts/run_external_review.py#L4686)). The child is already dead there,
so the window is short. Those two calls were not probed themselves. The defect is older than the epic.

## Proposed Direction

Give both drain calls a short timeout, and make the handler path poll instead of calling `wait()`. The epic fixed the
same class in `scripts/agy_dispatch.py`; reuse that approach. Add a test that sends SIGTERM during the drain.
