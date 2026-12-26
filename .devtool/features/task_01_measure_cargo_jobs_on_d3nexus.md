---
id: "task_01_measure_cargo_jobs_on_d3nexus"
status: "backlog"
priority: "medium"
assignee: null
epic: "heavy_step_budget_followups"
dueDate: null
created: "2026-12-26T13:54:07+07:00"
modified: "2026-12-26T13:54:07+07:00"
completedAt: null
labels: ["quality_check", "performance", "measurement"]
order: "c01"
---

# Follow-up 01: Measure The Cargo Jobs And Parallel Gates On D3Nexus

Source: the heavy step budget of release 1.49.0 (merged as `af868dba`).

This is a backlog card, not a task contract. It has no Verification table yet. Line numbers are as of
`cc28f9a7`.

Role 1.0 approved the measurement on 2026-12-26 and postponed it the same day: it runs once, after the changes
in the other sessions are finished. Role 1.0 says when.

## Problem

`cargo_jobs()` in
[`_host_heavy_semaphore.py`](../../skills/quality_check/resources/scripts/_host_heavy_semaphore.py) (line 622)
gives a Cargo step that runs alone the budget minus 2, which is 12 jobs on the 14-core host. That number is an
estimate. It was never timed on a large Rust workspace. The step is still charged 6 cores, so a second step can
join it and the host is then over-committed. Nobody has timed whether two full gates side by side finish earlier
than one after the other.

## Start Conditions

- Role 1.0 has said that the other sessions are finished.
- At least 25 GB of disk are free. On 2026-12-26 it was 12 to 18 GB. Delete nothing to make room without a yes.
- No gate, `verify.sh` or Cargo build runs in any repository.

## Measurement

1. Create two temporary worktrees of D3Nexus at one commit, each with its own `target/`. Change nothing else in
   D3Nexus.
2. Time a cold build of `cargo clippy --workspace --all-targets` with 6, 10 and 12 jobs, three runs each, in
   alternating order. Use `scripts/host_tuning.py bench --values 6,10,12 --runs 3 --env CARGO_BUILD_JOBS`, delete
   `target/` before each run, and set `D3NEXUS_SCCACHE=0` and `CARGO_INCREMENTAL=0`. Otherwise later runs reuse
   the work of the first one. Record the lowest available memory of each run.
3. Time the gate of one worktree alone, then the gates of both worktrees at once. Record the wall time, the wait
   for host slots, and each failed step with its `beside=`, `load=` and `short=` fields.
4. Delete both worktrees.

## Decision

- Keep 12 jobs only if its median is clearly lower than that of 10 jobs and memory stayed above 8 GB. Otherwise
  lower the number in `cargo_jobs()`.
- If two gates at once take as long as two in a row, or fail steps that pass alone, raise the charge of a lone
  Cargo step to the jobs it really gets.
- Write the numbers into
  [`gate4-speed-guide.md`](../../skills/quality_check/references/gate4-speed-guide.md), section "How heavy steps
  share the host".

## Related

nexus sets `host_heavy_concurrency: 2` in its registry and so uses at most two of the four slots. Removing that
key needs a yes from Role 1.0. Decide it with the result of step 3.
