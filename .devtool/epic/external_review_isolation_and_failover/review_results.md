# Cross-Model Review: external_review_isolation_and_failover

## Round 1

- **Date**: 2026-12-17T11:05:48Z
- **SHA**: 596dd54e0bbdccc9f84956e8b8f07b1346ae65be
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Position**: concerns
- **Strongest-Objection**: A fixer from an older revision can mark a newer revision’s unaddressed findings fixed.
- **Raw log**: `build/reviews/external_review_isolation_and_failover_code_round1_596dd54.raw.log`

### Red-Team Top-3 Risks

1. Fix decisions crossing revision boundaries.
2. Mutable inputs contaminating pinned review evidence.
3. False local-review success and orphaned reviewer processes.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:5975 | Writers identify rounds only by number. After concurrent archival, an older fixer can stamp replacement Round 1 findings fixed; the probe reproduced this, and tests/test_erif_scope_and_revision_integration.py:995 expects that unsafe behavior. Proposed: capture revision identity and reviewed SHA before fixing, revalidate under the lock, and reject stale updates across all three writers. | fixed in 0cbc02c3 |
| 2 | Important | skills/dev-implementation/resources/scripts/run_external_review.py:2380 | Missing snapshot reports silently fall back to source-checkout artifacts without freshness or candidate binding. A probe forwarded an existing source XML after a successful command produced no report. Proposed: require freshly generated snapshot reports or explicitly verified SHA-bound cached evidence. | fixed in 0cbc02c3 |
| 3 | Important | skills/dev-implementation/resources/scripts/run_external_review.py:7295 | Diff queries retain mutable base references. Detached worktrees share refs, so concurrent advancement of main can turn main...candidate into an empty diff. Proposed: resolve base and commit-range endpoints alongside candidate capture and use immutable SHAs throughout prechecks and prompts. | fixed in 0cbc02c3 |
| 4 | Important | skills/dev-implementation/resources/scripts/run_external_review.py:6244 | Absolute --doc paths bypass snapshot_root and read the mutable source checkout. A probe embedded source content despite a nonexistent snapshot. Proposed: map repository-local absolute paths into the snapshot; explicitly snapshot external documents. | fixed in 0cbc02c3 |
| 5 | Important | skills/dev-implementation/resources/scripts/run_external_review.py:7982 | Local ad-hoc review ignores merged-verdict validation errors. Probes returned exit 0 for both finding-free CHANGES REQUIRED and scope-disclaiming PASS responses rejected by the common classifier. Proposed: apply the common classifier and return exit 2 for invalid responses. | fixed in 0cbc02c3 |
| 6 | Important | skills/dev-implementation/resources/scripts/run_external_review.py:2175 | KeyboardInterrupt clears the active-process holder without terminating the child; the signal guard handles only SIGTERM/SIGHUP. The same gap exists at line 4317. Proposed: terminate and reap children on exceptional unwinding before clearing ownership, releasing leases, or removing worktrees. | fixed in 0cbc02c3 |

Raw output:

```text
Position: concerns
Strongest-Objection: A fixer from an older revision can mark a newer revision’s unaddressed findings fixed.
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-17T15:30:05Z
- **SHA**: e1a513fb6a0e35dd8ed9bde3ba81fbbd78ec68bf
- **Base**: main
- **CLI**: claude
- **Profile**: default
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: anthropic
- **Position**: concerns
- **Strongest-Objection**: The documented `record-decision` CLI still identifies rounds only by number, so a stale fixer can stamp a newer revision's Critical finding as fixed, which the Round 1 fix closed only in the three `lifecycle_runner` writers.
- **Raw log**: `build/reviews/external_review_isolation_and_failover_code_round2_e1a513f.raw.log`

### Red-Team Top-3 Risks

1. Decisions crossing a `--new-revision` boundary through `record-decision` (reproduced: the new Round 1 Critical at `new.py:9` was stamped `fixed in abc1234`).
2. DB and Redis credentials leaking through the denylist redaction in the `[Pre-check env] effective:` stderr line, which agent transcripts forward to model providers.
3. The `lifecycle_runner` writers do not catch `ReviewTargetLockError`. After 30s of lock contention with a concurrent review, the runner crashes with uncommitted persona edits instead of recording a halt.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | skills/dev-implementation/resources/scripts/run_external_review.py:9042 | `record_decision_cmd`/`_record_decision_locked` find the target round only by `--round N` and never check the superseded-revision count or the round `- **SHA**:` under the lock; probe: after archival plus a fresh Round 1, `record-decision --round 1 --finding 1` stamped the new revision's Critical finding `fixed in abc1234` (exit 0). Proposed: add `--expected-round-sha` (and optional `--expected-revision`) and, under `review_target_lock`, reject with exit 2 on mismatch, reusing the logic of `lifecycle_runner._active_round_identity_matches`; update review-triage.md and critic-review.md to pass the round SHA. | fixed in 90fe5433 |
| 2 | Important | skills/dev-implementation/resources/scripts/run_external_review.py:2645 | `_format_effective_precheck_env` uses a denylist (URL/DSN/TOKEN/SECRET/KEY/PASS), so `DB_PWD`, `REDIS_AUTH` and `DB_CREDENTIALS` values print in clear to stderr (probe confirmed). Proposed: print values only for keys ending in `_PORT` or `_HOST` (or `PORT`/`HOST`) and render every other matched key as `<set>`. | fixed in 90fe5433 |
| 3 | Minor | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:3376 | `_apply_minor_fixes`, `_apply_aligned_fixes` (L3504) and `_record_review_decisions` (L6117) do not catch `ReviewTargetLockError`. Proposed: catch it, set `state.last_error`, call `save_state()` and return False. | fixed in 90fe5433 |
| 4 | Minor | skills/dev-implementation/resources/scripts/proof_workspace.py:178 | `reset_detached_worktree` runs `git reset --hard <sha>` while HEAD may be attached; if a rogue reviewer switched to an existing branch, that shared branch ref is moved to `sha`. Proposed: run `git checkout --detach --force <sha>` before `reset --hard`. | fixed in 90fe5433 |
| 5 | Minor | scripts/persona_config.py:156 | the bare `could not be refreshed` pattern can classify unrelated non-zero worker stderr as `model_unavailable`. Proposed: anchor it to OAuth/session context, e.g. `(?:oauth\|session\|token)[^\n]*could not be refreshed`. | fixed in 90fe5433 |
| 6 | Minor | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:189 | `_call_with_round_identity` inspects `fn.side_effect`, and `_call_run_gate`/`_call_collect_facts` use `inspect.signature`, both to accommodate test mocks in production code. Proposed: call the writers with explicit kwargs and update the mocks instead. | dismissed: intentional backward compatibility with Existing-Test Lock mocks in locked test suites |

Raw output:

```text
Position: concerns
Strongest-Objection: The documented `record-decision` CLI still identifies rounds only by number, so a stale fixer can stamp a newer revision's Critical finding as fixed, which the Round 1 fix closed only in the three `lifecycle_runner` writers.
Verdict: CHANGES REQUIRED
```
