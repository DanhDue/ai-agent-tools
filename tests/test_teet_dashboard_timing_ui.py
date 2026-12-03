"""Node VM DOM integration tests for inline epic execution timing in tasks_dashboard.html.

Covers BDD Scenarios:
- TEET-HP-02: Dashboard renders Start, End Running, and live Duration inline to the right of PIC on Doing epic cards
- TEET-EC-03: Duration formatter handles sub-minute, minute, multi-hour, multi-day, and negative spans deterministically
- TEET-ST-02: Optimistic Pending, Cancel, and Resume transitions freeze and unfreeze End time immediately and roll back on server error
- TEET-AR-02: buildTier2Sig includes started_at and ended_at boundaries while excluding volatile duration_seconds
- TEET-FR-02: Dashboard renders safe placeholder dashes and escapes untrusted strings when started_at is null or unparseable
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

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


def _run_node_with_tz(
    script_source: str,
    tz: str = "Asia/Ho_Chi_Minh",
    timeout: int = 30,
) -> dict[str, Any]:
    """Execute a Node.js verification script under a deterministic TZ and parse JSON stdout."""
    node_bin = shutil.which("node")
    assert node_bin is not None, "Node.js binary must be installed"

    with tempfile.NamedTemporaryFile(
        mode="w",
        suffix=".mjs",
        encoding="utf-8",
        delete=False,
    ) as tmp_file:
        tmp_file.write(script_source)
        script_path = Path(tmp_file.name)

    env = {**os.environ, "TZ": tz}
    try:
        proc = subprocess.run(
            [node_bin, str(script_path)],
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
            check=False,
        )
    finally:
        script_path.unlink(missing_ok=True)

    assert proc.returncode == 0, (
        f"Node script failed (rc={proc.returncode}):\n"
        f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    )
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    assert lines, (
        f"Expected JSON line on stdout, got empty output. STDERR:\n{proc.stderr}"
    )
    return json.loads(lines[-1])  # type: ignore[no-any-return]


_NODE_DOM_HARNESS_PREAMBLE = r"""
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const HTML_PATH = __HTML_PATH__;
const html = fs.readFileSync(HTML_PATH, 'utf8');
const scriptMatches = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
assert.equal(scriptMatches.length, 1, 'Expected single inline <script> in tasks_dashboard.html');
const dashboardScript = scriptMatches[0][1];

function decodeBasicEntities(str) {
  return String(str || '')
    .replace(/&quot;/g, '"')
    .replace(/&#039;/g, "'")
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&amp;/g, '&');
}

function createClassList() {
  const classes = new Set();
  return {
    add(...items) { items.forEach((c) => classes.add(c)); },
    remove(...items) { items.forEach((c) => classes.delete(c)); },
    contains(c) { return classes.has(c); },
    toggle(c) {
      if (classes.has(c)) { classes.delete(c); return false; }
      classes.add(c);
      return true;
    },
    toString() { return [...classes].join(' '); },
  };
}

