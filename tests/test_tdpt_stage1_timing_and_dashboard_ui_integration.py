"""Integration tests for TDPT Task 4: Stage 1 epic start-time anchoring.

BDD scenarios covered:
- TDPT-HP-05: Stage 1 spec-only epics are harvested and a relocated spec retains its original git-add author timestamp after a rebase
- TDPT-EC-03: Stage 0 handoff placeholder events and heartbeats are excluded from compute_epic_timing start candidates
- TDPT-AR-01: Done-epic timing preserves the TEET-AR-01 archive skip, excludes .vi.md mirrors, and memoizes git-add lookups across scans
- TDPT-HP-06: Dashboard renders concurrent quality progress bars, null timing fallback, and default verdicted review round in Headless Chrome CDP
- TDPT-FR-01: Dashboard degrades cleanly on legacy quality_active payloads and null epic timing without NaN or console errors
"""

# mypy: disable-error-code="import-not-found"
from __future__ import annotations

from datetime import UTC, datetime
import http.server
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
from typing import Any
from urllib.parse import urlparse

import pytest  # type: ignore[import-not-found]

REPO_ROOT = Path(__file__).resolve().parents[1]
DASHBOARD_HTML = (
    REPO_ROOT
    / "skills"
    / "check-tasks"
    / "resources"
    / "dashboard"
    / "tasks_dashboard.html"
)
SCRIPTS_DIR = REPO_ROOT / "skills" / "check-tasks" / "resources" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import check_tasks  # noqa: E402

_GIT_ENV = {
    **os.environ,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "tdpt",
    "GIT_AUTHOR_EMAIL": "tdpt@example.com",
    "GIT_COMMITTER_NAME": "tdpt",
    "GIT_COMMITTER_EMAIL": "tdpt@example.com",
}
_STAGE0_MSG = "Stage 0: Ready for Stage 1"
_STAGE1_MSG = "Stage 1: Brainstorming design spec"


