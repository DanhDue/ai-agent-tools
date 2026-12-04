"""End-to-end TasksServer + Headless Chrome CDP acceptance tests for epic execution timing.

Covers BDD Scenarios:
- TEET-HP-03: End-to-end TasksServer and Headless Chrome render inline timing right of PIC with zero console errors
- TEET-ST-03: Headless Chrome 1-minute live duration ticker updates Doing durations in place without mutating Tier 2 DOM signature
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import urllib.request
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest  # type: ignore[import-not-found]

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_ROOT = REPO_ROOT / "scripts"
CHECK_TASKS_SCRIPTS = REPO_ROOT / "skills" / "check-tasks" / "resources" / "scripts"
if str(SCRIPTS_ROOT) not in sys.path:
    sys.path.append(str(SCRIPTS_ROOT))
if str(CHECK_TASKS_SCRIPTS) in sys.path:
    sys.path.remove(str(CHECK_TASKS_SCRIPTS))
sys.path.insert(0, str(CHECK_TASKS_SCRIPTS))

import _state_envelope  # type: ignore[import-not-found]  # noqa: E402
from tasks_server import (  # type: ignore[import-not-found]  # noqa: E402
    TasksServer,
    find_available_port,
)
from tests.test_rsdh_tasks_dashboard_ui import (  # noqa: E402
    _NODE_CDP_HELPER,
    _resolve_chrome_binary,
    _run_node_script,
)

HANDOFF_START_ISO = "2026-12-03T07:23:40+00:00"
STAGE1_START_ISO = "2026-12-03T08:15:00+00:00"


def _init_git_repo(repo_dir: Path) -> Path:
    """Create a clean temporary Git repository for TasksServer scanning."""
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo_dir, check=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"], cwd=repo_dir, check=True
    )
    subprocess.run(
        ["git", "config", "user.name", "Test User"], cwd=repo_dir, check=True
    )
    (repo_dir / "README.md").write_text("# Demo Repo\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo_dir, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo_dir, check=True)
    return repo_dir


def _seed_teet_workspace(ws_root: Path) -> Path:
    """Seed active Doing epic handoff_epic and pre-handoff Doing epic stage1_epic."""
    repo = _init_git_repo(ws_root / "ai-agent-tools")
    devtool = repo / ".devtool"

    ep1 = devtool / "epic" / "handoff_epic"
    ep1.mkdir(parents=True, exist_ok=True)
    (ep1 / "handoff_epic.md").write_text(
        "# Epic: handoff_epic\n\n- **Status**: In Progress\n- **PIC**: danhdue\n",
        encoding="utf-8",
    )
    (ep1 / "handoff.md").write_text("# Handoff\nPackaged.\n", encoding="utf-8")

    ep2 = devtool / "epic" / "stage1_epic"
    ep2.mkdir(parents=True, exist_ok=True)
    (ep2 / "stage1_epic.md").write_text(
        "# Epic: stage1_epic\n\n- **Status**: In Progress\n- **PIC**: danhdue\n",
        encoding="utf-8",
    )

    features = devtool / "features"
    features.mkdir(parents=True, exist_ok=True)
    (features / "task_01_handoff.md").write_text(
        "---\nid: task_01_handoff\nepic: handoff_epic\nstatus: in-progress\n"
        "priority: P0\ntitle: Handoff Task 1\n---\n# Handoff Task 1\n",
        encoding="utf-8",
    )
    (features / "task_02_handoff.md").write_text(
        "---\nid: task_02_handoff\nepic: handoff_epic\nstatus: todo\n"
        "priority: P1\ntitle: Handoff Task 2\n---\n# Handoff Task 2\n",
        encoding="utf-8",
    )
    (features / "task_03_stage1.md").write_text(
        "---\nid: task_03_stage1\nepic: stage1_epic\nstatus: backlog\n"
        "priority: P1\ntitle: Stage 1 Task\n---\n# Stage 1 Task\n",
        encoding="utf-8",
    )

    state_dir = devtool / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    gate_records = [
        {
            "gate": 1,
            "epic": "handoff_epic",
            "timestamp": HANDOFF_START_ISO,
            "commit": "abc1234",
            "scope": "Spec approved",
        },
        {
            "gate": 2,
            "epic": "handoff_epic",
            "timestamp": "2026-12-03T07:45:00+00:00",
            "commit": "abc1235",
            "scope": "HLD approved",
        },
        {
            "gate": 1,
            "epic": "stage1_epic",
            "timestamp": STAGE1_START_ISO,
            "commit": "def5678",
            "scope": "Stage 1 Spec",
        },
    ]
    (state_dir / "gate_ledger.jsonl").write_text(
        "\n".join(json.dumps(rec) for rec in gate_records) + "\n",
        encoding="utf-8",
    )
    (devtool / "GATE_LEDGER.md").write_text(
        "| Timestamp | Epic | Gate | Commit | Approved Scope | Deviations / Notes | Approver |\n"
        "|---|---|---|---|---|---|---|\n"
        f"| {HANDOFF_START_ISO} | handoff_epic | 1 | abc1234 | Spec | | developer |\n"
        "| 2026-12-03T07:45:00+00:00 | handoff_epic | 2 | abc1235 | HLD | | developer |\n"
        f"| {STAGE1_START_ISO} | stage1_epic | 1 | def5678 | Spec | | developer |\n",
        encoding="utf-8",
    )
    _state_envelope.record_pending_decision(
        repo,
        "handoff_epic",
        "Confirm execution mode",
        kind="gate_2",
        stage="Stage 2 Exit (Handoff)",
    )
    return repo


def _parse_duration_minutes(label: str) -> int:
    """Convert a formatted duration string (e.g. '16h 14m', '2d 3h 12m') to total minutes."""
    text = label.strip()
    if text == "<1m":
        return 0
    total_minutes = 0
    matched = False
    for value, unit in re.findall(r"(\d+)\s*([dhm])", text):
        matched = True
        amount = int(value)
        if unit == "d":
            total_minutes += amount * 1440
        elif unit == "h":
            total_minutes += amount * 60
        elif unit == "m":
            total_minutes += amount
    assert matched, f"Unrecognized duration text: {label!r}"
    return total_minutes


def _build_cdp_acceptance_script(chrome_bin: str, base_url: str) -> str:
    """Build single-launch Headless Chrome CDP script capturing TEET-HP-03 and TEET-ST-03."""
    return f"""
{_NODE_CDP_HELPER}