function matchesSimpleSelector(el, simple) {
  let rest = simple.trim();
  if (!rest) return false;
  const tagMatch = rest.match(/^([a-zA-Z0-9]+)/);
  if (tagMatch) {
    if (el.tagName.toLowerCase() !== tagMatch[1].toLowerCase()) return false;
    rest = rest.slice(tagMatch[1].length);
  }
  const tokenRegex = /\.([a-zA-Z0-9_-]+)|\[([a-zA-Z0-9_-]+)(?:=(?:'([^']*)'|"([^"]*)"))?\]/g;
  let consumed = 0;
  let m;
  while ((m = tokenRegex.exec(rest)) !== null) {
    if (m.index !== consumed) return false;
    consumed = tokenRegex.lastIndex;
    if (m[1]) {
      if (!el.classList.contains(m[1])) return false;
    } else if (m[2]) {
      const attrName = m[2];
      const expected = m[3] !== undefined ? m[3] : m[4];
      if (expected === undefined) {
        if (!el.hasAttribute(attrName)) return false;
      } else if (el.getAttribute(attrName) !== expected) {
        return false;
      }
    }
  }
  return consumed === rest.length;
}

class FakeElement {
  constructor(tagName = 'div', id = '') {
    this.tagName = tagName.toUpperCase();
    this.id = id;
    this.style = { display: '', overflow: '', color: '' };
    this.dataset = {};
    this.attributes = {};
    this.classList = createClassList();
    this.listeners = new Map();
    this.children = [];
    this.parentNode = null;
    this._innerHTML = '';
    this._explicitText = null;
    this.value = '';
    this.scrollTop = 0;
    this.scrollLeft = 0;
    this.contentWindow = null;
    this._doc = null;
  }

  set className(val) {
    this.classList = createClassList();
    String(val || '').split(/\s+/).filter(Boolean).forEach((c) => this.classList.add(c));
  }
  get className() {
    return this.classList.toString();
  }

  set textContent(val) {
    this._explicitText = String(val);
    this._innerHTML = String(val);
    this.children = [];
  }
  get textContent() {
    if (this._explicitText !== null) return this._explicitText;
    return decodeBasicEntities(this._innerHTML.replace(/<[^>]+>/g, ''));
  }

  setAttribute(k, v) {
    const decoded = decodeBasicEntities(v);
    this.attributes[k] = decoded;
    if (k === 'id') this.id = decoded;
    if (k === 'class') this.className = decoded;
    if (k.startsWith('data-')) {
      const camel = k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
      this.dataset[camel] = decoded;
    }
  }
  getAttribute(k) {
    if (k === 'id') return this.id || null;
    if (k === 'class') return this.className || null;
    if (k in this.attributes) return this.attributes[k];
    if (k.startsWith('data-')) {
      const camel = k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
      return camel in this.dataset ? this.dataset[camel] : null;
    }
    return null;
  }
  hasAttribute(k) { return this.getAttribute(k) !== null; }

  getBoundingClientRect() {
    return { top: 0, left: 0, right: 0, bottom: 0, width: 0, height: 0 };
  }

  addEventListener(type, fn) {
    if (!this.listeners.has(type)) this.listeners.set(type, []);
    this.listeners.get(type).push(fn);
  }
  contains(node) {
    if (node === this) return true;
    return this.children.some((c) => c.contains(node));
  }
  appendChild(child) {
    child.parentNode = this;
    child._doc = this._doc;
    this.children.push(child);
    if (this._doc && child.id) this._doc._byId.set(child.id, child);
    return child;
  }

  set innerHTML(markup) {
    this._explicitText = null;
    this._innerHTML = String(markup || '');
    this.children = [];
    if (!this._doc) return;
    const cleanHtml = this._innerHTML.replace(/<!--[\s\S]*?-->/g, '');
    const voidTags = new Set(['input', 'br', 'hr', 'img', 'meta', 'link']);
    const tokenRegex = /<(\/?)([a-zA-Z0-9]+)\b((?:[^>"']|"[^"]*"|'[^']*')*)>/g;
    const stack = [{ el: this, tag: this.tagName.toLowerCase(), innerStart: 0 }];
    let m;
    while ((m = tokenRegex.exec(cleanHtml)) !== null) {
      const isClose = m[1] === '/';
      const tag = m[2].toLowerCase();
      const attrsRaw = m[3] || '';
      if (isClose) {
        for (let idx = stack.length - 1; idx >= 1; idx--) {
          if (stack[idx].tag === tag) {
            while (stack.length - 1 >= idx) {
              const popped = stack.pop();
              popped.el._innerHTML = cleanHtml.slice(popped.innerStart, m.index);
            }
            break;
          }
        }
        continue;
      }
      const parentEntry = stack[stack.length - 1];
      const child = new FakeElement(tag);
      child._doc = this._doc;
      child.parentNode = parentEntry.el;
      const attrRegex = /([a-zA-Z0-9_-]+)="([^"]*)"/g;
      let am;
      while ((am = attrRegex.exec(attrsRaw)) !== null) {
        child.setAttribute(am[1], am[2]);
      }
      parentEntry.el.children.push(child);
      if (child.id) this._doc._byId.set(child.id, child);
      if (!voidTags.has(tag) && !/\/\s*$/.test(attrsRaw)) {
        stack.push({ el: child, tag, innerStart: m.index + m[0].length });
      }
    }
  }
  get innerHTML() {
    return this._innerHTML;
  }

  querySelectorAll(selector) {
    const parts = selector.trim().split(/\s+/).filter(Boolean);
    const collect = (root, simple) => {
      const found = [];
      const visit = (node) => {
        for (const ch of node.children) {
          if (matchesSimpleSelector(ch, simple)) found.push(ch);
          visit(ch);
        }
      };
      visit(root);
      return found;
    };
    let current = [this];
    for (const part of parts) {
      const next = [];
      const seen = new Set();
      for (const root of current) {
        for (const el of collect(root, part)) {
          if (!seen.has(el)) {
            seen.add(el);
            next.push(el);
          }
        }
      }
      current = next;
    }
    return current;
  }

  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }
}

function createTimingHarness({ fetchHandler, nowIso = '2026-12-03T22:37:40Z' } = {}) {
  const RealDate = Date;
  let currentNowMs = RealDate.parse(nowIso);
  class MockDate extends RealDate {
    constructor(...args) {
      if (args.length === 0) {
        super(currentNowMs);
      } else {
        super(...args);
      }
    }
    static now() {
      return currentNowMs;
    }
  }

  const storage = new Map();
  const intervals = [];
  const body = new FakeElement('body');
  const documentElement = new FakeElement('html');
  const doc = {
    _byId: new Map(),
    body,
    documentElement,
    activeElement: body,
    _listeners: new Map(),
    createElement(tag) {
      const el = new FakeElement(tag);
      el._doc = doc;
      return el;
    },
    getElementById(id) {
      return doc._byId.get(id) || null;
    },
    querySelectorAll(selector) {
      return body.querySelectorAll(selector);
    },
    querySelector(selector) {
      return body.querySelector(selector);
    },
    addEventListener(type, fn) {
      if (!doc._listeners.has(type)) doc._listeners.set(type, []);
      doc._listeners.get(type).push(fn);
    },
  };
  body._doc = doc;

  const coreIds = [
    ['div', 'metrics-summary'],
    ['div', 'stat-repos-count'],
    ['div', 'stat-epics-count'],
    ['div', 'stat-tasks-progress'],
    ['div', 'stat-worktrees-count'],
    ['nav', 'repo-tab-bar'],
    ['main', 'repo-detail-view'],
    ['div', 'repos-container'],
    ['div', 'modal-epics'],
    ['div', 'epics-modal-title'],
    ['div', 'epics-modal-body'],
    ['div', 'modal-quota'],
    ['iframe', 'quota-iframe'],
    ['div', 'quota-loading-msg'],
    ['div', 'toast'],
    ['span', 'toast-icon'],
    ['span', 'toast-text'],
  ];
  for (const [tag, id] of coreIds) {
    const el = doc.createElement(tag);
    el.id = id;
    if (id.startsWith('modal-')) el.className = 'modal-backdrop';
    el.style.display = 'none';
    body.appendChild(el);
  }

  const quotaIframe = doc.getElementById('quota-iframe');
  quotaIframe.contentWindow = { postMessage() {} };

  const windowObj = {
    location: { protocol: 'http:', port: '8766', origin: 'http://127.0.0.1:8766', href: 'http://127.0.0.1:8766/' },
    scrollY: 0,
    scrollX: 0,
    scrollTo() {},
    addEventListener() {},
    getComputedStyle(el) {
      return { display: el?.style?.display || 'none' };
    },
    open() {},
  };

  const sandbox = {
    window: windowObj,
    document: doc,
    localStorage: {
      getItem(k) { return storage.has(k) ? storage.get(k) : null; },
      setItem(k, v) { storage.set(k, String(v)); },
      removeItem(k) { storage.delete(k); },
    },
    navigator: { clipboard: { writeText: async () => {} } },
    fetch: fetchHandler || (async () => ({ ok: true, status: 200, json: async () => ({}), text: async () => '{}' })),
    URL,
    URLSearchParams,
    Event: class Event { constructor(type) { this.type = type; } },
    setTimeout(fn, delay) {
      if (fn && fn.name === 'initDashboard') return 0;
      if (delay <= 100 && typeof fn === 'function') fn();
      return 0;
    },
    clearTimeout() {},
    setInterval(fn, delay) {
      intervals.push({ fn, name: fn?.name || '', delay });
      return intervals.length;
    },
    clearInterval() {},
    console,
    Math,
    JSON,
    Date: MockDate,
    Set,
    Map,
    Array,
    Object,
    String,
    Number,
    Boolean,
    RegExp,
    Error,
    Promise,
  };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(dashboardScript, sandbox);

  return {
    sandbox,
    doc,
    intervals,
    setNowMs(ms) { currentNowMs = ms; },
    advanceMs(deltaMs) { currentNowMs += deltaMs; },
  };
}
"""


def _build_node_script(body_js: str) -> str:
    preamble = _NODE_DOM_HARNESS_PREAMBLE.replace(
        "__HTML_PATH__",
        json.dumps(str(DASHBOARD_HTML)),
    )
    return preamble + "\n" + body_js


def test_teet_hp_02_dashboard_renders_start_end_running_and_live_duration_right_of_pic() -> (
    None
):
    """[TEET-HP-02] Dashboard renders Start, End Running, and live Duration inline right of PIC on Doing cards."""
    script = _build_node_script(
        r"""
async function main() {
  let pollPayload = {
    tracked_projects: ['ai-agent-tools'],
    repos: [
      {
        name: 'ai-agent-tools',
        path: '/tmp/ai-agent-tools',
        account_id: 'danhdue',
        active_epic: 'alpha_epic',
        active_stage: 'Stage 3 (Implementation)',
        active_epic_timing: {
          started_at: '2026-12-03T07:23:40+00:00',
          ended_at: null,
          duration_seconds: 54840,
        },
        task_progress: { total_tasks: 2, done_tasks: 1, in_progress_tasks: 1, todo_tasks: 0, percentage: 50, tasks: [] },
        epics_summary: {
          epics: [
            {
              slug: 'alpha_epic',
              status: 'in_progress',
              execution_state: 'doing',
              pic: 'danhdue',
              active_stage: 'Stage 3 (Implementation)',
              started_at: '2026-12-03T07:23:40+00:00',
              ended_at: null,
              duration_seconds: 54840,
            },
          ],
        },
      },
    ],
  };

  const harness = createTimingHarness({
    nowIso: '2026-12-03T22:37:40Z',
    fetchHandler: async (url) => {
      if (String(url).includes('/api/tasks')) {
        return { ok: true, status: 200, json: async () => pollPayload };
      }
      return { ok: true, status: 200, json: async () => ({}) };
    },
  });
  const { sandbox, doc, intervals, advanceMs } = harness;

  // 1. Render Doing tab directly via renderExecutionEpics(repo)
  const repo = pollPayload.repos[0];
  const wrapper = doc.createElement('div');
  wrapper.id = 'tier2-execution-epics-wrapper-ai-agent-tools';
  doc.body.appendChild(wrapper);
  wrapper.innerHTML = sandbox.renderExecutionEpics(repo);

  const card = wrapper.querySelector(".epic-execution-item[data-epic-slug='alpha_epic']");
  assert.ok(card, 'Expected .epic-execution-item card for alpha_epic');

  const timingSpan = card.querySelector("[data-epic-timing='alpha_epic']");
  assert.ok(timingSpan, 'Expected [data-epic-timing="alpha_epic"] span inside card');

  // Verify Row 1 immediate placement right after PIC badge and flex-wrap enabled
  const row1LeftGroup = timingSpan.parentNode;
  assert.ok(row1LeftGroup, 'Expected Row 1 title/PIC parent container');
  assert.ok(
    String(row1LeftGroup.getAttribute('style') || '').includes('flex-wrap: wrap'),
    'Row 1 title/PIC container must set flex-wrap: wrap'
  );
  const siblings = row1LeftGroup.children;
  const timingIdx = siblings.indexOf(timingSpan);
  assert.ok(timingIdx >= 1, 'Timing span must follow PIC badge in Row 1');
  const prevSibling = siblings[timingIdx - 1];
  assert.ok(
    prevSibling.textContent.includes('@danhdue') && prevSibling.textContent.includes('PIC:'),
    `Expected PIC badge immediately before timing span, got: ${prevSibling.textContent}`
  );

  const timingText = timingSpan.textContent;
  assert.ok(timingText.includes('Start: 14:23 03/12'), `Missing local Start in: ${timingText}`);
  assert.ok(timingText.includes('End: Running'), `Missing End: Running in: ${timingText}`);
  assert.ok(timingText.includes('15h 14m'), `Missing 15h 14m duration in: ${timingText}`);

  const liveEl = timingSpan.querySelector("[data-epic-live-duration='2026-12-03T07:23:40+00:00']");
  assert.ok(liveEl, 'Expected [data-epic-live-duration="2026-12-03T07:23:40+00:00"] element');
  assert.equal(liveEl.textContent, '15h 14m');

  const tooltip = timingSpan.getAttribute('title') || '';
  assert.ok(tooltip.includes('Start: 2026-12-03 14:23:40'), `Unexpected tooltip: ${tooltip}`);
  assert.ok(tooltip.includes('End: Running'), `Unexpected tooltip: ${tooltip}`);

  // 2. Stage 1 active_epic_timing fallback when epic is not yet in epics_summary.epics
  const stage1Repo = {
    name: 'ai-agent-tools',
    path: '/tmp/ai-agent-tools',
    account_id: 'danhdue',
    active_epic: 'stage1_only_epic',
    active_stage: 'Stage 1 (Brainstorming)',
    active_epic_timing: {
      started_at: '2026-12-03T21:37:40+00:00',
      ended_at: null,
      duration_seconds: 3600,
    },
    task_progress: { total_tasks: 0, done_tasks: 0, in_progress_tasks: 0, todo_tasks: 0, percentage: 0, tasks: [] },
    epics_summary: { epics: [] },
  };
  wrapper.innerHTML = sandbox.renderExecutionEpics(stage1Repo);
  const stage1Timing = wrapper.querySelector("[data-epic-timing='stage1_only_epic']");
  assert.ok(stage1Timing, 'Expected timing span for Stage 1 active_epic_timing fallback');
  assert.ok(stage1Timing.textContent.includes('1h'), `Expected 1h duration for Stage 1 fallback, got: ${stage1Timing.textContent}`);

  // 3. initDashboard registers 60000ms ticker and fetchTasks updates live duration in place without rebuilding Tier 2 DOM
  sandbox.initDashboard();
  const tickerEntry = intervals.find((i) => i.name === 'updateLiveEpicDurations' && i.delay === 60000);
  assert.ok(tickerEntry, `Expected setInterval(updateLiveEpicDurations, 60000), got: ${JSON.stringify(intervals)}`);

  await sandbox.fetchTasks();
  const detailWrapper = doc.getElementById('tier2-execution-epics-wrapper-ai-agent-tools');
  assert.ok(detailWrapper, 'Expected detailWrapper rendered by fetchTasks');
  const sigBefore = detailWrapper.dataset.sig;
  const liveNodeBefore = detailWrapper.querySelector("[data-epic-live-duration='2026-12-03T07:23:40+00:00']");
  assert.ok(liveNodeBefore, 'Expected live duration element after fetchTasks');
  assert.equal(liveNodeBefore.textContent, '15h 14m');

  // Advance wall clock by 2 minutes and poll with incremented duration_seconds only
  advanceMs(120000);
  pollPayload = JSON.parse(JSON.stringify(pollPayload));
  pollPayload.repos[0].epics_summary.epics[0].duration_seconds = 54960;
  pollPayload.repos[0].active_epic_timing.duration_seconds = 54960;
  await sandbox.fetchTasks();

  const sigAfterPoll = detailWrapper.dataset.sig;
  assert.equal(sigAfterPoll, sigBefore, 'Tier 2 dataset.sig must stay identical when only duration_seconds advances');
  assert.equal(liveNodeBefore.textContent, '15h 16m', 'fetchTasks must update live duration in place to 15h 16m');

  // Advance wall clock by another 1 minute and invoke 60000ms interval callback directly
  advanceMs(60000);
  tickerEntry.fn();
  assert.equal(liveNodeBefore.textContent, '15h 17m', '60s ticker must update live duration in place to 15h 17m');

  console.log(JSON.stringify({
    ok: true,
    timingText,
    tooltip,
    sigPreserved: sigAfterPoll === sigBefore,
    liveAfterTicker: liveNodeBefore.textContent,
  }));
}
main().catch((err) => { console.error(err); process.exit(1); });
"""
    )
    result = _run_node_with_tz(script, tz="Asia/Ho_Chi_Minh")
    assert result["ok"] is True
    assert result["sigPreserved"] is True
    assert result["liveAfterTicker"] == "15h 17m"


class TestTeetDashboardTimingUi_Integration:
    """Integration harness suite for TEET Task 02 dashboard timing UI scenarios."""

    def test_teet_hp_02_integration(self) -> None:
        """[TEET-HP-02] [Tier C - Integration] Dashboard renders Start, End Running, and live Duration inline right of PIC."""
        test_teet_hp_02_dashboard_renders_start_end_running_and_live_duration_right_of_pic()

    @pytest.mark.parametrize(
        ("seconds", "expected"),
        [
            (-15, "<1m"),
            (0, "<1m"),
            (59, "<1m"),
            (60, "1m"),
            (2520, "42m"),
            (54000, "15h"),
            (54840, "15h 14m"),
            (184320, "2d 3h 12m"),
            (86400, "1d"),
            (90000, "1d 1h"),
            (86460, "1d 1m"),
            (None, "—"),
            ("invalid", "—"),
        ],
    )
    def test_teet_ec_03_duration_formatter_handles_all_spans_deterministically(
        self,
        seconds: int | str | None,
        expected: str,
    ) -> None:
        """[TEET-EC-03] [Tier C - Integration] Duration formatter handles sub-minute, minute, multi-hour, multi-day, negative, and invalid spans."""
        script = _build_node_script(
            f"""
const harness = createTimingHarness();
const actual = harness.sandbox.formatEpicDurationSeconds({json.dumps(seconds)});
assert.equal(actual, {json.dumps(expected)});
console.log(JSON.stringify({{ ok: true, actual }}));
"""
        )
        result = _run_node_with_tz(script, tz="Asia/Ho_Chi_Minh")
        assert result["actual"] == expected

    def test_teet_st_02_optimistic_pending_cancel_resume_and_error_rollback(
        self,
    ) -> None:
        """[TEET-ST-02] [Tier C - Integration] Optimistic Pending, Cancel, and Resume transitions freeze/unfreeze End time and roll back on error."""
        script = _build_node_script(
            r"""
async function main() {
  let pendingFetchControl = null;
  let fetchMode = 'defer_ok';

  const harness = createTimingHarness({
    nowIso: '2026-12-03T09:15:00Z',
    fetchHandler: () => {
      if (fetchMode === 'defer_ok') {
        return new Promise((resolve) => {
          pendingFetchControl = () => resolve({
            ok: true,
            status: 200,
            text: async () => JSON.stringify({ status: 'ok' }),
          });
        });
      }
      if (fetchMode === 'http_500') {
        return Promise.resolve({
          ok: false,
          status: 500,
          text: async () => JSON.stringify({ error: 'Internal Server Error' }),
        });
      }
      return Promise.reject(new Error('Network offline'));
    },
  });
  const { sandbox, doc, advanceMs } = harness;

  const repo = {
    name: 'ai-agent-tools',
    path: '/tmp/ai-agent-tools',
    account_id: 'danhdue',
    active_epic: 'alpha_epic',
    active_epic_timing: {
      started_at: '2026-12-03T07:00:00+00:00',
      ended_at: null,
      duration_seconds: 8100,
    },
    task_progress: { total_tasks: 1, done_tasks: 0, in_progress_tasks: 1, todo_tasks: 0, percentage: 20, tasks: [] },
    epics_summary: {
      epics: [
        {
          slug: 'alpha_epic',
          status: 'in_progress',
          execution_state: 'doing',
          execution_state_reason: '',
          execution_state_updated_at: '',
          pic: 'danhdue',
          started_at: '2026-12-03T07:00:00+00:00',
          ended_at: null,
          duration_seconds: 8100,
        },
      ],
    },
  };

  sandbox.__seedRepo = repo;
  vm.runInContext('currentReposData = [__seedRepo];', sandbox);

  const wrapper = doc.createElement('div');
  wrapper.id = 'tier2-execution-epics-wrapper-ai-agent-tools';
  doc.body.appendChild(wrapper);
  wrapper.innerHTML = sandbox.renderExecutionEpics(repo);

  const targetEp = repo.epics_summary.epics[0];

  // 1. Optimistic Pending transition BEFORE fetch resolves
  fetchMode = 'defer_ok';
  const pendingPromise = sandbox.updateEpicExecutionState(
    'ai-agent-tools',
    'alpha_epic',
    'pending',
    'Wait for API'
  );

  assert.equal(targetEp.execution_state, 'pending');
  assert.equal(targetEp.ended_at, '2026-12-03T09:15:00.000Z');
  assert.equal(targetEp.execution_state_updated_at, '2026-12-03T09:15:00.000Z');
  assert.equal(repo.active_epic_timing.ended_at, '2026-12-03T09:15:00.000Z');

  // Switch to Pending tab and inspect optimistic frozen card
  sandbox.setExecutionTab('ai-agent-tools', 'pending');
  const pendingTiming = wrapper.querySelector("[data-epic-timing='alpha_epic']");
  assert.ok(pendingTiming, 'Expected alpha_epic timing span in Pending tab');
  assert.ok(!pendingTiming.textContent.includes('End: Running'), 'Pending card must replace End: Running');
  assert.ok(
    pendingTiming.textContent.includes('End: 16:15 03/12'),
    `Expected frozen local End: 16:15 03/12, got: ${pendingTiming.textContent}`
  );
  assert.ok(
    pendingTiming.textContent.includes('2h 15m'),
    `Expected frozen duration 2h 15m, got: ${pendingTiming.textContent}`
  );
  assert.equal(
    pendingTiming.querySelector('[data-epic-live-duration]'),
    null,
    'Pending card must omit [data-epic-live-duration]'
  );

  // Resolve first transition cleanly
  pendingFetchControl();
  const ok1 = await pendingPromise;
  assert.equal(ok1, true);

  // 2. Optimistic Resume back to Doing unfreezes ended_at
  advanceMs(15 * 60 * 1000); // 09:30 UTC (16:30 +07)
  fetchMode = 'defer_ok';
  const resumePromise = sandbox.updateEpicExecutionState('ai-agent-tools', 'alpha_epic', 'doing');
  assert.equal(targetEp.execution_state, 'doing');
  assert.equal(targetEp.ended_at, null);
  assert.equal(targetEp.execution_state_updated_at, '');
  assert.equal(repo.active_epic_timing.ended_at, null);

  sandbox.setExecutionTab('ai-agent-tools', 'doing');
  const resumedTiming = wrapper.querySelector("[data-epic-timing='alpha_epic']");
  assert.ok(resumedTiming && resumedTiming.textContent.includes('End: Running'));
  assert.ok(resumedTiming.querySelector("[data-epic-live-duration='2026-12-03T07:00:00+00:00']"));

  pendingFetchControl();
  const ok2 = await resumePromise;
  assert.equal(ok2, true);

  // 3. HTTP 500 failure rolls back execution_state, ended_at, execution_state_updated_at, and active_epic_timing.ended_at
  fetchMode = 'http_500';
  const fail500Promise = sandbox.updateEpicExecutionState(
    'ai-agent-tools',
    'alpha_epic',
    'cancelled',
    'Abandon experiment'
  );
  // Immediately after optimistic call, state is cancelled and ended_at is frozen
  assert.equal(targetEp.execution_state, 'cancelled');
  assert.equal(targetEp.ended_at, '2026-12-03T09:30:00.000Z');

  const ok3 = await fail500Promise;
  assert.equal(ok3, false);
  assert.equal(targetEp.execution_state, 'doing', 'HTTP 500 must restore execution_state to doing');
  assert.equal(targetEp.ended_at, null, 'HTTP 500 must restore ended_at to null');
  assert.equal(targetEp.execution_state_updated_at, '', 'HTTP 500 must restore execution_state_updated_at');
  assert.equal(repo.active_epic_timing.ended_at, null, 'HTTP 500 must restore active_epic_timing.ended_at');
  const restoredDoingTiming = wrapper.querySelector("[data-epic-timing='alpha_epic']");
  assert.ok(restoredDoingTiming && restoredDoingTiming.textContent.includes('End: Running'));

  // 4. Network error (.catch) rolls back Pending -> Doing transition to prior frozen ended_at
  targetEp.execution_state = 'pending';
  targetEp.ended_at = '2026-12-03T09:15:00+00:00';
  targetEp.execution_state_updated_at = '2026-12-03T09:15:00+00:00';
  repo.active_epic_timing.ended_at = '2026-12-03T09:15:00+00:00';
  sandbox.setExecutionTab('ai-agent-tools', 'pending');

  fetchMode = 'network_reject';
  const failNetPromise = sandbox.updateEpicExecutionState('ai-agent-tools', 'alpha_epic', 'doing');
  assert.equal(targetEp.ended_at, null, 'Optimistic Resume clears ended_at before network rejection');

  const ok4 = await failNetPromise;
  assert.equal(ok4, false);
  assert.equal(targetEp.execution_state, 'pending', 'Network error must restore execution_state to pending');
  assert.equal(targetEp.ended_at, '2026-12-03T09:15:00+00:00', 'Network error must restore prior ended_at');
  assert.equal(targetEp.execution_state_updated_at, '2026-12-03T09:15:00+00:00');
  assert.equal(repo.active_epic_timing.ended_at, '2026-12-03T09:15:00+00:00');

  // 5. Clock skew clamping (ended_at < started_at) and Done status freeze
  const skewedMeta = sandbox.resolveEpicTimingMeta(
    repo,
    'skew_epic',
    {
      slug: 'skew_epic',
      status: 'done',
      started_at: '2026-12-03T12:00:00+00:00',
      ended_at: '2026-12-03T11:55:00+00:00',
    },
    'doing'
  );
  assert.equal(skewedMeta.isRunning, false);
  assert.equal(skewedMeta.durationText, '<1m');
  assert.equal(skewedMeta.endShort, '19:00 03/12');

  console.log(JSON.stringify({ ok: true }));
}
main().catch((err) => { console.error(err); process.exit(1); });
"""
        )
        result = _run_node_with_tz(script, tz="Asia/Ho_Chi_Minh")
        assert result["ok"] is True

    def test_teet_ar_02_build_tier2_sig_tracks_start_end_excludes_duration_seconds(
        self,
    ) -> None:
        """[TEET-AR-02] [Tier C - Integration] buildTier2Sig includes started_at and ended_at boundaries while excluding volatile duration_seconds."""
        script = _build_node_script(
            r"""
const { sandbox } = createTimingHarness();

function makeRepo({ startedAt, endedAt, durationSeconds, activeEndedAt = null, activeDuration = durationSeconds }) {
  return {
    name: 'ai-agent-tools',
    active_epic: 'alpha_epic',
    active_stage: 'Stage 3 (Implementation)',
    account_id: 'danhdue',
    prompt: 'Executing...',
    is_human_action_required: false,
    active_epic_timing: {
      started_at: startedAt,
      ended_at: activeEndedAt,
      duration_seconds: activeDuration,
    },
    task_progress: { total_tasks: 2, done_tasks: 1, in_progress_tasks: 1, todo_tasks: 0, percentage: 50, tasks: [] },
    epics_summary: {
      epics: [
        {
          slug: 'alpha_epic',
          status: 'in_progress',
          execution_state: 'doing',
          execution_state_reason: '',
          task_count: 2,
          pic: 'danhdue',
          active_stage: 'Stage 3 (Implementation)',
          action_prompt: '',
          is_action_required: false,
          is_review_converged: false,
          started_at: startedAt,
          ended_at: endedAt,
          duration_seconds: durationSeconds,
        },
      ],
    },
  };
}

const snap1 = makeRepo({ startedAt: '2026-12-03T07:00:00+00:00', endedAt: null, durationSeconds: 3600 });
const snap2 = makeRepo({ startedAt: '2026-12-03T07:00:00+00:00', endedAt: null, durationSeconds: 3605 });
const snap3 = makeRepo({ startedAt: '2026-12-03T07:00:00+00:00', endedAt: '2026-12-03T09:00:00+00:00', durationSeconds: 7200 });
const snap4 = makeRepo({ startedAt: '2026-12-03T06:00:00+00:00', endedAt: null, durationSeconds: 7200 });
const snap5 = makeRepo({
  startedAt: '2026-12-03T07:00:00+00:00',
  endedAt: null,
  durationSeconds: 3600,
  activeEndedAt: '2026-12-03T09:00:00+00:00',
});

const sig1 = sandbox.buildTier2Sig(snap1);
const sig2 = sandbox.buildTier2Sig(snap2);
const sig3 = sandbox.buildTier2Sig(snap3);
const sig4 = sandbox.buildTier2Sig(snap4);
const sig5 = sandbox.buildTier2Sig(snap5);

assert.equal(sig1, sig2, 'Volatile duration_seconds must not change buildTier2Sig');
assert.notEqual(sig1, sig3, 'ended_at change must produce distinct buildTier2Sig');
assert.notEqual(sig1, sig4, 'started_at change must produce distinct buildTier2Sig');
assert.notEqual(sig1, sig5, 'active_epic_timing ended_at change must produce distinct buildTier2Sig');

console.log(JSON.stringify({ ok: true }));
"""
        )
        result = _run_node_with_tz(script, tz="Asia/Ho_Chi_Minh")
        assert result["ok"] is True

    @pytest.mark.parametrize(
        ("slug", "started_at", "ended_at"),
        [
            ("null_start_epic", None, None),
            ("xss_start_epic", "<img src=x onerror=alert(1)>", None),
            ("numeric_start_epic", "123", "456"),
            ("empty_start_epic", "", "<script>alert(1)</script>"),
            ('bad"><img src=x onerror=alert(1)>', "<img src=x onerror=alert(1)>", None),
        ],
    )
    def test_teet_fr_02_safe_placeholders_and_xss_escaping_on_missing_or_unparseable_timestamps(
        self,
        slug: str,
        started_at: str | None,
        ended_at: str | None,
    ) -> None:
        """[TEET-FR-02] [Tier C - Integration] Dashboard renders safe placeholder dashes and escapes untrusted strings when started_at is null or unparseable."""
        script = _build_node_script(
            f"""
const {{ sandbox, doc }} = createTimingHarness();

const slug = {json.dumps(slug)};
const startedAt = {json.dumps(started_at)};
const endedAt = {json.dumps(ended_at)};

assert.equal(Number.isNaN(sandbox.parseEpicIsoMs(startedAt)), true);
assert.equal(sandbox.formatEpicShortLocalTime(startedAt), '—');
assert.equal(sandbox.formatEpicFullLocalTime(startedAt), '—');

const repo = {{
  name: 'ai-agent-tools',
  path: '/tmp/ai-agent-tools',
  account_id: 'danhdue',
  active_epic: slug,
  task_progress: {{ total_tasks: 0, done_tasks: 0, in_progress_tasks: 0, todo_tasks: 0, percentage: 0, tasks: [] }},
  epics_summary: {{
    epics: [
      {{
        slug,
        status: 'in_progress',
        execution_state: 'doing',
        pic: 'danhdue',
        started_at: startedAt,
        ended_at: endedAt,
        duration_seconds: null,
      }},
    ],
  }},
}};

const htmlOut = sandbox.renderExecutionEpics(repo);
assert.ok(!htmlOut.includes('NaN'), `Rendered HTML must not contain NaN: ${{htmlOut}}`);
assert.ok(!htmlOut.includes('Invalid Date'), `Rendered HTML must not contain Invalid Date: ${{htmlOut}}`);
assert.ok(!htmlOut.includes('<img'), `Rendered HTML must escape untrusted <img> payloads: ${{htmlOut}}`);
assert.ok(!htmlOut.includes('<script'), `Rendered HTML must escape untrusted <script> payloads: ${{htmlOut}}`);
assert.ok(!htmlOut.includes('data-epic-live-duration'), 'Missing/invalid started_at must omit data-epic-live-duration');

const wrapper = doc.createElement('div');
doc.body.appendChild(wrapper);
wrapper.innerHTML = htmlOut;

const timingSpan = wrapper.querySelector('[data-epic-timing]');
assert.ok(timingSpan, 'Expected [data-epic-timing] span');
const text = timingSpan.textContent;
assert.ok(text.includes('Start: —'), `Expected Start: — in ${{text}}`);
assert.ok(text.includes('End: —'), `Expected End: — in ${{text}}`);
assert.ok(text.includes('⏱ —'), `Expected ⏱ — in ${{text}}`);
assert.equal(timingSpan.querySelector('[data-epic-live-duration]'), null);

// Also verify valid started_at with unparseable ended_at in pending state stays safe and escaped
const pendingFallback = sandbox.resolveEpicTimingMeta(
  repo,
  'pending_bad_end',
  {{
    slug: 'pending_bad_end',
    status: 'in_progress',
    started_at: '2026-12-03T07:00:00+00:00',
    ended_at: '<img src=x onerror=alert(1)>',
    duration_seconds: null,
  }},
  'pending'
);
assert.equal(pendingFallback.isRunning, false);
assert.equal(pendingFallback.endShort, '—');
assert.equal(pendingFallback.durationText, '—');
const pendingHtml = sandbox.renderEpicTimingInlineHtml('pending_bad_end', pendingFallback);
assert.ok(!pendingHtml.includes('<img'));
assert.ok(!pendingHtml.includes('data-epic-live-duration'));

console.log(JSON.stringify({{ ok: true }}));
"""
        )
        result = _run_node_with_tz(script, tz="Asia/Ho_Chi_Minh")
        assert result["ok"] is True