@pytest.fixture(autouse=True)
def _isolate_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep host Antigravity profile directories out of repository scans."""
    fake_home = tmp_path / "fake_home"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("REAL_HOME", str(fake_home))
    monkeypatch.delenv("AGY_PROFILE", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_PROFILE", raising=False)


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    _write_text(path, "".join(json.dumps(rec) + "\n" for rec in records))


def _git(repo: Path, *args: str, env: dict[str, str] | None = None) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
        env={**_GIT_ENV, **(env or {})},
        timeout=30,
    )
    return proc.stdout


def _commit_all(
    repo: Path, message: str, *, author: str, committer: str | None = None
) -> None:
    _git(repo, "add", "-A")
    _git(
        repo,
        "commit",
        "-q",
        "-m",
        message,
        env={
            "GIT_AUTHOR_DATE": author,
            "GIT_COMMITTER_DATE": committer or author,
        },
    )


def _init_repo(tmp_path: Path) -> Path:
    check_tasks._GIT_FIRST_ADDED_CACHE.clear()
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _write_text(repo / "README.md", "seed\n")
    _commit_all(repo, "seed", author="2026-08-01T00:00:00+00:00")
    return repo


def _spec_text(title: str) -> str:
    """Spec body unique per title, so `git log --follow` copy detection never links two specs."""
    return f"# {title}\n\n" + "".join(f"- {title} requirement {n}\n" for n in range(12))


def _state_text(slug: str, status: str) -> str:
    return (
        f"# Active Epic: {slug}\n- Role: architect | Updated: 2026-12-10 08:00\n\n"
        f"## Recent Decisions Locked:\n- Initialized state snapshot\n\n"
        f"## Repo/Task Status:\n- {status}\n\n"
        f"## Next Immediate Step:\n- Continue task execution\n"
    )


def _entry(summary: Any, slug: str) -> dict[str, Any]:
    for ep in summary.epics:
        if ep.get("slug") == slug:
            return dict(ep)
    raise AssertionError(
        f"epic {slug!r} missing from {[e['slug'] for e in summary.epics]}"
    )


def _build_stage1_repo(tmp_path: Path) -> Path:
    repo = _init_repo(tmp_path)
    specs = repo / "docs" / "superpowers" / "specs"

    _write_text(specs / "2026-12-10-gamma-epic-design.md", _spec_text("Gamma Epic"))
    _write_text(
        repo / ".devtool" / "state" / "gamma_epic.md",
        _state_text("gamma_epic", _STAGE1_MSG),
    )
    _commit_all(repo, "gamma spec", author="2026-12-10T08:00:00+00:00")

    _write_text(specs / "2026-09-16-orphan-spec-design.md", _spec_text("Orphan Spec"))
    _commit_all(repo, "orphan spec", author="2026-09-16T08:00:00+00:00")

    delta_spec = specs / "2026-12-01-delta-epic-design.md"
    _write_text(delta_spec, _spec_text("Delta Epic"))
    _commit_all(
        repo,
        "delta spec",
        author="2026-12-01T09:30:00+00:00",
        committer="2026-12-15T14:00:00+00:00",
    )
    relocated = repo / ".devtool" / "epic" / "delta_epic"
    relocated.mkdir(parents=True)
    _git(
        repo,
        "mv",
        str(delta_spec.relative_to(repo)),
        str((relocated / delta_spec.name).relative_to(repo)),
    )
    _write_text(
        relocated / "delta_epic.md",
        "# Epic: delta_epic\n\n- **Status**: In Progress\n",
    )
    _commit_all(repo, "relocate delta spec", author="2026-12-16T10:00:00+00:00")
    return repo


def test_tdpt_hp_05_stage1_spec_harvest_and_git_add_inception(tmp_path: Path) -> None:
    """[TDPT-HP-05] Stage 1 spec-only epics are harvested; relocated specs keep their original git-add author date."""
    repo = _build_stage1_repo(tmp_path)

    summary = check_tasks.harvest_epics_overview(repo)
    gamma = _entry(summary, "gamma_epic")
    assert gamma["source_kind"] == "spec"
    assert gamma["status"] == "in_progress"
    assert gamma["started_at"] == "2026-12-10T08:00:00+00:00"

    orphan = _entry(summary, "orphan-spec")
    assert orphan["source_kind"] == "spec"
    assert orphan["status"] == "unstarted"

    delta_timing = check_tasks.compute_epic_timing(
        repo, "delta_epic", status="in_progress"
    )
    assert delta_timing["started_at"] == "2026-12-01T09:30:00+00:00"

    meta = check_tasks.scan_repo(
        repo, now_utc=datetime(2026, 12, 21, 12, 0, 0, tzinfo=UTC)
    )
    assert meta.epics_summary is not None
    scanned_gamma = _entry(meta.epics_summary, "gamma_epic")
    assert scanned_gamma["source_kind"] == "spec"
    assert scanned_gamma["status"] == "in_progress"
    assert scanned_gamma["started_at"] == "2026-12-10T08:00:00+00:00"
    assert _entry(meta.epics_summary, "delta_epic")["started_at"] == (
        "2026-12-01T09:30:00+00:00"
    )


@pytest.mark.parametrize(
    ("gate_ts", "expected_start"),
    [
        ("2026-12-10T08:00:00+00:00", "2026-12-01T09:30:00+00:00"),
        ("2026-11-15T00:00:00+00:00", "2026-11-15T00:00:00+00:00"),
    ],
)
def test_tdpt_hp_05_gate_ledger_timestamp_never_suppresses_git_add_lookup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, gate_ts: str, expected_start: str
) -> None:
    """[TDPT-HP-05] Dec 1 git-add < Dec 10 Gate 1 < Dec 21 relocation: the relocated spec's later filesystem time never hides the git-add inception."""
    repo = _build_stage1_repo(tmp_path)
    relocated_spec = repo / ".devtool/epic/delta_epic/2026-12-01-delta-epic-design.md"
    relocation = datetime(2026, 12, 21, 12, 0, 0, tzinfo=UTC).timestamp()
    os.utime(relocated_spec, (relocation, relocation))
    git_log_calls: list[list[str]] = []
    real_run = subprocess.run

    def _spy_run(cmd: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(cmd, list) and "log" in cmd:
            git_log_calls.append([str(part) for part in cmd])
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(check_tasks.subprocess, "run", _spy_run)
    gate = {"gate": 1, "epic": "delta_epic", "timestamp": gate_ts}
    timing = check_tasks.compute_epic_timing(
        repo, "delta_epic", status="in_progress", gate_entries=[gate]
    )

    assert timing["started_at"] == expected_start
    assert len(git_log_calls) == 1


def test_tdpt_ec_03_stage0_placeholders_are_excluded_from_start_candidates(
    tmp_path: Path,
) -> None:
    """[TDPT-EC-03] Stage 0 handoff placeholder events and heartbeats never become started_at."""
    repo = _init_repo(tmp_path)
    logs = repo / ".devtool" / "logs"
    _write_jsonl(
        logs / "events_staged_epic.jsonl",
        [
            {
                "ts": "2026-12-01T06:00:00Z",
                "epic": "staged_epic",
                "message": _STAGE0_MSG,
            },
            {
                "ts": "2026-12-02T10:00:00Z",
                "epic": "staged_epic",
                "message": _STAGE1_MSG,
            },
        ],
    )
    _write_jsonl(
        logs / "events_stage0_only.jsonl",
        [{"ts": "2026-12-03T06:00:00Z", "epic": "stage0_only", "message": _STAGE0_MSG}],
    )
    _write_text(
        repo / ".devtool" / "state" / "stage0_only.heartbeat.json",
        json.dumps(
            {
                "epic_slug": "stage0_only",
                "generation": 1,
                "stage": _STAGE0_MSG,
                "last_event": _STAGE0_MSG,
                "updated_at": "2026-12-03T06:00:05+00:00",
                "events": [
                    {
                        "ts": "2026-12-03T06:00:00Z",
                        "stage": "Stage 0",
                        "message": _STAGE0_MSG,
                    }
                ],
            }
        ),
    )

    staged = check_tasks.compute_epic_timing(repo, "staged_epic", status="in_progress")
    only = check_tasks.compute_epic_timing(repo, "stage0_only", status="in_progress")
    staged_done = check_tasks.compute_epic_timing(repo, "staged_epic", status="done")

    assert staged["started_at"] == "2026-12-02T10:00:00+00:00"
    assert only["started_at"] is None
    assert staged_done["started_at"] == "2026-12-02T10:00:00+00:00"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Stage 0: Ready for Stage 1", True),
        ("  stage0 handoff", True),
        ("Ready for Stage 1", True),
        ("Stage 2: revised after Stage 0 handoff", False),
        ("Stage 01: not a placeholder", False),
        ("Stage 1: Brainstorming design spec", False),
        (None, False),
    ],
)
def test_tdpt_ec_03_stage0_placeholder_match_is_start_anchored(
    text: Any, expected: bool
) -> None:
    """[TDPT-EC-03] Only start-anchored Stage 0 text is a placeholder; mid-sentence mentions are kept."""
    assert check_tasks._is_stage0_placeholder_text(text) is expected


