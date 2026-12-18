# Cross-Model Review: quality_gate_cache_coverage_and_host_load

## Round 1

- **Date**: 2026-12-18T09:03:41Z
- **SHA**: 51667fbf129e1ed0059f02ad4184c226e85e4043
- **Base**: main
- **CLI**: claude
- **Profile**: default
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Family**: anthropic (same-family)
- **Position**: concerns
- **Strongest-Objection**: A presence-only `required_outputs` check accepts a stale build output left over from an older commit in the worktree, so a cache hit can still feed downstream capabilities an outdated binary; the HLD accepts this but nothing enforces freshness.
- **Raw log**: `build/reviews/quality_gate_cache_coverage_and_host_load_code_round1_51667fb.raw.log`
- **Post-Sweep-SHA**: c64889dc33bea56e484e590c7cf4e90194abbc1a

### Red-Team Top-3 Risks

1. A stale but non-empty `required_outputs` file or directory in a linked worktree passes the check, so a cache hit can still feed downstream capabilities an outdated binary.
2. In repos with both local `main` and `develop`, no `origin/HEAD` and no configured `base_ref`, every gate run without `--base-ref` now ends `BLOCKED` (`unresolved_base_ref`) even when no capability uses `{base_ref}`.
3. `host_tuning.py bench` exports `D3NEXUS_HEAVY_SLOT_HELD_DIR` to its children, so a benchmarked multi-provider gate skips its own heavy-slot and load-gate serialization and measures an unthrottled run.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Minor | skills/quality_check/resources/scripts/check_diff_coverage.py:1754 | the summary line still formats truncated percentages with `:.1f`, which rounds them back up; probe: 8999/10000 lines against `--min-coverage 90` prints `FAIL: coverage=90.0% (floor>=90.0%)`, the same identical-numbers symptom as #2077, only now on the headline line. Proposed: render `coverage=` and `diff=` (value and floor) with `:.2f`. | fixed in c64889dc |
| 2 | Minor | skills/web-quality-check/resources/scripts/validate_web_quality.py:1136 | `--no-cache` is parsed but never used, because `main()` only validates the manifest and never calls `run_capabilities`; the help text promises a cache bypass that does nothing. Proposed: remove the flag, or state in the help that the bypass applies only through `verify_polyglot_registry.py --no-cache`. | fixed in f8909b12 |
| 3 | Minor | skills/quality_check/resources/scripts/verify_polyglot_registry.py:61 (and validate_web_quality.py:50) | the local `_VALID_NOT_APPLICABLE_CODES` set (`platform_absent`, `feature_disabled`, `profile_excluded`) differs from `validate_quality_contract.VALID_NOT_APPLICABLE_CODES`: codes the contract would reject are passed through, and valid contract codes (`target_absent`, `profile_policy`, `capability_not_configured`, `platform_not_applicable`) are silently rewritten to `scope_unmodified`. Proposed: import `VALID_NOT_APPLICABLE_CODES` from `validate_quality_contract` in both runners. | fixed in 0fa8f792 |
| 4 | Minor | scripts/verify.sh:864 | the VLH suite path is split across two adjacent string literals so that VLH-HP-07's literal-count check still sees it once; this bends a load-bearing production file to get past the existing-test lock. Proposed: amend `tests/test_vlh_e2e_acceptance.py` with authorisation so the count covers only the `SUITES = [...]` block, and restore a plain literal in `TIMING_SENSITIVE_SUITES`. |  |
| 5 | Minor | skills/quality_check/resources/scripts/_host_heavy_semaphore.py:923 | no production code calls `preflight_low_swap_disk`, so `D3NEXUS_LOW_SWAP_DISK_PREFLIGHT_GB` has no effect in either runner, despite the HLD's optional fast-block before heavy capabilities. Proposed: call it before heavy capabilities in `_run_capability_subprocess` and in `validate_web_quality.run_capabilities` (returning `BLOCKED` `host_low_swap_disk`), or drop the env-var contract from the HLD and docs. |  |

Raw output:

```text
Position: concerns
Strongest-Objection: A presence-only `required_outputs` check accepts a stale build output left over from an older commit in the worktree, so a cache hit can still feed downstream capabilities an outdated binary; the HLD accepts this but nothing enforces freshness.
Verdict: PASS
```
