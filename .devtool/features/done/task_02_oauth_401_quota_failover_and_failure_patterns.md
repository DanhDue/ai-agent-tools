---
id: "task_02_oauth_401_quota_failover_and_failure_patterns"
status: "done"
priority: "high"
assignee: null
epic: "external_review_isolation_and_failover"
dueDate: null
created: "2026-12-17T11:35:00+07:00"
modified: "2026-12-17T06:45:17Z"
completedAt: "2026-12-17T06:45:17Z"
labels: ["security", "architecture", "feature"]
order: "a02"
review_tier: "full"
---

# Task 02: Fail Closed to NEED_LOGIN on OAuth HTTP 401 and 403 in Quota Fetchers and Extend Persona Failure Patterns

Epic: [external_review_isolation_and_failover](../../epic/external_review_isolation_and_failover/external_review_isolation_and_failover.md)

## Requirement Analysis

When a Claude or Codex OAuth access token expires (`HTTP 401` or `HTTP 403`), `scripts/agy_quota.py` (`fetch_claude_quota` and `fetch_codex_quota`) currently catches `urllib.error.HTTPError` inside its generic `except Exception:` offline-fallback handler and returns `status = "ACTIVE"` from `.claude.json` `cachedUsageUtilization` or `~/.codex/logs_2.sqlite` (`Obs 2335, 2336`), tricking `--auto-quota` preflight into launching a dead CLI session. Catch `urllib.error.HTTPError` with `code in (401, 403)` explicitly ahead of `except Exception:` in both `fetch_claude_quota()` and `fetch_codex_quota()` to return `status = "NEED_LOGIN"` (`isLive = False`) while leaving `URLError`/timeout and `5xx`/`429` offline cache fallback untouched. Also extend `scripts/persona_config.py:_MODEL_FAILURE_PATTERNS` (`L131-L155`) with modern OAuth authentication/expiry patterns without touching `build_dispatch_argv()` (reserved for Sub-Epic C1b).

## Files

Allowed files:
- `scripts/agy_quota.py`
- `scripts/persona_config.py`
- `tests/test_erif_oauth_and_quota_preflight_integration.py` (new)

Read-only context:
- `.devtool/epic/external_review_isolation_and_failover/external_review_isolation_and_failover.md`
- `.devtool/epic/external_review_isolation_and_failover/bdd_scenarios.md`
- `tests/test_claude_quota.py`
- `tests/test_lfwh_charter_init_and_quota_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Distinguish authoritative upstream authentication rejection (`HTTPError` `401` / `403`) from transient transport unavailability (`URLError`, `TimeoutError`, `HTTPError` `429`/`5xx`) so offline terminals continue showing cached fractions (`tests/test_claude_quota.py:244-282`) while expired OAuth sessions fail closed to `NEED_LOGIN` immediately.
- Respect the strict Wave C1a / C1b file-and-symbol boundary: edit only `_MODEL_FAILURE_PATTERNS` (`L131-L155`) in `scripts/persona_config.py` and do **not** modify `build_dispatch_argv()` (`L1532-L1608`).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/agy_quota.py` (`6633` lines): `fetch_claude_quota` (`L3049-L3213`, specifically HTTP request/catch `L3073-L3098` and status determination `L3125-L3142`) and `fetch_codex_quota` (`L3380-L3572`, specifically HTTP request/catch `L3480-L3530`).
  - `scripts/persona_config.py` (`1810` lines): `_MODEL_FAILURE_PATTERNS` (`L131-L155`) and `classify_model_failure_output` (`L158-L185`).