def test_tdpt_ec_03_stage0_only_state_file_is_not_harvested(tmp_path: Path) -> None:
    """[TDPT-EC-03] A Stage 0-only state file with no spec does not create an epic entry."""
    repo = _init_repo(tmp_path)
    _write_text(
        repo / ".devtool" / "state" / "stage0_only.md",
        _state_text("stage0_only", _STAGE0_MSG),
    )
    _write_text(
        repo / ".devtool" / "state" / "finished_epic.md",
        _state_text("finished_epic", "Done"),
    )
    _write_text(
        repo / ".devtool" / "state" / "live_epic.md",
        _state_text("live_epic", "Stage 1: Brainstorming design spec"),
    )

    summary = check_tasks.harvest_epics_overview(repo)

    slugs = {ep["slug"] for ep in summary.epics}
    assert "stage0_only" not in slugs
    assert "finished_epic" not in slugs
    assert _entry(summary, "live_epic")["status"] == "in_progress"


def test_tdpt_ar_01_done_epic_skips_archive_excludes_vi_and_memoizes_git_add(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[TDPT-AR-01] Done-epic timing never reads archived streams, skips .vi.md mirrors, and memoizes git-add lookups."""
    repo = _init_repo(tmp_path)
    specs = repo / "docs" / "superpowers" / "specs"
    _write_text(specs / "2026-11-01-done-epic-design.md", _spec_text("Done Epic"))
    _write_text(specs / "2026-11-02-viet-only-design.vi.md", _spec_text("Viet Only"))
    _write_text(
        repo / ".devtool" / "PROJECT_LEDGER.md",
        "# Project Ledger\n\n- **[2026-11-05] `done-epic`**: Shipped\n",
    )
    archived = repo / ".devtool" / "archive" / "events_done_epic_20261101_1200.jsonl"
    _write_jsonl(
        archived,
        [{"ts": "2026-10-31T10:00:00Z", "epic": "done_epic", "message": _STAGE1_MSG}],
    )
    _commit_all(repo, "done epic", author="2026-11-01T08:00:00+00:00")

    read_calls: list[Path] = []
    real_read = check_tasks._read_stream_events

    def _spy_read(stream_path: Path, norm_target: str, source: str) -> Any:
        read_calls.append(stream_path)
        return real_read(stream_path, norm_target, source)

    git_log_calls: list[list[str]] = []
    real_run = subprocess.run

    def _spy_run(cmd: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(cmd, list) and "log" in cmd:
            git_log_calls.append([str(part) for part in cmd])
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(check_tasks, "_read_stream_events", _spy_read)
    monkeypatch.setattr(check_tasks.subprocess, "run", _spy_run)

    now = datetime(2026, 12, 21, 12, 0, 0, tzinfo=UTC)
    first = check_tasks.scan_repo(repo, now_utc=now)
    first_log_calls = len(git_log_calls)
    second = check_tasks.scan_repo(repo, now_utc=now)

    assert first.epics_summary is not None and second.epics_summary is not None
    assert all(p.name != archived.name for p in read_calls)
    slugs = {ep["slug"] for ep in first.epics_summary.epics}
    assert not any("viet" in slug for slug in slugs)
    assert _entry(first.epics_summary, "done-epic")["status"] == "done"
    assert first_log_calls == 1
    assert len(git_log_calls) == first_log_calls


# ---------------------------------------------------------------------------
# Task 5: dashboard parallel quality progress UI, `!= null` timing fallback,
# and Headless Chrome CDP end-to-end (TDPT-HP-06, TDPT-FR-01)
# ---------------------------------------------------------------------------

_UI_REPO_NAME = "ai-agent-tools"
_UI_REPO_PATH = "/tmp/ws/ai-agent-tools"
_UI_EPIC_SLUG = "alpha_epic"
_UI_WORKTREE = ".worktrees/alpha_epic"
_UI_FALLBACK_START_ISO = "2026-12-10T08:00:00+00:00"
_UI_TIER2_WRAPPER = f"#tier2-execution-epics-wrapper-{_UI_REPO_NAME}"


def _resolve_chrome_binary() -> str:
    """Resolve the provisioned Chrome/Chromium binary for headless CDP tests."""
    env_bin = os.environ.get("CHROME_BIN", "").strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    mac_chrome = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    if mac_chrome.is_file():
        return str(mac_chrome)
    for candidate in ("google-chrome", "chromium", "chromium-browser"):
        resolved = shutil.which(candidate)
        if resolved:
            return resolved
    msg = (
        "Headless Chrome binary not found (checked CHROME_BIN, macOS Chrome, and PATH)"
    )
    raise AssertionError(msg)


def _run_node_script(
    script_source: str, tmp_path: Path, timeout: int = 30
) -> dict[str, Any]:
    """Run an ES-module Node script and parse the last JSON line of its stdout."""
    node_bin = shutil.which("node")
    assert node_bin is not None, "Node.js binary must be installed"
    script_path = tmp_path / "ui_script.mjs"
    script_path.write_text(script_source, encoding="utf-8")
    proc = subprocess.run(
        [node_bin, str(script_path)],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    assert proc.returncode == 0, (
        f"Node script failed (rc={proc.returncode}):\n"
        f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    )
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    assert lines, f"Expected a JSON line on stdout. STDERR:\n{proc.stderr}"
    return json.loads(lines[-1])  # type: ignore[no-any-return]


_NODE_VM_PREAMBLE = r"""
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const html = fs.readFileSync(__HTML_PATH__, 'utf8');
const scriptMatches = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
assert.equal(scriptMatches.length, 1, 'Expected single inline <script> in tasks_dashboard.html');

// Permissive DOM stub: the VM tests exercise pure render functions, not layout.
function makeStub() {
  const handler = {
    get(_target, prop) {
      if (prop === Symbol.toPrimitive) return () => '';
      if (prop === 'length') return 0;
      if (prop === 'then') return undefined;
      return makeStub();
    },
    set() { return true; },
    apply() { return makeStub(); },
    construct() { return makeStub(); },
  };
  return new Proxy(function () {}, handler);
}

function loadDashboard() {
  const consoleErrors = [];
  const storage = new Map();
  const sandbox = {
    window: makeStub(),
    document: makeStub(),
    localStorage: {
      getItem: (k) => (storage.has(k) ? storage.get(k) : null),
      setItem: (k, v) => storage.set(k, String(v)),
      removeItem: (k) => storage.delete(k),
    },
    navigator: {},
    fetch: async () => ({ ok: true, status: 200, json: async () => ({}) }),
    setTimeout() { return 0; },
    clearTimeout() {},
    setInterval() { return 0; },
    clearInterval() {},
    console: { ...console, error: (...args) => consoleErrors.push(args.join(' ')) },
    Math, JSON, Date, Set, Map, Array, Object, String, Number, Boolean, RegExp, Error, Promise, URL, URLSearchParams,
    Event: class Event { constructor(type) { this.type = type; } },
  };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(scriptMatches[0][1], sandbox);
  return { sandbox, consoleErrors };
}
"""


def _build_vm_script(body_js: str) -> str:
    preamble = _NODE_VM_PREAMBLE.replace(
        "__HTML_PATH__", json.dumps(str(DASHBOARD_HTML))
    )
    return preamble + "\n" + body_js


_NODE_CDP_HELPER = r"""
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';

export async function launchHeadlessChromeCdp(chromeBin) {
  const userDataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'tdpt-cdp-'));
  const chrome = spawn(
    chromeBin,
    [
      '--headless=new',
      '--disable-gpu',
      '--no-first-run',
      '--no-default-browser-check',
      '--disable-background-networking',
      '--use-mock-keychain',
      '--password-store=basic',
      '--remote-debugging-port=0',
      `--user-data-dir=${userDataDir}`,
      'about:blank',
    ],
    { stdio: ['ignore', 'ignore', 'pipe'] },
  );

  const killChromeOnExit = () => {
    try { chrome.kill('SIGKILL'); } catch {}
  };
  process.once('exit', killChromeOnExit);

  const exitPromise = new Promise((resolve) => {
    chrome.once('exit', () => {
      process.removeListener('exit', killChromeOnExit);
      resolve();
    });
  });

  const wsEndpoint = await new Promise((resolve, reject) => {
    let stderrBuf = '';
    const timer = setTimeout(() => {
      reject(new Error(`Timed out waiting for Chrome DevTools URL. STDERR:\n${stderrBuf}`));
    }, 15000);
    chrome.stderr.on('data', (chunk) => {
      stderrBuf += chunk.toString('utf8');
      const m = /DevTools listening on (ws:\/\/[^\s]+)/.exec(stderrBuf);
      if (m) {
        clearTimeout(timer);
        resolve(m[1]);
      }
    });
    chrome.once('error', (err) => {
      clearTimeout(timer);
      reject(err);
    });
    chrome.once('exit', (code) => {
      clearTimeout(timer);
      reject(new Error(`Chrome exited prematurely (${code}). STDERR:\n${stderrBuf}`));
    });
  });

  const baseHttpUrl = wsEndpoint.replace(/^ws:/, 'http:').replace(/\/devtools\/browser\/.*$/, '');
  const targets = await (await fetch(`${baseHttpUrl}/json/list`)).json();
  const pageTarget = targets.find((t) => t.type === 'page') || targets[0];
  if (!pageTarget || !pageTarget.webSocketDebuggerUrl) {
    throw new Error(`No page target returned by Chrome DevTools: ${JSON.stringify(targets)}`);
  }

  const ws = new WebSocket(pageTarget.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    ws.addEventListener('open', () => resolve());
    ws.addEventListener('error', (err) => reject(err));
  });

  let nextId = 1;
  const pending = new Map();
  const consoleErrors = [];
  const runtimeExceptions = [];

  ws.addEventListener('message', (event) => {
    const msg = JSON.parse(String(event.data));
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) reject(new Error(JSON.stringify(msg.error)));
      else resolve(msg.result);
      return;
    }
    if (msg.method === 'Runtime.consoleAPICalled' && msg.params?.type === 'error') {
      consoleErrors.push((msg.params.args || []).map((a) => a.value ?? a.description ?? '').join(' '));
    }
    if (msg.method === 'Runtime.exceptionThrown') {
      const details = msg.params?.exceptionDetails;
      runtimeExceptions.push(details?.exception?.description || details?.text || 'Unknown exception');
    }
  });

  function send(method, params = {}) {
    const id = nextId++;
    return new Promise((resolve, reject) => {
      pending.set(id, { resolve, reject });
      ws.send(JSON.stringify({ id, method, params }));
    });
  }

  async function evaluate(expression) {
    const res = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (res.exceptionDetails) {
      throw new Error(`Page evaluation failed: ${JSON.stringify(res.exceptionDetails)}`);
    }
    return res.result?.value;
  }

  async function close() {
    try { ws.close(); } catch {}
    if (!chrome.killed && chrome.exitCode === null) chrome.kill('SIGTERM');
    const forceTimer = setTimeout(() => {
      if (chrome.exitCode === null) {
        try { chrome.kill('SIGKILL'); } catch {}
      }
    }, 3000);
    await exitPromise;
    chrome.stderr.destroy();
    clearTimeout(forceTimer);
    fs.rmSync(userDataDir, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
  }

  await send('Page.enable');
  await send('Runtime.enable');
  return { send, evaluate, close, consoleErrors, runtimeExceptions };
}
"""

_CDP_E2E_SCRIPT = r"""
import assert from 'node:assert/strict';
import { launchHeadlessChromeCdp } from __HELPER_PATH__;

