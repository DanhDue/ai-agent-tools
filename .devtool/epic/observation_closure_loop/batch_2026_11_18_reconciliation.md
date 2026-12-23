# Staged Batch 2026-11-18: Reconciliation Against Live Code

Epic: [observation_closure_loop.md](observation_closure_loop.md) (Spec Errata `[SE-01]`, Rollout Strategy step 2).

## Table of Contents

- [Summary](#summary)
- [Method](#method)
- [Per-Change Verdicts](#per-change-verdicts)
- [What Is Missing for Each Not Live Row](#what-is-missing-for-each-not-live-row)
- [Partial Gaps in Rows Not Counted as Not Live](#partial-gaps-in-rows-not-counted-as-not-live)
- [Follow-up Observations](#follow-up-observations)
- [Not Verified](#not-verified)

## Summary

The batch `skill-observations/skill-updates/2026-11-18/` was staged on 2026-11-18 and never installed. Its manifest `skill-observations/skill-updates/PENDING.md` lists 17 per-change lines for six skills. Each line was compared with the code on `main` at `e88c7cd1` (2026-12-23).

| Verdict | Meaning | Rows | Count |
| :--- | :--- | :--- | :--- |
| `live` | The named behaviour exists in the live code, possibly under another name. | 2, 6, 9 | 3 |
| `superseded` | The live code meets the same need another way. | 3, 4, 10, 16, 17 | 5 |
| `not live` | No live code or skill text meets the need. | 1, 5, 7, 8, 11, 12, 13, 14, 15 | 9 |

The batch must not be installed: its copies of eight scripts are five weeks older than the live ones, and installing them would undo later work. The script `apply_staged_updates.sh` in the batch folder was not run.

## Method

- A read-only agent checked every line by reading live code and running `grep`. Nothing was executed, edited or installed.
- The design model then checked nine rows (1, 2, 3, 6, 7, 9, 10, 13, 16) against the cited lines; all nine matched.
- A line that names a script and a skill section gets one row. The verdict follows the code part; a missing documentation part is listed under [Partial Gaps](#partial-gaps-in-rows-not-counted-as-not-live).
- A documentation-only line is `live` when the named file states it, `superseded` when another live skill, CLI help text or code path covers the need, and `not live` otherwise.
- Staged copies were read only to understand what a line meant. No verdict rests on a staged file.
- Observation ids `#27` to `#33` are the ids of the archived entries the batch claimed to action.

## Per-Change Verdicts

Paths are relative to the repository root.

| Row | Skill | Obs | Change | Verdict | Evidence |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | `dev-implementation` | #27 | Rule "Greenfield RED Import Placement" in `references/worker-execution-rules.md`. | `not live` | No match for `greenfield`, `ImportError` or `inside the test` in that file. The RED validator is unchanged: `skills/dev-implementation/resources/scripts/run_task_checks.py:225`. |
| 2 | `dev-implementation` | #28 | `package_epic.py` rewrites a queued Status to a dated `Packaged` value and re-checks readiness. | `live` | `package_epic.py:474` (`update_epic_status_to_packaged`), `:490`, `:532` (`_verify_packaged_hld_status`), called at `:1140`. The text is lower-case `queued`, and the post-write check runs R7 only. |
| 3 | `dev-implementation` | #29 | Readiness check `check_contract_sync_allowance` (`R6b`). | `superseded` | Neither name exists. `check_epic_readiness.py:400` (`_check_contract_map_coverage`), called under R1, fails when `Allowed files` hit a mapped contract domain without the ack carrier. |
| 4 | `dev-implementation` | #30 | `SKILL.md` Phase 4 Step 5 documents automatic `base_ref` detection. | `superseded` | Documented in the owning skill, `skills/quality_check/SKILL.md:41`, and in the CLI help of `verify_polyglot_registry.py`. Phase 4 passes `--base-ref` explicitly. |
| 5 | `dev-implementation` | #31 | Rule "Dynamic Contract Snapshot Assertions" in `references/worker-execution-rules.md`. | `not live` | The file has no rule on `sha256` literals. Only the detector of row 9 exists, and it runs at `ack` time. |
| 6 | `dev-implementation` | #32 | `manage_worker_pool.py` discards transient `.devtool/` mirrors before a slot merge. | `live` | `manage_worker_pool.py:1712` (`_reconcile_main_wt_devtool_mirrors`), called inside `merge_slot` before the fast-forward merge. |
| 7 | `sync-shared-contracts` | #29 | `cmd_diff_check` accepts the proof `pre_acknowledged_live_snapshot`. | `not live` | The string does not exist. Coverage still needs a changed entry: `sync_contracts.py:3070`. |
| 8 | `sync-shared-contracts` | #30 | `cmd_diff_check` probes `develop` and `main` when the configured `base_ref` is absent. | `not live` | `sync_contracts.py:2542-2555` goes from the configured ref straight to `git merge-base` and reports `BLOCKED` on failure. |
| 9 | `sync-shared-contracts` | #31 | `cmd_ack` warns when a replaced `snapshot_id` is pinned in tests. | `live` | `sync_contracts.py:2266` and `:2275` (`WATERMARK_PINNING_TESTS_DETECTED`). The live code also has `--fail-on-pinned-tests`. |
| 10 | `quality_check` | #30 | `verify_polyglot_registry.py` detects `base_ref` instead of using `"main"`. | `superseded` | `verify_polyglot_registry.py:1315` (`resolve_default_base_ref`) uses another priority chain and fails closed with `unresolved_base_ref`. |
| 11 | `principal-review` | #28 | `SKILL.md` step 4 documents the dated `Packaged` Status and the post-packaging check. | `not live` | `skills/principal-review/SKILL.md:95` names the command only. The code behaviour is live (row 2). |
| 12 | `principal-review` | #29 | `SKILL.md` step 3 forbids `sync_contracts.py ack` commits on the base branch. | `not live` | The file does not mention `sync_contracts`, and `cmd_ack` has no branch guard. |
| 13 | `dev-lifecycle` | #28 | "End-of-Review Packaging" matches the Status that `package_epic.py` writes. | `not live` | `skills/dev-lifecycle/SKILL.md:96` still has the manual `sync_task_status.py epic <epic_dir> Packaged` step, and `:100` the older note text. |
| 14 | `dev-lifecycle` | #31 | "Stage 3" forbids hardcoded `sha256:` snapshot strings in tests. | `not live` | No match for `sha256`, `snapshot` or `hardcod` in `skills/dev-lifecycle/SKILL.md`. |
| 15 | `save-context` | #27 | Worker briefs carry the exact `run-checks` and `check-bdd` command lines and the greenfield import rule. | `not live` | No match for `d3nexus run-checks` or `d3nexus check-bdd` in `scripts/resume_context.py`. The implementer contract names phases only (`:3690`). |
| 16 | `save-context` | #33 | `resume_context.py` mirrors both ledgers into the epic worktree. | `superseded` | The live code writes the ledgers in the linked worktree directly: `scripts/resume_context.py:1796-1814` and `:1979-2007`. |
| 17 | `finishing-a-development-branch` | #33 | "Pre-Finish Hook" copies both ledgers into the worktree. | `superseded` | Row 16 removes the need. Rows left in the primary checkout are caught at land time: `integrate_branch.py:921-929` (`_uncommitted_ledger_collisions`). |

## What Is Missing for Each Not Live Row

- **Row 1**: no rule tells a `task-implementer` to import a module that does not exist yet inside the test function, so that the RED run fails on the test and not on collection.
- **Row 5**: no rule forbids static `sha256:` contract snapshot literals in tests or tells a worker to derive the value from `.agents/contract_sync.json`.
- **Row 7**: a satellite branch whose merge base already acknowledged the exact live snapshot reports `uncovered` unless it adds a new acknowledgement or waiver.
- **Row 8**: `cmd_diff_check` reports `BLOCKED` when the configured `base_ref` does not exist locally.
- **Row 11**: the `principal-review` skill does not say that `package_epic.py` rewrites a queued Status and rolls back when the R7 check fails.
- **Row 12**: no skill text and no guard in `cmd_ack` stops an acknowledgement commit on the base branch at Stage 2. A fix should name the R1 contract-map check, because `R6b` does not exist.
- **Row 13**: "End-of-Review Packaging" describes a manual Status step that `package_epic.py` now performs.
- **Row 14**: the Stage 3 section has no rule on hardcoded snapshot strings.
- **Row 15**: the `task-implementer` and `task-reviewer` briefs carry no exact command lines for the RED, verify and status steps, and no greenfield import rule.

## Partial Gaps in Rows Not Counted as Not Live

- **Row 3**: the note "include `.agents/contract_sync.json` in the final task's `Allowed files`" exists only in `skills/sync-shared-contracts/SKILL.md:77`, not in `dev-implementation` Phase 4.
- **Row 6**: `skills/dev-implementation/SKILL.md:121` does not tell the Orchestrator to commit the "In Progress" Status before `manage_worker_pool.py init`.
- **Row 9**: `skills/sync-shared-contracts/SKILL.md` documents neither the `WATERMARK_PINNING_TESTS_DETECTED` warning nor `--fail-on-pinned-tests`.
- **Row 16**: `skills/save-context/SKILL.md` section 6 does not say that `--gate`, run from a linked worktree, writes the gate ledger inside that worktree.

## Follow-up Observations

Several `not live` rows are the same need stated for two skills. After Gate 5, Role 2.1 creates one observation for each group below with `d3nexus obs-new --slug <slug>`; each cites the archived id and the rows of this report. This epic implements none of them.

| Group | Rows | Archived id | Need |
| :--- | :--- | :--- | :--- |
| G1 | 1, 15 | #27 | Greenfield RED import rule and exact check commands in the worker rules and in the worker briefs. |
| G2 | 5, 14 | #31 | Rule against hardcoded contract snapshot literals in tests; document the detector of row 9. |
| G3 | 7, 12 | #29 | Diff check accepts a snapshot already acknowledged at the merge base; no acknowledgement commit on the base branch. |
| G4 | 8 | #30 | Diff check probes the trunk refs when the configured `base_ref` is absent locally. |
| G5 | 11, 13 | #28 | Skill text of `principal-review` and `dev-lifecycle` matches the Status that `package_epic.py` writes. |
| G6 | 3, 6, 16 (partial gaps) | #29, #32, #33 | Three documentation gaps listed in the previous section. |

## Not Verified

- No test or script was run. Every verdict comes from reading code.
- Reference documents the manifest does not name were not opened. A prose rule for rows 1, 5, 12 or 14 could exist in one of them.
- Two side effects were inferred from code and not reproduced: the first slot merge would restore an uncommitted "In Progress" Status (row 6), and following `skills/dev-lifecycle/SKILL.md:96` after `package_epic.py` would replace the dated Status with plain `Packaged` (row 13).
- The installed plugin copies and the `.skill` package files of the batch folder were not examined.
