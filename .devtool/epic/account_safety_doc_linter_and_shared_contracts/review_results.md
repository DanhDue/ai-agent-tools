# Cross-Model Review: account_safety_doc_linter_and_shared_contracts

## Round 1

- **Date**: 2026-12-18T07:02:10Z
- **SHA**: be17cb63dab49cdb96ea6dd2baf91be16fe5c2d0
- **Base**: main
- **CLI**: claude
- **Profile**: default
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Family**: anthropic
- **Skipped**: codex/default: SKIPPED (quota: 5H=0.0%, 7D=29.0%, status=EXHAUSTED, resets=16:08:36 (2h 11m))
- **Position**: concerns
- **Strongest-Objection**: The Antigravity executable allowlist regex accepts any `language_server`/`agy` binary under `.antigravity*` or `antigravity_homes/` paths, so third-party extension binaries with those exact names are SIGKILLed despite the documented "sparing third-party LSPs" guarantee.
- **Raw log**: `build/reviews/account_safety_doc_linter_and_shared_contracts_code_round1_be17cb6.raw.log`
- **Post-Sweep-SHA**: 448719433c334c56558b790c7cc4ca982903dbb8

### Red-Team Top-3 Risks

1. `_ANTIGRAVITY_TRUSTED_EXE_RE` over-matches `.antigravity/extensions/<third-party>/bin/language_server` (probe returned True).
2. `check_document.py` fence detection ignores list-item context, so 4+-space fences inside nested list items are linted as prose (probe: false `TODO` and broken-link findings; the base version reported 0).
3. A broken mid-edit `refresh_session.py` now raises `SyntaxError` out of every `_load_refresh_session_module()` caller instead of falling back to the cached module or the built-in fallback.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Minor | skills/audit-account-block/resources/scripts/audit_account_block.py:110 | `_ANTIGRAVITY_TRUSTED_EXE_RE` alternatives `\.antigravity(?:-ide\|-cli)?` and `antigravity[^/]*` (which matches `antigravity_homes`) trust any binary named `language_server`/`agy`/`jetski` under extension directories, contradicting `profile-isolation-and-remediation.md` Rule 2.1. Proposed: reject paths containing `/extensions/` unless the extension segment is an Antigravity/Google publisher, and drop the `antigravity[^/]*` catch-all in favour of explicit `.gemini/antigravity\|.gemini/bin` roots. | fixed in 44871943 |
| 2 | Minor | skills/doc_quality_check/resources/scripts/check_document.py:51 | `_FENCE_OPEN_RE`/`_FENCE_CLOSE_RE` cap indentation at 3 spaces without list-item context, so valid fences nested in list items are scanned as prose (placeholder, link and MD018 false positives; MD040 and Mermaid lint skipped). Proposed: allow `^\s*` leading whitespace for fence open/close (keeping char and length matching), or measure indentation relative to the enclosing list item's content column. | fixed in 44871943 |
| 3 | Minor | scripts/agy_quota.py:185 | `_load_refresh_session_module()` lets `_load_sibling_module` exceptions propagate, so a mid-edit `SyntaxError` breaks `is_bucket_activated`, `parse_agy_models_output` and the other callers even though a valid module sits in `_SIBLING_MOD_CACHE` and built-in fallbacks exist. Proposed: in the wrapper only, catch `Exception` and return the cached module (or `None` to use the built-in fallback), leaving `_load_sibling_module` raising as ASDL-FR-02 requires. | fixed in 44871943 |
| 4 | Minor | skills/sync-shared-contracts/resources/scripts/sync_contracts.py:67 | `env` (and `vendor`) are excluded at every depth, so endpoints and headers declared under common paths like `lib/env/` or `src/config/env/` become `MISSING_IN_CODE` in `brief`. Proposed: move `env` into `_ROOT_ONLY_EXCLUDED_DIRS`. | fixed in 44871943 |
| 5 | Minor | skills/audit-account-block/resources/scripts/audit_account_block.py:100 | this predates the epic: the hard-coded keychain password is now promoted to module constant `KC_PASS`, used as the default in the reference doc snippet, and passed in `unlock-keychain -p` argv, where `ps` can see it. Proposed: require `AGY_KEYCHAIN_PASS` with no literal default (a Role 1.0 decision), and keep it as a follow-up if it is deferred. | dismissed: pre-existing kit keychain fallback matching refresh_session.py/agy_profile_pool.py per approved HLD LCD-1 |

Raw output:

```text
Position: concerns
Strongest-Objection: The Antigravity executable allowlist regex accepts any `language_server`/`agy` binary under `.antigravity*` or `antigravity_homes/` paths, so third-party extension binaries with those exact names are SIGKILLed despite the documented "sparing third-party LSPs" guarantee.
Verdict: PASS
```