const TIER2 = __TIER2_WRAPPER__;
const banner = `${TIER2} .quality-live-banner`;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const cdp = await launchHeadlessChromeCdp(__CHROME_BIN__);

async function waitFor(expression, label) {
  for (let i = 0; i < 100; i++) {
    if (await cdp.evaluate(expression)) return;
    await sleep(100);
  }
  throw new Error(`Timed out waiting for ${label}`);
}

function measure(selector) {
  return cdp.evaluate(`(() => {
    const el = document.querySelector(${JSON.stringify(selector)});
    if (!el) return null;
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    return {
      w: r.width, h: r.height, display: cs.display, visibility: cs.visibility,
      text: el.textContent.trim(), styleWidth: el.style.width, title: el.getAttribute('title'),
    };
  })()`);
}

function assertVisible(box, label) {
  assert.ok(box, `${label} must exist in the DOM`);
  assert.ok(box.w > 0 && box.h > 0, `${label} must have positive bounding box, got ${box.w}x${box.h}`);
  assert.notEqual(box.display, 'none', `${label} must not be display:none`);
  assert.equal(box.visibility, 'visible', `${label} must be visible`);
}

try {
  await cdp.send('Page.navigate', { url: __URL__ });
  await waitFor(`Boolean(document.querySelector(${JSON.stringify(banner)}))`, 'quality banner render');

  // --- Concurrent quality progress banner ---------------------------------
  const bannerBox = await measure(banner);
  assertVisible(bannerBox, 'quality banner');
  assert.match(bannerBox.text, /2\/4/, 'banner must display completed/total progress');
  assert.doesNotMatch(bannerBox.text, /NaN|undefined/);

  const rowKeys = await cdp.evaluate(
    `Array.from(document.querySelectorAll(${JSON.stringify(banner + ' [data-running-check]')})).map((el) => el.getAttribute('data-running-check'))`,
  );
  assert.deepEqual(rowKeys, ['rust-core:coverage', 'web-quality:e2e']);
  for (const key of rowKeys) {
    assertVisible(await measure(`${banner} [data-running-check="${key}"]`), `running check ${key}`);
  }

  const track = await measure(`${banner} [data-quality-progress-track]`);
  const fill = await measure(`${banner} [data-quality-progress-bar]`);
  assertVisible(track, 'progress track');
  assertVisible(fill, 'progress fill');
  assert.equal(fill.styleWidth, '50%');
  assert.ok(Math.abs(fill.w / track.w - 0.5) < 0.02, `fill/track ratio must be ~0.5, got ${fill.w / track.w}`);

  const cached = await measure(`${banner} [data-quality-cached]`);
  assertVisible(cached, 'cached badge');
  assert.match(cached.text, /1/);

  const worktree = await measure(`${banner} [data-quality-worktree]`);
  assertVisible(worktree, 'worktree badge');
  assert.equal(worktree.title, __WORKTREE__);
  assert.ok(worktree.text.includes('alpha_epic'));

  // --- Null epic timing falls back to repo.active_epic_timing --------------
  const timing = await measure(`${TIER2} [data-epic-timing="alpha_epic"]`);
  assertVisible(timing, 'epic timing');
  const expectedStart = await cdp.evaluate(`(() => {
    const d = new Date(${JSON.stringify(__FALLBACK_START__)});
    const p = (n) => String(n).padStart(2, '0');
    return p(d.getHours()) + ':' + p(d.getMinutes()) + ' ' + p(d.getDate()) + '/' + p(d.getMonth() + 1);
  })()`);
  assert.ok(timing.text.includes(`Start: ${expectedStart}`), `timing "${timing.text}" must show fallback start ${expectedStart}`);
  assert.ok(!timing.text.includes('Start: —'), 'timing must not render the empty placeholder');

  // --- Default verdicted review round -------------------------------------
  await cdp.evaluate(`openEpicHistoryModal(${JSON.stringify(__REPO__)}, ${JSON.stringify(__SLUG__)})`);
  await cdp.evaluate(`switchEpicHistoryTab('principal')`);
  await waitFor(`document.querySelectorAll('#epic-history-body button[data-review-round]').length === 2`, 'principal round tabs');
  const rounds = await cdp.evaluate(`Array.from(document.querySelectorAll('#epic-history-body button[data-review-round]')).map((b) => ({
    round: b.getAttribute('data-review-round'),
    active: b.classList.contains('active'),
    w: b.getBoundingClientRect().width,
    h: b.getBoundingClientRect().height,
  }))`);
  assert.deepEqual(rounds.map((r) => r.round), ['1', '2']);
  assert.deepEqual(rounds.map((r) => r.active), [false, true], 'Round 2 must be active by default');
  assert.ok(rounds.every((r) => r.w > 0 && r.h > 0), 'round tabs must have positive geometry');

  assert.deepEqual(cdp.consoleErrors, [], `Unexpected console errors: ${cdp.consoleErrors}`);
  assert.deepEqual(cdp.runtimeExceptions, [], `Unexpected runtime exceptions: ${cdp.runtimeExceptions}`);
  console.log(JSON.stringify({ status: 'ok', rowKeys, fillRatio: fill.w / track.w, expectedStart }));
} finally {
  await cdp.close();
}
"""


def _parallel_quality_run(now: datetime) -> dict[str, Any]:
    started = (
        datetime.fromtimestamp(now.timestamp() - 12, UTC)
        .replace(microsecond=0)
        .isoformat()
    )
    return {
        "run_id": "run-alpha",
        "epic_slug": _UI_EPIC_SLUG,
        "status": "running",
        "provider": "rust-core",
        "capability": "coverage",
        "step_index": 2,
        "step_total": 4,
        "total_checks": 4,
        "completed_checks": 2,
        "cached_checks": 1,
        "failed_checks": 0,
        "worktree": _UI_WORKTREE,
        "running_checks": [
            {
                "provider": "rust-core",
                "capability": "coverage",
                "label": "Coverage",
                "started_at": started,
            },
            {
                "provider": "web-quality",
                "capability": "e2e",
                "label": "E2E",
                "started_at": started,
            },
        ],
    }


def _ui_tasks_payload(now: datetime) -> dict[str, Any]:
    quality = _parallel_quality_run(now)
    tasks = [
        {
            "id": f"task_{idx:02d}",
            "title": f"Task {idx}",
            "status": "done" if idx <= 2 else "in-progress",
            "priority": "high",
            "epic": _UI_EPIC_SLUG,
        }
        for idx in range(1, 4)
    ]
    return {
        "workspace_root": "/tmp/ws",
        "scanned_at": now.isoformat(),
        "available_profiles": ["danhdue"],
        "repos": [
            {
                "name": _UI_REPO_NAME,
                "path": _UI_REPO_PATH,
                "theme_color": "#b45309",
                "window_title": _UI_REPO_NAME,
                "active_epic": _UI_EPIC_SLUG,
                "active_stage": "Stage 3 Phase 4 (Review)",
                "account_id": "danhdue",
                "prompt": "Running Gate 4 verification",
                "is_human_action_required": False,
                "heartbeat": None,
                "active_epic_timing": {
                    "started_at": _UI_FALLBACK_START_ISO,
                    "ended_at": None,
                },
                "quality_active": quality,
                "quality_runs": [quality],
                "worktrees": [
                    {"path": _UI_REPO_PATH, "branch": "main", "is_dirty": False},
                    {
                        "path": f"{_UI_REPO_PATH}/{_UI_WORKTREE}",
                        "branch": f"epic/{_UI_EPIC_SLUG}",
                        "is_dirty": False,
                        "dirty_file_count": 0,
                    },
                ],
                "task_progress": {
                    "total_tasks": 3,
                    "done_tasks": 2,
                    "in_progress_tasks": 1,
                    "todo_tasks": 0,
                    "percentage": 67,
                    "active_task_name": "Task 3",
                    "tasks": tasks,
                },
                "epics_summary": {
                    "total": 1,
                    "completed": 0,
                    "in_progress": 1,
                    "unstarted": 0,
                    "abandoned": 0,
                    "epics": [
                        {
                            "slug": _UI_EPIC_SLUG,
                            "title": "Alpha Epic",
                            "status": "in_progress",
                            "pic": "danhdue",
                            "task_count": 3,
                            "mtime": 1794550000.0,
                            "last_updated": "2026-12-21T08:00:00Z",
                            "last_updated_human": "1h",
                            "started_at": None,
                            "ended_at": None,
                        }
                    ],
                },
            }
        ],
    }


def _ui_history_payload() -> dict[str, Any]:
    return {
        "success": True,
        "epic": {
            "slug": _UI_EPIC_SLUG,
            "title": "Alpha Epic",
            "status": "in_progress",
            "pic": "danhdue",
            "done_tasks": 2,
            "total_tasks": 3,
        },
        "timeline": [],
        "tasks": [],
        "log_completeness": "full",
        "reviews": {
            "principal": {
                "present": True,
                "round": 2,
                "available_rounds": [1, 2],
                "verdict": "PASS",
                "reviewer": "claude",
                "findings": [],
                "has_raw_output": False,
            },
            "cross_model": {"present": False},
        },
    }


class _DashboardMockServer(http.server.ThreadingHTTPServer):
    """Serves the real tasks_dashboard.html with a fixed mocked repo payload."""

    def __init__(
        self, tasks_payload: dict[str, Any], history_payload: dict[str, Any]
    ) -> None:
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send(self, code: int, content_type: str, body: bytes) -> None:
                self.send_response(code)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _send_json(self, code: int, data: Any) -> None:
                self._send(
                    code, "application/json; charset=utf-8", json.dumps(data).encode()
                )

            def do_GET(self) -> None:
                path = urlparse(self.path).path
                if path == "/":
                    self._send(
                        200, "text/html; charset=utf-8", DASHBOARD_HTML.read_bytes()
                    )
                elif path == "/api/tasks":
                    self._send_json(200, tasks_payload)
                elif path == "/api/profiles":
                    self._send_json(200, {"profiles": ["danhdue"]})
                elif path == "/api/epic/history":
                    self._send_json(200, history_payload)
                else:
                    self._send_json(404, {"success": False, "error": "not found"})

        super().__init__(("127.0.0.1", 0), Handler)


def test_tdpt_hp_06_node_vm_parallel_banner_and_null_timing_fallback(
    tmp_path: Path,
) -> None:
    """[TDPT-HP-06] [Tier C - Integration] Banner renders concurrent running_checks, 50% bar, badges, and null timing falls back to active_epic_timing."""
    script = _build_vm_script(
        r"""
