---
id: "task_03_dispatch_auth_expired_and_auto_memory"
status: "done"
priority: "high"
assignee: null
epic: "obs_batch3_code_fixes"
dueDate: null
created: "2026-12-29T08:35:00+07:00"
modified: "2026-12-29T02:41:02Z"
completedAt: "2026-12-29T02:41:02Z"
labels: ["security", "dispatch", "config"]
order: "03"
review_tier: "full"
---

# Task 03: Dispatch Auth Expired Classification and Auto-Memory Off

## Epic Reference

- **HLD**: [obs_batch3_code_fixes.md](../../epic/obs_batch3_code_fixes/obs_batch3_code_fixes.md)
- **Source Spec**: [2026-12-28-obs-batch3-code-fixes-design.md](../../epic/obs_batch3_code_fixes/2026-12-28-obs-batch3-code-fixes-design.md)
- **BDD Suite**: [bdd_scenarios.md](../../epic/obs_batch3_code_fixes/bdd_scenarios.md)
- **Observations**: `#2626`, `#2546`

## Requirement Analysis

1. **`#2626` — Classify expired CLI login as `auth_expired` & forbid silent in-session subagent fallback:**
   - Update `scripts/persona_config.py:classify_dispatch_failure(exit_code, stdout, stderr)` to search **both** `stdout` and `stderr` (currently `_ = stdout` ignores `stdout`) and classify authentication/OAuth-expiry failures (`oauth session expired`, `oauth token expired`, `failed to authenticate`, `need_login`, `please log in`, `could not be refreshed`) as `"auth_expired"` (distinct from `"task_failure"` and generic `"model_unavailable"`).
   - Update `scripts/agy_dispatch.py` so when `failure_kind == "auth_expired"`, `DispatchResult` returns `status="auth_expired"` (exit `1`) with an actionable CLI login command hint in `reason` (e.g., `claude auth login`, `codex login`, `kiro-cli login`, or `agy auth`).
   - Update `skills/dev-implementation/references/worker-execution-rules.md`, `skills/dev-config/SKILL.md`, and (concisely within its 4470-word cap — adding <= 8 words!) `skills/dev-implementation/SKILL.md` to document `auth_expired` and state explicitly that substituting an in-session subagent is NOT permitted without explicit Role 1.0 approval (checkpoint `model_unavailable`, record `--pending-decision`, stop).
2. **`#2546` — Structurally disable Claude auto-memory in headless worker dispatch:**
   - Force `out["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"` unconditionally in `_apply_headless_cli_env_defaults` (`scripts/agy_dispatch.py:93-112`) — overriding any inherited `"0"` and independent of `D3NEXUS_PAGER_GUARD` — without mutating `build_dispatch_argv` or `personas.default.json`'s `headless_flags` (preserving `tests/test_lte_headless_flags.py`).
3. **`#2613` (dispatch log sinks) — Redact host profile names in persisted `agy_dispatch.py` logs:**
   - Redact host profile folder names to `<profile>` across all serialized log sinks in `scripts/agy_dispatch.py` (`open_file` L352, `write_chunk` L366, `finish` L384) using `check_exposure.profile_pattern()` so persisted worker logs never leak host profile names.

## Impact Analysis & Blast Radius

