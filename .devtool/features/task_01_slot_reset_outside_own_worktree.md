---
id: "task_01_slot_reset_outside_own_worktree"
status: "backlog"
priority: "high"
assignee: null
epic: "dispatch_supervision_pool_and_full_auto_safety_followups"
dueDate: null
created: "2026-12-19T01:15:00+07:00"
modified: "2026-12-19T01:15:00+07:00"
completedAt: null
labels: ["worker_pool", "data_loss", "bug"]
order: "a01"
---

# Follow-up 01: Slot Reset Can Act On The Enclosing Checkout

Source epic: [dispatch_supervision_pool_and_full_auto_safety](../epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md) (Done, merged as `e410deee`).
Residual 5 of the round 1 fix plan, kept open as `RC-4` in
[fix_plan_round2.md](../epic/dispatch_supervision_pool_and_full_auto_safety/fix_plan_round2.md) (L848).

This is a backlog card, not a task contract. It has no Verification table yet. Route it through
`writing-plans` or `dev-brainstorming` before anyone implements it. Line numbers are as of `e410deee`.

## Problem

`sync_slot()` resets a slot with `git reset --hard <epic branch>` and `git clean -fd`, both run with `cwd=slot_path`.
It only checks that the slot path is a directory. When that directory is not a git worktree of its own, git walks up
and answers for the enclosing repository, so the reset hits the main checkout:

- the branch checked out there (normally `main`) is moved to the epic branch tip;
- uncommitted edits to tracked files are lost for good, while the dropped commits survive only in the reflog;
- the function still returns `True`, so the caller goes on as if the slot were ready.

## Evidence

- [`manage_worker_pool.py`](../../skills/dev-implementation/resources/scripts/manage_worker_pool.py#L1432-L1453): the reset and clean block, with no ownership check.
- [`_preserved_slot_block_reason`](../../skills/dev-implementation/resources/scripts/manage_worker_pool.py#L1333-L1368) returns `None` ("safe to reset") for a resettable status
  without `runner_pid` before it looks at git, and for a metadata-only ghost directory. `--force-reset` skips it.
- Reproduced on 2026-12-19 by calling `sync_slot()` in a temporary repository whose slot path was a plain directory:

| Slot directory | Result |
|---|---|
| empty, no heartbeat entry, `status="working"` | returned `True`; `main` moved to the epic tip; uncommitted edit lost |
| same, with `force_reset=True` | returned `True`; `main` moved to the epic tip; uncommitted edit lost |
| holds a file, no heartbeat entry | refused with `SLOT_PRESERVED_FAILED`; checkout untouched |

The `sync` command line and a heartbeat entry of `idle` were not run. From the code, both reach the same block.

Exposure: `init` sweeps ghost directories and recreates the worktrees, so this needs a `sync` without a successful
`init`, or a slot that lost its worktree after `init`. The defect is older than the epic.

## Proposed Direction

Before any git command in the reset block, refuse with a `PoolError` (code `SLOT_NOT_A_WORKTREE`) when
[`_is_own_worktree(slot_path)`](../../skills/dev-implementation/resources/scripts/manage_worker_pool.py#L1303-L1311) is false, also under `force_reset`. The message should point to `init`.

The round 2 fix plan already designed this guard and a test
(`test_reset_refuses_a_slot_directory_that_is_not_its_own_worktree`), then dropped both as outside that round's
findings: [fix_plan_round2.md](../epic/dispatch_supervision_pool_and_full_auto_safety/fix_plan_round2.md), item B-7, the caller table at L2500 and the test at L3136.

Check the other functions that run git in a slot: `triage_fix_slot` (L1971), `finalize_slot` (L2598) and
`cleanup_slots` (L3252). `finalize_slot` commits, so it can write to the enclosing checkout too.

Existing tests may use plain directories as slots. Correct those fixtures instead of weakening the guard.
