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