- `scripts/persona_config.py` (L134-L190: `_UNRECOGNIZED_MODEL_AUTH_MARKERS` / `_MODEL_FAILURE_PATTERNS`; L1717-L1728: `classify_dispatch_failure`)
- `scripts/agy_dispatch.py` (L93-L115: `_apply_headless_cli_env_defaults` forcing `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`; L345-L395: `open_file`/`write_chunk`/`finish` profile redaction; L1830-L1875 & L2040-L2090: `failure_kind == "auth_expired"` status & login hint)
- `tests/test_fpg_agy_dispatch.py` (L650-L660: narrow `(amend)` updating expected status on auth failure from `"model_unavailable"` to `"auth_expired"`)
- `tests/test_erif_oauth_and_quota_preflight_integration.py` (L249-L280: narrow `(amend)` updating the 5 OAuth/auth-expiry cases from `"model_unavailable"` to `"auth_expired"` and pattern membership check from `_MODEL_FAILURE_PATTERNS` to `_AUTH_EXPIRED_PATTERNS`, preserving both `"task_failure"` cases and all `build_dispatch_argv` assertions)
- `tests/test_fpg_dispatch_and_quota.py` (L366-L393: narrow `(amend)` updating only L374 `"401 Unauthorized: please log in"`, L377 `"Error: usage limit reached; login required"`, and L378 `"not authenticated; please sign in"` from `"model_unavailable"` to `"auth_expired"`, preserving L375 `"403 Forbidden: access denied"` and all non-auth `"model_unavailable"`, `"task_failure"`, and `None` cases)
- `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py` (L311-L336: narrow `(amend)` updating L336 `auth_out["status"]` for `"401 Unauthorized: please log in"` from `"model_unavailable"` to `"auth_expired"`, preserving `rc_401 == 1`, `len(auth_seen) == 1`, and all non-auth `"model_unavailable"` assertions)
- `skills/dev-implementation/SKILL.md` (currently 4453/4470 words — add `auth_expired` token concisely without exceeding 4470 words)
- `skills/dev-implementation/references/worker-execution-rules.md` (add `auth_expired` row to reaction list and explicit no-in-session-subagent rule)
- `skills/dev-config/SKILL.md` (mention `auth_expired` exit-1 status and `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`)
- Downstream regression suites: `tests/test_fpg_persona_config.py`, `tests/test_fpg_agy_dispatch.py`, `tests/test_lte_headless_flags.py`, `tests/test_erif_e2e_acceptance_integration.py`, `tests/test_erif_oauth_and_quota_preflight_integration.py`, `tests/test_fpg_dispatch_and_quota.py`, `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`.

## Files

Allowed files:
- `scripts/persona_config.py`
- `scripts/agy_dispatch.py`
- `skills/dev-implementation/SKILL.md`
- `skills/dev-implementation/references/worker-execution-rules.md`
- `skills/dev-config/SKILL.md`
- `tests/test_fpg_agy_dispatch.py` (amend) — line 657 asserts old `status == "model_unavailable"` on auth failure; update to `"auth_expired"` (`#2626`)
- `tests/test_erif_oauth_and_quota_preflight_integration.py` (amend) — lines 249-280 (`test_erif_ar_01_persona_config_oauth_failure_patterns_and_c1b_boundary`): update the 5 OAuth/auth-expiry cases from `"model_unavailable"` to `"auth_expired"` and assert membership in `_AUTH_EXPIRED_PATTERNS`, preserving both `"task_failure"` cases and all `build_dispatch_argv` assertions (`#2626`)
- `tests/test_fpg_dispatch_and_quota.py` (amend) — lines 366-393 (`test_fpg_fr_02_dispatch_failure_classification`): update only lines 374 (`"401 Unauthorized: please log in"`), 377 (`"Error: usage limit reached; login required"`), and 378 (`"not authenticated; please sign in"`) from `"model_unavailable"` to `"auth_expired"`, preserving line 375 (`"403 Forbidden: access denied"`) and all non-auth `"model_unavailable"`, `"task_failure"`, and `None` cases (`#2626`)
- `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py` (amend) — lines 311-336: update line 336 `assert auth_out["status"] == "auth_expired"` (and line 311 comment) for `"401 Unauthorized: please log in"`, preserving `rc_401 == 1`, `len(auth_seen) == 1`, and all non-auth `"model_unavailable"` assertions (`#2626`)
- `tests/test_ob3_dispatch_auth_and_memory_integration.py` (new)

Read-only context:
- `tests/test_fpg_persona_config.py`
- `tests/test_lte_headless_flags.py`
- `tests/test_erif_e2e_acceptance_integration.py`

## Decisions Already Made

