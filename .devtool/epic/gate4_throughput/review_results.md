# Cross-Model Review: gate4_throughput

## Round 1

- **Date**: 2026-12-01T13:03:19Z
- **SHA**: b4e01dd9ea0888dd3132a19f259271332c107b13
- **Base**: main
- **CLI**: codex
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Raw log**: `build/reviews/gate4_throughput_code_round1_b4e01dd.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | skills/quality_check/resources/scripts/_capability_cache.py:318 | Failed updates overwrite artifacts before replacing the PASS record. Fault probing restored mixed new/old artifacts under the old key. Proposed: stage an immutable artifact generation and publish its record atomically. | fixed in f4e0516d |
| 2 | Important | skills/quality_check/resources/scripts/_capability_cache.py:215 | Lookup ignores the record’s artifact list. Expanding the declaration can restore leftover artifacts from an older run while reporting a current cache hit. Proposed: validate the declaration against the record and bind copies to that record’s generation. | fixed in f4e0516d |
| 3 | Important | skills/web-quality-check/resources/scripts/validate_web_quality.py:645; skills/quality_check/resources/scripts/verify_polyglot_registry.py:2092 | Storage recomputes key inputs after execution. A production-loop probe executed with version `v1`, stored PASS under `v2`, then skipped execution for untested `v2`. Proposed: capture the complete key before execution and refuse storage if it changes. | fixed in 75051fa4 |
| 4 | Important | skills/quality_check/resources/scripts/_capability_cache.py:221 | Content-only copying loses executable permissions during storage and restoration, breaking executable artifacts restored into fresh worktrees. Proposed: preserve permission bits in both directions while refreshing restored mtimes. | fixed in f4e0516d |
| 5 | Important | skills/quality_check/resources/scripts/verify_polyglot_registry.py:2219; skills/dev-implementation/resources/scripts/run_external_review.py:1854 | Invalid UTF-8 receipts raise uncaught UnicodeDecodeError, crashing pre-review receipt handling. Confirmed with production-helper probes. Proposed: catch UnicodeError and cover undecodable receipts. | fixed in 43aad2a8 |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-01T14:18:29Z
- **SHA**: fa5b5172185151bfa97fa7333bafd2d0aff95b6d
- **Base**: main
- **CLI**: agy
- **Model**: gemini-4-carbon-medium
- **Thinking**: medium
- **Status**: completed
- **Verdict**: PASS
- **Scope**: delta from round 1 (b4e01dd)
- **Raw log**: `build/reviews/gate4_throughput_code_round2_fa5b517.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|

Raw output:

```text
Verdict: PASS
```