const { sandbox, consoleErrors } = loadDashboard();
const startedAt = new Date(Date.now() - 12000).toISOString();
const makeRepo = (overrides = {}) => ({
  name: 'ai-agent-tools',
  path: '/tmp/ws/ai-agent-tools',
  active_epic: 'alpha_epic',
  active_epic_timing: { started_at: '2026-12-10T08:00:00+00:00', ended_at: null },
  quality_active: {
    run_id: 'run-alpha', epic_slug: 'alpha_epic', status: 'running',
    provider: 'rust-core', capability: 'coverage', step_index: 2, step_total: 4,
    total_checks: 4, completed_checks: 2, cached_checks: 1, failed_checks: 0,
    worktree: '.worktrees/alpha_epic',
    running_checks: [
      { provider: 'rust-core', capability: 'coverage', label: 'Coverage', started_at: startedAt },
      { provider: 'web-quality', capability: 'e2e', label: 'E2E', started_at: startedAt },
    ],
    ...overrides,
  },
});
const render = (repo) => sandbox.renderLiveTelemetryBanner(repo, 'alpha_epic', true);

// 1. Concurrent rows, completed/total, 50% bar, cached pill, non-root worktree badge
const parallel = render(makeRepo());
assert.doesNotMatch(parallel, /NaN|undefined/);
const keys = [...parallel.matchAll(/data-running-check="([^"]+)"/g)].map((m) => m[1]);
assert.deepEqual(keys, ['rust-core:coverage', 'web-quality:e2e']);
assert.match(parallel, /2\/4/);
assert.match(parallel, /data-quality-progress-bar[^>]*width: 50%/);
assert.match(parallel, /data-quality-cached/);
assert.doesNotMatch(parallel, /data-quality-failed/, 'failed pill is omitted when failed_checks is 0');
assert.match(parallel, /data-quality-worktree="\.worktrees\/alpha_epic"/);
const elapsed = [...parallel.matchAll(/data-running-check-elapsed="(\d+)"/g)].map((m) => Number(m[1]));
assert.equal(elapsed.length, 2);
assert.ok(elapsed.every((s) => s >= 12 && s < 120), `per-check elapsed seconds, got ${elapsed}`);

