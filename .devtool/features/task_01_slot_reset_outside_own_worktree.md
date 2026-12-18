---
id: "task_01_slot_reset_outside_own_worktree"
status: "done"
priority: "high"
assignee: null
epic: "dispatch_supervision_pool_and_full_auto_safety_followups"
dueDate: null
created: "2026-12-19T01:15:00+07:00"
modified: "2026-12-19T03:28:52+07:00"
completedAt: "2026-12-19T03:28:52+07:00"
labels: ["worker_pool", "data_loss", "bug"]
order: "a01"
---

# Follow-up 01: Slot Reset Can Act On The Enclosing Checkout

Source epic: [dispatch_supervision_pool_and_full_auto_safety](../epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md) (Done, merged as `e410deee`).
Residual 5 of the round 1 fix plan, kept open as `RC-4` in
[fix_plan_round2.md](../epic/dispatch_supervision_pool_and_full_auto_safety/fix_plan_round2.md) (L848).

Role 1.0 approved the scope below on 2026-12-19, so this card is now the task contract. Line numbers are
as of `e410deee`.

## Approved Scope

1. `sync_slot()` refuses with `PoolError` code `SLOT_NOT_A_WORKTREE` before every git command of the reset
   step, also under `--force-reset`. The message tells the user to run `init`.
2. `triage_fix_slot`, `finalize_slot` and `cleanup_slots` are checked. Each one that can write to the
   enclosing checkout the same way gets the same guard.
3. Backlog cards 02, 03 and 04 are not touched.

Added by Role 1.0 on 2026-12-19, after the independent review:

4. `lifecycle_runner.py` `_finalize_task_done()` refuses to stage or commit in a slot directory that is not
   its own worktree (review finding 2).
5. `triage_fix_slot()` refuses with the same guard instead of reporting on the enclosing checkout
   (review finding 4).
6. The branch is merged into `main` locally, without a push.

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

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/manage_worker_pool.py`
- `tests/test_dspf_pool_slug_and_observations_integration.py`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`
- `.devtool/features/task_01_slot_reset_outside_own_worktree.md`
- Any test file whose fixture uses a plain directory as a slot and fails only for that reason (fixture
  correction only)

Read-only context:
- `scripts/_worktree_storage.py`
- `.devtool/epic/dispatch_supervision_pool_and_full_auto_safety/fix_plan_round2.md`

## Design Rationale & Applicable Skills

- Apply `d3nexus:systematic-debugging` and `d3nexus:test-driven-development`.
- Reproduce the defect only inside a temporary git repository created under pytest's `tmp_path`.
- Each reset test asserts that `main` did not move and that the uncommitted edit is still there.
- V3 runs one file at a time because the kit's safe runner stops a pytest process after 300 s.

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short tests/test_dspf_pool_slug_and_observations_integration.py tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py -k not_its_own_worktree` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short tests/test_dspf_pool_slug_and_observations_integration.py tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py -k not_its_own_worktree` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `set -e; for f in tests/test_dspf_pool_slug_and_observations_integration.py skills/dev-implementation/resources/scripts/test_manage_worker_pool.py tests/test_lifecycle_runner.py tests/test_phase3_watchdog_se12_and_c7.py tests/test_trc_worker_pool_triage.py tests/test_trc_runner_and_acceptance.py tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py tests/test_dspf_full_auto_safety_integration.py tests/test_plq_worker_pool_polyglot.py tests/test_v142_pool_and_rust_cache.py tests/test_dwpc_worker_pool_codegen_and_cleanup.py tests/test_awso_pool_mounts_and_bootstrap.py tests/test_awso_worktree_gc_and_disk_guard.py tests/test_ohk_worktree_and_pool.py tests/test_phase1b_pool_and_envelopes.py tests/test_fpg_runner_personas.py tests/test_rsdh_orchestration.py; do python3 -m pytest -q --tb=short "$f"; done` | exit 0; every file prints "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/manage_worker_pool.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_dspf_pool_slug_and_observations_integration.py tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py && ruff format --check tests/test_dspf_pool_slug_and_observations_integration.py tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py && mypy skills/dev-implementation/resources/scripts/manage_worker_pool.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | REGRESSION | `VERIFY_SH_WORKERS=3 scripts/verify.sh` | exit 0 | — |

## Stop and Report If

- A command, path, symbol or anchor named in this card does not match the repository.
- A Verification row fails for a reason other than its Expect.
- An existing test fails for any reason other than using a plain directory as a slot.
- The work needs a change to backlog cards 02, 03 or 04.

## Definition of Done

