# Release Notes: d3nexus v1.41.0

**Release Date:** December 4, 2026  
**Version:** `1.41.0`  
**Git Tag:** `v1.41.0`, `d3nexus--v1.41.0`

---

## Executive Summary

`v1.41.0` delivers **External Review Provider and Profile Exhaustion** (`review_provider_profile_exhaustion`, merge `23ef0d16`) across Principal Review, Cross-Model Review, the Antigravity profile pool, and the autonomous lifecycle runner. External reviews now walk candidates as two nested loops — outer over configured review providers, inner over each provider's eligible profiles — selecting `agy` pool profiles with the highest remaining headroom in the model's exact quota bucket (`argonWeekly`, `gemini5h`, or `claude5h`), isolating third-party `claude5h` cooldowns from Gemini/Argon callers, recording review rounds only when a valid verdict is produced, and exiting with distinct code `3` (`EXIT_CANDIDATES_EXHAUSTED`) when every `(provider, profile)` pair is spent.

---

## Pool Bucket Matching, Headroom Ranking & `claude5h` Cooldown Isolation

- **Per-model entitlement and bucket mapping (`scripts/agy_profile_pool.py`)**:
  - `agy_quota_pool_for_model()` routes third-party Claude/GPT models on `agy` to `claude5h`, Argon / `orchestrator`+`g1-pro` models to `argonWeekly`, and Hydrogen/Carbon/Neon models to `gemini5h`.
  - `agy_profile_offers_model()` skips profiles lacking Argon or third-party entitlement (`hasArgon == False`, `unavailable == True`, or absent from `availableModels`) without marking the profile exhausted.
  - Null-safe `_safe_window_info()` and `evaluate_agy_quota()` handle absent weekly windows and `{"fraction": None}` payloads without raising `TypeError`.
- **Headroom-first review leasing (`selection_strategy="max_headroom"`)**:
  - Eligible `agy` pool candidates are ranked by `(-target_bucket_fraction, pool_order_index)` to minimize mid-review `429` failures on long runs, while persona subagent `dispatch` retains default `"pool_order"` EDF ordering.
- **Bucket-isolated `claude5h` cooldown (`bucket_exhausted["claude5h"]`)**:
  - Runtime or preflight third-party quota exhaustion on `claude5h` stores cooldown state under `bucket_exhausted["claude5h"]` and invalidates cached `claude5h` fractions inside the 120s cache TTL without setting account-wide `exhausted_until` or blocking `gemini5h` / `argonWeekly` dispatches.

---

## Nested `(provider, profile)` Review Coordinator & Grounded Classification

- **Unified candidate walk (`skills/dev-implementation/resources/scripts/run_external_review.py`)**:
  - Runs mechanical pre-checks once, rejects incompatible `--auto-quota --model` and `--auto-quota --cli` flags upfront (exit `2`), resolves catalogue model aliases on `--cli <provider> --model <alias>`, and walks every eligible `(provider, profile)` pair across epic code, epic principal, `--doc` principal, and ad-hoc diff reviews.
  - Launches non-host leased `agy` profiles via `zsh -ic 'ag_run "$0" cli "$@"'` (`--sandbox --mode plan`) with `REAL_HOME` in child `env`, daemon lease heartbeats, `SIGTERM` process-group forwarding, and guaranteed `finally:` lease release.
  - Adds every runtime `profile_unusable` profile to `exclude_profiles` for the active run so `acquire()` never re-selects a failed profile.
- **Prose-safe 5-step failure classification (`classify_review_attempt()`)**:
  - Evaluates `tree_modified` -> `timeout` -> valid `verdict` -> `unparseable_verdict` before inspecting CLI error patterns, and checks `stdout` only on short (`<= 8` non-empty lines, `<= 1024` bytes) non-zero outputs with no verdict or findings — ensuring valid reviews quoting `"429"` or `"RESOURCE_EXHAUSTED"` never rotate providers.
- **Verdict-only persistence & distinct exit `3`**:
  - Writes rounds into `principal_review.md` / `review_results.md` only on valid `PASS` or `CHANGES REQUIRED` verdicts (recording `- **CLI**:` and `- **Profile**:`), isolates failed attempt logs under `build/reviews/`, numbers delta rounds from `len(completed) + 1`, and exits `3` with a per-pair diagnostic ledger when all pairs are spent.
- **Lifecycle runner & skill alignment (`lifecycle_runner.py`, `skills/*`)**:
  - Both `step_principal_review()` and `step_cross_model_review()` check `run_external_review.py` exit codes before running `triage`, halting cleanly with `REVIEW_PROVIDERS_EXHAUSTED` (exit `3`) or `REVIEW_EXECUTION_FAILED` (exit `2`).

---

## Verifications & Quality Gates Passed

- `bash scripts/verify.sh`: **179 test suites PASS** (`PASS — safe to publish`), including Section 41 (`tests/test_rpe_pool_headroom_and_buckets.py`, `tests/test_rpe_review_exhaustion.py`, `tests/test_rpe_lifecycle_and_docs.py` — 54 hermetic tests).
- `@quality_check` (`--profile epic`): **GATE_VERDICT: PASS** (`architecture`, `format`, `lint`, `test`, `type_check` all `GATE_PASS`).
