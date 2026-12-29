# Cross-Model Review: obs_batch3_code_fixes

## Round 1

- **Date**: 2026-12-29T04:24:46Z
- **SHA**: fc76ca8a84f7852e63b5bce7161baa9c25c44cc8
- **Base**: main
- **CLI**: kiro
- **Profile**: default
- **Model**: claude-opus-5.5
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: anthropic
- **Sandbox**: sandbox-exec
- **Secrets**: 0 removed by name; not searched: .mypy_cache, .pytest_cache, .ruff_cache, files and output of the checks
- **Skipped**: claude/default: SKIPPED (quota: 5H=100.0%, 7D=1.0%, status=ACTIVE — below 7d_min_fraction 2.0%, 7D resets=30/12 07:00 (19h 41m)); codex/default: SKIPPED (quota: 5H=2.0%, 7D=85.0%, status=ACTIVE — below 5h_min_fraction 5.0%, 5H resets=13:34:58 (2h 16m))
- **Position**: concerns
- **Strongest-Objection**: classify_dispatch_failure scans the worker's whole stdout for expired-login phrases first, so ordinary task failures and supervisor timeouts in apps with login screens are reported as auth_expired and halt the run.
- **Raw log**: `build/reviews/obs_batch3_code_fixes_code_round1_fc76ca8.raw.log`

### Red-Team Top-3 Risks

1. False auth_expired halts in consuming mobile projects, which also hide timeout, idle_stall and self-kill diagnostics.
2. task_contract.resolve_prerequisite_epic_dirs relies on sys.path, which the new scoped loaders no longer keep; its lazy `import sync_task_status` fails for in-process callers that load the module by file path.
3. The duplicated `_load_module_from_path` copies have already drifted apart: the copy in manage_worker_pool.py lacks the missing-file guard.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | scripts/persona_config.py:classify_dispatch_failure (and scripts/agy_dispatch.py:_dispatch_direct_non_pool status mapping) | the expired-login patterns are checked against the worker's full stdout before supervisor abort reasons, so any non-zero exit whose output mentions "Please log in", "not authenticated" or "401 Unauthorized" becomes auth_expired; a probe confirmed this for rc 124, 1 and 137. Proposed: match stdout only against the CLI's own error envelope (the last ~20 non-empty lines, or the claude `-p` JSON `is_error`/`result` field), give timeout, idle_stall and low_disk precedence over auth_expired, and add negative tests for app-text and timeout cases. | Fixed in f9e7c852 with regression tests (141 passed) |
| 2 | Minor | skills/dev-implementation/resources/scripts/task_contract.py:resolve_prerequisite_epic_dirs | the lazy `import sync_task_status` raises ModuleNotFoundError after task_contract is loaded through the new scoped loaders, which remove its scripts directory from sys.path. Proposed: load sync_task_status by file path, as in `_load_module_from_path`. | Fixed in f9e7c852 with regression tests (141 passed) |
| 3 | Minor | skills/dev-implementation/resources/scripts/manage_worker_pool.py:_load_module_from_path | the sixth copy of the loader lacks the `fc76ca8a` missing-file `ModuleNotFoundError` guard. Proposed: apply the same guard, or move the six copies into one shared helper as the design intended. | Fixed in f9e7c852 with regression tests (141 passed) |
| 4 | Minor | scripts/reviewer_sandbox.py:_strip_node_preload_options | `shlex.join` re-quotes kept flags with single quotes, which Node's NODE_OPTIONS parser rejects. Proposed: rebuild the value with double quotes, or keep the original token text for flags that are kept. | Fixed in f9e7c852 with regression tests (141 passed) |
| 5 | Minor | scripts/agy_dispatch.py:_AttemptLogStream.write_chunk | redaction runs per chunk, so a profile name split across two pipe reads is written unmasked. Proposed: hold back a partial trailing line until the next chunk or `finish()`, then redact. | Fixed in f9e7c852 with regression tests (141 passed) |

Raw output:

