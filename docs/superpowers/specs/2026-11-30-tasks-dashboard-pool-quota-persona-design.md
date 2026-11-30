# Tasks Dashboard Pool Management, Quota Sync, and Persona Model Selector Design

- **Date**: 2026-11-30
- **Repository**: `ai-agent-tools`
- **PIC**: peter
- **Status**: Approved (Gate 1)

## Table of Contents

- [Overview](#overview)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Architecture and Data Flow](#architecture-and-data-flow)
- [Component 1: Agy Profile Pool Add Profile](#component-1-agy-profile-pool-add-profile)
- [Component 2: Long-Click Remove in Agy Profile Pool](#component-2-long-click-remove-in-agy-profile-pool)
- [Component 3: Check Quota to Tasks Dashboard Sync](#component-3-check-quota-to-tasks-dashboard-sync)
- [Component 4: Persona Bindings Model Scanner and Selector](#component-4-persona-bindings-model-scanner-and-selector)
- [Error Handling and Edge Cases](#error-handling-and-edge-cases)
- [TDD Verification Plan](#tdd-verification-plan)

## Overview

This design enhances the `check-tasks` web dashboard (`tasks_dashboard.html` and `tasks_server.py`) and its supporting `d3nexus` scripts (`agy_profile_pool.py`, `agy_quota.py`, `quota_dashboard.html`, `persona_config.py`) across four workflows:

1. Adding Antigravity profiles discovered from `$REAL_HOME/antigravity_homes` via a top-right `+ Add Profile` button in the `Agy Profile Pool` card.
2. Long-clicking the `Agy Profile Pool` table to reveal inline remove buttons next to each profile name while preserving existing priority/concurrency controls and live-lease safety.
3. Synchronizing refreshed Antigravity quota payloads from Check Quota (`agy_quota.py` / `quota_dashboard.html`) into `$REAL_HOME/.d3nexus/agy_profile_leases.json` and notifying the parent Tasks Dashboard immediately.
4. Allowing interactive model selection on `Persona Bindings` using cached and on-demand live model scans across a chosen `agy` profile, `claude`, and `codex`, with `personas.default.json` and layered `personas.json` fallback and auto-registration of newly selected models.

## Shared Contract Warnings

`shared-contracts/` is absent in `ai-agent-tools`; this change is self-contained inside the `ai-agent-tools` kit and does not alter any cross-repository hub/satellite wire contract.

## Architecture and Data Flow

```mermaid
flowchart TD
    UI["Tasks Dashboard (tasks_dashboard.html)"] -->|"GET /api/agy-pool/discover"| TS["Tasks HTTP Server (tasks_server.py)"]
    UI -->|"POST /api/agy-pool/add & /remove"| TS
    UI -->|"GET /api/personas/models & POST /rescan & /binding"| TS
    TS -->|"discover / add / remove / sync_cached_quota"| POOL["Pool Store (agy_profile_pool.py)"]
    TS -->|"scan chosen agy + claude + codex + fallback"| MD["Model Discovery Helper (model_discovery.py)"]
    TS -->|"locked_update_layer"| PC["Persona Config (persona_config.py)"]
    CQ["Check Quota (agy_quota.py & quota_dashboard.html)"] -->|"sync_cached_quota on refresh"| POOL
    CQ -->|"postMessage quota_refreshed"| UI
    MD -->|"read cached profile models & run live scan"| CQ
```

## Component 1: Agy Profile Pool Add Profile

### Backend Endpoints

- `GET /api/agy-pool/discover`:
  - Scans `$REAL_HOME/antigravity_homes` using `discover_antigravity_profiles(real_home)` (which delegates to `agy_quota.get_all_profiles()` on the default host home and directory validation for custom test homes).
  - Cross-references `agy_profile_pool.load_pool_config(real_home)` and `agy_quota.load_cached_profiles()` (read-only, zero CLI spawns).
  - Returns JSON:
    - `profiles`: list of `{profile, in_pool, is_host, tier, status, has_quota_cache}` sorted alphabetically.
    - `available`: list of profile names not yet in `agy_profiles.json`.
  - Preserves existing `GET /api/profiles` (`{"profiles": [...]}`) unchanged.
- `POST /api/agy-pool/add`:
  - Accepts `{"profile": "<name>", "priority": 1, "max_concurrent": 2}`.
  - Calls `agy_profile_pool.add_profile(...)` under file lock, returning `400` on invalid/missing/symlinked directory and `409` if already in pool.
  - Immediately seeds any cached quota for `<name>` from `agy_quota.load_cached_profiles()` into `$REAL_HOME/.d3nexus/agy_profile_leases.json` via `agy_profile_pool.sync_cached_quota(...)` so `5H` and `WEEKLY` bars appear immediately when Check Quota data already exists.
  - Invalidates server warmup cache and returns `200` with `{"status": "ok", "profile": ..., "pool": ...}`.

### Frontend Behavior

- `renderAgyProfiles(repo)` always renders the `#agy-profiles-<repo>` card even when `repo.agy_profiles` is empty (showing an empty-state hint row when no profiles are configured).
- The card header aligns `🔑 Agy Profile Pool` on the left and `<button id="btn-add-agy-profile-<repo>">＋ Add Profile</button>` on the top-right.
- Clicking `+ Add Profile` opens `#modal-add-agy-profile`, fetches `GET /api/agy-pool/discover`, displays selectable profiles scanned from `antigravity_homes` (filtering out profiles already in the pool or marking them disabled), optional `Priority` (`1..6`, default `1`) and `Concurrency` (`0..6`, default `2`), and submits `POST /api/agy-pool/add`.

## Component 2: Long-Click Remove in Agy Profile Pool

### Backend Endpoint

- `POST /api/agy-pool/remove`:
  - Accepts `{"profile": "<name>"}`.
  - Calls `agy_profile_pool.remove_profile(name, real_home=...)` under file lock.
  - Returns `400` for missing/invalid profile name, `404` if not in pool, `409` if held by active live leases (`Cannot remove profile '...': held by live lease(s) [...]`), and `200` with updated `pool` on success.

### Frontend Interaction

- Uses a `500ms` `pointerdown` long-press recognizer (`initAgyPoolLongPress`) matching the existing `#repo-tab-bar` edit-mode convention (`initRepoTabBarLongPress`).
- Applies `user-select: none` on the pool container/table while the `500ms` long-press gesture is active (restored immediately on `pointerup`, `pointercancel`, `pointerleave`, or timer completion) so holding on a profile row never highlights text.
- `pointerdown` events originating inside `select`, `button`, `a`, `input`, `.agy-profile-remove-btn`, or `.agy-pool-add-btn` are ignored so priority/concurrency dropdowns and header buttons never trigger edit mode accidentally.
- Holding for `500ms` without moving more than `10px` toggles `isAgyPoolEditMode`, applies `.edit-mode` styling on `#agy-profiles-<repo>`, and renders a compact `✕` remove button inside `td[data-agy-col="profile"]` right beside each profile name.
- Keeping the button inside `td[data-agy-col="profile"]` preserves the exact 7-column cell order (`profile`, `status`, `priority`, `concurrency`, `quota-5h`, `quota-weekly`, `task`).
- Clicking outside the pool card (ignoring `#toast` and `#modal-add-agy-profile`) or pressing `Escape` exits `isAgyPoolEditMode`.
- Clicking `✕` calls `POST /api/agy-pool/remove`, displays error toasts safely if refused due to live leases, or updates the pool table and refreshes `pollDashboard()` on success.

## Component 3: Check Quota to Tasks Dashboard Sync

### Backend Quota Synchronization

- Add `agy_profile_pool.sync_cached_quota(profile, payload, *, thresholds=None, real_home=None, now=None)` in `scripts/agy_profile_pool.py`:
  - Ignores non-Antigravity provider keys (`claude`, `codex`, `kiro`) or profiles absent from `agy_profiles.json` and `agy_profile_leases.json`.
  - Sanitizes `payload` via `_sanitize_quota_payload(payload, fetched_at=now)` (`status`, `gemini5h`, `geminiWeekly`, `argonWeekly`, `fetched_at`).
  - Writes `rec["quota"] = sanitized` atomically under `_with_file_lock(leases_path, ...)`.
  - Clears stale `exhausted_until`, `exhausted_checked_at`, and `exhausted_reason` only when `sanitized.get("status") == "ACTIVE"` and `evaluate_agy_quota(...)` confirms the previously exhausted quota window has recovered above `DEFAULT_QUOTA_THRESHOLDS`. Never wipes active exhaustion when a window remains below threshold or status is `DISABLED`.
- Hook `scripts/agy_quota.py` `update_cached_profile(profile, data)` to call `sync_cached_quota` (best-effort, isolated against missing pool files) so refreshes from `/api/refresh`, `/api/refresh-all`, and `check-quota refresh` synchronize immediately into `agy_profile_leases.json`.
- Ensure `tasks_server.py` checks the `mtime_ns` / `size` of `agy_profile_leases.json` (alongside `agy_profiles.json` and `personas.json`) before serving any cached `/api/tasks` warmup payload so refreshes triggered from the CLI or a separate browser tab (without `postMessage`) synchronize cleanly on the next dashboard poll.

### Cross-Window Dashboard Notification

- In `skills/check-quota/resources/dashboard/quota_dashboard.html`:
  - After single-profile `/api/refresh` succeeds and after `/api/refresh-all` updates `PROFILES_DATA`, send `window.parent.postMessage({ action: "quota_refreshed", profile: ... }, "*")` when embedded inside an iframe.
- In `tasks_dashboard.html`:
  - Listen for `action === "quota_refreshed"` in the existing `window.addEventListener("message", ...)` handler and immediately trigger `pollDashboard()`.
  - Also trigger `pollDashboard()` when closing `#modal-quota` after an embedded refresh session.

## Component 4: Persona Bindings Model Scanner and Selector

### Model Discovery Helper and Caching

- Add `scripts/model_discovery.py` (loaded via `_load_kit_module` in `tasks_server.py` and registered in `compute_server_code_fingerprint()`):
  - **Selectable `agy` profile (Single Chosen Profile Strategy)**:
    - Reads default `agy_model_scan_profile` from `$REAL_HOME/.d3nexus/tasks_dashboard_prefs.json`; if unset, falls back to the active cached profile with the largest `availableModels` count (preferring pool profiles), else `detect_host_profile()`, else the first discovered `antigravity_homes` profile.
  - **Cached Fast Path (`discover_available_models(..., live_scan=False)`)**:
    - **`agy`**: Reads `availableModels` and `modelCatalog` strictly for the single chosen `agy_profile` from `agy_quota.load_cached_profiles()` (zero CLI spawns).
    - **`codex`**: Reads `$REAL_HOME/.codex/models_cache.json` (`models` where `visibility != "hide"` -> `slug` and `supported_reasoning_levels`), falling back to `agy_quota` cached `codex.availableModels`.
    - **`claude`**: Reads `$REAL_HOME/.claude/settings.json` active `model` and `agy_quota` cached `claude.availableModels`, normalizing display names dynamically with a regex (`^Claude\s+(Opus|Sonnet|Haiku)\s+(\d+(?:\.\d+)?)$` -> `claude-<family>-<major>-<minor>`, supporting `4.5`, `4.6`, `5.5`, and newer releases) alongside canonical aliases (`opus`, `sonnet`, `haiku`).
    - **Fallback Merge**: Always merges configured models from `personas.default.json`, `$REAL_HOME/.d3nexus/personas.json`, and `<repo>/.agents/config/personas.json` (`agy`, `claude`, `codex`, `kiro`) so offline/unauthenticated environments never lose valid choices.
    - **Server Mtime Cache**: `tasks_server.py` caches the assembled response keyed by `(agy_profile, repo_key, mtimes...)` so repeated reads complete in a few milliseconds.
  - **Live Rescan Path (`discover_available_models(..., live_scan=True)`)**:
    - Validates `agy_profile` (non-symlink directory inside `$REAL_HOME/antigravity_homes`) and persists it to `$REAL_HOME/.d3nexus/tasks_dashboard_prefs.json`.
    - Runs live scans across the chosen `agy_profile` (`agy_quota._query_agy_models_stdout` under `build_profile_cli_env(agy_profile)` + keychain check with timeout guard, updating `availableModels` / `modelCatalog` / `modelsFetchedAt` in `agy_quota` cache without clobbering quota fields), `claude` (`agy_quota.fetch_claude_quota()` + local settings), and `codex` (`$REAL_HOME/.codex/models_cache.json` + `agy_quota.fetch_codex_quota()`), falling back gracefully per CLI if any binary or network probe fails.
  - **Model Variant Grouping**:
    - Groups `agy` model variants sharing `<base>-{low|medium|high|xhigh}` (e.g. `gemini-4-carbon-low`, `gemini-4-carbon-medium`, `gemini-4-carbon-high`) into selectable family `<base>-{effort}` with discovered `efforts`, while keeping fixed models (`gemini-pro-orchestrator-neon`, `claude-sonnet-4-6`, `gpt-oss-120b-medium`) with `efforts: ["none"]` or supported efforts.

### API Endpoints and Auto-Registration

- `GET /api/personas/models?agy_profile=<name>&repo=<repo_name>`: returns `{status, agy_profile, agy_profiles_available, models_by_cli, cli_status, scanned_at}`.
- `POST /api/personas/models/rescan`: accepts `{"agy_profile": "<name>", "repo": "<repo_name>"}`, executes the live scan for that `agy_profile` + `claude` + `codex`, refreshes server cache, and returns the updated model catalog.
- `POST /api/personas/binding`:
  - Accepts `{"persona": "...", "cli": "...", "model_id": "...", "alias": "...", "effort": "...", "scope": "global"|"project", "repo": "..."}`.
  - Uses `persona_config.locked_update_layer(...)` to:
    1. Reuse an existing catalogue alias matching `(cli, model_id)` (including `{effort}` templates) if compatible, or auto-register a deterministic alias under `layer["models"][alias]` with validated `cli`, `id`, `efforts`, and derived `quota_pool`.
    2. Set `layer["overrides"][persona] = {"model": alias, "effort": effort}` while preserving any existing `fallback_model`.
  - Invalidates warmup cache and returns updated `persona_bindings`.

### Frontend Behavior in Persona Bindings

- Card header displays `🎭 Persona Bindings` on the left and controls on the right:
  - `agy` profile `<select>` (`data-persona-agy-profile`) listing selectable `antigravity_homes` profiles.
  - `↻ Rescan` button (`data-action="rescan-persona-models"`) triggering `POST /api/personas/models/rescan` with loading spinner and result toast.
  - Scope selector (`global` default, `project` option; highlights if the active repo currently has a `project` override shadowing `global`).
- Each persona row (`ai_architect_reviewer`, `orchestrator`, `programmer`) renders inline `CLI`, `Model`, and `Effort` `<select>` controls plus source/fallback info (`global → claude-opus`), saving via `POST /api/personas/binding` with optimistic UI feedback and rollback on error.

## Error Handling and Edge Cases

- Missing or empty `agy_profiles.json` renders the pool card with `+ Add Profile` instead of hiding the panel.
- Symlinked or path-escaping `antigravity_homes` profile names are rejected by `agy_profile_pool.validate_profile_dir` and `validate_profile_name`.
- Removing a profile with active leases returns HTTP `409` and leaves `agy_profiles.json` untouched.
- `agy models` timeout/auth error during live rescan falls back cleanly to cached + `personas.default.json` entries and surfaces a non-blocking warning per CLI without breaking `claude` or `codex` results.
- Project-scoped override shadowing: when saving with `scope: "global"` while `.agents/config/personas.json` overrides the same persona, the response includes a warning notice so the UI informs the user or offers switching to `project` scope.

## TDD Verification Plan

Tests will be authored RED-first before implementation across focused pytest suites:

1. **Pool discovery, add, and remove APIs**:
   - `discover_antigravity_profiles` / `GET /api/agy-pool/discover` scanning custom `antigravity_homes` directories and marking `in_pool` status.
   - `POST /api/agy-pool/add` seeding cached quota, rejecting duplicates (`409`) and invalid/symlinked profiles (`400`).
   - `POST /api/agy-pool/remove` succeeding on idle profiles, returning `404` for absent profiles, and returning `409` when live leases are held.
2. **Quota sync**:
   - `agy_profile_pool.sync_cached_quota` updating `agy_profile_leases.json`, clearing stale exhaustion only when quota recovers above thresholds, ignoring non-pool / non-`agy` providers, and preserving `DISABLED` state.
   - `agy_quota.update_cached_profile` invoking pool sync cleanly.
3. **Model discovery, rescan, fallback, and persona binding persistence**:
   - `model_discovery` scanning a chosen `agy` profile (`agy models` mock + cache), `codex` (`models_cache.json` filtering `visibility == "hide"` + cache fallback), and `claude` (settings + Check Quota normalization), plus fallback to `personas.default.json` when live CLIs fail.
   - `GET /api/personas/models`, `POST /api/personas/models/rescan`, and `POST /api/personas/binding` auto-registering uncatalogued models in `global` and `project` scopes under `locked_update_layer` and verifying `persona_config.resolve_all_personas()` succeeds.
4. **Dashboard UI and full verification**:
   - JS/DOM/CDP tests verifying `+ Add Profile` top-right button & modal, `500ms` long-click edit mode revealing `✕` beside profile name (ignoring `<select>` interactions), `quota_refreshed` `postMessage` triggering refresh, and `Persona Bindings` profile picker + `Rescan` + inline model/effort selection.
   - Final full verification: `bash scripts/verify.sh --full` passing with zero errors.