async function waitFor(cdp, expr, label, timeoutMs = 15000) {{
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {{
    const val = await cdp.evaluate(expr);
    if (val) return val;
    await new Promise((r) => setTimeout(r, 120));
  }}
  throw new Error('Timed out waiting for: ' + label);
}}

async function run() {{
  const cdp = await launchHeadlessChromeCdp({json.dumps(chrome_bin)});
  try {{
    await cdp.send('Emulation.setDeviceMetricsOverride', {{
      width: 1440,
      height: 900,
      deviceScaleFactor: 1,
      mobile: false,
    }});
    await cdp.send('Page.addScriptToEvaluateOnNewDocument', {{
      source: `(() => {{
        const origSetInterval = window.setInterval.bind(window);
        window.__teetIntervals = [];
        window.setInterval = function(fn, delay, ...args) {{
          window.__teetIntervals.push({{
            name: typeof fn === 'function' ? (fn.name || '') : String(fn),
            delay: Number(delay),
          }});
          return origSetInterval(fn, delay, ...args);
        }};
      }})();`,
    }});

    await cdp.send('Page.navigate', {{ url: {json.dumps(base_url)} }});

    await waitFor(cdp, `(() => {{
      const w = document.getElementById('tier2-execution-epics-wrapper-ai-agent-tools');
      if (!w || !w.dataset || !w.dataset.sig) return false;
      const cards = w.querySelectorAll('.epic-execution-item');
      const t1 = w.querySelector('[data-epic-timing="handoff_epic"]');
      const t2 = w.querySelector('[data-epic-timing="stage1_epic"]');
      const live1 = w.querySelector('.epic-execution-item[data-epic-slug="handoff_epic"] [data-epic-live-duration]');
      return cards.length === 2 && Boolean(t1) && Boolean(t2) && Boolean(live1);
    }})()`, 'Initial Tier 2 render with both Doing epics and inline timing spans');

    const hp03 = await cdp.evaluate(`(() => {{
      const wrapper = document.getElementById('tier2-execution-epics-wrapper-ai-agent-tools');
      const handoffCard = wrapper.querySelector('.epic-execution-item[data-epic-slug="handoff_epic"]');
      const stage1Card = wrapper.querySelector('.epic-execution-item[data-epic-slug="stage1_epic"]');
      const timingEl = handoffCard.querySelector('[data-epic-timing="handoff_epic"]');
      const picEl = timingEl.previousElementSibling;
      const row1 = handoffCard.firstElementChild;
      const stageEl = row1.children[1].querySelector('span');
      const liveEl = timingEl.querySelector('[data-epic-live-duration]');
      const stage1TimingEl = stage1Card.querySelector('[data-epic-timing="stage1_epic"]');
      const stage1LiveEl = stage1TimingEl ? stage1TimingEl.querySelector('[data-epic-live-duration]') : null;

      const toPlainRect = (r) => ({{
        left: r.left,
        right: r.right,
        top: r.top,
        bottom: r.bottom,
        width: r.width,
        height: r.height,
      }});

      return {{
        viewportWidth: window.innerWidth,
        viewportHeight: window.innerHeight,
        cardCount: wrapper.querySelectorAll('.epic-execution-item').length,
        picText: picEl ? picEl.textContent.trim() : '',
        timingText: timingEl ? timingEl.textContent.trim() : '',
        timingTitle: timingEl ? (timingEl.getAttribute('title') || '') : '',
        stageText: stageEl ? stageEl.textContent.trim() : '',
        liveDurationAttr: liveEl ? liveEl.getAttribute('data-epic-live-duration') : null,
        liveDurationText: liveEl ? liveEl.textContent.trim() : '',
        stage1TimingText: stage1TimingEl ? stage1TimingEl.textContent.trim() : '',
        stage1LiveDurationAttr: stage1LiveEl ? stage1LiveEl.getAttribute('data-epic-live-duration') : null,
        picRect: toPlainRect(picEl.getBoundingClientRect()),
        timingRect: toPlainRect(timingEl.getBoundingClientRect()),
        stageRect: toPlainRect(stageEl.getBoundingClientRect()),
      }};
    }})()`);

    const hp03ConsoleErrors = [...cdp.consoleErrors];
    const hp03RuntimeExceptions = [...cdp.runtimeExceptions];

    const st03 = await cdp.evaluate(`(async () => {{
      const wrapper = document.getElementById('tier2-execution-epics-wrapper-ai-agent-tools');
      const liveEl = wrapper.querySelector('.epic-execution-item[data-epic-slug="handoff_epic"] [data-epic-live-duration]');
      const initDashboardSource = typeof initDashboard === 'function' ? initDashboard.toString() : '';
      const capturedIntervals = Array.isArray(window.__teetIntervals) ? window.__teetIntervals : [];

      const sigBefore = wrapper.dataset.sig;
      wrapper.firstElementChild.dataset.keepAlive = '1';
      window.__teetLiveNode = liveEl;

      const origDateNow = Date.now;
      const origFetch = window.fetch.bind(window);
      const baseNow = origDateNow();
      const startIso = liveEl.getAttribute('data-epic-live-duration');
      const startMs = parseEpicIsoMs(startIso);

      updateLiveEpicDurations(baseNow);
      const durationBefore = liveEl.textContent.trim();
      const expectedBefore = formatEpicDurationSeconds(Math.max(0, Math.floor((baseNow - startMs) / 1000)));
      const expectedAfter = formatEpicDurationSeconds(Math.max(0, Math.floor((baseNow + 120000 - startMs) / 1000)));

      let pollObserved = false;
      let serverDuration = null;
      let bumpedDuration = null;
      let pollStartedAt = null;
      let pollEndedAt = 'UNSET';

      try {{
        if (typeof activeFetchTasksPromise !== 'undefined' && activeFetchTasksPromise) {{
          await activeFetchTasksPromise;
        }}

        Date.now = () => baseNow + 120000;
        window.fetch = async (input, init) => {{
          const urlStr = typeof input === 'string' ? input : (input && input.url ? input.url : '');
          const resp = await origFetch(input, init);
          if (!urlStr.includes('/api/tasks')) {{
            return resp;
          }}
          const payload = await resp.json();
          const targetRepo = (payload.repos || []).find((r) => r.name === 'ai-agent-tools');
          if (targetRepo) {{
            const ep = (targetRepo.epics_summary?.epics || []).find((e) => e.slug === 'handoff_epic');
            if (ep) {{
              pollObserved = true;
              serverDuration = Number(ep.duration_seconds || 0);
              bumpedDuration = serverDuration + 120;
              pollStartedAt = ep.started_at;
              pollEndedAt = ep.ended_at;
              ep.duration_seconds = bumpedDuration;
            }}
            if (targetRepo.active_epic_timing) {{
              targetRepo.active_epic_timing.duration_seconds = Number(targetRepo.active_epic_timing.duration_seconds || 0) + 120;
            }}
          }}
          return new Response(JSON.stringify(payload), {{
            status: resp.status,
            headers: {{ 'Content-Type': 'application/json' }},
          }});
        }};

        await fetchTasks();
        updateLiveEpicDurations();

        const liveAfterEl = wrapper.querySelector('.epic-execution-item[data-epic-slug="handoff_epic"] [data-epic-live-duration]');
        return {{
          initDashboardSource,
          capturedIntervals,
          startIso,
          sigBefore,
          sigAfter: wrapper.dataset.sig,
          keepAliveAfter: wrapper.firstElementChild ? wrapper.firstElementChild.dataset.keepAlive : null,
          liveElSameNode: liveAfterEl === window.__teetLiveNode,
          durationBefore,
          durationAfter: liveAfterEl ? liveAfterEl.textContent.trim() : '',
          expectedBefore,
          expectedAfter,
          pollObserved,
          serverDuration,
          bumpedDuration,
          pollStartedAt,
          pollEndedAt,
        }};
      }} finally {{
        window.fetch = origFetch;
        Date.now = origDateNow;
      }}
    }})()`);

    console.log(JSON.stringify({{
      hp03,
      hp03ConsoleErrors,
      hp03RuntimeExceptions,
      st03,
      consoleErrors: cdp.consoleErrors,
      runtimeExceptions: cdp.runtimeExceptions,
    }}));
  }} finally {{
    await cdp.close();
  }}
}}