```text
Position: concerns
Strongest-Objection: classify_dispatch_failure scans the worker's whole stdout for expired-login phrases first, so ordinary task failures and supervisor timeouts in apps with login screens are reported as auth_expired and halt the run.
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-29T04:45:45Z
- **SHA**: 0da4b27fbdc4627bc35805ce13a4a061f21f1fb9
- **Base**: main
- **CLI**: kiro
- **Profile**: default
- **Model**: claude-opus-5.5
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: anthropic
- **Sandbox**: sandbox-exec
- **Secrets**: 0 removed by name; not searched: .mypy_cache, .pytest_cache, .ruff_cache, files and output of the checks
- **Skipped**: claude/default: SKIPPED (quota: 5H=100.0%, 7D=1.0%, status=ACTIVE — below 7d_min_fraction 2.0%, 7D resets=30/12 07:00 (19h 20m)); codex/default: SKIPPED (quota: 5H=2.0%, 7D=85.0%, status=ACTIVE — below 5h_min_fraction 5.0%, 5H resets=13:34:58 (1h 55m))
- **Position**: concerns
- **Strongest-Objection**: When the Round 2 diff is over --diff-limit, the code and principal review prompts get neither the delta diff nor the full base diff, but the round is recorded as `Scope: full (diff over the limit)`.
- **Raw log**: `build/reviews/obs_batch3_code_fixes_code_round2_0da4b27.raw.log`

### Red-Team Top-3 Risks

1. Plan-only or shell-less reviewers review large Round 2 fixes without any diff content, and the record says the review was full.
2. Failed worker transcripts that end with app login text ("Please log in") still halt the run as auth_expired.
3. Signal exits (137/143) now skip quota/model classification, so pool rotation on quota errors is lost.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | skills/dev-implementation/resources/scripts/run_external_review.py:run (~L8418 `is_delta_code`) and run_principal_doc (~L7885 `not r_ctx`) | when `delta_inputs.diff_over_limit` is true the prompt omits both the delta diff and the full base diff payload, while the round records Scope "full" and says "full base diff omitted in delta round". Proposed: treat over-limit as non-delta (`is_delta_code = bool(round_context_initial) and not full and not (delta_inputs and delta_inputs.diff_over_limit)`, same condition for the principal epic diff section) and add a test that asserts the rendered prompt contains the `_render_diff_payload` output. | Fixed in d326d5a5 with regression tests |
| 2 | Minor | scripts/persona_config.py:_stdout_auth_error_envelope | the last 20 lines of plain-text stdout still include worker or app text (probe: rc=1 stdout "...expected text 'Please log in' not found" gives auth_expired). Proposed: for non-JSON stdout, match only CLI error-shaped lines (for example lines starting with `Error:`/`error:`) or only the last few lines. | Fixed in d326d5a5 with regression tests |
| 3 | Minor | scripts/agy_dispatch.py:_attempt_abort_flags and scripts/persona_config.py:classify_dispatch_failure | exit codes 137/143/negative now force task_failure even when stderr has quota or model errors, which drops pool rotation. Proposed: let supervisor aborts override only auth_expired, and keep model_unavailable matching for signal exits that have no supervisor abort reason. | Fixed in d326d5a5 with regression tests |
| 4 | Minor | skills/dev-implementation/resources/scripts/run_task_checks.py:_resolve_hold_back_targets | a held-back symlink is replaced by a regular file and restored as one. Proposed: reject `os.path.islink` targets with a ContractError. | Fixed in d326d5a5 with regression tests |
| 5 | Minor | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:_invoke_quota_gate | a 120 s subprocess timeout returns 2 and halts as QUOTA_LOW. Proposed: report the timeout as a distinct blocker reason instead of insufficient quota. | Fixed in d326d5a5 with regression tests |

Raw output:

```text
Position: concerns
Strongest-Objection: When the Round 2 diff is over --diff-limit, the code and principal review prompts get neither the delta diff nor the full base diff, but the round is recorded as `Scope: full (diff over the limit)`.
Verdict: CHANGES REQUIRED
```

## Round 3

- **Date**: 2026-12-29T06:40:09Z
- **SHA**: 391362601d9c6c354ec5b19ac89bde206dc5ff75
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Family**: openai
- **Sandbox**: provider limits
- **Secrets**: 0 removed by name; not searched: .mypy_cache, .pytest_cache, .ruff_cache, files and output of the checks
- **Skipped**: claude/default: SKIPPED (quota: 5H=100.0%, 7D=1.0%, status=ACTIVE — below 7d_min_fraction 2.0%, 7D resets=30/12 07:00 (17h 23m))
- **Scope**: convergence from round 2 (0da4b27)
- **Position**: approve
- **Strongest-Objection**: none
- **Raw log**: `build/reviews/obs_batch3_code_fixes_code_round3_3913626.raw.log`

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
