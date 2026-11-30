# Tasks Dashboard Pool Management, Quota Sync, and Persona Model Selector Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `d3nexus:subagent-driven-development` (recommended) or `d3nexus:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement Tasks Dashboard `+ Add Profile` discovery/modal, `500ms` long-click profile removal, bidirectional Check Quota synchronization (including `agy_profile_leases.json` `mtime` invalidation), and chosen-profile `agy` + `claude` + `codex` model scanning with inline `Persona Bindings` selection under strict TDD.

**Architecture:** Backend helpers in `scripts/agy_profile_pool.py` and a dedicated `scripts/model_discovery.py` module manage file-locked quota sync, dynamic Claude regex normalization, Codex cache parsing, single-profile `agy models` scanning, and `personas.json` auto-registration via `persona_config.locked_update_layer`. `skills/check-tasks/resources/scripts/tasks_server.py` exposes clean REST endpoints with `mtime`-based cache invalidation, while `tasks_dashboard.html` and `quota_dashboard.html` handle UI controls, long-press `user-select: none` guarding, and instant `postMessage` refreshes.

**Tech Stack:** Python 3.12 (`http.server`, `fcntl`, `pytest`, `ruff`, `mypy`), Vanilla HTML/CSS/JavaScript, Chrome CDP / Playwright E2E, `scripts/verify.sh`.

**Spec:** [2026-11-30-tasks-dashboard-pool-quota-persona-design.md](../specs/2026-11-30-tasks-dashboard-pool-quota-persona-design.md)

## Table of Contents

