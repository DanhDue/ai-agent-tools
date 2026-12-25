from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "check-tasks" / "resources" / "scripts"
QUOTA_HTML = (
    REPO_ROOT
    / "skills"
    / "check-quota"
    / "resources"
    / "dashboard"
    / "quota_dashboard.html"
)
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.append(str(REPO_ROOT / "scripts"))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import agy_profile_pool  # noqa: E402
import check_tasks  # noqa: E402
import model_discovery  # noqa: E402
import tasks_server  # noqa: E402
from tests.test_rsdh_tasks_dashboard_ui import (  # noqa: E402
    _NODE_CDP_HELPER,
    _resolve_chrome_binary,
    _run_node_script,
)


def _init_git_repo(repo_dir: Path) -> Path:
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "config", "user.email", "test@test.local"], cwd=repo_dir, check=True
    )
    subprocess.run(
        ["git", "config", "user.name", "Test User"], cwd=repo_dir, check=True
    )
    (repo_dir / "README.md").write_text(f"# {repo_dir.name}\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "Initial commit"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )
    return repo_dir


def test_tasks_dashboard_pool_quota_sync_and_persona_selector_e2e(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chrome_bin = _resolve_chrome_binary()
    if not chrome_bin:
        pytest.skip("Headless Chrome/Chromium binary not available")

    homes = tmp_path / "antigravity_homes"
    (homes / "danhdue" / ".gemini").mkdir(parents=True)
    (homes / "mau" / ".gemini").mkdir(parents=True)
    d3 = tmp_path / ".d3nexus"
    d3.mkdir(parents=True)
    # Start with empty pool so test also proves empty pool card still renders + Add Profile
    (d3 / "agy_profiles.json").write_text(
        json.dumps({"schema_version": 1, "pool": []}), encoding="utf-8"
    )
    (d3 / "agy_profile_leases.json").write_text(
        json.dumps({"schema_version": 1, "profiles": {}}), encoding="utf-8"
    )
    # A cross-cli alias as written by the pre-1.44.1 provider-switch bug; it sorts first under claude.
    stale_alias = {
        "cli": "claude",
        "id": "gemini-4-argon-medium",
        "efforts": ["medium"],
    }
    (d3 / "personas.json").write_text(
        json.dumps({"schema_version": 1, "models": {"claude-argon": stale_alias}}),
        encoding="utf-8",
    )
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
                            {"effort": "medium"},
                            {"effort": "high"},
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    ws = tmp_path / "workspace"
    _init_git_repo(ws / "demo_repo")
    check_tasks.save_tracked_projects(
        [{"name": "demo_repo", "path": str((ws / "demo_repo").resolve())}], ws
    )

    quota_html_text = QUOTA_HTML.read_text(encoding="utf-8")
    assert "function notifyParentQuotaRefreshed" in quota_html_text
    assert "action: 'quota_refreshed'" in quota_html_text

    future_5h = (datetime.now(timezone.utc) + timedelta(hours=4)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    future_wk = (datetime.now(timezone.utc) + timedelta(days=4)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("REAL_HOME", str(tmp_path))
    monkeypatch.setenv("D3NEXUS_AGY_POOL_HOME", str(tmp_path))
    monkeypatch.setattr(
        tasks_server,
        "_load_cached_quota_profiles_map",
        lambda *_args, **_kwargs: {
            "mau": {
                "tier": "PRO",
                "status": "ACTIVE",
                "gemini5h": {"fraction": 0.42, "resetTime": future_5h},
                "geminiWeekly": {"fraction": 0.80, "resetTime": future_wk},
            },
            "danhdue": {
                "tier": "PRO",
                "status": "ACTIVE",
                "gemini5h": {"fraction": 0.90, "resetTime": future_5h},
                "geminiWeekly": {"fraction": 0.60, "resetTime": future_wk},
            },
        },
    )
    monkeypatch.setattr(
        model_discovery,
        "_default_agy_scanner",
        lambda prof, **_kw: (
            ["gemini-4-carbon-low", "gemini-4-carbon-medium", "gemini-4-carbon-high"]
            if prof == "danhdue"
            else ["gemini-4-hydrogen-high"]
        ),
    )
    monkeypatch.setattr(
        model_discovery,
        "_default_claude_scanner",
        lambda *_a, **_kw: ["Claude Opus 5.5", "Claude Sonnet 4.6"],
    )
    monkeypatch.setattr(
        model_discovery, "_default_codex_scanner", lambda *_a, **_kw: []
    )

    srv = tasks_server.TasksServer(
        port=0,
        workspace_root=ws,
        pid_file=tmp_path / "srv.pid",
        agy_pool_real_home=tmp_path,
    )
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()

    cdp_helper = tmp_path / "cdp_helper.mjs"
    cdp_helper.write_text(_NODE_CDP_HELPER, encoding="utf-8")
    url = f"http://127.0.0.1:{srv.server_port}/"

    # Helper path so node can trigger an external leases update mid-test via a tiny flag or we do it from Python?
    # Better: use a two-phase script OR expose nothing in prod — we run phase 1, update leases from Python, run phase 2, OR test postMessage + poll with live server by doing 2 short CDP sessions or updating via /api? Wait: single CDP session can check quota sync via an explicit helper file? No! Actually 2 CDP runs against the same running server is super fast (<2s) and 100% pure!

    phase1 = rf"""
import assert from 'node:assert/strict';
import {{ launchHeadlessChromeCdp }} from {json.dumps(str(cdp_helper))};

async function waitFor(cdp, expr, label, timeoutMs = 10000) {{
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {{
    const val = await cdp.evaluate(expr);
    if (val) return val;
    await new Promise((r) => setTimeout(r, 80));
  }}
  throw new Error('Timed out waiting for: ' + label);
}}

const cdp = await launchHeadlessChromeCdp({json.dumps(chrome_bin)});
try {{
  await cdp.send('Page.enable');
  await cdp.send('Page.addScriptToEvaluateOnNewDocument', {{
    source: "window.__pageErrors = []; window.addEventListener('error', (e) => window.__pageErrors.push(e.message)); window.addEventListener('unhandledrejection', (e) => window.__pageErrors.push(String(e.reason)));",
  }});
  await cdp.send('Emulation.setDeviceMetricsOverride', {{
    width: 1440,
    height: 1100,
    deviceScaleFactor: 1,
    mobile: false,
  }});
  await cdp.send('Page.navigate', {{ url: {json.dumps(url)} }});
  await waitFor(
    cdp,
    `Boolean(document.querySelector('#agy-profiles-demo_repo') && document.querySelector('#persona-bindings-demo_repo'))`,
    'Initial pool and persona cards render even when pool is empty',
  );

  // 1. Add Profile button is top-right of Agy Profile Pool card
  const addBtnGeom = await cdp.evaluate(`(() => {{
    const card = document.getElementById('agy-profiles-demo_repo');
    const title = card.querySelector('.agy-pool-title');
    const btn = document.getElementById('btn-add-agy-profile-demo_repo');
    if (!card || !title || !btn) return null;
    const tRect = title.getBoundingClientRect();
    const bRect = btn.getBoundingClientRect();
    const cRect = card.getBoundingClientRect();
    return {{
      titleRight: tRect.right,
      btnLeft: bRect.left,
      btnRight: bRect.right,
      cardRight: cRect.right,
      btnTop: bRect.top,
      titleTop: tRect.top,
      width: bRect.width,
      height: bRect.height,
    }};
  }})()`);
  assert.ok(addBtnGeom, 'Top-right Add Profile button and title must exist');
  assert.ok(addBtnGeom.btnLeft > addBtnGeom.titleRight, 'Add Profile button must be to the right of title');
  assert.ok(addBtnGeom.btnRight <= addBtnGeom.cardRight + 2, 'Add Profile button must sit inside card right edge');
  assert.ok(Math.abs(addBtnGeom.btnTop - addBtnGeom.titleTop) <= 16, 'Add Profile button must align vertically with header');

  // Open Add Profile modal and add "mau"
  await cdp.evaluate(`document.getElementById('btn-add-agy-profile-demo_repo').click()`);
  await waitFor(
    cdp,
    `(() => {{
      const m = document.getElementById('modal-add-agy-profile');
      const sel = document.getElementById('add-agy-profile-select');
      return Boolean(m && m.style.display === 'flex' && sel && Array.from(sel.options).some(o => o.value === 'mau'));
    }})()`,
    'Add Profile modal populated from antigravity_homes',
  );
  await cdp.evaluate(`(() => {{
    const sel = document.getElementById('add-agy-profile-select');
    sel.value = 'mau';
    sel.dispatchEvent(new Event('change', {{ bubbles: true }}));
    document.getElementById('btn-submit-add-agy-profile').click();
  }})()`);
  await waitFor(
    cdp,
    `Boolean(document.querySelector('#agy-profiles-demo_repo tr[data-agy-profile-row="mau"]'))`,
    'mau appears in pool table after add',
  );

  // Also add danhdue so we have 2 profiles in pool
  await cdp.evaluate(`document.getElementById('btn-add-agy-profile-demo_repo').click()`);
  await waitFor(
    cdp,
    `Boolean(document.getElementById('modal-add-agy-profile')?.style.display === 'flex' && Array.from(document.getElementById('add-agy-profile-select').options).some(o => o.value === 'danhdue'))`,
    'danhdue available in Add Profile modal',
  );
  await cdp.evaluate(`(() => {{
    const sel = document.getElementById('add-agy-profile-select');
    sel.value = 'danhdue';
    document.getElementById('btn-submit-add-agy-profile').click();
  }})()`);
  await waitFor(
    cdp,
    `Boolean(document.querySelector('#agy-profiles-demo_repo tr[data-agy-profile-row="danhdue"]'))`,
    'danhdue appears in pool table after add',
  );

  // Verify mau seeded quota_5h 42% immediately
  const mauPct = await cdp.evaluate(`document.querySelector('#agy-profiles-demo_repo tr[data-agy-profile-row="mau"] [data-agy-col="quota-5h"] [data-quota-window="5h"]')?.getAttribute('data-quota-pct')`);
  assert.equal(mauPct, '42');

  // 2. Long click on pool table applies user-select: none while holding and reveals remove buttons next to profile names
  await cdp.evaluate(`(() => {{
    const td = document.querySelector('#agy-profiles-demo_repo tr[data-agy-profile-row="mau"] td[data-agy-col="profile"]');
    const r = td.getBoundingClientRect();
    td.dispatchEvent(new PointerEvent('pointerdown', {{ bubbles: true, button: 0, clientX: r.left + 8, clientY: r.top + 8 }}));
  }})()`);
  const whileHoldingUserSelect = await cdp.evaluate(`getComputedStyle(document.getElementById('agy-profiles-demo_repo')).userSelect`);
  assert.equal(whileHoldingUserSelect, 'none', 'Pool card must enforce user-select: none during 500ms press');

  await waitFor(
    cdp,
    `Boolean(document.querySelector('#agy-profiles-demo_repo td[data-agy-col="profile"] .agy-profile-remove-btn[data-remove-agy-profile="mau"]'))`,
    'Long click reveals remove button inside profile name cell',
  );
  await cdp.evaluate(`(() => {{
    const td = document.querySelector('#agy-profiles-demo_repo tr[data-agy-profile-row="mau"] td[data-agy-col="profile"]');
    td.dispatchEvent(new PointerEvent('pointerup', {{ bubbles: true, button: 0 }}));
  }})()`);
  const colsDuringEdit = await cdp.evaluate(`Array.from(document.querySelector('#agy-profiles-demo_repo tr[data-agy-profile-row="mau"]').children).map(td => td.getAttribute('data-agy-col'))`);
  assert.deepEqual(colsDuringEdit, ['profile', 'status', 'priority', 'concurrency', 'quota-5h', 'quota-weekly', 'task']);

  // Click remove on mau -> removes mau from table
  await cdp.evaluate(`document.querySelector('#agy-profiles-demo_repo .agy-profile-remove-btn[data-remove-agy-profile="mau"]').click()`);
  await waitFor(
    cdp,
    `!document.querySelector('#agy-profiles-demo_repo tr[data-agy-profile-row="mau"]')`,
    'Removing mau deletes row from pool table',
  );

  // Escape exits edit mode
  await cdp.evaluate(`document.dispatchEvent(new KeyboardEvent('keydown', {{ key: 'Escape', bubbles: true }}))`);
  await waitFor(
    cdp,
    `document.querySelectorAll('#agy-profiles-demo_repo .agy-profile-remove-btn').length === 0`,
    'Escape exits pool edit mode',
  );

  // 4. Persona Bindings: select agy profile (danhdue), click Rescan, switch Programmer to codex gpt-6.2-sol high
  await waitFor(
    cdp,
    `Boolean(document.querySelector('#persona-bindings-demo_repo select.select-persona-agy-profile') && document.querySelector('#persona-bindings-demo_repo button[data-action="rescan-persona-models"]'))`,
    'Persona Bindings header controls render',
  );
  await cdp.evaluate(`(() => {{
    const pSel = document.querySelector('#persona-bindings-demo_repo select.select-persona-agy-profile');
    pSel.value = 'danhdue';
    pSel.dispatchEvent(new Event('change', {{ bubbles: true }}));
    document.querySelector('#persona-bindings-demo_repo button[data-action="rescan-persona-models"]').click();
  }})()`);
  await waitFor(
    cdp,
    `(() => {{
      const cliSel = document.querySelector('#persona-bindings-demo_repo select.select-persona-cli[data-persona="programmer"]');
      if (!cliSel) return false;
      return Boolean(
        window.personaModelsCatalog?.models_by_cli?.agy?.some(m => m.id === 'gemini-4-carbon-{{effort}}') &&
        window.personaModelsCatalog?.models_by_cli?.claude?.some(m => m.id === 'claude-opus-5-5') &&
        window.personaModelsCatalog?.models_by_cli?.codex?.some(m => m.id === 'gpt-6.2-sol')
      );
    }})()`,
    'Rescan updates catalog with chosen agy profile + codex + claude',
  );

  // The stale claude-argon alias sorts first; a switch must default to a model claude reported.
  const orchSwitch = await cdp.evaluate(`(() => {{
    const cliSel = document.querySelector('#persona-bindings-demo_repo select.select-persona-cli[data-persona="orchestrator"]');
    cliSel.focus();
    cliSel.value = 'claude';
    cliSel.dispatchEvent(new Event('change', {{ bubbles: true }}));
    const mSel = document.querySelector('#persona-bindings-demo_repo select.select-persona-model[data-persona="orchestrator"]');
    const picked = (window.personaModelsCatalog?.models_by_cli?.claude || []).find(m => m.id === mSel?.value);
    return {{ value: mSel?.value || '', first: mSel?.options[0]?.value || '', source: picked?.source || '' }};
  }})()`);
  assert.equal(orchSwitch.first, 'gemini-4-argon-medium', 'Seeded stale alias must sort first under claude');
  assert.ok(
    orchSwitch.source && orchSwitch.source !== 'catalogue',
    `Provider switch must default to a model claude reported, got ${{orchSwitch.value}} (${{orchSwitch.source}})`,
  );

  // A real pick leaves the select focused; the lists must still redraw at once.
  const afterCliSwitch = await cdp.evaluate(`(() => {{
    const cliSel = document.querySelector('#persona-bindings-demo_repo select.select-persona-cli[data-persona="programmer"]');
    cliSel.focus();
    cliSel.value = 'codex';
    cliSel.dispatchEvent(new Event('change', {{ bubbles: true }}));
    const mSel = document.querySelector('#persona-bindings-demo_repo select.select-persona-model[data-persona="programmer"]');
    return {{ value: mSel?.value || '', options: Array.from(mSel?.options || []).map(o => o.value) }};
  }})()`);
  assert.ok(afterCliSwitch.options.includes('gpt-6.2-sol'), `Switching CLI to codex must list codex models at once, got ${{JSON.stringify(afterCliSwitch.options)}}`);
  assert.ok(
    !afterCliSwitch.options.some(v => v.startsWith('gemini-')),
    `codex model list must not carry the previous agy model, got ${{JSON.stringify(afterCliSwitch.options)}}`,
  );
  await waitFor(
    cdp,
    `Boolean(document.querySelector('#persona-bindings-demo_repo select.select-persona-model[data-persona="programmer"] option[value="gpt-6.2-sol"]'))`,
    'Switching CLI to codex populates gpt-6.2-sol option',
  );
  await cdp.evaluate(`(() => {{
    const mSel = document.querySelector('#persona-bindings-demo_repo select.select-persona-model[data-persona="programmer"]');
    mSel.focus();
    mSel.value = 'gpt-6.2-sol';
    mSel.dispatchEvent(new Event('change', {{ bubbles: true }}));
  }})()`);
  await waitFor(
    cdp,
    `(() => {{
      const e = document.querySelector('#persona-bindings-demo_repo select.select-persona-effort[data-persona="programmer"]');
      return Boolean(e && Array.from(e.options).map(o => o.value).join(',') === 'low,medium,high');
    }})()`,
    'Effort list follows the chosen model without waiting for a poll',
    2000,
  );
  await waitFor(
    cdp,
    `(() => {{
      const s = document.querySelector('#persona-bindings-demo_repo select.select-persona-model[data-persona="programmer"]');
      return Boolean(s && s.value === 'gpt-6.2-sol' && s.getBoundingClientRect().width <= 140);
    }})()`,
    'Selecting gpt-6.2-sol updates binding and shrinks select width',
  );

  const compactGeom = await cdp.evaluate(`(() => {{
    const panel = document.getElementById('orchestration-panel-demo_repo');
    const personaCard = document.getElementById('persona-bindings-demo_repo');
    const checkpointCard = panel ? panel.children[1] : null;
    const cliSel = document.querySelector('#persona-bindings-demo_repo select.select-persona-cli[data-persona="programmer"]');
    const modelSel = document.querySelector('#persona-bindings-demo_repo select.select-persona-model[data-persona="programmer"]');
    const effSel = document.querySelector('#persona-bindings-demo_repo select.select-persona-effort[data-persona="programmer"]');
    return {{
      personaWidth: personaCard?.getBoundingClientRect().width || 0,
      checkpointWidth: checkpointCard?.getBoundingClientRect().width || 0,
      cliWidth: cliSel?.getBoundingClientRect().width || 0,
      modelWidth: modelSel?.getBoundingClientRect().width || 0,
      effWidth: effSel?.getBoundingClientRect().width || 0,
    }};
  }})()`);
  assert.ok(compactGeom.cliWidth > 0 && compactGeom.cliWidth <= 68, `CLI select should hug provider text tightly, got ${{compactGeom.cliWidth}}px`);
  assert.ok(compactGeom.modelWidth > 0 && compactGeom.modelWidth <= 140, `Model select for 'gpt-6.2-sol' should hug model text tightly, got ${{compactGeom.modelWidth}}px`);
  assert.ok(compactGeom.effWidth > 0 && compactGeom.effWidth <= 74, `Effort select should hug effort text tightly, got ${{compactGeom.effWidth}}px`);
  assert.ok(compactGeom.checkpointWidth >= 580, `Orchestrator Checkpoint (${{compactGeom.checkpointWidth}}px) must receive expanded width (> 580px vs legacy 513px) alongside compact Persona Bindings (${{compactGeom.personaWidth}}px)`);

  const pageErrors = await cdp.evaluate(`window.__pageErrors || []`);
  assert.deepEqual(pageErrors, []);
  console.log(JSON.stringify({{ phase1: 'ok', compactGeom }}));
}} finally {{
  await cdp.close();
}}
"""

    try:
        res1 = _run_node_script(phase1)
        assert res1["phase1"] == "ok"
        persisted_models = json.loads(
            (d3 / "personas.json").read_text(encoding="utf-8")
        ).get("models", {})
        cross_cli = {
            alias: entry
            for alias, entry in persisted_models.items()
            if entry.get("cli") != "agy"
            and str(entry.get("id", "")).startswith("gemini-")
        }
        assert cross_cli == {"claude-argon": stale_alias}, (
            f"agy model registered under another cli: {cross_cli}"
        )

        # 3. Simulate Check Quota refreshing danhdue externally (CLI / separate tab) and postMessage wakeup
        agy_profile_pool.sync_cached_quota(
            "danhdue",
            {
                "status": "ACTIVE",
                "gemini5h": {"fraction": 0.33, "resetTime": future_5h},
                "geminiWeekly": {"fraction": 0.77, "resetTime": future_wk},
            },
            real_home=tmp_path,
        )
        # Also seed a live lease on danhdue to test UI error handling when removing leased profile
        leases_path = d3 / "agy_profile_leases.json"
        leases_doc = json.loads(leases_path.read_text(encoding="utf-8"))
        leases_doc["profiles"]["danhdue"]["leases"] = [
            {
                "lease_id": "lease-e2e",
                "owner_id": "runner-e2e",
                "pid": os.getpid(),
                "host": socket.gethostname(),
                "role": "runner",
                "epic": "demo_epic",
                "task": "task_01",
                "slot": 1,
                "acquired_at": "2026-11-30T11:00:00Z",
                "heartbeat_at": "2099-01-01T00:00:00Z",
            }
        ]
        leases_path.write_text(json.dumps(leases_doc), encoding="utf-8")

        phase2 = rf"""
import assert from 'node:assert/strict';
import {{ launchHeadlessChromeCdp }} from {json.dumps(str(cdp_helper))};

async function waitFor(cdp, expr, label, timeoutMs = 10000) {{
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {{
    const val = await cdp.evaluate(expr);
    if (val) return val;
    await new Promise((r) => setTimeout(r, 80));
  }}
  throw new Error('Timed out waiting for: ' + label);
}}

const cdp = await launchHeadlessChromeCdp({json.dumps(chrome_bin)});
try {{
  await cdp.send('Page.navigate', {{ url: {json.dumps(url)} }});
  await waitFor(
    cdp,
    `Boolean(document.querySelector('#agy-profiles-demo_repo tr[data-agy-profile-row="danhdue"]'))`,
    'Phase 2 danhdue row loaded',
  );
  // Verify Programmer binding persisted across page reload
  const progModel = await cdp.evaluate(`document.querySelector('#persona-bindings-demo_repo select.select-persona-model[data-persona="programmer"]')?.value`);
  assert.equal(progModel, 'gpt-6.2-sol');

  // Verify synced quota 33% appears
  const pct5h = await cdp.evaluate(`document.querySelector('#agy-profiles-demo_repo tr[data-agy-profile-row="danhdue"] [data-agy-col="quota-5h"] [data-quota-window="5h"]')?.getAttribute('data-quota-pct')`);
  assert.equal(pct5h, '33');

  // Verify postMessage quota_refreshed invokes pollDashboard cleanly
  await cdp.evaluate(`(() => {{
    window.__pollCount = 0;
    const orig = window.pollDashboard;
    window.pollDashboard = (...args) => {{ window.__pollCount++; return orig(...args); }};
    window.postMessage({{ action: 'quota_refreshed', profile: 'danhdue' }}, '*');
  }})()`);
  await waitFor(cdp, `window.__pollCount >= 1`, 'postMessage quota_refreshed triggers pollDashboard');

  // Verify removing leased profile shows error toast and keeps row
  await cdp.evaluate(`(() => {{
    window.setAgyPoolEditMode(true);
  }})()`);
  await waitFor(
    cdp,
    `Boolean(document.querySelector('#agy-profiles-demo_repo .agy-profile-remove-btn[data-remove-agy-profile="danhdue"]'))`,
    'Edit mode shows remove button on danhdue',
  );
  await cdp.evaluate(`document.querySelector('#agy-profiles-demo_repo .agy-profile-remove-btn[data-remove-agy-profile="danhdue"]').click()`);
  await waitFor(
    cdp,
    `Boolean(document.getElementById('toast')?.textContent.toLowerCase().includes('live lease'))`,
    'Removing leased profile surfaces live lease error toast',
  );
  assert.ok(await cdp.evaluate(`Boolean(document.querySelector('#agy-profiles-demo_repo tr[data-agy-profile-row="danhdue"]'))`));
  console.log(JSON.stringify({{ phase2: 'ok' }}));
}} finally {{
  await cdp.close();
}}
"""
        res2 = _run_node_script(phase2)
        assert res2["phase2"] == "ok"

        import agy_quota

        assert agy_quota._load_configured_pool_profiles(tmp_path) == ["danhdue"]
        quota_file_url = QUOTA_HTML.resolve().as_uri() + "?no-auto-refresh=1"
        phase3_quota = rf"""
import assert from 'node:assert/strict';
import {{ launchHeadlessChromeCdp }} from {json.dumps(str(cdp_helper))};

const cdp = await launchHeadlessChromeCdp({json.dumps(chrome_bin)});
try {{
  await cdp.send('Page.navigate', {{ url: {json.dumps(quota_file_url)} }});
  const start = Date.now();
  while (Date.now() - start < 8000) {{
    const ok = await cdp.evaluate(`Boolean(document.getElementById('statBtnPool') && typeof syncPoolProfilesList === 'function')`);
    if (ok) break;
    await new Promise((r) => setTimeout(r, 80));
  }}
  const poolState = await cdp.evaluate(`(() => {{
    PROFILES_DATA['danhdue'] = Object.assign({{ status: 'ACTIVE' }}, PROFILES_DATA['danhdue'] || {{}});
    PROFILES_DATA['mau'] = Object.assign({{ status: 'ACTIVE' }}, PROFILES_DATA['mau'] || {{}});
    syncPoolProfilesList(['danhdue']);
    renderAllProfiles();
    const badgeBefore = document.getElementById('statPoolCount')?.textContent || '';
    document.getElementById('statBtnPool').click();
    const filtered = getFilteredProfilesState();
    return {{
      badgeBefore,
      statusFilter: filtered.statusFilter,
      matching: filtered.matchingProfiles,
      isActiveRing: document.getElementById('statBtnPool').classList.contains('ring-2'),
    }};
  }})()`);
  assert.equal(poolState.badgeBefore, '1 Pool Profiles');
  assert.equal(poolState.statusFilter, 'POOL');
  assert.deepEqual(poolState.matching, ['danhdue']);
  assert.equal(poolState.isActiveRing, true);
  console.log(JSON.stringify({{ phase3: 'ok' }}));
}} finally {{
  await cdp.close();
}}
"""
        res3 = _run_node_script(phase3_quota)
        assert res3["phase3"] == "ok"
    finally:
        srv.shutdown()
        srv.server_close()

    # Check quota_dashboard.html posts quota_refreshed on single and global refresh
    q_html = QUOTA_HTML.read_text(encoding="utf-8")
    assert "quota_refreshed" in q_html
    assert "window.parent.postMessage" in q_html
