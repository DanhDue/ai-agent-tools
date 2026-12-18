# Cross-Model Review: dispatch_supervision_pool_and_full_auto_safety

## Round 1

- **Date**: 2026-12-18T09:29:52Z
- **SHA**: 5df55584c7470f1ebe14e16bb6aa7a9db3cace36
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Position**: concerns
- **Strongest-Objection**: Recovery paths can bypass failed-slot protection and discard observation journals before their audit commit.
- **Raw log**: `build/reviews/dispatch_supervision_pool_and_full_auto_safety_code_round1_5df5558.raw.log`

### Red-Team Top-3 Risks

1. Failed worker changes becoming eligible for automatic reset.
2. Observation recovery reporting success without durable audit evidence.
3. Supervision ignoring disk-check errors or missing active transcripts.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:4666-4671 | Heartbeat read exceptions return `None`, allowing callers to proceed to `init_slots` without establishing preservation safety. The exception probe reproduced this. Proposed: halt initialization on unreadable or invalid preservation state. | fixed in 107e471 |
| 2 | Important | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:4814-4833 | The batch returns after marking its first failed slot. A two-failure probe left slot 2 `working`; after slot 1 recovery, the preservation guard missed slot 2. Proposed: persist failed status for every failed result before returning. | fixed in 107e471 |
| 3 | Important | skills/dev-implementation/resources/scripts/manage_worker_pool.py:2874-2895 | Resume deduplicates against working-tree audit text, then deletes the journal without verifying a commit. A crash-after-append probe returned success with zero audit-commit calls and one journal deletion. Proposed: commit pending audit content before deleting its journal; test this crash boundary. | fixed in 107e471 |
| 4 | Important | scripts/agy_dispatch.py:489-494 | An enabled disk floor fails open on `disk_usage` errors: the probe returned `(True, 0.0)` for a 10 GiB floor. Proposed: abort with an explicit measurement error and perform supervised cleanup. | fixed in 880c333 |
| 5 | Important | scripts/agy_dispatch.py:762-795 | Transcript discovery truncates arbitrary directory order before identifying current activity. The probe missed an active conversation after 32 older entries; Claude has the equivalent 64-file cutoff. Quiet workers relying on transcript progress can therefore receive false idle kills. Proposed: track invocation-specific transcripts or select current activity before truncation, with regressions beyond both limits. | fixed in 880c333 |

Raw output:

```text
Position: concerns
Strongest-Objection: Recovery paths can bypass failed-slot protection and discard observation journals before their audit commit.
Verdict: CHANGES REQUIRED
```