run().catch((err) => {{
  console.error(err && err.stack ? err.stack : String(err));
  process.exit(1);
}});
"""


def test_teet_suites_registered_in_verify_sh() -> None:
    """Verify scripts/verify.sh registers all three Section 40 epic timing test suites."""
    verify_sh = REPO_ROOT / "scripts" / "verify.sh"
    content = verify_sh.read_text(encoding="utf-8")
    expected_entries = (
        '("40", "pytest", "tests/test_teet_harvester_timing.py", 10, False)',
        '("40", "pytest", "tests/test_teet_dashboard_timing_ui.py", 15, False)',
        '("40", "pytest", "tests/test_teet_e2e_acceptance.py", 25, False)',
    )
    for entry in expected_entries:
        assert entry in content, (
            f"Missing Section 40 verify.sh suite registration: {entry}"
        )


@pytest.fixture(scope="module")
def teet_e2e_session(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[dict[str, Any]]:
    """Launch one shared TasksServer and Headless Chrome CDP session for TEET E2E acceptance."""
    chrome_bin = _resolve_chrome_binary()
    ws_root = tmp_path_factory.mktemp("teet_e2e_ws")
    _seed_teet_workspace(ws_root)

    port = find_available_port(19790)
    server = TasksServer("127.0.0.1", port, workspace_root=ws_root)
    actual_port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base_url = f"http://127.0.0.1:{actual_port}"
        with urllib.request.urlopen(f"{base_url}/api/tasks", timeout=15) as resp:
            assert resp.status == 200
            api_tasks = json.loads(resp.read().decode("utf-8"))

        script = _build_cdp_acceptance_script(str(chrome_bin), base_url)
        cdp_result = _run_node_script(script, timeout=45)
        yield {
            "base_url": base_url,
            "api_tasks": api_tasks,
            "cdp": cdp_result,
        }
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


class TestTeetE2eAcceptance_Integration:
    """Tier C end-to-end integration acceptance suite for TEET-HP-03 and TEET-ST-03."""

    def test_teet_hp_03_e2e_tasks_server_and_chrome_inline_timing_layout(
        self,
        teet_e2e_session: dict[str, Any],
    ) -> None:
        """[TEET-HP-03] [Tier C - Integration] End-to-end TasksServer and Headless Chrome render inline timing right of PIC with zero console errors."""
        api_tasks = teet_e2e_session["api_tasks"]
        repos = api_tasks.get("repos") or []
        repo = next((r for r in repos if r.get("name") == "ai-agent-tools"), None)
        assert repo is not None, f"Expected ai-agent-tools in /api/tasks repos: {repos}"

        assert repo.get("active_epic") == "handoff_epic"
        active_timing = repo.get("active_epic_timing")
        assert isinstance(active_timing, dict), (
            f"Expected active_epic_timing dict, got: {active_timing!r}"
        )
        assert active_timing.get("started_at") == HANDOFF_START_ISO
        assert active_timing.get("ended_at") is None
        assert isinstance(active_timing.get("duration_seconds"), int)
        assert active_timing["duration_seconds"] > 0

        summary_epics = (repo.get("epics_summary") or {}).get("epics") or []
        epics_by_slug = {ep.get("slug"): ep for ep in summary_epics}
        assert {"handoff_epic", "stage1_epic"} <= set(epics_by_slug)

        handoff_ep = epics_by_slug["handoff_epic"]
        stage1_ep = epics_by_slug["stage1_epic"]

        assert handoff_ep.get("started_at") == HANDOFF_START_ISO
        assert handoff_ep.get("ended_at") is None
        assert isinstance(handoff_ep.get("duration_seconds"), int)
        assert handoff_ep["duration_seconds"] > 0
        assert datetime.fromisoformat(handoff_ep["started_at"]) == datetime(
            2026, 12, 3, 7, 23, 40, tzinfo=UTC
        )

        assert stage1_ep.get("started_at") == STAGE1_START_ISO
        assert stage1_ep.get("ended_at") is None
        assert isinstance(stage1_ep.get("duration_seconds"), int)
        assert stage1_ep["duration_seconds"] > 0

        cdp = teet_e2e_session["cdp"]
        assert cdp["hp03ConsoleErrors"] == [], (
            f"Expected zero console errors, got: {cdp['hp03ConsoleErrors']}"
        )
        assert cdp["hp03RuntimeExceptions"] == [], (
            f"Expected zero uncaught page errors, got: {cdp['hp03RuntimeExceptions']}"
        )

        hp03 = cdp["hp03"]
        assert hp03["viewportWidth"] == 1440
        assert hp03["viewportHeight"] == 900
        assert hp03["cardCount"] == 2
        assert "@danhdue" in hp03["picText"]
        assert "Start:" in hp03["timingText"]
        assert "End: Running" in hp03["timingText"]
        assert "⏱" in hp03["timingText"]
        assert "End: Running" in hp03["timingTitle"]
        assert hp03["liveDurationAttr"] == HANDOFF_START_ISO
        assert hp03["liveDurationText"] not in ("", "—")
        assert hp03["stage1LiveDurationAttr"] == STAGE1_START_ISO
        assert "End: Running" in hp03["stage1TimingText"]
        assert hp03["stageText"]

        pic_rect = hp03["picRect"]
        timing_rect = hp03["timingRect"]
        stage_rect = hp03["stageRect"]

        assert pic_rect["width"] > 0 and pic_rect["height"] > 0
        assert timing_rect["width"] > 0 and timing_rect["height"] > 0
        assert stage_rect["width"] > 0 and stage_rect["height"] > 0

        assert timing_rect["left"] >= pic_rect["right"] - 2, (
            f"Timing span must render right of PIC badge: timing={timing_rect}, pic={pic_rect}"
        )
        pic_center_y = (pic_rect["top"] + pic_rect["bottom"]) / 2
        timing_center_y = (timing_rect["top"] + timing_rect["bottom"]) / 2
        assert abs(timing_center_y - pic_center_y) <= 12, (
            f"Timing span must align on Row 1 with PIC badge: timing={timing_rect}, pic={pic_rect}"
        )
        assert timing_rect["right"] <= stage_rect["left"] + 2, (
            f"Timing span must stay left of stage badge: timing={timing_rect}, stage={stage_rect}"
        )
        overlaps_stage = not (
            timing_rect["right"] <= stage_rect["left"]
            or timing_rect["left"] >= stage_rect["right"]
            or timing_rect["bottom"] <= stage_rect["top"]
            or timing_rect["top"] >= stage_rect["bottom"]
        )
        assert not overlaps_stage, (
            f"Timing span must not overlap right-aligned stage badge: timing={timing_rect}, stage={stage_rect}"
        )

    def test_teet_st_03_live_duration_ticker_updates_in_place_without_sig_mutation(
        self,
        teet_e2e_session: dict[str, Any],
    ) -> None:
        """[TEET-ST-03] [Tier C - Integration] Headless Chrome 1-minute live duration ticker updates Doing durations in place without mutating Tier 2 DOM signature."""
        cdp = teet_e2e_session["cdp"]
        assert cdp["consoleErrors"] == [], (
            f"Expected zero console errors, got: {cdp['consoleErrors']}"
        )
        assert cdp["runtimeExceptions"] == [], (
            f"Expected zero uncaught page errors, got: {cdp['runtimeExceptions']}"
        )

        st03 = cdp["st03"]
        assert (
            "setInterval(updateLiveEpicDurations, 60000)" in st03["initDashboardSource"]
        )
        assert any(
            item.get("name") == "updateLiveEpicDurations" and item.get("delay") == 60000
            for item in st03["capturedIntervals"]
        ), (
            f"Expected 60000ms updateLiveEpicDurations interval, got: {st03['capturedIntervals']}"
        )

        assert st03["pollObserved"] is True
        assert st03["bumpedDuration"] == st03["serverDuration"] + 120
        assert st03["pollStartedAt"] == HANDOFF_START_ISO
        assert st03["pollEndedAt"] is None

        assert st03["sigBefore"]
        assert st03["sigAfter"] == st03["sigBefore"], (
            "Tier 2 wrapper dataset.sig must remain identical across volatile duration_seconds poll"
        )
        assert st03["keepAliveAfter"] == "1", (
            "Tier 2 wrapper innerHTML must not rebuild when dataset.sig is unchanged"
        )
        assert st03["liveElSameNode"] is True, (
            "[data-epic-live-duration] DOM node must update in place"
        )

        assert st03["durationBefore"] == st03["expectedBefore"]
        assert st03["durationAfter"] == st03["expectedAfter"]
        assert st03["durationAfter"] != st03["durationBefore"]
        before_mins = _parse_duration_minutes(st03["durationBefore"])
        after_mins = _parse_duration_minutes(st03["durationAfter"])
        assert after_mins - before_mins == 2, (
            f"Expected duration to advance by 2 minutes ({st03['durationBefore']} -> {st03['durationAfter']})"
        )