// 2. Failed pill appears only when failed_checks > 0; cached pill disappears at 0
const failed = render(makeRepo({ failed_checks: 2, cached_checks: 0 }));
assert.match(failed, /data-quality-failed/);
assert.doesNotMatch(failed, /data-quality-cached/);

// 3. Worktree badge is omitted when the normalized worktree equals repo.path
for (const rootWorktree of ['/tmp/ws/ai-agent-tools', '/tmp/ws/ai-agent-tools/']) {
  assert.doesNotMatch(render(makeRepo({ worktree: rootWorktree })), /data-quality-worktree/);
}

// 4. completed_checks above total_checks is clamped to 100%
assert.match(render(makeRepo({ completed_checks: 9 })), /data-quality-progress-bar[^>]*width: 100%/);

// 5. Null epic timing falls back to repo.active_epic_timing (!= null)
const meta = sandbox.resolveEpicTimingMeta(
  makeRepo(),
  'alpha_epic',
  { slug: 'alpha_epic', status: 'in_progress', started_at: null, ended_at: null },
  'doing',
  Date.parse('2026-12-10T09:30:00+00:00'),
);
assert.equal(meta.hasValidStart, true);
assert.equal(meta.startedAt, '2026-12-10T08:00:00+00:00');
assert.equal(meta.isRunning, true);
assert.equal(meta.durationText, '1h 30m');