- **Downstream Callers**: `tests/test_claude_quota.py`, `tests/test_lfwh_charter_init_and_quota_integration.py`, `tests/test_rpe_review_exhaustion.py`, `tests/test_fpg_persona_config.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: 100% branch coverage on HTTP `401`, `403`, `503`, and `URLError` paths in `fetch_claude_quota()` and `fetch_codex_quota()`.

### BDD SCENARIOS

Covers: ERIF-HP-03, ERIF-EC-02, ERIF-AR-01, ERIF-FR-02

```gherkin
Scenario: [ERIF-HP-03] [Tier C - Integration] fetch_claude_quota and fetch_codex_quota return NEED_LOGIN on HTTP 401 and 403 despite cached utilization
Given a temporary HOME containing ".claude.json" with cached "five_hour" utilization 0.22 and valid local OAuth token fixtures plus a ".codex" auth fixture with cached SQLite rate-limit rows
When "agy_quota.fetch_claude_quota()" and "agy_quota.fetch_codex_quota()" receive "urllib.error.HTTPError" with HTTP status 401 or 403 from the upstream usage endpoint
Then both functions return "status" equal to "NEED_LOGIN" and "isLive" equal to False instead of "ACTIVE"

Scenario: [ERIF-EC-02] [Tier C - Integration] Network URLError and HTTP 503 preserve offline quota cache fallback in fetch_claude_quota and fetch_codex_quota
Given a temporary HOME containing ".claude.json" cached utilization (five_hour 0.20, seven_day 0.15) with a logged-in OAuth fixture and a ".codex" SQLite rate-limit cache fixture
When "agy_quota.fetch_claude_quota()" and "agy_quota.fetch_codex_quota()" encounter "urllib.error.URLError('offline')" or "urllib.error.HTTPError" with HTTP status 503
Then neither function overrides cached logged-in utilization to "NEED_LOGIN", preserving offline fallback fractions with "isLive" equal to False

Scenario: [ERIF-AR-01] [Tier C - Integration] persona_config._MODEL_FAILURE_PATTERNS detects OAuth session expiry while preserving Sub-Epic C1b build_dispatch_argv boundary
Given "scripts/persona_config.py" in the repository
When "persona_config.classify_model_failure_output()" (or "_MODEL_FAILURE_PATTERNS" matching) evaluates "Error: Failed to authenticate: OAuth session expired and could not be refreshed" and "OAuth token expired"
Then the matcher identifies both strings as model/auth availability failures
And "persona_config.build_dispatch_argv" signature and "--effort" behavior remain unchanged for Sub-Epic C1b

Scenario: [ERIF-FR-02] [Tier C - Integration] fetch_claude_quota sets clear Vietnamese OAuth expiry countdown on HTTP 401 without raising uncaught exceptions
Given a mocked "urllib.request.urlopen" raising "urllib.error.HTTPError(..., 401, 'Unauthorized', ...)" inside "agy_quota.fetch_claude_quota()"
When "agy_quota.fetch_claude_quota()" returns its quota dictionary
Then the returned dict has "status" equal to "NEED_LOGIN", "isLive" equal to False, and "remainingCountdown" equal to "Phiên OAuth hết hạn (401/403)"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_erif_oauth_and_quota_preflight_integration.py::test_erif_hp_03_claude_and_codex_http_401_403_return_need_login` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_erif_oauth_and_quota_preflight_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_claude_quota.py tests/test_lfwh_charter_init_and_quota_integration.py tests/test_rpe_review_exhaustion.py tests/test_fpg_persona_config.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py scripts/persona_config.py tests/test_erif_oauth_and_quota_preflight_integration.py && ruff check --select E9,F63,F7,F82 scripts/agy_quota.py && ruff format --check tests/test_erif_oauth_and_quota_preflight_integration.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/web-quality-check/resources/scripts/run_safe_node_test.py skills/web-quality-check/resources/scripts/check_test_memory_hygiene.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py scripts/persona_config.py tests/test_erif_oauth_and_quota_preflight_integration.py --ignore-missing-imports --follow-imports=silent && mypy scripts/agy_quota.py --ignore-missing-imports --follow-imports=silent --disable-error-code=var-annotated --disable-error-code=arg-type --disable-error-code=assignment --disable-error-code=attr-defined --disable-error-code=index --disable-error-code=operator --disable-error-code=return-value --disable-error-code=call-overload --disable-error-code=union-attr --disable-error-code=misc --disable-error-code=valid-type --disable-error-code=no-redef --disable-error-code=call-arg --disable-error-code=dict-item --disable-error-code=list-item --disable-error-code=override` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/erif-task-02.xml tests/test_erif_oauth_and_quota_preflight_integration.py` | exit 0; results build/test-results/erif-task-02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/agy_quota.py`, `fetch_claude_quota`, `L3070-L3142`)**:
  - Initialize `auth_http_expired = False` before the `try:` block around `urllib.request.urlopen(req, timeout=8)`.
  - Catch `urllib.error.HTTPError as http_err:` **before** `except Exception:`:
    - Check `if http_err.code in (401, 403): auth_http_expired = True; is_live = False; usage_data = None` (closing `http_err` cleanly if needed).
    - For other HTTP codes (`429`, `5xx`), fall through to the existing cached `.claude.json` offline fallback (`is_live = False`).
  - When `auth_http_expired` is `True`: do **not** promote status to `"ACTIVE"` from cached `.claude.json` utilization; set `status = "NEED_LOGIN"`, `isLive = False`, and `remainingCountdown = "Phiên OAuth hết hạn (401/403)"`.
