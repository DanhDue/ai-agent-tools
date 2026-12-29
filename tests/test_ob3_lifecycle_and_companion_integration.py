"""Integration tests for Batch 3 Task 04: visual companion, prereq grounding, back-pressure, and runner quota/auth."""

from __future__ import annotations

import inspect
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

KIT_ROOT = Path(__file__).resolve().parents[1]
HELPER_JS = KIT_ROOT / "skills" / "dev-brainstorming" / "scripts" / "helper.js"
SERVER_CJS = KIT_ROOT / "skills" / "dev-brainstorming" / "scripts" / "server.cjs"
BACK_PRESSURE_SCRIPT = KIT_ROOT / "scripts" / "back_pressure.py"

for _p in (
    str(KIT_ROOT / "scripts"),
    str(KIT_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"),
    str(KIT_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import _state_envelope  # noqa: E402
import agy_dispatch  # noqa: E402
import back_pressure  # noqa: E402
import check_task_contract  # noqa: E402
import lifecycle_runner  # noqa: E402

MD_HEADER = (
    "# Gate Approval Ledger (Permanent)\n\n"
    "| Timestamp | Epic | Gate | Commit | Approved Scope | Deviations | By |\n"
    "|---|---|---|---|---|---|---|\n"
)


def _md_row(
    *,
    timestamp: str,
    epic: str,
    gate: int,
    commit: str = "abc1234",
    approved: str = "Gate passed",
    deviations: str = "",
    by: str = "developer",
) -> str:
    return (
        f"| {timestamp} | {epic} | {gate} | {commit} | "
        f"{approved} | {deviations} | {by} |\n"
    )


def _git(repo: Path, *args: str) -> None:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
    }
    subprocess.run(
        ["git", *args],
        cwd=repo,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )


def _init_git_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.com")
    (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-q", "-m", "init")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _isolated_env(home_dir: Path, **extra: str) -> dict[str, str]:
    home_dir.mkdir(parents=True, exist_ok=True)
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
    }
    env["HOME"] = str(home_dir)
    env["REAL_HOME"] = str(home_dir)
    env.update(extra)
    return env


def _read_pending_decision(repo: Path, epic: str) -> dict[str, Any]:
    path = repo / ".devtool" / "state" / "pending_decision.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    decisions = data.get("decisions", {})
    assert isinstance(decisions, dict)
    key = epic if epic in decisions else epic.replace("-", "_")
    return dict(decisions[key])


def _capture_helper_choice_payload(value: str) -> dict[str, Any]:
    script = (
        "const fs = require('fs');\n"
        "const vm = require('vm');\n"
        "const sent = [];\n"
        "let activeWs = null;\n"
        "class FakeWebSocket {\n"
        "  static OPEN = 1;\n"
        "  constructor() { this.readyState = 1; activeWs = this; }\n"
        "  send(msg) { sent.push(msg); }\n"
        "}\n"
        "const sandbox = {\n"
        "  window: { location: { host: '127.0.0.1:1' } },\n"
        "  document: { addEventListener() {}, getElementById() { return null; } },\n"
        "  WebSocket: FakeWebSocket,\n"
        "  setTimeout: () => 0,\n"
        "  Date,\n"
        "  JSON,\n"
        "};\n"
        "vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), sandbox);\n"
        "sandbox.window.brainstorm.choice(process.argv[2]);\n"
        "process.stdout.write(sent[0] || '');\n"
    )
    proc = subprocess.run(
        ["node", "-e", script, str(HELPER_JS), value],
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    )
    payload = json.loads(proc.stdout)
    assert isinstance(payload, dict)
    return payload


def _send_ws_messages(port: int, messages: list[dict[str, Any]]) -> None:
    script = (
        "const http = require('http');\n"
        "const crypto = require('crypto');\n"
        "const serverMod = require(process.argv[1]);\n"
        "const port = Number(process.argv[2]);\n"
        "const messages = JSON.parse(process.argv[3]);\n"
        "function maskFrame(payloadObj) {\n"
        "  const payload = Buffer.from(JSON.stringify(payloadObj), 'utf8');\n"
        "  const mask = crypto.randomBytes(4);\n"
        "  const header = payload.length < 126\n"
        "    ? Buffer.from([0x81, 0x80 | payload.length])\n"
        "    : (() => { const b = Buffer.alloc(4); b[0] = 0x81; b[1] = 0x80 | 126; b.writeUInt16BE(payload.length, 2); return b; })();\n"
        "  const masked = Buffer.alloc(payload.length);\n"
        "  for (let i = 0; i < payload.length; i++) masked[i] = payload[i] ^ mask[i % 4];\n"
        "  return Buffer.concat([header, mask, masked]);\n"
        "}\n"
        "const req = http.request({\n"
        "  hostname: '127.0.0.1',\n"
        "  port,\n"
        "  path: '/',\n"
        "  headers: {\n"
        "    Connection: 'Upgrade',\n"
        "    Upgrade: 'websocket',\n"
        "    'Sec-WebSocket-Version': '13',\n"
        "    'Sec-WebSocket-Key': crypto.randomBytes(16).toString('base64'),\n"
        "  },\n"
        "});\n"
        "req.on('upgrade', (_res, socket) => {\n"
        "  for (const msg of messages) socket.write(maskFrame(msg));\n"
        "  setTimeout(() => { socket.write(Buffer.from([0x88, 0x80, 0, 0, 0, 0])); socket.end(); }, 150);\n"
        "});\n"
        "req.on('error', (err) => { console.error(err.message); process.exit(1); });\n"
        "req.end();\n"
        "void serverMod;\n"
    )
    subprocess.run(
        ["node", "-e", script, str(SERVER_CJS), str(port), json.dumps(messages)],
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    )


def _wait_for_server_info(state_dir: Path, timeout_s: float = 5.0) -> None:
    info_file = state_dir / "server-info"
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if info_file.is_file() and info_file.read_text(encoding="utf-8").strip():
            return
        time.sleep(0.05)
    raise AssertionError("server.cjs did not write server-info within timeout")


def test_ob3_hp_04_companion_prereq_and_gate5_landed(tmp_path: Path) -> None:
    """[OB3-HP-04] [Tier C - Integration] Visual companion choice() writes to events file and prerequisite (new) paths plus Gate 5 merge-landed state pass."""
    # 1. Visual companion helper.js + server.cjs (#2607)
    helper_payload = _capture_helper_choice_payload("alpha")
    assert helper_payload.get("type") == "choice"
    assert helper_payload.get("value") == "alpha"
    assert helper_payload.get("choice") == "alpha"

    session_dir = tmp_path / "companion"
    state_dir = session_dir / "state"
    port = _free_port()
    env = _isolated_env(
        tmp_path / "home",
        BRAINSTORM_DIR=str(session_dir),
        BRAINSTORM_PORT=str(port),
        BRAINSTORM_HOST="127.0.0.1",
        BRAINSTORM_OWNER_PID=str(os.getpid()),
    )
    proc = subprocess.Popen(
        ["node", str(SERVER_CJS)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        _wait_for_server_info(state_dir)
        _send_ws_messages(
            port,
            [helper_payload, {"type": "choice", "value": "beta", "timestamp": 1}],
        )
        events_file = state_dir / "events"
        deadline = time.monotonic() + 3.0
        lines: list[str] = []
        while time.monotonic() < deadline:
            if events_file.is_file():
                lines = [
                    ln
                    for ln in events_file.read_text(encoding="utf-8").splitlines()
                    if ln.strip()
                ]
                if len(lines) >= 2:
                    break
            time.sleep(0.05)
        parsed = [json.loads(ln) for ln in lines]
        choices = [row.get("choice") for row in parsed]
        assert choices == ["alpha", "beta"]
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)

    # 2. Prerequisite (new) path grounding (#2609)
    prereq_repo = tmp_path / "prereq_repo"
    _init_git_repo(prereq_repo)
    checker = check_task_contract.Checker(prereq_repo)
    allowed_md = "## Files\n\nAllowed files:\n- `pkg/prereq_dir/extra.py` (new)\n"
    check_task_contract.check_allowed(
        checker,
        "task_01",
        allowed_md,
        design=True,
        prereq_files={"pkg/prereq_dir/base.py"},
        ancestor_new_files=set(),
    )
    assert checker.problems == []

    # 3. Back-pressure Gate 5 merge/landed detection (#2553)
    bp_repo = tmp_path / "bp_repo"
    _init_git_repo(bp_repo)
    devtool = bp_repo / ".devtool"
    devtool.mkdir(parents=True, exist_ok=True)
    gamma_hld = devtool / "epic" / "gamma" / "gamma.md"
    gamma_hld.parent.mkdir(parents=True, exist_ok=True)
    gamma_hld.write_text("# gamma\n\n- **Status**: Done\n", encoding="utf-8")
    (devtool / "GATE_LEDGER.md").write_text(
        MD_HEADER
        + _md_row(
            timestamp="2026-12-20T10:00:00Z",
            epic="alpha",
            gate=4,
            approved="Gate 4 passed",
        )
        + _md_row(
            timestamp="2026-12-20T11:00:00Z",
            epic="alpha",
            gate=5,
            approved="Option 1: Merge back to main locally",
        )
        + _md_row(
            timestamp="2026-12-20T10:00:00Z",
            epic="beta",
            gate=4,
            approved="Gate 4 passed",
        )
        + _md_row(
            timestamp="2026-12-20T10:00:00Z",
            epic="beta",
            gate=5,
            approved="Gate 5 landed as abc1234",
        )
        + _md_row(
            timestamp="2026-12-20T10:00:00Z",
            epic="gamma",
            gate=4,
            approved="Gate 4 passed",
        ),
        encoding="utf-8",
    )
    assert back_pressure.has_landed(bp_repo, "alpha") is True
    assert back_pressure.has_landed(bp_repo, "beta") is True
    assert back_pressure.has_landed(bp_repo, "gamma") is True
    assert back_pressure.awaiting_epics(bp_repo, exclude="demo") == []


def test_ob3_ec_03_back_pressure_reason_without_hld_or_gate5(tmp_path: Path) -> None:
    """[OB3-EC-03] [Tier C - Integration] back_pressure.py handles non-landing, revoked, timestamp-tied Gate 5 rows and prints no HLD reason."""
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    charter_path = repo / ".agents" / "config" / "charter.json"
    charter_path.parent.mkdir(parents=True, exist_ok=True)
    charter_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "tier": "oss",
                "load_bearing_paths": ["src/**"],
                "behaviour_doc_paths": ["skills/**/*.md"],
                "max_epics_awaiting_finish": 3,
            }
        ),
        encoding="utf-8",
    )
    devtool = repo / ".devtool"
    devtool.mkdir(parents=True, exist_ok=True)
    (devtool / "GATE_LEDGER.md").write_text(
        MD_HEADER
        + _md_row(timestamp="2026-12-20T10:00:00Z", epic="non_landing", gate=4)
        + _md_row(
            timestamp="2026-12-20T11:00:00Z",
            epic="non_landing",
            gate=5,
            approved="Gate 5 approved — keep branch, deferred merge",
        )
        + _md_row(timestamp="2026-12-20T10:00:00Z", epic="option_pr", gate=4)
        + _md_row(
            timestamp="2026-12-20T11:00:00Z",
            epic="option_pr",
            gate=5,
            approved="Gate 5 approved — Option 2: open PR",
        )
        + _md_row(timestamp="2026-12-20T10:00:00Z", epic="revoked_g5", gate=4)
        + _md_row(
            timestamp="2026-12-20T11:00:00Z",
            epic="revoked_g5",
            gate=5,
            approved="Option 1: merge locally",
        )
        + _md_row(
            timestamp="2026-12-20T12:00:00Z",
            epic="revoked_g5",
            gate=5,
            approved="REVOKED: rolled back",
        )
        + _md_row(
            timestamp="2026-12-20T10:00:00Z",
            epic="tied_earlier",
            gate=5,
            approved="Option 1: merge locally",
        )
        + _md_row(timestamp="2026-12-20T10:00:00Z", epic="tied_earlier", gate=4)
        + _md_row(timestamp="2026-12-20T10:00:00Z", epic="reopened", gate=4)
        + _md_row(
            timestamp="2026-12-20T11:00:00Z",
            epic="reopened",
            gate=5,
            approved="Option 1: merge locally",
        )
        + _md_row(timestamp="2026-12-20T12:00:00Z", epic="reopened", gate=4)
        + _md_row(timestamp="2026-12-20T10:00:00Z", epic="plain_missing", gate=4),
        encoding="utf-8",
    )

    expected = [
        "non_landing",
        "option_pr",
        "plain_missing",
        "reopened",
        "revoked_g5",
        "tied_earlier",
    ]
    assert back_pressure.awaiting_epics(repo, exclude="demo") == expected
    for slug in expected:
        assert back_pressure.has_landed(repo, slug) is False

    res = subprocess.run(
        [sys.executable, str(BACK_PRESSURE_SCRIPT), "--epic", "demo"],
        cwd=repo,
        env=_isolated_env(tmp_path / "home"),
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert res.returncode == 0, res.stderr
    assert res.stdout == (
        "BACK_PRESSURE: status=warn awaiting=6 limit=3 tier=oss "
        f"epics={','.join(expected)} release=none\n"
    )
    assert "BACK_PRESSURE:" not in res.stderr
    for slug in expected:
        assert f"{slug} (no HLD, no Gate 5 row)" in res.stderr

    # Cross-file timestamp tie is ambiguous and must NOT be treated as landed.
    tie_repo = tmp_path / "tie_repo"
    _init_git_repo(tie_repo)
    tie_state = tie_repo / ".devtool" / "state"
    tie_state.mkdir(parents=True, exist_ok=True)
    (tie_state / "gate_ledger.jsonl").write_text(
        json.dumps(
            {
                "timestamp": "2026-12-20T10:00:00Z",
                "epic": "cross_tie",
                "gate": 4,
                "commit": "abc1234",
                "approved": "Gate 4 passed",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (tie_repo / ".devtool" / "GATE_LEDGER.md").write_text(
        MD_HEADER
        + _md_row(
            timestamp="2026-12-20T10:00:00Z",
            epic="cross_tie",
            gate=5,
            approved="Option 1: merge locally",
        ),
        encoding="utf-8",
    )
    assert back_pressure.has_landed(tie_repo, "cross_tie") is False
    assert back_pressure.awaiting_epics(tie_repo, exclude="demo") == ["cross_tie"]


def test_ob3_st_02_quota_gate_no_redirect_stdout_race(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[OB3-ST-02] [Tier C - Integration] lifecycle_runner runs quota gate without redirect_stdout, stops on auth_expired, and parses raw-newline plan JSON."""
    # 1. No redirect_stdout in _invoke_quota_gate + concurrent worker stdout preserved (#2622)
    invoke_src = inspect.getsource(lifecycle_runner.LifecycleRunner._invoke_quota_gate)
    assert "redirect_stdout" not in invoke_src

    repo = tmp_path / "runner_repo"
    _init_git_repo(repo)
    real_home = tmp_path / "real_home"
    real_home.mkdir()
    monkeypatch.setenv("HOME", str(real_home))
    monkeypatch.setenv("REAL_HOME", str(real_home))
    epic = "demo_epic"
    runner = lifecycle_runner.LifecycleRunner(
        root=repo,
        epic_slug=epic,
        config=lifecycle_runner.RunnerConfig(real_home=real_home),
    )

    entered = threading.Event()
    release = threading.Event()

    def slow_quota_dict(*_a: Any, **_kw: Any) -> dict[str, Any]:
        entered.set()
        release.wait(timeout=2.0)
        return {
            "sufficient": False,
            "personas": [
                {
                    "persona": "programmer",
                    "cli": "agy",
                    "alias": "hydrogen",
                    "sufficient": False,
                    "quota_line": "5H=1.0%",
                    "warning": None,
                }
            ],
        }

    runner.quota_gate = slow_quota_dict

    def noisy_worker() -> None:
        entered.wait(timeout=2.0)
        print("WORKER_NOISE_LINE", flush=True)
        release.set()

    worker = threading.Thread(target=noisy_worker)
    worker.start()
    ok_quota = runner._run_quota_gate(("programmer",))
    worker.join(timeout=2.0)

    captured_out = capsys.readouterr().out
    assert "WORKER_NOISE_LINE" in captured_out
    assert ok_quota is False
    assert runner.state.halt_reason == "QUOTA_LOW"
    decision_q = _read_pending_decision(repo, epic)
    assert decision_q["kind"] == "quota"
    assert "5H=1.0%" in str(decision_q["reason"])

    # Default dev_config.cmd_quota_check path runs via subprocess without redirect_stdout
    # and honors RunnerConfig(real_home=...) even when HOME points into an isolated profile.
    fake_host_home = tmp_path / "fake_host_home"
    fake_profile_home = fake_host_home / "antigravity_homes" / "fake-profile"
    fake_profile_home.mkdir(parents=True)
    fake_cfg = fake_host_home / ".d3nexus" / "personas.json"
    fake_cfg.parent.mkdir(parents=True)
    fake_cfg.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "overrides": {"programmer": {"model": "argon", "effort": "high"}},
            }
        ),
        encoding="utf-8",
    )
    real_cfg = real_home / ".d3nexus" / "personas.json"
    real_cfg.parent.mkdir(parents=True, exist_ok=True)
    real_cfg.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "overrides": {"programmer": {"model": "neon", "effort": "xhigh"}},
            }
        ),
        encoding="utf-8",
    )
    sub_repo = tmp_path / "runner_sub_repo"
    _init_git_repo(sub_repo)
    sub_runner = lifecycle_runner.LifecycleRunner(
        root=sub_repo,
        epic_slug=epic,
        config=lifecycle_runner.RunnerConfig(real_home=real_home),
    )
    with monkeypatch.context() as mp:
        mp.setenv("HOME", str(fake_profile_home))
        sub_res, sub_out = sub_runner._invoke_quota_gate(("programmer",))
    assert sub_res in (0, 2)
    sub_payload = json.loads(sub_out)
    assert isinstance(sub_payload, dict)
    assert sub_payload["personas"][0]["alias"] == "neon"

    # 2. auth_expired stop propagation in pooled and direct dispatch (#2626)
    pooled_repo = tmp_path / "pooled_auth_repo"
    _init_git_repo(pooled_repo)
    pooled_runner = lifecycle_runner.LifecycleRunner(
        root=pooled_repo,
        epic_slug=epic,
        config=lifecycle_runner.RunnerConfig(real_home=real_home),
    )
    pooled_runner.dispatcher.pool_dispatcher = lambda *_a, **_kw: (
        agy_dispatch.DispatchResult(
            status="auth_expired",
            profile_used=None,
            attempts=1,
            exit_code=1,
            reason="OAuth session expired. Run `claude auth login`.",
            report=[],
        )
    )
    _, _, _, p_ok = pooled_runner._dispatch_persona(
        "programmer", "write", "hello", task_id="task_01"
    )
    assert p_ok is False
    assert pooled_runner.state.halt_reason == "MODEL_UNAVAILABLE"
    p_hb = _state_envelope.read_epic_heartbeat(pooled_repo, epic)
    assert p_hb["checkpoint"]["event"] == "model_unavailable"
    p_decision = _read_pending_decision(pooled_repo, epic)
    assert p_decision["kind"] == "blocker"
    assert "claude auth login" in str(p_decision["reason"])

    direct_repo = tmp_path / "direct_auth_repo"
    _init_git_repo(direct_repo)
    direct_runner = lifecycle_runner.LifecycleRunner(
        root=direct_repo,
        epic_slug=epic,
        config=lifecycle_runner.RunnerConfig(real_home=real_home),
    )
    direct_runner.dispatcher.pool_dispatcher = None
    with patch.object(
        lifecycle_runner.ModelDispatcher,
        "dispatch",
        return_value=(1, "OAuth session expired and could not be refreshed", ""),
    ):
        _, _, _, d_ok = direct_runner._dispatch_persona(
            "programmer", "write", "hello", task_id="task_02"
        )
    assert d_ok is False
    assert direct_runner.state.halt_reason == "MODEL_UNAVAILABLE"
    d_hb = _state_envelope.read_epic_heartbeat(direct_repo, epic)
    assert d_hb["checkpoint"]["event"] == "model_unavailable"
    d_decision = _read_pending_decision(direct_repo, epic)
    assert d_decision["kind"] == "blocker"
    assert "OAuth session expired" in str(d_decision["reason"])

    # 3. Raw-newline plan_markdown recovery via strict=False (#2544)
    raw_fenced = (
        "Summary follows:\n"
        "```json\n"
        '{"status": "PLANNED", "plan_markdown": "## Plan\n- Step 1\n- Step 2"}\n'
        "```\n"
    )
    parsed = lifecycle_runner._extract_last_fenced_json(raw_fenced)
    assert parsed is not None
    assert parsed.get("status") == "PLANNED"
    assert parsed.get("plan_markdown") == "## Plan\n- Step 1\n- Step 2"


def test_quota_gate_timeout_reports_distinct_blocker_reason(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Subprocess timeout in _invoke_quota_gate reports a distinct blocker halt instead of QUOTA_LOW."""
    repo = tmp_path / "timeout_repo"
    _init_git_repo(repo)
    real_home = tmp_path / "real_home"
    real_home.mkdir()
    monkeypatch.setenv("HOME", str(real_home))
    monkeypatch.setenv("REAL_HOME", str(real_home))
    epic = "demo_epic"
    runner = lifecycle_runner.LifecycleRunner(
        root=repo,
        epic_slug=epic,
        config=lifecycle_runner.RunnerConfig(real_home=real_home),
    )

    def _raise_timeout(*_a: Any, **_kw: Any) -> Any:
        raise subprocess.TimeoutExpired(cmd=["dev_config.py"], timeout=120)

    monkeypatch.setattr(lifecycle_runner, "_REAL_SUBPROCESS_RUN", _raise_timeout)
    code, detail = runner._invoke_quota_gate(("programmer",))
    assert code == 124
    assert "timed out" in detail

    ok = runner._run_quota_gate(("programmer",))
    assert ok is False
    assert runner.state.halt_reason == "QUOTA_CHECK_TIMEOUT"
    assert runner.state.halt_reason != "QUOTA_LOW"
    decision = _read_pending_decision(repo, epic)
    assert decision["kind"] == "blocker"
    assert "timed out" in str(decision["reason"])