- **Source (`scripts/persona_config.py:155-182, 1717-1727`)**: Extract auth/OAuth-expiry regexes (`\b401\b.*unauthori[sz]ed`, `not authenticated`, `please (log|sign) in`, `login required`, `need_login`, `failed to authenticate`, `oauth (?:token|session) (?:has )?expired`, `(?:oauth|session|token|credential|auth)[^\n]*could not be refreshed`) into a dedicated `_AUTH_EXPIRED_PATTERNS: tuple[re.Pattern[str], ...]` and remove them from `_MODEL_FAILURE_PATTERNS`. Keep non-auth patterns — including `\b403\b.*forbidden` (authorization/access denial, not expired login), quota/rate-limit, missing CLI, spawn failure, eligibility/ToS, and invalid-model patterns — in `_MODEL_FAILURE_PATTERNS`. In `classify_dispatch_failure(exit_code, stdout, stderr)`, check `_AUTH_EXPIRED_PATTERNS` against **both** `stderr` and `stdout` first (returning `"auth_expired"`), then check `_MODEL_FAILURE_PATTERNS` against `stderr` only (returning `"model_unavailable"`, so stdout test output such as `tests/test_fpg_dispatch_and_quota.py:382` `"HTTP 429 Too Many Requests"` with `"AssertionError: boom"` stays `"task_failure"`), else `"task_failure"`.
- **Amended locked-test expectations (`#2626`)**:
  - `tests/test_erif_oauth_and_quota_preflight_integration.py:249-280`: Update the 5 OAuth/auth-expiry cases to expect `"auth_expired"` and assert pattern matching against `persona_config._AUTH_EXPIRED_PATTERNS` (`expected_match = expected_classification == "auth_expired"`). Preserve both `"task_failure"` cases and all `build_dispatch_argv` assertions unchanged.
  - `tests/test_fpg_dispatch_and_quota.py:366-393`: Update only L374 (`"401 Unauthorized: please log in"`), L377 (`"Error: usage limit reached; login required"`), and L378 (`"not authenticated; please sign in"`) to expect `"auth_expired"`. Preserve all non-auth `"model_unavailable"` assertions (L369-L373, L375 `"403 Forbidden: access denied"`, L376), all `"task_failure"` assertions (L379-L382), and both `None` assertions (L383-L384) unchanged.
  - `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py:311-336`: Update L336 `auth_out["status"]` to `"auth_expired"` (and L311 comment) for `"401 Unauthorized: please log in"`. Preserve `rc_401 == 1`, `len(auth_seen) == 1`, and all non-auth `"model_unavailable"` assertions unchanged.
- **Source (`scripts/agy_dispatch.py:93-112`, `LCD-2`)**: Force `out["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"` unconditionally in `_apply_headless_cli_env_defaults` (even when the caller environment sets `"0"` and regardless of `D3NEXUS_PAGER_GUARD`). Do NOT modify `build_dispatch_argv` or `personas.default.json` `headless_flags` so `tests/test_lte_headless_flags.py:328,358` stay untouched and green.
- **Source (`scripts/agy_dispatch.py:345-395`, `#2613`)**: Redact host profile folder names to `<profile>` in `open_file`, `write_chunk`, and `finish` when persisting dispatch logs.
- **Word-cap guard**: `skills/dev-implementation/SKILL.md` must stay `<= 4470` words (verified in V5).

### BDD SCENARIOS

Covers: OB3-HP-03, OB3-FR-02

```gherkin
Scenario: [OB3-HP-03] [Tier C - Integration] Claude headless worker dispatch forces auto-memory off and redacts profile names in persisted dispatch logs
  Given a project with a Claude persona binding, default headless_flags, and an inherited CLAUDE_CODE_DISABLE_AUTO_MEMORY="0"
  When agy_dispatch builds the launch environment for a headless Claude worker and writes dispatch log headers and chunks containing a synthetic host profile name
  Then CLAUDE_CODE_DISABLE_AUTO_MEMORY is forced to "1" regardless of D3NEXUS_PAGER_GUARD and build_dispatch_argv preserves existing headless_flags untouched
  And persisted dispatch log files mask host profile names to <profile> across headers, chunks, and trailer lines

Scenario: [OB3-FR-02] [Tier C - Integration] Expired CLI OAuth session on stdout or stderr classifies as auth_expired with login hint
  Given a dispatched worker CLI exiting non-zero with "OAuth session expired and could not be refreshed" on stdout or stderr
  When persona_config.classify_dispatch_failure and agy_dispatch classify the outcome
  Then the dispatch result reports status "auth_expired" (not "task_failure") with the login command hint in reason
  And dev-implementation and dev-config skills document that auth_expired halts via checkpoint without in-session subagent substitution
```

## Verification

