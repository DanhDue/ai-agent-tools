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

## Round 2

- **Date**: 2026-12-24T12:15:42Z
- **SHA**: 9f70a0b6de3726c487dacfec2ff830031327ae2e
- **Base**: main
- **CLI**: claude
- **Profile**: default
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Family**: anthropic (same-family fallback)
- **Skipped**: codex/default: SKIPPED (quota: 5H=100.0%, 7D=0.0%, status=EXHAUSTED, resets=00:13:24 (5h 0m)); 17 agy pool profiles (13 disabled, 3 quota, 1 status)
- **Kind**: principal
- **Scope**: delta from round 1 (24b7304)
- **Position**: concerns
- **Strongest-Objection**: The Gate 5 check added for LCD-1 reads logs that mix stdout and stderr without a marker, so it cannot see a blank-stdout run that wrote anything to stderr, which is the failure LCD-1 is about.
- **Raw log**: `build/reviews/dispatch_truthfulness_principal_round2_9f70a0b.raw.log`

### Red-Team Top-3 Risks

1. LCD-1: the 793-log evidence and the new Gate 5 check both rest on logs that mix both streams, so a CLI that writes progress to stderr and leaves stdout blank on success would pass the check and later be reported as `no_output`.
2. A runner caller of `sync_slot` that the `real_home` contract does not name (`_sync_slot_idle`) keeps `real_home=None` and takes a second lock file for the same checkout.
3. LCD-3: the same process id within one second, or a change in the `ps -o lstart=` text, still decides whether a process is ended; it is now visible but cannot be prevented.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Minor | task_09_skill_texts_and_acceptance.md:Decisions Already Made (New contract, check before Gate 5) | the log file mixes stdout and stderr with no marker (`agy_dispatch.py:338-346`) and the dispatcher adds its own lines to it (`:604`, `:1312-1322`), so the "answer" of a log can hold only stderr text; a blank-stdout run then counts as answered, and where the logs live is not stated. Proposed: name the log locations the check reads; say that the remaining text is passed to `classify_answer` as `out` with `err=""`, so its `no_output` count is a lower bound; and have the Gate 5 result also give, by CLI, how many counted logs come from a CLI that writes to stderr on success, so Role 1.0 sees the blind spot at Gate 5. | fixed in 9b5fe058 |
| 2 | Minor | task_07_wave_start_and_end.md:Decisions Already Made (New contract `real_home`) | the runner calls `sync_slot` from two places, `_sync_slot_for_task` (`lifecycle_runner.py:4971-5001`) and `_sync_slot_idle` (`:4756-4791`), and both reset because `sync_slot` resets by default (`manage_worker_pool.py:1393`); the contract names only the first, so `_sync_slot_idle` can keep `real_home=None` and a second lock file. Proposed: name `_init_pool_slots`, `_sync_slot_for_task` and `_sync_slot_idle` as the runner callers that pass `real_home=self.config.real_home`, and add both helpers to the Target Files list. | fixed in 9b5fe058 |

Raw output:

```text
Position: concerns
Strongest-Objection: The Gate 5 check added for LCD-1 reads logs that mix stdout and stderr without a marker, so it cannot see a blank-stdout run that wrote anything to stderr, which is the failure LCD-1 is about.
Verdict: PASS
```
