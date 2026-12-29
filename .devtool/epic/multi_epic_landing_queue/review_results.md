# Cross-Model Review: multi_epic_landing_queue

## Round 1

- **Date**: 2026-12-29T14:34:45Z
- **SHA**: f3b3dabc15bf0350b2434307a6e10454f81ff3c4
- **Base**: main
- **CLI**: claude
- **Profile**: default
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: anthropic
- **Sandbox**: sandbox-exec; open: login keychain
- **Secrets**: 0 removed by name; not searched: .mypy_cache, .pytest_cache, .ruff_cache, files and output of the checks
- **Position**: concerns
- **Strongest-Objection**: When `/bin/ps` is unavailable, `evaluate_lazy_ttls` takes an empty process start time to mean the owner is dead, so any queue command releases a live owner's turn and another epic can claim it.
- **Raw log**: `build/reviews/multi_epic_landing_queue_code_round1_f3b3dab.raw.log`

### Red-Team Top-3 Risks

1. In sandboxed sessions, turns claimed with `--owner-pid` are released straight away (confirmed with a probe), breaking the one-turn-per-base guarantee.
2. `PARKED_READY` epics can be passed by queued epics, because `claim` ignores the parked list unless the parked epic claims by name first.
3. A `LANDING` turn whose merge hooks run longer than 10 minutes can be parked mid-merge, after which the lease release returns silently and the landed epic stays parked with no `LANDED` record.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | scripts/landing_queue.py:881-889 | `pid_dead = not live_started` treats an unreadable `ps` start time ("") as a dead owner, and `claim` stores `owner_started: ""` without warning. Proposed: count the owner as dead only when `os.kill(pid, 0)` raises `ProcessLookupError`, or when both recorded and live start times are non-empty and differ; treat an empty live start time as unknown (keep the lease) and add a regression test that mocks `process_start_time` to return "". | fixed in 90a8b335 |
| 2 | Important | scripts/landing_queue.py:1862-1925 (`_cmd_claim`) / scripts/landing_queue.py:1043 (`_default_queue_order`) | `PARKED_READY` entries with `resume_priority: true` are left out of claim ordering, so queued epics can take the turn ahead of them, against spec line 189 and MLQ-ST-01. Proposed: put dependency-eligible `resume_priority` parked entries ahead of queued entries (behind starving epics with `pass_over_count >= 2`) in both the plain and explicit-epic claim paths, and add a negative assertion to `test_mlq_st_01` that `claim --epic epic-3` and a plain `claim` exit 2 while epic-1 is parked. | fixed in 90a8b335 |
| 3 | Minor | skills/finishing-a-development-branch/resources/scripts/integrate_branch.py:1376-1395 | nothing refreshes the `LANDING` heartbeat while `git merge` hooks run, so the 10-minute limit can park a turn mid-merge and `_release_landing_lease` then returns silently on the token mismatch. Proposed: refresh `heartbeat_at` right before the merge, and when the token doesn't match after a successful merge, run `apply_landed_side_effects` by epic slug and print a warning. | fixed in 90a8b335 |
| 4 | Minor | skills/quality_check/resources/scripts/verify_polyglot_registry.py:1438-1485 (`_is_branch_or_named_ref`) | tags count as `base_mode: "branch"`, so a receipt checked against a fixed tag can be marked `landing_certified`. Proposed: count only `HEAD`, `refs/heads/*` and `refs/remotes/*` as branch mode. | fixed in 90a8b335 |
| 5 | Minor | scripts/landing_queue.py:2344-2395 (`_cmd_install_hook`) | the hooks are written to `<git-common-dir>/hooks` even when `core.hooksPath` is set, so they never run and nothing says so. Proposed: install into `core.hooksPath` when it is set, or refuse with a clear message. | fixed in 90a8b335 |
| 6 | Minor | skills/impact-analysis/resources/scripts/check_code_impact.py:666-670,694-697,856-861 | formatter-only rewrites of unrelated lines go against the surgical-change rule. Proposed: revert those edits. | dismissed: required by ruff format --check in agent-tools-python:format |

Raw output:

```text
Position: concerns
Strongest-Objection: When `/bin/ps` is unavailable, `evaluate_lazy_ttls` takes an empty process start time to mean the owner is dead, so any queue command releases a live owner's turn and another epic can claim it.
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-29T14:45:28Z
- **SHA**: 5136a32a490c67040b7d27ac0a3465b8f0358050
- **Base**: main
- **CLI**: claude
- **Profile**: default
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Family**: anthropic
- **Sandbox**: sandbox-exec; open: login keychain
- **Secrets**: 0 removed by name; not searched: .mypy_cache, .pytest_cache, .ruff_cache, files and output of the checks
- **Scope**: delta from round 1 (f3b3dab)
- **Position**: concerns
- **Strongest-Objection**: The new token-mismatch success branch in `_release_landing_lease` can record LANDED side effects a second time after a concurrent LANDING-TTL ancestry check already recorded them, double-incrementing `pass_over_count`.
- **Raw log**: `build/reviews/multi_epic_landing_queue_code_round2_5136a32.raw.log`
- **Post-Sweep-SHA**: b8863cec

### Red-Team Top-3 Risks

1. Parked epics with `resume_priority`, including ones auto-parked after their owner crashed, now block every later-arriving queued epic until someone runs `claim --epic` or `remove`; there is no parked TTL.
2. Mid-merge TTL expiry can double-apply `apply_landed_side_effects`, pushing a waiting epic into starvation priority after a single landing.
3. The block message tells other agents to "resume it with --epic <parked>", inviting a foreign orchestrator to claim another epic's turn.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Minor | skills/finishing-a-development-branch/resources/scripts/integrate_branch.py:1235-1252 | on token mismatch after a successful merge, `apply_landed_side_effects` runs even when a concurrent `evaluate_lazy_ttls` LANDING-TTL path already recorded LANDED for the epic (merged by ancestry), so `pass_over_count` is incremented twice and a duplicate LANDED history event is written (a probe gives pass_over_count 2 and events ['LANDED','LANDED']). Proposed: apply side effects only when the epic slug still appears in active_turn, queue, or parked, or when no LANDED history event for it exists since the lease's `since`; otherwise only print the warning. | fixed in b8863cec |

Raw output:

```text
Position: concerns
Strongest-Objection: The new token-mismatch success branch in `_release_landing_lease` can record LANDED side effects a second time after a concurrent LANDING-TTL ancestry check already recorded them, double-incrementing `pass_over_count`.
Verdict: PASS
```