- [Global Constraints](#global-constraints)
- [Task 1: Pool Quota Sync and Server Mtime Cache Invalidation](#task-1-pool-quota-sync-and-server-mtime-cache-invalidation)
- [Task 2: Pool Discovery, Add Profile, and Remove Profile APIs](#task-2-pool-discovery-add-profile-and-remove-profile-apis)
- [Task 3: Chosen-Profile Model Discovery and Persona Binding API](#task-3-chosen-profile-model-discovery-and-persona-binding-api)
- [Task 4: Tasks Dashboard and Check Quota Frontend Controls](#task-4-tasks-dashboard-and-check-quota-frontend-controls)
- [Task 5: Hermetic Browser E2E Verification and Full Quality Gate](#task-5-hermetic-browser-e2e-verification-and-full-quality-gate)

## Global Constraints

- Follow TDD strictly: write failing tests first, verify failure, write minimal implementation, verify pass.
- Check `mtime_ns` and size of `$REAL_HOME/.d3nexus/agy_profile_leases.json` (plus `agy_profiles.json` and `personas.json`) inside `tasks_server.py` before returning cached `/api/tasks` warmup snapshots so external CLI and detached-tab quota refreshes sync cleanly.
- Normalize Claude display names dynamically with regex (`^Claude\s+(Opus|Sonnet|Haiku)\s+(\d+(?:\.\d+)?)$` -> `claude-<family>-<major>-<minor>`) to support `4.5`, `4.6`, `5.5`, and future versions.
- Apply `user-select: none` during the `500ms` long-press gesture on the `Agy Profile Pool` table/card and restore it on release/cancel/completion.
- Preserve existing 7-column `td[data-agy-col]` order (`profile`, `status`, `priority`, `concurrency`, `quota-5h`, `quota-weekly`, `task`) and never violate `ruff format --check`, `ruff check`, or `scripts/verify.sh --full`.

---

### Task 1: Pool Quota Sync and Server Mtime Cache Invalidation

**Files:**
- Modify: `scripts/agy_profile_pool.py`
- Modify: `scripts/agy_quota.py`
- Modify: `skills/check-tasks/resources/scripts/tasks_server.py`
- Create: `tests/test_tdp_pool_quota_sync.py`

**Interfaces:**
- Consumes: `agy_profile_pool._sanitize_quota_payload`, `agy_profile_pool.evaluate_agy_quota`, `agy_profile_pool.DEFAULT_QUOTA_THRESHOLDS`, `agy_profile_pool._with_file_lock`
- Produces: `agy_profile_pool.sync_cached_quota(profile: str, payload: Mapping[str, Any] | None, *, thresholds: Mapping[str, float] | None = None, real_home: Path | str | None = None, now: datetime | None = None) -> bool`
- Produces: `TasksServer._warmup_state_fingerprint() -> tuple[tuple[int, int] | None, ...]`

- [ ] **Step 1: Write the failing unit and integration tests for `sync_cached_quota`, `agy_quota.update_cached_profile` hook, and `TasksServer` `agy_profile_leases.json` mtime invalidation**

```python
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import urllib.request

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "skills" / "check-tasks" / "resources" / "scripts"))

import agy_profile_pool
import tasks_server


def test_sync_cached_quota_updates_pool_record_and_recovers_stale_exhaustion(
    tmp_path: Path,
) -> None:
    d3 = tmp_path / ".d3nexus"
    d3.mkdir(parents=True)
    (d3 / "agy_profiles.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "pool": [{"profile": "danhdue", "priority": 1, "max_concurrent": 2}],
            }
        ),
        encoding="utf-8",
    )
    (d3 / "agy_profile_leases.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "profiles": {
                    "danhdue": {
                        "leases": [],
                        "exhausted_until": "2026-12-03T12:00:00Z",
                        "exhausted_checked_at": "2026-11-30T01:00:00Z",
                        "exhausted_reason": "5h",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    now = datetime(2026, 11, 30, 12, 0, 0, tzinfo=timezone.utc)
    ok = agy_profile_pool.sync_cached_quota(
        "danhdue",
        {
            "status": "ACTIVE",
            "gemini5h": {"fraction": 0.92, "resetTime": "2026-11-30T17:00:00Z"},
            "geminiWeekly": {"fraction": 0.65, "resetTime": "2026-12-05T12:00:00Z"},
        },
        real_home=tmp_path,
        now=now,
    )
    assert ok is True
    leases = json.loads((d3 / "agy_profile_leases.json").read_text(encoding="utf-8"))
    rec = leases["profiles"]["danhdue"]
    assert rec["quota"]["gemini5h"]["fraction"] == pytest.approx(0.92)
    assert rec["exhausted_until"] is None
    assert rec["exhausted_reason"] is None


@pytest.mark.parametrize(
    ("profile_name", "payload", "expected_result"),
    [
        ("claude", {"status": "ACTIVE", "gemini5h": {"fraction": 0.5}}, False),
        ("not_in_pool", {"status": "ACTIVE", "gemini5h": {"fraction": 0.5}}, False),
    ],
)
def test_sync_cached_quota_ignores_non_agy_and_non_pool_profiles(
    tmp_path: Path, profile_name: str, payload: dict, expected_result: bool
) -> None:
    d3 = tmp_path / ".d3nexus"
    d3.mkdir(parents=True)
    (d3 / "agy_profiles.json").write_text(
        json.dumps({"schema_version": 1, "pool": []}), encoding="utf-8"
    )
    assert (
        agy_profile_pool.sync_cached_quota(profile_name, payload, real_home=tmp_path)
        is expected_result
    )


def test_tasks_server_invalidates_warmup_cache_when_leases_mtime_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    d3 = tmp_path / ".d3nexus"
    d3.mkdir(parents=True)
    leases_path = d3 / "agy_profile_leases.json"
    leases_path.write_text(
        json.dumps({"schema_version": 1, "profiles": {}}), encoding="utf-8"
    )
    ws = tmp_path / "workspace"
    ws.mkdir()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("REAL_HOME", str(tmp_path))
    srv = tasks_server.TasksServer(
        port=0, workspace_root=ws, pid_file=tmp_path / "srv.pid", agy_pool_real_home=tmp_path
    )
    try:
        with srv._tasks_inflight_lock:
            srv._warmup_payload = {"repos": [], "stale": True}
            srv._warmup_expires_at = 9e12
            srv._warmup_files_sig = srv._warmup_state_fingerprint()
        leases_path.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "profiles": {"peter": {"leases": [], "quota": {"status": "ACTIVE"}}},
                }
            ),
            encoding="utf-8",
        )
        payload = srv.get_coalesced_tasks_payload()
        assert payload.get("stale") is not True
    finally:
        srv.server_close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_tdp_pool_quota_sync.py -q`
Expected: FAIL with `AttributeError: module 'agy_profile_pool' has no attribute 'sync_cached_quota'`.

- [ ] **Step 3: Implement `sync_cached_quota`, `agy_quota.update_cached_profile` hook, and `TasksServer` `mtime` check**

Implement `sync_cached_quota` in `scripts/agy_profile_pool.py`, add `_sync_pool_quota_cache` hook inside `agy_quota.update_cached_profile`, and add `_warmup_state_fingerprint` checking `agy_profile_leases.json`, `agy_profiles.json`, and `personas.json` `mtime_ns` / `st_size` inside `TasksServer` in `skills/check-tasks/resources/scripts/tasks_server.py`.

- [ ] **Step 4: Run test to verify it passes**

Run: `python3 -m pytest tests/test_tdp_pool_quota_sync.py -q`
Expected: PASS.

- [ ] **Step 5: Integration and edge-case checks**

Add tests verifying `DISABLED` status preserves exhaustion, `weekly` below threshold preserves `exhausted_until`, and `agy_quota.update_cached_profile` forwards live updates into `agy_profile_leases.json`, then run the registered Python lint and type checks:

```bash
ruff format --check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/agy_profile_pool.py scripts/agy_quota.py skills/check-tasks/resources/scripts/tasks_server.py
ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py
mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py
```

- [ ] **Step 6: Commit**

```bash
git add scripts/agy_profile_pool.py scripts/agy_quota.py skills/check-tasks/resources/scripts/tasks_server.py tests/test_tdp_pool_quota_sync.py
git commit -m "[TASKS_DASHBOARD] Add pool quota sync and leases mtime invalidation"
```

---

### Task 2: Pool Discovery, Add Profile, and Remove Profile APIs

**Files:**
- Modify: `skills/check-tasks/resources/scripts/tasks_server.py`
- Create: `tests/test_tdp_pool_crud_api.py`

**Interfaces:**
- Consumes: `check_tasks.discover_antigravity_profiles`, `agy_profile_pool.add_profile`, `agy_profile_pool.remove_profile`, `agy_profile_pool.load_pool_config`, `agy_profile_pool.sync_cached_quota`
- Produces: `GET /api/agy-pool/discover`, `POST /api/agy-pool/add`, `POST /api/agy-pool/remove`

- [ ] **Step 1: Write the failing unit and HTTP integration tests for pool discover, add, and remove**

```python
from __future__ import annotations

import json
from pathlib import Path
import sys
import threading
import urllib.error
import urllib.request

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "skills" / "check-tasks" / "resources" / "scripts"))

import tasks_server


def _post_json(url: str, body: dict) -> tuple[int, dict]:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def test_agy_pool_discover_add_and_remove_lifecycle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    homes = tmp_path / "antigravity_homes"
    (homes / "alpha" / ".gemini").mkdir(parents=True)
    (homes / "beta" / ".gemini").mkdir(parents=True)
    (homes / "sym_bad").symlink_to(homes / "alpha")
    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("REAL_HOME", str(tmp_path))

    srv = tasks_server.TasksServer(
        port=0, workspace_root=ws, pid_file=tmp_path / "srv.pid", agy_pool_real_home=tmp_path
    )
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{srv.server_port}"
    try:
        with urllib.request.urlopen(f"{base}/api/agy-pool/discover", timeout=10) as r:
            disc = json.loads(r.read().decode("utf-8"))
        assert disc["available"] == ["alpha", "beta"]

        code, added = _post_json(f"{base}/api/agy-pool/add", {"profile": "alpha"})
        assert code == 200 and added["status"] == "ok"

        dup_code, _ = _post_json(f"{base}/api/agy-pool/add", {"profile": "alpha"})
        assert dup_code == 409

        rem_code, rem = _post_json(f"{base}/api/agy-pool/remove", {"profile": "alpha"})
        assert rem_code == 200 and rem["pool"] == []
    finally:
        srv.shutdown()
        srv.server_close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_tdp_pool_crud_api.py -q`
Expected: FAIL with HTTP `404` on `/api/agy-pool/discover`.

- [ ] **Step 3: Implement `discover_agy_pool_candidates`, `add_agy_pool_profile`, `remove_agy_pool_profile`, and HTTP routes in `tasks_server.py`**

Wire `GET /api/agy-pool/discover`, `POST /api/agy-pool/add` (including cached quota seeding from `agy_quota.load_cached_profiles()`), and `POST /api/agy-pool/remove` (mapping missing profile to `404` and live lease conflict to `409`).

- [ ] **Step 4: Run test to verify it passes**

Run: `python3 -m pytest tests/test_tdp_pool_crud_api.py -q`
Expected: PASS.

- [ ] **Step 5: Edge-case verification**

Test symlink rejection (`400`), missing profile removal (`404`), live-lease refusal (`409`), and cached quota seeding on add; run registered Python lint and type checks:

```bash
ruff format --check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/check-tasks/resources/scripts/tasks_server.py
ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py
mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py
```

- [ ] **Step 6: Commit**

```bash
git add skills/check-tasks/resources/scripts/tasks_server.py tests/test_tdp_pool_crud_api.py
git commit -m "[TASKS_DASHBOARD] Add agy pool discover, add, and remove endpoints"
```

---

### Task 3: Chosen-Profile Model Discovery and Persona Binding API

**Files:**
- Create: `scripts/model_discovery.py`
- Modify: `skills/check-tasks/resources/scripts/tasks_server.py`
- Create: `tests/test_tdp_model_discovery_and_bindings.py`

**Interfaces:**
- Consumes: `persona_config.load_persona_config`, `persona_config.locked_update_layer`, `persona_config.resolve_all_personas`, `agy_quota.load_cached_profiles`, `agy_quota._query_agy_models_stdout`, `agy_quota.fetch_claude_quota`, `agy_quota.fetch_codex_quota`
- Produces: `model_discovery.normalize_claude_model_name(raw_name: str) -> str`
- Produces: `model_discovery.discover_available_models(project_root: Path, *, agy_profile: str | None = None, live_scan: bool = False, real_home: Path | str | None = None, ...) -> dict[str, Any]`
- Produces: `model_discovery.update_persona_binding(...) -> dict[str, Any]`
- Produces: `GET /api/personas/models`, `POST /api/personas/models/rescan`, `POST /api/personas/binding`

- [ ] **Step 1: Write the failing unit and integration tests for dynamic Claude regex, Codex cache parsing, chosen `agy` profile scanning, fallback, and auto-registration**

```python
from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import model_discovery
import persona_config


@pytest.mark.parametrize(
    ("raw_name", "expected_id"),
    [
        ("Claude Opus 4.6", "claude-opus-4-6"),
        ("Claude Sonnet 5.5", "claude-sonnet-5-5"),
        ("Claude Haiku 4.5", "claude-haiku-4-5"),
        ("Claude Opus 6.0", "claude-opus-6-0"),
        ("opus", "opus"),
    ],
)
def test_normalize_claude_model_name_dynamic_regex(
    raw_name: str, expected_id: str
) -> None:
    assert model_discovery.normalize_claude_model_name(raw_name) == expected_id


def test_discover_available_models_scans_chosen_agy_profile_claude_codex_and_fallback(
    tmp_path: Path,
) -> None:
    homes = tmp_path / "antigravity_homes"
    (homes / "danhdue" / ".gemini").mkdir(parents=True)
    (homes / "mau" / ".gemini").mkdir(parents=True)
    codex_dir = tmp_path / ".codex"
    codex_dir.mkdir(parents=True)
    (codex_dir / "models_cache.json").write_text(
        json.dumps(
            {
                "models": [
                    {
                        "slug": "gpt-6.2-sol",
                        "visibility": "list",
                        "supported_reasoning_levels": [
                            {"effort": "low"},
                            {"effort": "high"},
                        ],
                    },
                    {"slug": "gpt-hidden", "visibility": "hide"},
                ]
            }
        ),
        encoding="utf-8",
    )
    repo = tmp_path / "repo"
    repo.mkdir()
    result = model_discovery.discover_available_models(
        repo,
        agy_profile="danhdue",
        live_scan=True,
        real_home=tmp_path,
        agy_scanner=lambda p: ["gemini-4-carbon-low", "gemini-4-carbon-high"]
        if p == "danhdue"
        else ["gemini-4-hydrogen-high"],
        claude_scanner=lambda: ["Claude Opus 5.5", "Claude Sonnet 4.6"],
        codex_scanner=lambda: [],
    )
    agy_ids = {m["id"] for m in result["models_by_cli"]["agy"]}
    codex_ids = {m["id"] for m in result["models_by_cli"]["codex"]}
    claude_ids = {m["id"] for m in result["models_by_cli"]["claude"]}
    assert "gemini-4-carbon-{effort}" in agy_ids
    assert "gpt-6.2-sol" in codex_ids and "gpt-hidden" not in codex_ids
    assert {"claude-opus-5-5", "claude-sonnet-4-6"}.issubset(claude_ids)


def test_update_persona_binding_auto_registers_new_model_and_resolves(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    res = model_discovery.update_persona_binding(
        repo,
        persona="programmer",
        cli="codex",
        model_id="gpt-6.2-sol",
        effort="high",
        scope="global",
        real_home=tmp_path,
    )
    assert res["status"] == "ok"
    resolved = persona_config.resolve_all_personas(repo, real_home=tmp_path)
    assert resolved["programmer"].cli == "codex"
    assert resolved["programmer"].model_id == "gpt-6.2-sol"
    assert resolved["programmer"].effort == "high"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_tdp_model_discovery_and_bindings.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'model_discovery'`.

- [ ] **Step 3: Implement `scripts/model_discovery.py` and wire `/api/personas/models`, `/api/personas/models/rescan`, and `/api/personas/binding` into `tasks_server.py`**

Implement dynamic Claude regex (`^Claude\s+(Opus|Sonnet|Haiku)\s+(\d+(?:\.\d+)?)$`), Codex `models_cache.json` filtering, chosen `agy` profile live/cached scanning, fallback merge with `personas.default.json`, `mtime`-keyed response caching, `tasks_dashboard_prefs.json` persistence, and `compute_server_code_fingerprint()` registration in `tasks_server.py`.

- [ ] **Step 4: Run test to verify it passes**

Run: `python3 -m pytest tests/test_tdp_model_discovery_and_bindings.py -q`
Expected: PASS.

- [ ] **Step 5: Integration and fallback edge-case tests**

Verify CLI timeout/error fallback preserves catalogue entries, `scope="project"` overrides, global masking warning when project override exists, and HTTP endpoints return `200`/`400`/`404`; run registered Python lint and type checks:

```bash
ruff format --check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/model_discovery.py skills/check-tasks/resources/scripts/tasks_server.py
ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py
mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py
```

- [ ] **Step 6: Commit**

```bash
git add scripts/model_discovery.py skills/check-tasks/resources/scripts/tasks_server.py tests/test_tdp_model_discovery_and_bindings.py
git commit -m "[TASKS_DASHBOARD] Add chosen-profile model discovery and persona binding API"
```

---

### Task 4: Tasks Dashboard and Check Quota Frontend Controls

**Files:**
- Modify: `skills/check-tasks/resources/dashboard/tasks_dashboard.html`
- Modify: `skills/check-quota/resources/dashboard/quota_dashboard.html`

**Interfaces:**
- Consumes: `GET /api/agy-pool/discover`, `POST /api/agy-pool/add`, `POST /api/agy-pool/remove`, `GET /api/personas/models`, `POST /api/personas/models/rescan`, `POST /api/personas/binding`
- Produces: `#modal-add-agy-profile`, `initAgyPoolLongPress`, `isAgyPoolEditMode`, `window.parent.postMessage({ action: 'quota_refreshed' })`, inline `Persona Bindings` CLI/Model/Effort/Scope + `agy` scan profile + `Rescan` UI

- [ ] **Step 1: Write failing DOM/JS + browser test assertions in `tests/test_tasks_dashboard_pool_persona_e2e.py`**

Cover:
1. Top-right `+ Add Profile` button in `🔑 Agy Profile Pool` opening `#modal-add-agy-profile` populated from `/api/agy-pool/discover` and adding a profile into the pool table.
2. `500ms` long-click on `#agy-profiles-<repo>` applying `user-select: none` during hold, revealing `.agy-profile-remove-btn` inside `td[data-agy-col="profile"]`, preserving the 7-column `data-agy-col` layout, exiting on outside click or `Escape`, and cleanly displaying errors when removing a leased profile.
3. Receiving `window.postMessage({ action: 'quota_refreshed' })` triggers `pollDashboard()` immediately, and `quota_dashboard.html` emits `quota_refreshed` after `/api/refresh` and `/api/refresh-all`.
4. `🎭 Persona Bindings` displays the `agy` profile selector, `↻ Rescan` button, and inline `CLI` / `Model` / `Effort` / `Scope` controls that call `/api/personas/models/rescan` and `/api/personas/binding`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_tasks_dashboard_pool_persona_e2e.py -q`
Expected: FAIL because UI controls and handlers are not present yet.

- [ ] **Step 3: Implement frontend changes in `tasks_dashboard.html` and `quota_dashboard.html`**

Add styles (including `.agy-pool-pressing { user-select: none; }`, `.agy-pool-add-btn`, `.agy-profile-remove-btn`, `.select-persona-*`), `#modal-add-agy-profile`, `initAgyPoolLongPress`, `isOrchestrationSelectFocused` extensions, `renderPersonaBindings` inline selectors + rescan header, and `quota_dashboard.html` `postMessage({ action: 'quota_refreshed' })` notifications.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_tasks_dashboard_pool_persona_e2e.py tests/test_tasks_ui_enhancements.py tests/test_fpg_dashboard_sync.py -q`
Expected: PASS.

- [ ] **Step 5: Verify `quota_dashboard.html` runtime cache lines remain unstaged and run lint**

Verify only intended JS hunks are staged in `quota_dashboard.html` and run `ruff format --check` and `ruff check` on test files.

- [ ] **Step 6: Commit**

```bash
git add skills/check-tasks/resources/dashboard/tasks_dashboard.html tests/test_tasks_dashboard_pool_persona_e2e.py
git commit -m "[TASKS_DASHBOARD] Add pool add/remove UI, quota postMessage, and persona model selector"
```

---

### Task 5: Hermetic Browser E2E Verification and Full Quality Gate

**Files:**
- Modify: `scripts/verify.sh`
- Verify: `tests/test_tdp_pool_quota_sync.py`, `tests/test_tdp_pool_crud_api.py`, `tests/test_tdp_model_discovery_and_bindings.py`, `tests/test_tasks_dashboard_pool_persona_e2e.py`

- [ ] **Step 1: Register the new test suites in `scripts/verify.sh` `SUITES`**

Add the 4 new test files under a new Section 32 in `scripts/verify.sh` so `bash scripts/verify.sh --full` executes them automatically.

- [ ] **Step 2: Run Browser Verification (Playwright / CDP hermetic browser E2E)**

Pre-flight check `DevToolsActivePort` / bundled Chromium/Chrome binary and run `tests/test_tasks_dashboard_pool_persona_e2e.py` and `tests/test_tasks_ui_enhancements.py`, verifying zero console errors, computed styles (`user-select`, dropdown alignment, 7-column geometry), and interactive workflows.

- [ ] **Step 3: Run full `scripts/verify.sh --full` and `@quality_check`**

Run: `bash scripts/verify.sh --full`
Expected: `PASS — safe to publish` (exit 0).
Run Python quality checks (`ruff format --check`, `ruff check`, `mypy`) and `verify_polyglot_registry.py` where applicable.

- [ ] **Step 4: Final Commit**

```bash
git add scripts/verify.sh
git commit -m "[TASKS_DASHBOARD] Register pool, quota sync, and persona E2E tests in verify.sh"
```