- [x] `sync_slot()` raises `PoolError` code `SLOT_NOT_A_WORKTREE` before any git command of the reset step when the slot directory is not its own worktree, also under `--force-reset`, and the message points to `init` (V1, V2) — V1 on unpatched code: 6 failed, 1 passed, each failure because `main` moved; V2: 7 passed
- [x] The reset tests cover an empty slot directory, a slot whose heartbeat status is `idle`, `--force-reset` and the `sync` command line; each asserts `main` did not move and the uncommitted edit is kept (V2) — 5 parametrized cases passed
- [x] `triage_fix_slot`, `finalize_slot` and `cleanup_slots` are checked, and each one that can write to the enclosing checkout carries the same guard with a test (V2) — `finalize_slot` committed the main checkout's edits to `main` and is guarded; `triage_fix_slot` and `cleanup_slots` left the main checkout unchanged and are not guarded
- [x] Every test file that calls `sync_slot`, including the lifecycle runner tests, passes (V3) — 17 files, 300 tests passed at `f66575a9`; all 284 suites passed at `5e5ffc0f` (V5)
- [x] `ruff check`, `ruff format --check` and `mypy` pass (V4) — exit 0 at `5e5ffc0f`
- [x] `d3nexus:quality_check` and `scripts/verify.sh` pass (V5) — `quality_check --profile pr --base-ref main` PASS at `5e5ffc0f` and again at `92cd2ab0` (284 suites, 3 workers); `verify.sh` PASS, its suite step served from that run's cache
- [x] `_finalize_task_done()` refuses with `SLOT_NOT_A_WORKTREE` in a slot directory that is not its own worktree; its test asserts `main` did not move and the uncommitted edit is kept (V1, V2) — failed on unpatched code because `main` moved and the epic worktree was dirtied; passes at `92cd2ab0`
- [x] `triage_fix_slot()` refuses with `SLOT_NOT_A_WORKTREE` and records no `last_triage` for a slot directory that is not its own worktree (V1, V2) — failed on unpatched code with `ELIGIBLE_FOR_SHORT_CIRCUIT` recorded; passes at `92cd2ab0`; V2 now 9 passed
- [x] An independent review by a model of a different family than the author finds no open blocker — round 2 at `92cd2ab0` by `gemini-4-neon-xhigh`: PASS, 2 Minor findings deferred

## Independent Review

Author: Claude (Anthropic). Reviewer: `gemini-4-neon-xhigh` through `agy`, on `6af8fde6...f66575a9`. Codex was
skipped by the runner's quota gate (7-day quota at 2.0%). Verdict: changes required, position `concerns`.
Round 1 findings:

| # | Severity | Finding | Checked | Decision |
|---|----------|---------|---------|----------|
| 1 | Important | After a slot loses its `.git` file, the refusal's advice (delete the directory, run `init`) makes `init` fail with git exit 128: the deleted slot is still registered | Reproduced in a temporary repository; `git worktree prune` before `init` works | Fixed in `5e5ffc0f`: the message names the prune step and both tests follow it. `init` itself still raises `CalledProcessError` there; unchanged, outside the approved scope |
| 2 | Important | `lifecycle_runner.py` `_finalize_task_done()` runs `git add -A` and `git commit` with `cwd` set to the slot path, guarded only by `git rev-parse --is-inside-work-tree` | Confirmed by reading `lifecycle_runner.py` L3341-L3367; not reproduced by a test. The runner resets the slot through the guarded `sync_slot()` first, so this needs the slot to lose its worktree while the task runs | Fixed in `92cd2ab0` after Role 1.0 added scope item 4: reproduced by a test, then guarded when `exec_root` is not the runner root |
| 3 | Minor | `_is_own_worktree()` follows a slot path that is itself a symlink | Not checked by a test | Not changed: the helper predates this card, and refusing symlinked slot paths could reject a legitimate slot |
| 4 | Minor | On a plain slot directory `triage_fix_slot()` reports `ELIGIBLE_FOR_SHORT_CIRCUIT` with no changed files | Reproduced in a temporary repository. It does not write to the main checkout, and the short-circuit `finalize_slot` that would follow is now refused | Fixed in `92cd2ab0` after Role 1.0 added scope item 5 |

Round 2, same reviewer, on `6af8fde6...92cd2ab0`. Verdict: PASS, position `concerns`. It raised no objection to
the fixes for findings 1, 2 and 4.

| # | Severity | Finding | Checked | Decision |
|---|----------|---------|---------|----------|
| 5 | Minor | `sync_slot(status="review")` calls `capture_slot_tree_sha()` without the guard, so on a slot that lost its worktree it records the enclosing checkout's tree and HEAD as the Pass 1 baseline | Confirmed by reading `sync_slot`; the snapshot uses a temporary index, so nothing in the checkout changes | Deferred: not a write to the checkout and outside the approved scope; `triage_fix_slot`, `finalize_slot` and the runner's finalize now refuse such a slot |
| 6 | Minor | `lifecycle_runner.py` `_execute_single_task()` calls `capture_slot_tree_sha(exec_root)` on a Pass 1 retry without the guard and spends a Pass 2 dispatch before `_finalize_task_done()` refuses | Confirmed by reading `lifecycle_runner.py` near L3635 | Deferred, for the same reason |

## References & Rollback

- Rollback: revert the merge commit of `fix/slot_reset_outside_own_worktree` on `main`.
