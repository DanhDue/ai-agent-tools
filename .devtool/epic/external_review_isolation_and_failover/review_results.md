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
