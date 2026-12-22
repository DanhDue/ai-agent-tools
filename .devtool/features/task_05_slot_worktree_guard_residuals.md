---
id: "task_05_slot_worktree_guard_residuals"
status: "backlog"
priority: "low"
assignee: null
epic: "dispatch_supervision_pool_and_full_auto_safety_followups"
dueDate: null
created: "2026-12-19T07:40:00+07:00"
modified: "2026-12-19T07:54:07+07:00"
completedAt: null
labels: ["worker_pool", "worktree_guard", "bug"]
order: "a05"
---

# Follow-up 05: Residual Gaps Around The Slot Worktree Guard

Source: [task_01_slot_reset_outside_own_worktree](task_01_slot_reset_outside_own_worktree.md) (Done, merged as
`933cdcee`). Its independent review left findings 3, 5 and 6 open, and its fix for finding 1 changed only the
refusal message. All four were outside the scope Role 1.0 approved for that card.

This is a backlog card, not a task contract. It has no Verification table yet. Route it through
`writing-plans` before anyone implements it. Line numbers are as of `933cdcee`.

Role 1.0 reviewed the card on 2026-12-19 and approved it as a backlog item. The directions for gaps 1 and 3
below are the ones Role 1.0 chose.

## Problem

Card 01 added `_require_own_worktree()` to every pool and runner step that writes through git from a slot
directory. Three gaps remain. Gaps 1 and 3 do not write to the enclosing checkout. Gap 2 can write to
another checkout when a slot path is a symlink that points to it.

1. **Unguarded tree snapshots.** `capture_slot_tree_sha()` runs from the slot directory without the guard. In a
   slot that lost its worktree it returns the tree of the enclosing checkout. Callers then store that tree as
   the Pass 1 baseline or diff against it.
2. **Symlinked slot path.** `_is_own_worktree()` compares paths with `os.path.samefile()`, which follows
   symlinks. A slot path that is a symlink to another checkout passes the guard, and git then acts on that
   checkout.
3. **`init` cannot recreate a deleted slot.** When a slot directory is deleted but git still lists it as a
   worktree, `init_slots()` fails with `subprocess.CalledProcessError` (git exit 128) instead of a `PoolError`.
   The user has to know to run `git worktree prune` first.

## Evidence

| Gap | Location | Effect | How it was checked |
|---|---|---|---|
| 1 | [`sync_slot`, `status="review"`](../../skills/dev-implementation/resources/scripts/manage_worker_pool.py#L1536-L1546) | Records the enclosing checkout's tree and HEAD as `pass1_tree_sha` and `pass1_head_sha` | Read on 2026-12-19 (review finding 5); no test |
| 1 | [`_execute_single_task`, Pass 1 retry](../../skills/dev-lifecycle/resources/scripts/lifecycle_runner.py#L3634-L3637) | Takes the wrong baseline, then spends a Pass 2 dispatch before `_finalize_task_done()` refuses | Read on 2026-12-19 (review finding 6); no test |
| 1 | [`review_delta`](../../skills/dev-implementation/resources/scripts/manage_worker_pool.py#L932-L947), called by [`_attach_review_delta`](../../scripts/agy_dispatch.py#L2388-L2409) | Would attach a diff of the enclosing checkout to a review prompt | Found by search while this card was written; not read in full, no test |
| 2 | [`_is_own_worktree`](../../skills/dev-implementation/resources/scripts/manage_worker_pool.py#L1303-L1311) | A symlinked slot path passes the guard | Review finding 3; read only, no test |
| 3 | [`init_slots`, `git worktree add`](../../skills/dev-implementation/resources/scripts/manage_worker_pool.py#L1172-L1193) | `init` stops with git exit 128 until `git worktree prune` has run | Reproduced in a temporary repository on 2026-12-19 (review finding 1) |

`capture_slot_tree_sha()` builds its snapshot in a temporary index, so gap 1 changes nothing in either checkout.
The two other callers of `capture_slot_tree_sha()`, in `finalize_slot` and `triage_fix_slot`, already run after
the guard.

The tests of card 01 follow the full advice of the refusal message (delete the directory, prune, then `init`),
so they do not cover gap 3.

## Proposed Direction

- Gap 1: call `_require_own_worktree()` inside `capture_slot_tree_sha()` itself. One guard there covers the
  five current callers, `review_delta` included, and every caller added later. In the runner, the refusal must
  stop the task before the Pass 2 dispatch.
- Gap 2: first establish whether a slot path is ever a symlink on purpose. `.worktrees/` may hold bridge
  symlinks to external storage (`d3nexus worktree-gc` reports them as `BRIDGE_SYMLINK_PROTECTED`), so refusing
  every symlink could reject a legitimate slot. A narrower rule is to refuse a slot path that resolves to the
  repository root or to the epic worktree.
- Gap 3: make `init_slots()` fail loudly on a registered but missing slot. It raises a `PoolError` that names
  the `git worktree prune` step. `init_slots()` does not run the prune itself. A prune covers the whole
  repository, and it could drop the registration of a worktree that sits behind a bridge symlink while its
  external storage is detached. That risk is Role 1.0's reason for the choice; it was not probed.

Each gap needs a test that fails first, in a pytest `tmp_path` repository, never in the real repository.
