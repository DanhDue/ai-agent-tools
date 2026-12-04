# External Review Provider and Profile Exhaustion Design

- **Date**: 2026-12-04
- **Repository**: `ai-agent-tools`
- **PIC**: hoangcongtam690
- **Status**: Done (Gate 1 Approved 2026-12-04; landed `23ef0d16`, released in `v1.41.0`)
- **Base commit**: `7e2eab3a` (`main`)
- **Next step**: Completed and merged into `main` (`23ef0d16`)

## Table of Contents

- [Overview](#overview)
- [Evidence and Observation Disposition](#evidence-and-observation-disposition)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Architecture and Candidate Walk](#architecture-and-candidate-walk)
- [Component 1: Pool-Backed Agy Candidate Enumeration and Bucket Matching](#component-1-pool-backed-agy-candidate-enumeration-and-bucket-matching)
- [Component 2: Leased Reviewer Execution and Sandbox Preservation](#component-2-leased-reviewer-execution-and-sandbox-preservation)
- [Component 3: Grounded Failure Classification and Round Persistence](#component-3-grounded-failure-classification-and-round-persistence)
- [Component 4: CLI Flag Semantics and Exit Codes](#component-4-cli-flag-semantics-and-exit-codes)
- [Component 5: Downstream Callers and Skill Contracts](#component-5-downstream-callers-and-skill-contracts)
- [Risks and Assumptions](#risks-and-assumptions)
- [Verification Plan](#verification-plan)

## Overview

Principal Review (`--kind principal`) and Cross-Model Review (`--kind code` / `--kind epic`) invoke
external frontier CLIs through `skills/dev-implementation/resources/scripts/run_external_review.py`.
At `main` (`7e2eab3a`), `resolve_review_settings()` selects a single `(cli, model, thinking_level)`
tuple before running mechanical pre-checks, `_default_quota_fetcher("agy")` inspects only the
caller's `AGY_PROFILE` or `basename(HOME)`, `agy` launches directly under the caller's environment
without acquiring a lease from `scripts/agy_profile_pool.py`, and any runtime quota, authentication,
account-suspension, or model-entitlement failure is persisted into `review_results.md` or
`principal_review.md` as a `Status: no verdict` round without trying remaining candidates.

This design replaces single-shot provider selection in `run_external_review.py` with a two-level
nested candidate walk:

1. **Outer loop**: providers in resolved review priority order (`--auto-quota`) or the single
   targeted provider (`--cli <provider>` or sticky single-provider mode).
2. **Inner loop**: candidate profiles for that provider — leased `agy` profiles from
   `agy_profile_pool.py` (filtered by model entitlement and target quota bucket, then ordered by
   highest remaining `fraction` in that `quota_pool` with pool order as tie-breaker), or the single
   `"default"` login for `claude`, `codex`, and `kiro`.

Every eligible `(provider, profile)` pair is tried until one produces a valid review verdict, a
stopping defect occurs (working-tree mutation, timeout, or unparseable non-infrastructure output),
or every pair is spent (exiting with distinct exit code `3` and a per-pair diagnostic report).
Continuing across quota or model failures applies strictly to external reviews; persona subagent
dispatch (`scripts/agy_dispatch.py` / `dev_config.py dispatch`) retains its existing fail-fast rule.

## Evidence and Observation Disposition

| Observation | Symptom | Disposition in This Design |
|---|---|---|
| `2086` | `run_external_review.py --cli agy` bypasses `agy_profile_pool.py`, ignores model entitlement, runs under caller `HOME` for 13 min into HTTP `429`, and leaves pool state `ok` | **In scope (primary)**: nested `(provider, profile)` loop, pool `acquire` / `heartbeat` / `release` / `mark_exhausted`, model-entitlement filter, and `- **Profile**: <name>` round metadata |
| `2056` | Pool candidates lack per-profile model-entitlement filtering (`availableModels` / capabilities) | **In scope for reviews**: `agy` review selection filters pool profiles by entitlement to the resolved review model; persona `dispatch` stays unchanged per scope boundary |
| `2084` | Codex usage-limit failure (`You've hit your usage limit`) writes an empty `Status: no verdict` round into `review_results.md` | **In scope**: classify usage/quota failures as `profile_unusable`, rotate to next candidate pair, and never write non-verdict attempts to tracked review files |
| `2102` | `--auto-quota` selects a ToS-disabled `agy` account (`403 PERMISSION_DENIED`), writes `no verdict`, and exits `0`/`2` | **In scope**: classify `403 PERMISSION_DENIED` / ToS appeal errors as `profile_unusable` (`disabled`), mark profile disabled in pool state, rotate to next pair, and keep review files clean |
| `2141` | Probe reports `agy` eligible on window quota, first call fails immediately with `429 RESOURCE_EXHAUSTED` (`Individual quota reached`), and runner stops | **In scope**: runtime quota failure marks `agy` Gemini/Argon exhaustion, records reset hint, and advances to the next `(provider, profile)` pair |
| `2142` | Quota probe ignores model-to-bucket mapping and per-round token cost | **Partial by directive**: model-to-bucket mapping (`argonWeekly`, `gemini5h`, `claude5h`) is in scope; dynamic per-round cost estimation is **out of scope** (keep current `quota_thresholds`) |
| `2167` | Provider `429` / `RESOURCE_EXHAUSTED` / `AGY_ERROR` and `CHANGES REQUIRED` with `0` parsed findings are written as empty rounds | **Partial by directive**: provider errors rotate with zero round written; `CHANGES REQUIRED` with `0` findings fails closed (exit `2`, no round written to review file, raw log in `build/reviews/`); unbracketed finding syntax is **out of scope** |
| `2242` | Explicit `--cli` skips pre-run quota check, and lost rounds increment `len(all_rounds) + 1` in `delta_round_context()` | **In scope**: explicit `--cli` checks quota across that provider's profiles, failed attempts are never written to review files, and `delta_round_context()` numbers `next_round` from `len(completed) + 1` |
| `2272` | `agy` configured with third-party `claude-opus-5-5-high` passes on Gemini `5H`/`Argon` quota and immediately fails with `Third-party quota reached` | **In scope**: third-party `claude-*` / `gpt-*` models on `agy` evaluate `claude5h` and `claudeWeekly` buckets rather than `gemini5h` or `argonWeekly` |

## Goals and Non-Goals

### Goals

1. Walk external review candidates as two nested loops (`provider` outer, `profile` inner) and
   exhaust every eligible `(provider, profile)` pair before giving up.
2. Route `agy` review candidates through `scripts/agy_profile_pool.py` (`acquire`, `heartbeat`,
   `release`, `mark_exhausted`), preserving `ag_run` `zsh -ic` launch safety, `--sandbox --mode plan`
   flags, and per-attempt working-tree mutation checks.
3. Match `agy` pre-launch checks to both per-profile model entitlement and the exact quota bucket
   consumed by the configured review model (`argonWeekly`, `gemini5h` + `geminiWeekly`, or
   third-party `claude5h` + `claudeWeekly`), keeping existing threshold values.
4. Distinguish `profile_unusable` infrastructure errors from malformed reviews and valid review
   prose quoting error tokens (such as `"429"`), grounded in real CLI output streams.
5. Persist a round into `principal_review.md` or `review_results.md` **only** when a valid verdict
   is produced, recording both `- **CLI**: <provider>` and `- **Profile**: <profile>`.
6. Align `lifecycle_runner.py` (including fixing `step_principal_review()` ignoring `run` exit
   codes) and affected skill documents (`principal-review`, `cross-model-review`, `dev-config`,
   `dev-lifecycle`, `dev-implementation`) within repository word and byte caps.

### Non-Goals

- Changing persona subagent dispatch (`scripts/agy_dispatch.py` / `dev_config.py dispatch`), which
  keeps its existing no-fallback rule on model/auth/quota failures.
- Adding multi-profile rotation for `claude`, `codex`, or `kiro` (each exposes a single host login
  on this machine).
- Replacing fixed `quota_thresholds` with historical token-cost estimators (Observation `2142`) or
  widening `FINDING` regex grammar to unbracketed prose lines (Observation `2167`).
- Altering `--cli ollama` (`run_local()`) slice execution or local Ollama round bookkeeping.

## Shared Contract Warnings

`shared-contracts/` is absent in `ai-agent-tools` (verified at `7e2eab3a`). No cross-repository wire
routes, DTOs, or shared contract schemas are affected.

## Architecture and Candidate Walk

```mermaid
flowchart TD
    Start["run_external_review.py run"] --> Validate["Validate CLI flags & clean tree"]
    Validate -->|"invalid flags or dirty tree"| Exit2A["Exit 2 (0 credits spent)"]
    Validate --> PreCheck["Run once: max_rounds, receipt check, readiness or collect_facts"]
    PreCheck -->|"pre-check failed"| Exit2B["Print gate banner & Exit 2"]
    PreCheck --> OuterLoop{"Next provider in scope?"}
    OuterLoop -->|"none left"| Exhausted["Print per-pair ledger & Exit 3"]
    OuterLoop -->|"provider"| InnerLoop{"Next profile for provider?"}
    InnerLoop -->|"none left"| OuterLoop
    InnerLoop -->|"profile"| Preflight{"Binary, lease, entitlement & quota OK?"}
    Preflight -->|"no (record skip reason)"| InnerLoop
    Preflight -->|"yes"| Launch["Build provider prompt, snapshot tree & launch under profile"]
    Launch --> TreeCheck{"Working tree mutated?"}
    TreeCheck -->|"yes"| Discard["Release lease, log to build/reviews/ & Exit 2"]
    TreeCheck -->|"no"| Classify{"Classify CLI result"}
    Classify -->|"Valid Verdict (PASS or CHANGES REQUIRED + findings)"| Record["Record round with CLI + Profile & Exit 0 or 1"]
    Classify -->|"profile_unusable (quota, auth, disabled, model_not_offered)"| MarkNext["Add to exclude_profiles, update bucket/pool state, log to build/reviews/ & try next pair"]
    MarkNext --> InnerLoop
    Classify -->|"Timeout or non-eligibility no-verdict"| StopBad["Log to build/reviews/, report & Exit 2"]
```

### Single Pre-Check Execution Invariant

Mechanical gates (`blocking_changes()`, Gate 4 `pr`/`epic` receipt verification, `max_rounds`
enforcement, `check_epic_readiness.py` for principal epics, heading validation for `--doc`, and
`collect_facts()` for code epics) depend solely on the repository state at `HEAD`, never on which
reviewer runs. They execute **once** before entering the outer provider loop so retries never
re-run `audit_epic.py` or integration test commands.

Prompt assembly runs per candidate provider because `delta_round_context()` embeds
`- **Current Reviewer**: \`<curr_cli>\` (\`<curr_model>\`)` in its Cross-Provider Handoff header;
the pre-computed `audit_output`, `results_output`, `readiness_output`, and `diff_section` strings
are reused across attempts without invoking Git or test subprocesses again.

### Unified Candidate Execution Across All Four External CLI Paths

All four non-Ollama review entry points in `run_external_review.py` share one candidate-walk
coordinator (`_run_with_candidate_exhaustion()`):

1. Epic code review (`--kind code` / `--kind epic` with `--epic-dir`) -> persists completed round to
   `review_results.md`.
2. Epic principal review (`--kind principal` with `--epic-dir`) -> persists completed round to
   `principal_review.md`.
3. Standalone document principal review (`--kind principal --doc <path>`) -> streams completed
   triage output to `stdout` without creating `principal_review.md`.
4. Ad-hoc branch/commit code review (`--kind code` without `--epic-dir`) -> streams completed
   triage output to `stdout` without creating `review_results.md`.

## Component 1: Pool-Backed Agy Candidate Enumeration and Bucket Matching

### Model-to-Bucket Mapping (`agy_quota_pool_for_model`)

`evaluate_provider_quota("agy", ...)` at `main` (`L357-L369`) admits any profile where either
`argonWeekly >= 10%` **or** `gemini5h >= 15%`, ignoring which bucket the configured model actually
spends. The replacement maps the resolved `agy` `model_id` (case-insensitive) to one of three quota
pools:

| Model ID Pattern on `agy` | Resolved `quota_pool` | Required Quota Condition (existing `quota_thresholds`, null-safe weekly guard) |
|---|---|---|
| Contains `"claude"`, `"sonnet"`, `"opus"`, `"haiku"`, or `"gpt"` (for example `claude-opus-5-5-high`, `gpt-oss-120b`) | `"claude5h"` | `status == "ACTIVE"`, `claude5h.unavailable` not `True`, `claude5h.fraction >= 5h_min_fraction` (`0.15`), and when `claudeWeekly` is present with a finite numeric `fraction` (`claudeWeekly.unavailable` not `True`), `claudeWeekly.fraction > 7d_min_fraction` (`0.02`) |
| Contains `"argon"` or (`"orchestrator"` and `"g1-pro"`) (for example `gemini-4-argon-high`, `gemini-pro-orchestrator-g1-pro`) | `"argonWeekly"` | `status == "ACTIVE"`, `argonWeekly.unavailable` not `True`, `argonWeekly.fraction >= agy_argon_min_fraction` (`0.10`), and if `argonWeekly.sharedPool` is `True`, `gemini5h.fraction >= 5h_min_fraction` (`0.15`) |
| All other `agy` models (`hydrogen`, `neon`, `carbon`, `flash`, `orchestrator-neon`) | `"gemini5h"` | `status == "ACTIVE"`, `gemini5h.unavailable` not `True`, `gemini5h.fraction >= 5h_min_fraction` (`0.15`), and when `geminiWeekly` is present with a finite numeric `fraction` (`geminiWeekly.unavailable` not `True`), `geminiWeekly.fraction > 7d_min_fraction` (`0.02`) |

### Per-Profile Model Entitlement Filter (`agy_profile_offers_model`)

Before leasing or launching an `agy` profile for `model_id`:

1. **Capability / bucket availability guard**:
   - If `quota_pool == "argonWeekly"` and (`payload.get("hasArgon") is False` or
     `(payload.get("argonWeekly") or {}).get("unavailable") is True`), reject with
     `"model <model_id> not offered (Argon unavailable)"`.
   - If `quota_pool == "claude5h"` and `(payload.get("claude5h") or {}).get("unavailable") is True`,
     reject with `"model <model_id> not offered (third-party bucket unavailable)"`.
2. **Discovered `availableModels` list**:
   - `agy_quota.format_profile_for_dashboard()` populates `availableModels` from `agy models` (with
     24-hour hybrid cache).
   - When `availableModels` is a non-empty list of strings, `model_id` (case-insensitive) must
     appear in `availableModels`; otherwise reject with
     `"model <model_id> not in availableModels"`.
   - When `availableModels` is absent or empty (cold cache on a profile never scanned with
     `agy models`) and step 1 did not reject it, preflight admits the profile; if the account lacks
     entitlement, `agy` exits immediately with `invalid model selection` /
     `is not recognized as a known model`, which Component 3 classifies as `model_not_offered` and
     rotates to the next profile.

### Minimal Extensions to `scripts/agy_profile_pool.py`

1. **Preserve model and third-party bucket metadata in `_sanitize_quota_payload()`**:
   - Extend `_QUOTA_WINDOW_KEYS` from `("gemini5h", "geminiWeekly", "argonWeekly")` to include
     `"claude5h"` and `"claudeWeekly"`, preserving boolean `"unavailable"` and `"sharedPool"` fields
     inside each window dict when present.
   - Preserve `"hasArgon"` (`bool`) and `"availableModels"` (`list[str]`) on sanitized quota dicts
     so cached pool entries in `agy_profile_leases.json` retain entitlement and third-party quota
     across the 120-second `QUOTA_CACHE_TTL_SECONDS` window.
2. **Null-safe `evaluate_agy_quota(payload, quota_pool, thresholds)` (and `evaluate_provider_quota()`)**:
   - Support `quota_pool == "claude5h"` alongside `"gemini5h"` and `"argonWeekly"`, enforcing the
     table above (including `unavailable` flags and `sharedPool` `gemini5h` floor).
   - **Null-safe window & weekly guard**: Extract every window (`gemini5h`, `geminiWeekly`,
     `claude5h`, `claudeWeekly`, `argonWeekly`, `creditsPool`) via a null-safe helper that verifies
     `isinstance(win, Mapping)` and converts `fraction` only when `raw is not None`,
     `not isinstance(raw, bool)`, `isinstance(raw, (int, float))`, and `math.isfinite(float(raw))`
     (never calling `float(None)` or raising `TypeError`). When `claudeWeekly` or `geminiWeekly` is
     absent or its `fraction` is `None`: if `weekly.unavailable` is `True`, fail sufficiency on the
     weekly window; otherwise treat the unpopulated weekly window as non-failing and gate sufficiency
     on the primary `5h` window.
3. **Headroom-first candidate ordering (`selection_strategy="max_headroom"`) in `acquire()`**:
   - Add keyword-only `exclude_profiles: Collection[str] = ()`, `required_model: str | None = None`,
     and `selection_strategy: Literal["pool_order", "max_headroom"] = "pool_order"` to `acquire()`
     (persona `dispatch` keeps the default `"pool_order"` EDF ordering unchanged; `run_external_review.py`
     passes `selection_strategy="max_headroom"`).
   - Under `selection_strategy="max_headroom"`, `_attempt_acquire_once()` filters out excluded
     (`exclude_profiles`), disabled (`max_concurrent <= 0`), account-exhausted or bucket-exhausted
     (`bucket_exhausted[quota_pool]`), at-capacity (`leased` / `resident_process`), non-`ACTIVE`,
     unentitled (`not agy_profile_offers_model()`), and below-threshold (`not evaluate_agy_quota()`)
     profiles — reading/fetching quota for each non-busy candidate so uncached profiles participate
     with real fractions.
   - Eligible candidates are sorted by `(-target_bucket_fraction, pool_order_index)`, where
     `target_bucket_fraction` is the remaining `fraction` of the active `quota_pool`
     (`claude5h.fraction`, `argonWeekly.fraction`, or `gemini5h.fraction`, defaulting to `-1.0` when
     an empty payload has no numeric fraction) and `pool_order_index` preserves the normalized
     `(priority, profile)` pool order on ties. The highest-headroom candidate is claimed under the
     file lock (advancing to the next sorted candidate if a concurrent writer took the slot).
4. **Bucket-isolated cooldown (`bucket_exhausted`) for `claude5h`**:
   - Store an optional per-profile `bucket_exhausted: dict[str, dict[str, str | None]]` map inside
     `agy_profile_leases.json` (backward-compatible under `POOL_SCHEMA_VERSION = 1`; cleared by
     `clear_exhausted()`).
   - Extend `mark_exhausted(..., quota_pool: str | None = None)` and `_finalize_claim()`:
     - When `quota_pool == "claude5h"` fails pre-launch quota or hits a runtime `quota` error
       (`Third-party quota reached`), record `{"until": until_iso, "checked_at": now_iso, "reason": "quota:claude5h"}`
       under `rec["bucket_exhausted"]["claude5h"]` **and** invalidate or zero `claude5h.fraction` in
       `rec["quota"]` so a subsequent review within the 120-second `QUOTA_CACHE_TTL_SECONDS` window
       immediately skips that profile for `claude5h`, while leaving top-level `rec["exhausted_until"]`
       untouched (`None`) so Role 2.3 `programmer` (`gemini5h`) and `argonWeekly` remain unblocked.
     - Failing `required_model` entitlement (`skipped[profile] = "model_not_offered"`) releases the
       tentative lease without setting either `exhausted_until` or `bucket_exhausted`.
5. **Empty pool fallback**:
   - When `load_pool_config()["pool"]` is empty, `agy` has a single candidate profile
     `detect_host_profile() or "default"`, evaluated against `_default_quota_fetcher("agy", profile)`
     (entitlement + bucket quota) and launched directly (`via_ag_run=False`) without writing lease
     files.
   - When `pool` is non-empty, `run_external_review.py` acquires exclusively from the pool with
     `wait_seconds=0` (any profile at capacity with `leased` or `resident_process` is skipped
     immediately rather than blocking, and its skip reason is recorded in the candidate ledger).

## Component 2: Leased Reviewer Execution and Sandbox Preservation

### Launching Under a Leased `agy` Profile

- **Host profile (`via_ag_run == False`)**:
  - Command: `["agy", "--sandbox", "--mode", "plan", "--model", model_id, *agy_extra_args]`.
- **Non-host pool profile (`via_ag_run == True`)**:
  - **Preflight (once per `run_external_review.py` process)**: Run
    `["zsh", "-ic", "typeset -f _ag_link_ok _ag_rel_link ag_run >/dev/null"]` with
    `REAL_HOME=str(real_home)` in the child environment. Never mutate `os.environ` (`HOME`,
    `AGY_PROFILE`, `TMPDIR`) in the runner process (Rule 9). If preflight fails, release the lease,
    record `"ag_run shell helpers missing"` for non-host `agy` profiles, and continue with any
    remaining direct candidates.
  - **Command**:
    `["zsh", "-ic", 'ag_run "$0" cli "$@"', profile, "--sandbox", "--mode", "plan", "--model", model_id, *agy_extra_args]`.
  - **Lease lifecycle**: While the child process runs in its own session (`start_new_session=True`),
    a daemon thread refreshes `agy_profile_pool.heartbeat(owner_id, real_home=real_home)` every
    `heartbeat_seconds` (default `30s`), and a `SIGTERM` handler forwards termination to the child
    process group before `finally:` calls `agy_profile_pool.release(owner_id, real_home=real_home)`.

### Non-`agy` Providers (`claude`, `codex`, `kiro`)

- Single profile `"default"` per provider:
  - `claude`: `["claude", "-p", "--dangerously-skip-permissions", "--effort", effort, "--model", claude_model]`
    (preserving current `cli_command("claude", ...)` flags).
  - `codex`: `["codex", "exec", "--sandbox", "read-only", "-c", f"model_reasoning_effort={effort}", "--model", model_id, "-"]`.
  - `kiro`: `[kiro_bin, "chat", "--no-interactive", "--trust-all-tools", "--wrap", "never", "--effort", effort, "--model", model_id]`
    with child `HOME` restored to `real_home` when the caller runs inside `antigravity_homes/<p>/`.
- Every child environment sets `D3NEXUS_HEADLESS=1` and runs in its own process group so timeout
  kills the entire tree cleanly (`SIGTERM` then `SIGKILL`).

### Per-Attempt Working-Tree Mutation Guard

Around each candidate execution:

1. Capture `before = status_lines(root, active_epic)` and `before_vscode = snapshot_vscode_settings(root)`.
2. Execute the candidate CLI and release any active pool lease.
3. Compute `changed = tree_changes(root, before, sha, before_vscode_settings=before_vscode, active_epic=active_epic)`
   (automatically restoring benign `window.title`-only `.vscode/settings.json` edits).
4. If `changed` is non-empty, write the raw output to `build/reviews/`, print
   `error: reviewer modified working tree (<paths>)` to `stderr`, do **not** write to
   `principal_review.md` or `review_results.md`, and **exit `2` immediately** without trying any
   further candidate.

## Component 3: Grounded Failure Classification and Round Persistence

### Precedence Order (Never Match Error Words Inside Valid Review Text)

A review legitimately quotes HTTP status codes, exception names, and CLI errors when analyzing code
(for example, quoting `"429"` or `"RESOURCE_EXHAUSTED"` in findings). Classification therefore
evaluates structural review outcomes **before** consulting error patterns, and restricts error
matching to `stderr` plus a tightly gated `stdout` error-banner check:

1. **Working-tree modified (`changed` non-empty)** -> `tree_modified` -> **stop (exit `2`)**.
2. **Timed out (`code is None`)** -> `timeout` -> **stop (exit `2`)**.
3. **Completed verdict (`code == 0` and (`verdict == "PASS"` or (`verdict == "CHANGES REQUIRED"` and `len(findings) >= 1`)))** ->
   `verdict` -> **record round and return `0` or `1`**. Error patterns are **never** checked.
4. **Bare `CHANGES REQUIRED` (`verdict == "CHANGES REQUIRED"` and `len(findings) == 0`)** ->
   `unparseable_verdict` -> reviewer ran and emitted a verdict header with zero parseable findings
   -> **stop (exit `2`)**. Error patterns are **never** checked.
5. **No verdict (`verdict is None`, or `code != 0`)** -> evaluate infrastructure patterns on
   **`stderr`**, and evaluate **`stdout` only when all four guards hold**:
   - `code != 0`,
   - `verdict is None`,
   - `parse_findings(out)` is empty, and
   - `out` has `<= 8` non-empty lines and `<= 1024` UTF-8 bytes (matching single-line CLI error
     banners emitted to `stdout` by tools such as `claude -p`, while excluding multi-paragraph
     review essays that quoted `"429"` and omitted a `Verdict:` line, as well as `code == 0`
     conversational replies like `"I looked at everything."`).

### Grounded `profile_unusable` Pattern Catalogue

Patterns are anchored to captured outputs from `agy`, `claude`, `codex`, and `kiro`:

| Category | Matched CLI Signals (`stderr`, or gated short `stdout` on `code != 0`) | Run & Pool Side-Effect (`agy` with non-empty pool) |
|---|---|---|
| `quota` | `RESOURCE_EXHAUSTED`, `\b(?:HTTP\|code)\s*429\b`, `\b429\b.*(?:Too Many Requests\|quota\|exhausted\|rate)`, `Individual quota reached`, `Third-party quota reached`, `quota (?:exceeded\|exhausted\|reached)`, `You've hit your usage limit`, `usage limit`, ` hit your limit`, `rate_limit_error`, `rate.?limit(?:ed)?\s+exceeded`, `credit balance is too low`, `insufficient[_ ]quota`, `insufficient credits`, `monthly credit limit`, `billing_hard_limit_reached` | **Always append `profile` to `exclude_profiles`** for the current run; call `mark_exhausted(profile, until=parsed_reset_or_default, reason=..., quota_pool=quota_pool)` — sets account-wide `exhausted_until` for `"gemini5h"` / `"argonWeekly"`, or bucket-scoped `bucket_exhausted["claude5h"]` + cache invalidation for `"claude5h"` |
| `disabled` | `PERMISSION_DENIED.*(?:disabled\|Terms of Service)`, `service has been disabled in this account`, `violation of Terms of Service`, `submit an appeal`, `account.*(?:disabled\|suspended\|deactivated)` | **Always append `profile` to `exclude_profiles`** for the current run; call `mark_exhausted(profile, reason="status:DISABLED")` |
| `auth` | `\b401\b.*unauthori[sz]ed`, `not authenticated`, `not logged in`, `login required`, `please (?:log\|sign) in`, `Please run /login`, `Run 'kiro-cli login'`, `Invalid API key`, `OAuth token has expired`, `authentication[ _]failed` | **Always append `profile` to `exclude_profiles`** for the current run; call `mark_exhausted(profile, reason="status:AUTH_NEEDED")` |
| `model_not_offered` | `invalid model selection`, `is not recognized as a known model`, `model .* (?:not found\|does not exist\|is not supported\|not available\|is not available)`, `issue with the selected model`, `unknown model` | **Always append `profile` to `exclude_profiles`** for the current run only (never `mark_exhausted`) |
| `binary_missing` | `code == 127`, `command not found`, `CLI binary '[^']+' not found on PATH`, `Failed to spawn process` | **Append `profile` to `exclude_profiles`** and skip remaining profiles of this provider |

**Mandatory per-run exclusion invariant**: Every runtime `profile_unusable` classification
unconditionally adds the attempted `profile` to `exclude_profiles` (`tried_agy_profiles`) before the
next `acquire()` iteration, guaranteeing the same profile can never be re-acquired within the same
review invocation regardless of pool cache state or `quota_pool`.

Any other failure without a verdict (for example `code == 0` with `"I looked at everything."`,
headless tool permission denial `jetski: no output produced — a tool required the "command" permission`,
or an unhandled CLI crash) classifies as `bad_review` -> **stop immediately with exit `2`**.

### Round Persistence and Failed-Attempt Isolation

- **Tracked review files (`principal_review.md`, `review_results.md`)**:
  - Written **only** when an external CLI attempt classifies as `verdict` (step 3 above).
  - Recorded round metadata includes `- **CLI**: <provider>` and `- **Profile**: <profile>`
    (`<profile_name>` for `agy`, `"default"` for `claude`/`codex`/`kiro`), alongside `Date`, `SHA`,
    `Base`, `Model`, `Thinking`, `Status: completed`, `Verdict`, `Raw log`, and optional `Kind` /
    `Scope`.
  - `format_triage_header()` preserves `• Reviewer: <CLI> ( <model> )` for existing parser
    compatibility and appends `• Profile: <profile>` immediately below `• Reviewer:` when a
    profile label is present.
- **Failed attempts (`profile_unusable`, `timeout`, `tree_modified`, `unparseable_verdict`, `bad_review`)**:
  - Persist full `stdout`, `stderr`, exit code, provider, profile, and classification to git-ignored
    `build/reviews/<target>_<kind>_attempt<k>_<cli>_<profile>_<sha7>.raw.log`.
  - Leave `principal_review.md` and `review_results.md` untouched so the git working tree remains
    clean, Gate 4 receipts are not invalidated, and failed attempts never count toward
    `max_principal_review_passes` or `max_cross_model_review_passes`.
- **Completed-only round numbering (`delta_round_context`)**:
  - `delta_round_context()` computes `next_round = len(completed) + 1` (instead of
    `len(all_rounds) + 1`), ensuring legacy files containing historical `no verdict` sections never
    skip `Round 2 (Delta)` straight into `Round 3 (Convergence)` (Observation `2242`).
- **Local Ollama preservation**:
  - `--cli ollama` (`run_local()`) continues calling `record_round()` directly with its slice
    `Pass` list so existing local-review unit tests (`test_local_review.py`) keep their exact
    contract.

## Component 4: CLI Flag Semantics and Exit Codes

### Provider and Model Resolution Matrix

| CLI Invocation | Outer Provider Loop | Model & Thinking Used |
|---|---|---|
| `--auto-quota` (optional `--provider-priority p1,p2,...`, no `--cli`, no `--model`) | Resolved `provider_priority` (default `claude -> codex -> kiro -> agy`) | Per-provider `review.providers.<cli>.model` and `--thinking-level` override (else `review.providers.<cli>.effort`) |
| `--cli <claude\|codex\|kiro\|agy>` (optional `--model <m>`, no `--auto-quota`) | Single provider `(<cli>,)` | `--model <m>` if given (resolved through catalogue alias if matching `<cli>`, else verbatim), else `prev_model` (if `prev_cli == <cli>`) or `review.providers.<cli>.model` |
| Neither `--auto-quota` nor `--cli` (optional `--model <m>`) | Single sticky provider `(prev_cli or last_used_provider or "claude",)` | Same as explicit `--cli` for that sticky provider; still runs inner profile loop and pre-launch quota check |
| `--cli ollama --model <m>` | Local Ollama path (`run_local()`) | `<m>` on `--host` |
| `--auto-quota` combined with `--model <m>` | **Rejected before pre-checks (exit `2`)** | Error message directs caller to `--cli <provider> --model <m>` or `dev-config review set <provider> --model <m>` |
| `--auto-quota` combined with `--cli <p>` | **Rejected before pre-checks (exit `2`)** | Error message explains `--auto-quota` and `--cli` are mutually exclusive |

### Exit Codes of `run_external_review.py run`

- `0`: Completed review round recorded (or streamed in ad-hoc mode) with `0` `Critical` and `0`
  `Important` findings.
- `1`: Completed review round recorded (or streamed in ad-hoc mode) with `>= 1` `Critical` or
  `Important` finding.
- `2`: Precondition failure, invalid CLI flag combination, working-tree modification, CLI timeout,
  or output lacking a readable verdict for a non-eligibility reason (`unparseable_verdict` /
  `bad_review`).
- `3` (`EXIT_CANDIDATES_EXHAUSTED`): Every `(provider, profile)` pair in the requested scope was
  evaluated and found unusable (pre-launch binary missing, pool lease busy, disabled account, model
  not offered, below quota threshold, or runtime `profile_unusable` error). Prints a structured
  per-pair summary to `stderr`:

```text
error: all review provider/profile candidates exhausted (0 verdicts produced):
  - claude/default: SKIPPED (5H=4.0%, 7D=41.0%, status=ACTIVE — below 5h_min_fraction 15.0%)
  - codex/default: FAILED at runtime (quota: You've hit your usage limit; try again at 6:29 PM)
  - kiro/default: SKIPPED (binary not found on PATH)
  - agy/profile_a: SKIPPED (model gemini-4-argon-high not in availableModels)
  - agy/profile_b: FAILED at runtime (quota: RESOURCE_EXHAUSTED 429; Resets in 3h27m)
```

## Component 5: Downstream Callers and Skill Contracts

### Code Callers Audited

1. **`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`**:
   - **`step_principal_review()` (`L2557`)**: Currently ignores `subprocess.run()` return code and
     runs `triage` unconditionally. Updated to inspect `review_res.returncode` and verify that a new
     completed round was recorded in `principal_review.md` before invoking `triage`.
   - **`step_principal_review()` and `step_cross_model_review()` (`L4158`)**:
     - On `returncode == 3` (`EXIT_CANDIDATES_EXHAUSTED`): decrement the in-memory round counter,
       write checkpoint `quota_low` (or `model_unavailable` when no candidate failed on quota),
       record `--pending-decision` (`decision_kind="quota"` or `"blocker"`) including the per-pair
       exhaustion summary, transition `active_stage` to `StageName.HALTED.value` with
       `halt_reason = "REVIEW_PROVIDERS_EXHAUSTED"`, save state, and return `False`.
     - On `returncode == 2` (or any non-`0`/`1` exit, or missing new completed round): decrement
       the round counter, record `last_error` and `--pending-decision` (`decision_kind="blocker"`),
       transition `active_stage` to `StageName.HALTED.value` with
       `halt_reason = "REVIEW_EXECUTION_FAILED"`, save state, and return `False`.
2. **`scripts/dev_config.py` (`L134-L159`)**:
   - Imports `run_external_review` only as an unused legacy parameter in `_load_quota_thresholds()`;
     no behavioral breakage, remains compatible.
3. **`skills/check-tasks/resources/scripts/check_tasks.py` and `tasks_server.py`**:
   - Both parse round metadata via independent `- **Key**: value` regexes and ignore unknown keys;
     adding `- **Profile**: <profile>` requires no schema migration and leaves historical rounds
     readable.
4. **`bin/d3nexus`**:
   - Passes CLI arguments straight through to `run_external_review.py` and forwards its exit code
     verbatim (`sys.exit(rc)`), so exit code `3` propagates unchanged.

### Skill and Governance Files to Update

| File | Current Cap / Size | Required Update |
|---|---|---|
| `skills/principal-review/SKILL.md` | No hard cap (`1364` words) | Replace single-provider `--auto-quota` prose (`L63`) with nested `(provider, profile)` exhaustion, `agy` pool lease + model/bucket matching (`argonWeekly`, `gemini5h`, `claude5h`), verdict-only round persistence with `Profile`, `--model` requiring single-provider mode, and exit `3` halt handling |
| `skills/cross-model-review/SKILL.md` | No hard cap (`1882` words) | Same update in `§2` (`L63`) and ad-hoc synopsis (`[--auto-quota \| --cli <...> [--model <model>]]` at `L41`, `L46`); keep `review-fixer` (`L87`) explicitly fail-fast (`no automatic fallback, no retry`) |
| `skills/dev-config/SKILL.md` | No hard cap (`2096` words) | Document in `Agy Profile Pool` and `External Review Settings` that `run_external_review.py` leases `agy` pool profiles with model-entitlement and `claude5h` third-party bucket checks, while `dev_config.py dispatch` keeps persona no-fallback |
| `skills/dev-lifecycle/SKILL.md` | **`<= 2500` words** (`2498` words) | Clarify at `L30` that no-fallback governs persona dispatch whereas external reviews exhaust `(provider, profile)` pairs and stop on exit `3`; trim redundant words in the same edit to stay `<= 2500` words |
| `skills/dev-implementation/SKILL.md` | **`<= 4500` words** (`4464` words) | Note exit `3` (`--pending-decision` and stop when all review `(provider, profile)` pairs are exhausted) in Automated Transition to Cross-Model Review (`L303-L313`), staying `<= 4500` words |
| `skills/dev-lifecycle/references/governance-checklists.md` | Reference file | Update `§1.1` (`agy` per-model bucket rules + nested `(provider, profile)` review exhaustion) and clarify `§2.2` (`model_unavailable` no-fallback applies to persona bindings) |
| `skills/dev-lifecycle/references/principal-review.md` | Reference file | Update `§1` (layered `dev-config review` precedence) and `§3` (only completed verdict rounds are written/committed; exit `3` records `--pending-decision` and stops) |
| `skills/dev-lifecycle/references/autonomous-mode.md` | Reference file | Clarify in `§1` and `§3` that `Orchestrator` fail-fast `MODEL_UNAVAILABLE` governs persona dispatches while `PRINCIPAL_REVIEW` / `CROSS_MODEL_REVIEW` halt with `REVIEW_PROVIDERS_EXHAUSTED` only after exhausting all candidate pairs |

`rules/CRITICAL_RULES.md` is at its exact `8192`-byte ceiling (`test_trc_ar_01_governance_exceptions_and_caps`).
In `CRITICAL_RULES.md`, Rule `5.2` already delegates Cross-Model Review to
`run_external_review.py run --epic-dir <epic_dir> --auto-quota --base <ref>` and Rule `8.3` scopes
`no fallback/retry` directly under `Subagents use python3 scripts/dev_config.py resolve ...`, so
`CRITICAL_RULES.md` requires no byte-growing edit.

## Risks and Assumptions

1. **Full-restart latency and token spend on mid-run failures (Recorded Risk)**:
   - External review CLIs are stateless one-shot invocations with no shared checkpoint. Whenever an
     eligible candidate passes pre-launch quota checks but exhausts its quota partway through a
     large review, the next `(provider, profile)` pair restarts the review from zero.
   - Grounded in Observation `2086` (`2026-12-04`), one Principal Review ran for **13 minutes**
     before failing with HTTP `429`; in Observation `2084`, Codex spent `~93k` tokens before hitting
     its usage limit.
   - Mitigation within scope: `selection_strategy="max_headroom"` picks the eligible `agy` profile
     with the highest remaining `fraction` in the target `quota_pool` first (breaking ties by pool
     order), pre-launch model-entitlement and exact-bucket checks prevent upfront mismatches
     (Observations `2056`, `2272`), and `mark_exhausted` (including bucket-isolated
     `bucket_exhausted["claude5h"]`) prevents subsequent runs from re-selecting an already-spent
     `agy` profile. Residual exposure when even the highest-headroom profile has remaining quota
     above the fixed floor yet smaller than one full round's cost (Observation `2142`) remains
     accepted by design.
2. **Cold `availableModels` cache on newly added pool profiles**:
   - If a profile in `agy_profiles.json` has never had `agy models` cached in `quota_dashboard.html`
     and `fetch_quota_for_profile` returns an empty `availableModels` list, preflight relies on
     `hasArgon` / `unavailable` flags first and falls back to runtime `invalid model selection`
     detection (`< 2s`) without marking the profile exhausted for other models.
3. **Single-account non-`agy` providers**:
   - `claude`, `codex`, and `kiro` each map to one host credential set (`"default"`). If multi-login
     pools are introduced for those CLIs in the future, the inner `profiles(provider)` interface
     already accommodates multiple entries without restructuring the outer loop.

## Verification Plan

All automated tests use fake pools, fake quota fetchers, and fake CLI launchers/binaries inside
throwaway temporary directories; **no test may invoke a real LLM CLI, unlock a keychain, or read
real host credentials**.

1. **Unit tests — `agy_profile_pool.py` (`tests/test_fpg_agy_profile_pool.py` or dedicated module)**:
   - `_sanitize_quota_payload()` preserves `claude5h`, `claudeWeekly`, `hasArgon`, `availableModels`,
     `unavailable`, and `sharedPool`.
   - `evaluate_agy_quota()` (and `evaluate_provider_quota()`) enforces `argonWeekly` (dedicated vs
     `sharedPool`), `gemini5h` + `geminiWeekly`, and `claude5h` + `claudeWeekly` (Observation `2272`),
     and handles missing `claudeWeekly` / `geminiWeekly` dicts or `{"fraction": None}` payloads
     null-safely without raising `TypeError`.
   - `acquire(..., selection_strategy="max_headroom")` selects the eligible profile with the highest
     remaining `fraction` in the target `quota_pool` (`claude5h`, `argonWeekly`, or `gemini5h`),
     preserving configured pool order on exact `fraction` ties, while default
     `selection_strategy="pool_order"` preserves existing EDF behavior for persona `dispatch`.
   - `acquire()` and `mark_exhausted(..., quota_pool="claude5h")` isolate cooldown in
     `bucket_exhausted["claude5h"]` and invalidate stale `claude5h` cache entries within the 120s
     TTL window so the next `claude5h` review skips that profile while `gemini5h` and `argonWeekly`
     acquisitions still succeed on it; `clear_exhausted()` resets `bucket_exhausted`.
2. **Unit & integration tests — `run_external_review.py` (`test_run_external_review.py`)**:
   - Nested loop with `--auto-quota`: walks `provider_priority` outer and `agy` pool profiles inner
     ordered by highest target-bucket headroom (tie-broken by pool order); skips busy (`leased` /
     `resident_process`), unentitled, disabled, and low-quota profiles; appends every runtime
     `profile_unusable` profile (`429` including `claude5h` `Third-party quota reached`, `usage limit`,
     `403 PERMISSION_DENIED`, `401` auth, `invalid model selection`) to `exclude_profiles` so no
     profile is ever tried twice in the same run.
   - Explicit `--cli agy` walks all `agy` pool profiles only; explicit `--cli claude` tries
     `claude/default` with pre-launch quota check and exits `3` when spent.
   - `--auto-quota --model <x>` fails fast with exit `2` before pre-checks.
   - Sandbox & `ag_run` launch: non-host `agy` profile runs via `zsh -ic 'ag_run "$0" cli "$@"'`
     with `--sandbox --mode plan`, active lease heartbeat, and guaranteed `release()` on exit;
     working-tree mutation stops immediately with exit `2` and writes no round.
   - Classification safety: a valid `PASS` or `CHANGES REQUIRED` review quoting `"HTTP 429"`,
     `"RESOURCE_EXHAUSTED"`, and `"usage limit"` in `stdout` is recorded as a completed round; a
     long `stdout` essay without `Verdict:` quoting `"429"` stops with exit `2` (`bad_review`) and
     does not rotate; short non-zero `claude -p` error banner on `stdout` (`"Credit balance is too low"`)
     rotates cleanly; timeout and bare `CHANGES REQUIRED` stop with exit `2`.
   - Persistence & round numbering: failed attempts write only to `build/reviews/` and leave
     `review_results.md` / `principal_review.md` absent or unchanged; completed rounds record
     `- **CLI**:` and `- **Profile**:`; `delta_round_context()` numbers from completed rounds only.
   - Exhaustion exit code: when every `(provider, profile)` pair is spent, exits `3` and prints each
     pair's reason.
3. **Caller & governance contract tests (`tests/test_lifecycle_runner.py`, `test_fpg_governance_text.py`, `test_trc_reviewer_briefs_and_governance.py`, `test_lifecycle_document_contract.py`)**:
   - `lifecycle_runner.py` halts cleanly on exit `3` (`REVIEW_PROVIDERS_EXHAUSTED`) and exit `2`
     (`REVIEW_EXECUTION_FAILED`) in **both** `step_principal_review()` and
     `step_cross_model_review()`, never falling through to `triage` without a new completed round.
   - All skill word limits (`dev-lifecycle <= 2500`, `dev-implementation <= 4500`),
     `CRITICAL_RULES.md <= 8192` bytes, and quoted CLI synopsis checks pass.
4. **Kit quality gates**:
   - `python3 skills/doc_quality_check/resources/scripts/check_document.py --require-toc docs/superpowers/specs/2026-12-04-review-provider-profile-exhaustion-design.md`
   - `@quality_check` and `bash scripts/verify.sh` in the isolated worktree.