- **Source (`scripts/agy_quota.py`, `fetch_codex_quota`, `L3480-L3535`)**:
  - In the live HTTP usage fetch `try:` block inside `fetch_codex_quota()`, catch `urllib.error.HTTPError as http_err:` ahead of `except Exception:`:
    - When `http_err.code in (401, 403)`: set `auth_http_expired = True`, `is_live = False`, skip promoting local SQLite `logs_2.sqlite` cache to `"ACTIVE"`, and return `status = "NEED_LOGIN"`, `isLive = False`, `remainingCountdown = "Phiên OAuth hết hạn (401/403)"`.
    - For `URLError` / timeout or non-`401/403` `HTTPError` (`503`, `429`), preserve existing local SQLite cache fallback unchanged.
- **Source (`scripts/persona_config.py`, `_MODEL_FAILURE_PATTERNS`, `L131-L155`)**:
  - Append case-insensitive regex/substring entries matching `"failed to authenticate"`, `r"oauth (?:token|session) (?:has )?expired"`, and `"could not be refreshed"` in `_MODEL_FAILURE_PATTERNS`.
  - **Strict boundary**: Do **not** alter `build_dispatch_argv()` (`L1532-L1608`) in any way (`tests/test_fpg_persona_config.py` pins its current `--effort` behavior until Sub-Epic C1b).

## Definition of Done

- [x] `fetch_claude_quota()` and `fetch_codex_quota()` return `status == "NEED_LOGIN"` (`isLive is False`, `remainingCountdown == "Phiên OAuth hết hạn (401/403)"`) on `HTTPError` `401` and `403` even when cached utilization exists (V2) — exit 0, 10 passed
- [x] `URLError`/timeout and `HTTPError(503)` preserve existing offline cache fallback without regression (V2, V3) — exit 0, 10 passed (V2) & 69 passed, 6 subtests passed (V3)
- [x] `persona_config._MODEL_FAILURE_PATTERNS` detects OAuth session refresh/expiry messages while keeping `build_dispatch_argv()` intact (V2, V3) — exit 0, 10 passed (V2) & 69 passed, 6 subtests passed (V3)
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4) — exit 0, ruff + mypy clean
- [x] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/erif-task-02.xml` (V5) — exit 0, 10 passed, 4/4 BDD covered

## Dependencies & Blockers

- Blocked by: None (Wave 1).

## References & Rollback

- Reference HLD: [external_review_isolation_and_failover.md](../../epic/external_review_isolation_and_failover/external_review_isolation_and_failover.md)
- Rollback: Revert `scripts/agy_quota.py` and `scripts/persona_config.py`; delete `tests/test_erif_oauth_and_quota_preflight_integration.py`.
