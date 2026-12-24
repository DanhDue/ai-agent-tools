# Principal Review: dispatch_truthfulness

## Round 1

- **Date**: 2026-12-24T12:10:04Z
- **SHA**: 24b7304bfd0788c98ffe312f135c44f9d56e4676
- **Base**: main
- **CLI**: claude
- **Profile**: default
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: anthropic (same-family fallback)
- **Skipped**: codex/default: SKIPPED (quota: 5H=100.0%, 7D=0.0%, status=EXHAUSTED, resets=23:57:23 (5h 0m)); 17 agy pool profiles (13 disabled, 3 quota, 1 status)
- **Kind**: principal
- **Position**: concerns
- **Strongest-Objection**: The only check of LCD-1 against real dispatch logs runs after landing and belongs to no gated task, so a false `no_output` would first show up in a release.
- **Raw log**: `build/reviews/dispatch_truthfulness_principal_round1_24b7304.raw.log`

### Red-Team Top-3 Risks

1. A CLI release that answers a successful run with a blank stdout would turn finished slots into `no_output`, and no check before Gate 5 would notice.
2. A worker record whose start time no longer matches is dropped silently, so an orphan that is not recognised keeps writing beside the next worker.
3. Only the wording of the briefs guards `--reuse-receipt-since`: any verifier that finds the option can reuse a PASS recorded for the same commit and code tree.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | dispatch_truthfulness.md:Rollout Strategy and Mitigation step 3 and 2026-12-24-dispatch-truthfulness-design.md:Testing ("Unit 1 is checked once against the logs of this host") | the spec requires this check, but only a step after landing does it and no gated task owns it, so LCD-1's "If wrong" has no stop condition before Gate 5. Proposed: add a `(Gate 5)` Definition of Done item to task_09 that runs `_dispatch_answer.classify_answer` over the host's dispatch logs, read-only and by count only, and expects zero logs with a non-blank answer reported as `no_output`; in LCD-1 add "If the count is above 0: stop at Gate 5 and revert the blank-answer rule of task_01". | fixed in 065cfe28 |
| 2 | Minor | task_09_skill_texts_and_acceptance.md:Decisions Already Made (Source `resume_context.py:4065`, `:4075`) | the write `dispatch` lines of the implement and cross-review prompts pass only `--epic`, so `plan_scope` returns `no task file and no --allowed` and every dispatch copied from these prompts reports `scope: not_checked`. Proposed: beside `--require-json`, add `--task <task_id> --slot <n>` to the implement-mode `dispatch` command and `--allowed <glob>` to the `review-fixer` command. | fixed in 065cfe28 |
| 3 | Minor | task_04_worker_records_and_orphans.md:Decisions Already Made (`end_orphans`) | a record whose start time differs is removed without output, so the second failure mode of LCD-3 cannot be seen. Proposed: write `warning: dropped worker record <pid>: start time changed` to stderr when the process is alive with another start time, and assert that line in DTF-EC-04. | fixed in 065cfe28 |
| 4 | Minor | task_07_wave_start_and_end.md:Decisions Already Made (`sweep_slot_orphans`, `sync_slot`) | these call `checkout_guard(..., real_home=None)`, while `ModelDispatcher.dispatch` passes `self.real_home` and `cmd_dispatch` passes its own `real_home`. A runner given an explicit `real_home` that differs from the one derived from `HOME` would use two lock files and two worker folders for one checkout. Proposed: add a `real_home` keyword to both functions and pass the runner's `config.real_home` from `_init_pool_slots` and `_sync_slot_for_task`. | fixed in 065cfe28 |
| 5 | Minor | task_08_resume_note_and_receipt_reuse.md:New contract (`receipt_reuse_failure`) | the receipt stores `timestamp` as epoch seconds (`verify_polyglot_registry.py:4144`), but the contract compares it with a datetime. Proposed: state the comparison as `float(receipt["timestamp"]) < since.timestamp()`, and say that a non-numeric `timestamp` gives `receipt_older_than_requested`. | fixed in 065cfe28 |
| 6 | Minor | task_07_wave_start_and_end.md:New contract (`check_wave_disk`) | below `D3NEXUS_DISK_WARN_GB` (15 GiB by default, `_worktree_storage.py:74`) `check_disk_budget` also returns WARN, so the "one warning" of DTF-FR-07 depends on a merge rule that is not written down. Proposed: state that a WARN from the estimate replaces the floor's WARN message, and that `could not be measured` is appended to the floor's message, so exactly one line is printed. | fixed in 065cfe28 |
| 7 | Minor | task_01_answers_and_empty_replies.md:Decisions Already Made (Source `lifecycle_runner.py:3111-3118`) | replacing `agy_plan_guard` with the shared rule drops the runner's own sentence "Inspect ONLY the attached REVIEW DELTA, `.devtool/epic/*/evidence/<task_id>.json`". Proposed: keep that sentence after `AGY_READ_ONLY_RULE` in the reviewer prompt. | fixed in 065cfe28 |

Raw output:

```text
Position: concerns
Strongest-Objection: The only check of LCD-1 against real dispatch logs runs after landing and belongs to no gated task, so a false `no_output` would first show up in a release.
Verdict: CHANGES REQUIRED
```