// 6. Real epic timing still wins over the repo fallback
const own = sandbox.resolveEpicTimingMeta(
  makeRepo(),
  'alpha_epic',
  { slug: 'alpha_epic', status: 'in_progress', started_at: '2026-12-09T08:00:00+00:00', ended_at: null },
  'doing',
  Date.parse('2026-12-09T08:10:00+00:00'),
);
assert.equal(own.startedAt, '2026-12-09T08:00:00+00:00');

assert.deepEqual(consoleErrors, []);
console.log(JSON.stringify({ status: 'ok' }));
"""
    )
    assert _run_node_script(script, tmp_path)["status"] == "ok"


def test_tdpt_fr_01_node_vm_legacy_quality_and_null_timing_degrade_cleanly(
    tmp_path: Path,
) -> None:
    """[TDPT-FR-01] [Tier C - Integration] Legacy quality_active payloads and null epic timing degrade cleanly without NaN or console errors."""
    script = _build_vm_script(
        r"""
const { sandbox, consoleErrors } = loadDashboard();
const repo = {
  name: 'ai-agent-tools',
  path: '/tmp/ws/ai-agent-tools',
  active_epic: 'alpha_epic',
  quality_active: {
    run_id: 'legacy', epic_slug: 'alpha_epic', status: 'running',
    provider: 'python-quality', capability: 'lint', step_index: 1, step_total: 3,
  },
};