| ID | Phase | Command | Expect | Needs |
|---|---|---|---|---|
| V1 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_dispatch_auth_and_memory_integration.py::test_ob3_hp_03_claude_auto_memory_disabled_via_env` | exit 1; contains "FAILED" | — |
| V2 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_dispatch_auth_and_memory_integration.py::test_ob3_fr_02_auth_expired_classification_and_docs` | exit 1; contains "FAILED" | — |
| V3 | GREEN | `python3 -m pytest -q --tb=short tests/test_ob3_dispatch_auth_and_memory_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short tests/test_fpg_persona_config.py tests/test_fpg_agy_dispatch.py tests/test_lte_headless_flags.py tests/test_erif_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff format --check scripts/persona_config.py scripts/agy_dispatch.py tests/test_fpg_agy_dispatch.py tests/test_erif_oauth_and_quota_preflight_integration.py tests/test_fpg_dispatch_and_quota.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py tests/test_ob3_dispatch_auth_and_memory_integration.py && ruff check scripts/persona_config.py scripts/agy_dispatch.py tests/test_fpg_agy_dispatch.py tests/test_erif_oauth_and_quota_preflight_integration.py tests/test_fpg_dispatch_and_quota.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py tests/test_ob3_dispatch_auth_and_memory_integration.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/web-quality-check/resources/scripts/run_safe_node_test.py skills/web-quality-check/resources/scripts/check_test_memory_hygiene.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py scripts/persona_config.py scripts/agy_dispatch.py tests/test_fpg_agy_dispatch.py tests/test_erif_oauth_and_quota_preflight_integration.py tests/test_fpg_dispatch_and_quota.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py tests/test_ob3_dispatch_auth_and_memory_integration.py --ignore-missing-imports --follow-imports=silent && python3 -c 'from pathlib import Path; w = len(Path("skills/dev-implementation/SKILL.md").read_text().split()); assert w <= 4470, w; print(f"IMPL_OK words={w}")'` | exit 0; contains "IMPL_OK" | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ob3_dispatch_auth_and_memory_integration.py --junitxml=build/test-results/task_03_ob3.xml` | exit 0; results build/test-results/task_03_ob3.xml | — |
| V7 | REGRESSION | `python3 -m pytest -q --tb=short tests/test_erif_oauth_and_quota_preflight_integration.py && python3 -m pytest -q --tb=short tests/test_fpg_dispatch_and_quota.py && python3 -m pytest -q --tb=short tests/test_dspf_dispatch_supervision_and_telemetry_integration.py` | exit 0; contains "passed" | — |

## Stop and Report If

- Any file outside `Allowed files` needs to be edited to make tests pass.
- `tests/test_lte_headless_flags.py` or `tests/test_fpg_persona_config.py` fails due to an unexpected status change on non-auth model errors.
- `skills/dev-implementation/SKILL.md` exceeds 4470 words.
- Verification requires weakening an existing assertion.
- Any real host credentials or profile names appear in tests or logs.

## Dependencies & Blockers

- Blocked by: None (Wave 2, disjoint files from Tasks 01, 02, and 04)

## Definition of Done

- [x] `persona_config.classify_dispatch_failure` inspects both `stdout` and `stderr` and returns `"auth_expired"` for OAuth/auth failures (V2, V3, V4, V6) — V2 RED exit 1; V3 exit 0, 14 passed; V4 exit 0, 112 passed; V6 exit 0, 14 passed
- [x] `agy_dispatch.py` surfaces `status="auth_expired"` with login command hint in `reason` and sets `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` in `_apply_headless_cli_env_defaults` without touching `headless_flags` (V1, V2, V3, V4, V6) — V1/V2 RED exit 1; V3 exit 0, 14 passed; V4 exit 0, 112 passed; V6 exit 0, 14 passed
- [x] `dev-implementation/SKILL.md` (`<= 4470` words), `worker-execution-rules.md`, and `dev-config/SKILL.md` document `auth_expired` and prohibit silent in-session subagent fallback (V2, V5) — V2 RED exit 1; V5 exit 0, `IMPL_OK words=4456`
- [x] Regression suites and TIER-B checks pass cleanly (V4, V5, V7) — V4 exit 0, 112 passed; V5 exit 0 (ruff/mypy 20 files/IMPL_OK words=4456); V7 exit 0 (12 + 40 + 39 passed)
- [ ] Human review of Batch 3 code fixes completes (Gate 5)
