# Cross-Model Review: reviewer_isolation

## Round 1

- **Date**: 2026-12-25T23:27:20Z
- **SHA**: a9cc0aed866e362d421c239a18ab0f6badb7f8d9
- **Base**: main
- **CLI**: kiro
- **Profile**: default
- **Model**: gpt-5.6-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Sandbox**: sandbox-exec
- **Secrets**: 0 removed by name; not searched: .mypy_cache, .pytest_cache, .ruff_cache, files and output of the checks
- **Position**: concerns
- **Strongest-Objection**: Claude can start with a stored login that expires during the review when the initial renewal fails.
- **Raw log**: `build/reviews/reviewer_isolation_code_round1_a9cc0ae.raw.log`

### Red-Team Top-3 Risks

1. The login preflight conflates absent credentials with expired or unrenewable credentials.
2. Negative proof has not run.
3. Real-account sandbox checks M-1 through M-5 remain unevidenced.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | scripts/agy_quota.py:4265-4277 | `claude_login_outlasts` returns true for expired or near-expiry stored credentials when the first renewal yields no token. Proposed: track whether credentials exist separately from token retrieval, return true only for genuinely absent credentials, and add failed-renewal tests below the default 60-second validity threshold. | fixed in 0dd7c549 |

Raw output:

```text
Position: concerns
Strongest-Objection: Claude can start with a stored login that expires during the review when the initial renewal fails.
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-25T23:39:21Z
- **SHA**: de36b1cd8bc65e3714a925d371fb35e2839d76da
- **Base**: main
- **CLI**: kiro
- **Profile**: default
- **Model**: gpt-5.6-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Sandbox**: sandbox-exec
- **Secrets**: 0 removed by name; not searched: .mypy_cache, .pytest_cache, .ruff_cache, files and output of the checks
- **Scope**: delta from round 1 (a9cc0ae)
- **Position**: concerns
- **Strongest-Objection**: A transient failure during the second keychain read still lets an expired, unrenewable Claude login pass preflight.
- **Raw log**: `build/reviews/reviewer_isolation_code_round2_de36b1c.raw.log`

### Red-Team Top-3 Risks

1. Claude may start and fail mid-review despite RVI-EC-09 requiring the readiness check to return false.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | scripts/agy_quota.py:4280-4304 | The original defect remains when `get_claude_oauth_token` reads an expired stored login and renewal fails, but `_claude_login_stored` cannot repeat the keychain read: the exception is treated as absence, so `claude_login_outlasts` returns true. Proposed: preserve credential-presence from the same scan that attempts renewal, or use a tri-state presence result that treats unreadable credentials as a failed check; add a regression case where renewal and the subsequent keychain read both fail. | fixed in 99bbb866 |

Raw output:

```text
Position: concerns
Strongest-Objection: A transient failure during the second keychain read still lets an expired, unrenewable Claude login pass preflight.
Verdict: CHANGES REQUIRED
```

## Round 3

- **Date**: 2026-12-26T00:16:35Z
- **SHA**: 8f789728ae70ba5270dfc1cd282c057509f00939
- **Base**: main
- **CLI**: kiro
- **Profile**: default
- **Model**: gpt-5.6-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Family**: openai
- **Sandbox**: sandbox-exec
- **Secrets**: 0 removed by name; not searched: .mypy_cache, .pytest_cache, .ruff_cache, files and output of the checks
- **Scope**: convergence from round 2 (de36b1c)
- **Position**: approve
- **Strongest-Objection**: none
- **Raw log**: `build/reviews/reviewer_isolation_code_round3_8f78972.raw.log`

### Red-Team Top-3 Risks

1. none

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|

Raw output:

```text
Position: approve
Strongest-Objection: none
Verdict: PASS
```