const banner = sandbox.renderLiveTelemetryBanner(repo, 'alpha_epic', true);
assert.doesNotMatch(banner, /NaN|undefined/);
assert.match(banner, /width: 33%/);
assert.match(banner, /\(1\/3\)/);
assert.match(banner, /python-quality/);
assert.doesNotMatch(banner, /data-running-check|data-quality-worktree|data-quality-cached|data-quality-failed/);

const meta = sandbox.resolveEpicTimingMeta(
  repo, 'alpha_epic', { slug: 'alpha_epic', started_at: null, ended_at: null }, 'doing',
);
assert.equal(meta.hasValidStart, false);
assert.equal(meta.durationText, '—');
assert.equal(meta.startShort, '—');
const inline = sandbox.renderEpicTimingInlineHtml('alpha_epic', meta);
assert.doesNotMatch(inline, /NaN|undefined/);

assert.deepEqual(consoleErrors, []);
console.log(JSON.stringify({ status: 'ok' }));
"""
    )
    assert _run_node_script(script, tmp_path)["status"] == "ok"


def test_tdpt_hp_06_headless_chrome_cdp_parallel_banner_and_timing(
    tmp_path: Path,
) -> None:
    """[TDPT-HP-06] [Tier C - Integration] Headless Chrome CDP renders concurrent quality bars, null timing fallback, and default Round 2 with real layout geometry."""
    chrome_bin = _resolve_chrome_binary()
    now = datetime.now(UTC)
    server = _DashboardMockServer(_ui_tasks_payload(now), _ui_history_payload())
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    helper_path = tmp_path / "cdp_helper.mjs"
    helper_path.write_text(_NODE_CDP_HELPER, encoding="utf-8")
    script = (
        _CDP_E2E_SCRIPT.replace("__HELPER_PATH__", json.dumps(str(helper_path)))
        .replace("__CHROME_BIN__", json.dumps(chrome_bin))
        .replace("__URL__", json.dumps(f"http://127.0.0.1:{server.server_port}/"))
        .replace("__TIER2_WRAPPER__", json.dumps(_UI_TIER2_WRAPPER))
        .replace("__WORKTREE__", json.dumps(_UI_WORKTREE))
        .replace("__FALLBACK_START__", json.dumps(_UI_FALLBACK_START_ISO))
        .replace("__REPO__", json.dumps(_UI_REPO_NAME))
        .replace("__SLUG__", json.dumps(_UI_EPIC_SLUG))
    )
    try:
        result = _run_node_script(script, tmp_path, timeout=90)
    finally:
        server.shutdown()
        server.server_close()

    assert result["status"] == "ok"
    assert result["rowKeys"] == ["rust-core:coverage", "web-quality:e2e"]
