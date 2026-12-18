"""Tier C1 tests for the epic token report and the dispatch ledger.

Covers BDD Scenarios:
- LTE-HP-01: The token report totals an epic by role
- LTE-HP-02: Every dispatch is recorded and the report uses the record to name the persona
- LTE-EC-01: A message id repeated in a transcript is counted once
- LTE-EC-02: Sessions outside the epic's time window are excluded
- LTE-EC-03: An epic whose name is a prefix of another is not mixed with it
- LTE-EC-12: A stale gate ledger does not hide an explicit session
- LTE-EC-13: Calls are counted by their own timestamp, so a session that starts before the window is kept
- LTE-AR-01: The token report holds counts and no transcript text
- LTE-AR-02: Recording a dispatch never writes into the kit under a test harness and never fails the dispatch
- LTE-FR-01: A missing or damaged transcript store yields a report, not an error
- LTE-FR-02: A session id that is a path is rejected
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
REPORT_SCRIPT = SCRIPTS_DIR / "token_report.py"
D3NEXUS_BIN = REPO_ROOT / "bin" / "d3nexus"
ENVELOPE_SCRIPT = SCRIPTS_DIR / "_state_envelope.py"
DISPATCH_SCRIPT = SCRIPTS_DIR / "agy_dispatch.py"
PERSONA_SCRIPT = SCRIPTS_DIR / "persona_config.py"

REPORT_KEYS = [
    "schema_version",
    "epic",
    "window",
    "totals",
    "roles",
    "personas",
    "not_measured",
    "dispatch_concurrency",
    "skipped_lines",
    "reason",
]
LEDGER_HEADER = (
    "| Timestamp | Epic | Gate | Commit | Note | Evidence | Approver |\n"
    "|---|---|---|---|---|---|---|\n"
)


def _load_private(name: str, path: Path) -> ModuleType:
    """Load a production module by path under a private name so a patch cannot leak to other suites."""
    if not path.is_file():
        pytest.fail(f"Expected module does not exist yet: {path}")
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def report_mod() -> ModuleType:
    return _load_private("_lte_token_report", REPORT_SCRIPT)


@pytest.fixture
def harness(monkeypatch: pytest.MonkeyPatch) -> dict[str, ModuleType]:
    """Private envelope, wired into a private dispatch module, so patching the kit root cannot leak."""
    envelope = _load_private("_lte_state_envelope", ENVELOPE_SCRIPT)
    persona = sys.modules.get("persona_config") or _load_private(
        "persona_config", PERSONA_SCRIPT
    )
    monkeypatch.setitem(sys.modules, "persona_config", persona)
    monkeypatch.setitem(sys.modules, "_state_envelope", envelope)
    dispatch = _load_private("_lte_agy_dispatch", DISPATCH_SCRIPT)
    return {"envelope": envelope, "dispatch": dispatch, "persona": persona}


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test Engineer",
            "-c",
            "user.email=test@example.com",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null"},
    )


def _init_repo(path: Path) -> Path:
    """Create a git repository with one commit at path and return its resolved path."""
    path.mkdir(parents=True)
    _git(path, "init", "-q", "-b", "main")
    (path / "README.md").write_text("fixture\n", encoding="utf-8")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "Initial fixture")
    return path.resolve()


def _write_gate_ledger(root: Path, rows: list[tuple[str, str]]) -> None:
    """Write a gate ledger of (timestamp, epic) rows in the format of the real file."""
    body = "".join(
        f"| {ts} | {epic} | 2 | abc1234 | note |  | developer |\n" for ts, epic in rows
    )
    ledger = root / ".devtool" / "GATE_LEDGER.md"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_text("# Gate Ledger\n\n" + LEDGER_HEADER + body, encoding="utf-8")


def _assistant(
    ts: str,
    context: int,
    *,
    cwd: Path,
    session: str,
    msg_id: str | None = None,
    cache_read: int = 0,
    cache_write: int = 0,
    output: int = 5,
    tool_inputs: list[dict[str, Any]] | None = None,
    text: str = "reply",
) -> dict[str, Any]:
    """Build one assistant transcript line whose context is `context` tokens."""
    content: list[dict[str, Any]] = [{"type": "text", "text": text}]
    for tool_input in tool_inputs or []:
        content.append({"type": "tool_use", "name": "Bash", "input": tool_input})
    message: dict[str, Any] = {
        "role": "assistant",
        "content": content,
        "usage": {
            "input_tokens": context - cache_read - cache_write,
            "cache_read_input_tokens": cache_read,
            "cache_creation_input_tokens": cache_write,
            "output_tokens": output,
        },
    }
    if msg_id is not None:
        message["id"] = msg_id
    return {
        "type": "assistant",
        "timestamp": ts,
        "cwd": str(cwd),
        "sessionId": session,
        "message": message,
    }


def _user(ts: str, *, cwd: Path, session: str, text: str = "hello") -> dict[str, Any]:
    return {
        "type": "user",
        "timestamp": ts,
        "cwd": str(cwd),
        "sessionId": session,
        "message": {"role": "user", "content": text},
    }


def _write_session(
    projects: Path,
    project_dir: str,
    session: str,
    lines: Sequence[dict[str, Any] | str],
) -> Path:
    """Write one transcript file; a str line is written verbatim (to model damage)."""
    path = projects / project_dir / f"{session}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered = [ln if isinstance(ln, str) else json.dumps(ln) for ln in lines]
    path.write_text("\n".join(rendered) + "\n", encoding="utf-8")
    return path


def _run_report(
    root: Path, projects: Path, *extra: str, epic: str = "demo"
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(REPORT_SCRIPT),
            "--epic",
            epic,
            "--root",
            str(root),
            "--projects-dir",
            str(projects),
            *extra,
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def _report(root: Path, epic: str = "demo") -> dict[str, Any]:
    path = root / ".devtool" / "epic" / epic / "token_report.json"
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def _fixture_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    return repo.resolve()


class TestLteTokenReport_Integration:
    """Tier C1 scenarios of the token report and the dispatch ledger; the class name is the runner provenance."""

    def test_lte_hp_01_report_totals_by_role(self, tmp_path: Path) -> None:
        """[LTE-HP-01] The token report totals an epic by role."""
        repo = _fixture_repo(tmp_path)
        projects = tmp_path / "projects"
        _write_gate_ledger(
            repo,
            [
                ("2026-01-01T00:00:00+00:00", "demo"),
                ("2026-01-02T00:00:00+00:00", "demo"),
            ],
        )
        epic_flag = [{"command": "d3nexus run-checks --epic demo task_01"}]
        _write_session(
            projects,
            "-repo",
            "s-a",
            [
                _user("2026-01-01T09:59:00.000Z", cwd=repo, session="s-a"),
                _assistant(
                    "2026-01-01T10:00:00.000Z",
                    100,
                    cwd=repo,
                    session="s-a",
                    msg_id="a1",
                    cache_read=90,
                    output=5,
                    tool_inputs=epic_flag,
                ),
                _assistant(
                    "2026-01-01T10:01:00.000Z",
                    200,
                    cwd=repo,
                    session="s-a",
                    msg_id="a2",
                    cache_read=190,
                    output=5,
                ),
                _assistant(
                    "2026-01-01T10:02:00.000Z",
                    300,
                    cwd=repo,
                    session="s-a",
                    msg_id="a3",
                    cache_read=240,
                    cache_write=50,
                    output=5,
                ),
            ],
        )
        slot = repo / ".worktrees" / "demo-slot-1"
        _write_session(
            projects,
            "-repo-slot",
            "s-b",
            [
                _assistant(
                    "2026-01-01T11:00:00.000Z", 40, cwd=slot, session="s-b", msg_id="b1"
                ),
                _assistant(
                    "2026-01-01T11:01:00.000Z", 60, cwd=slot, session="s-b", msg_id="b2"
                ),
            ],
        )
        wt = repo / ".worktrees" / "demo"
        _write_session(
            projects,
            "-repo-wt",
            "s-c",
            [
                _assistant(
                    "2026-01-01T12:00:00.000Z", 80, cwd=wt, session="s-c", msg_id="c1"
                )
            ],
        )

        proc = _run_report(repo, projects)

        assert proc.returncode == 0, proc.stderr
        report = _report(repo)
        assert report["schema_version"] == 1
        orchestrator = report["roles"]["orchestrator"]
        assert orchestrator == {
            "sessions": 1,
            "calls": 3,
            "cache_read_tokens": 520,
            "cache_write_tokens": 50,
            "input_tokens": 30,
            "output_tokens": 15,
            "mean_context": 200,
            "peak_context": 300,
        }
        headless = report["roles"]["headless"]
        assert (headless["sessions"], headless["calls"]) == (2, 3)
        assert headless["first_call_context_median"] == 60
        assert (report["totals"]["sessions"], report["totals"]["calls"]) == (3, 6)
        assert proc.stdout.splitlines()[-1] == (
            "Token report: sessions=3 calls=6 cache_read=520 mean_context=130 peak_context=300"
        )

    def test_lte_hp_01_d3nexus_token_report_subcommand_runs_the_script(
        self, tmp_path: Path
    ) -> None:
        """[LTE-HP-01] The d3nexus token-report subcommand resolves to the report script."""
        repo = _fixture_repo(tmp_path)

        proc = subprocess.run(
            [
                sys.executable,
                str(D3NEXUS_BIN),
                "token-report",
                "--epic",
                "demo",
                "--root",
                str(repo),
                "--projects-dir",
                str(tmp_path / "absent"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )

        assert proc.returncode == 0, proc.stderr
        assert (repo / ".devtool" / "epic" / "demo" / "token_report.json").is_file()
        assert (
            "token-report"
            in subprocess.run(
                [sys.executable, str(D3NEXUS_BIN), "--help"],
                capture_output=True,
                text=True,
                check=False,
            ).stdout
        )

    def test_lte_hp_02_dispatches_are_recorded_and_name_the_persona(
        self,
        harness: dict[str, ModuleType],
        report_mod: ModuleType,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """[LTE-HP-02] Every dispatch is recorded and the report uses the record to name the persona."""
        monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
        monkeypatch.delenv("VERIFY_SH_ACTIVE", raising=False)
        repo = _init_repo(tmp_path / "repo")
        slot = repo / ".worktrees" / "demo-slot-1"
        slot.mkdir(parents=True)
        prompt = tmp_path / "prompt.txt"
        prompt.write_text("do the task\n", encoding="utf-8")
        dispatch, persona = harness["dispatch"], harness["persona"]

        def binding(cli: str, name: str) -> Any:
            return persona.PersonaBinding(
                persona=name,
                alias=f"{cli}-alias",
                cli=cli,
                model_id="model-x",
                effort="none",
                quota_pool="pool",
                fallback_alias=None,
                sources={},
            )

        def launcher(argv: list[str], **kw: Any) -> tuple[int, str, str]:
            time.sleep(0.02)
            return (0, "ok\n", "")

        first = dispatch.run_on_pool(
            binding("claude", "programmer"),
            "write",
            prompt_file=prompt,
            cwd=slot,
            log=tmp_path / "first.log",
            owner={"epic": "demo", "task": "task_01", "slot": 1},
            launcher=launcher,
        )
        second = dispatch.run_on_pool(
            binding("codex", "ai_architect_reviewer"),
            "read-only",
            prompt_file=prompt,
            cwd=repo,
            log=tmp_path / "second.log",
            owner={"epic": "demo"},
            launcher=launcher,
        )

        assert (first.status, second.status) == ("ok", "ok")
        ledger = repo / ".devtool" / "logs" / "dispatch_demo.jsonl"
        records = [
            json.loads(ln) for ln in ledger.read_text(encoding="utf-8").splitlines()
        ]
        assert len(records) == 2
        keys = {
            "ts_start",
            "ts_end",
            "ts_exec_start",
            "queued_seconds",
            "exec_intervals",
            "epic",
            "task",
            "slot",
            "persona",
            "cli",
            "mode",
            "cwd",
            "status",
            "exit_code",
        }
        assert all(set(rec) == keys for rec in records)
        assert (records[0]["persona"], records[0]["cli"], records[0]["mode"]) == (
            "programmer",
            "claude",
            "write",
        )
        assert (records[0]["task"], records[0]["slot"], records[0]["cwd"]) == (
            "task_01",
            1,
            str(slot.resolve()),
        )
        assert (records[1]["task"], records[1]["slot"]) == (None, None)
        assert (records[1]["status"], records[1]["exit_code"]) == ("ok", 0)
        start = datetime.fromisoformat(records[0]["ts_start"])
        end = datetime.fromisoformat(records[0]["ts_end"])
        assert start.tzinfo is not None and start < end
        projects = tmp_path / "projects"
        middle = (start + (end - start) / 2).astimezone(timezone.utc)
        _write_session(
            projects,
            "-repo-slot",
            "s-w",
            [
                _assistant(
                    middle.isoformat().replace("+00:00", "Z"),
                    50,
                    cwd=slot,
                    session="s-w",
                    msg_id="w1",
                )
            ],
        )

        report = report_mod.build_report("demo", repo, projects, [], None, None)

        assert report["personas"]["programmer"]["sessions"] == 1
        assert "unattributed" not in report["personas"]
        assert report["not_measured"] == [
            {"cli": "codex", "persona": "ai_architect_reviewer", "dispatches": 1}
        ]

    @pytest.mark.parametrize(
        ("session_ts", "expected_persona"),
        [
            ("2026-01-01T10:00:30Z", "programmer"),
            ("2026-01-01T10:09:00Z", "unattributed"),
        ],
        ids=["inside-a-dispatch-interval", "outside-every-interval"],
    )
    def test_lte_hp_02_persona_comes_from_the_record_covering_the_first_timestamp(
        self,
        report_mod: ModuleType,
        tmp_path: Path,
        session_ts: str,
        expected_persona: str,
    ) -> None:
        """[LTE-HP-02] A headless session without a covering dispatch record is unattributed."""
        repo = _fixture_repo(tmp_path)
        slot = repo / ".worktrees" / "demo-slot-1"
        ledger = repo / ".devtool" / "logs" / "dispatch_demo.jsonl"
        ledger.parent.mkdir(parents=True)
        record = {
            "ts_start": "2026-01-01T10:00:00+00:00",
            "ts_end": "2026-01-01T10:05:00+00:00",
            "epic": "demo",
            "task": "task_01",
            "slot": 1,
            "persona": "programmer",
            "cli": "claude",
            "mode": "write",
            "cwd": str(slot),
            "status": "ok",
            "exit_code": 0,
        }
        decoy = {
            **record,
            "persona": "decoy",
            "slot": 2,
            "cwd": str(repo / ".worktrees" / "demo-slot-2"),
        }
        ledger.write_text(
            "not json\n[1]\n"
            + json.dumps({"cli": "claude"})
            + "\n"
            + json.dumps(decoy)
            + "\n"
            + json.dumps(record)
            + "\n",
            encoding="utf-8",
        )
        projects = tmp_path / "projects"
        _write_session(
            projects,
            "-slot",
            "s-1",
            [_assistant(session_ts, 50, cwd=slot, session="s-1", msg_id="x1")],
        )

        report = report_mod.build_report("demo", repo, projects, [], None, None)

        assert list(report["personas"]) == [expected_persona]
        assert report["not_measured"] == []

    def test_lte_ec_01_repeated_message_id_is_counted_once(
        self, tmp_path: Path
    ) -> None:
        """[LTE-EC-01] A message id repeated in a transcript is counted once."""
        repo = _fixture_repo(tmp_path)
        projects = tmp_path / "projects"
        flag = [{"command": "d3nexus run-checks --epic demo"}]
        _write_session(
            projects,
            "-repo",
            "s-1",
            [
                _assistant(
                    "2026-01-01T10:00:00Z",
                    100,
                    cwd=repo,
                    session="s-1",
                    msg_id="msg_1",
                    tool_inputs=flag,
                ),
                _assistant(
                    "2026-01-01T10:00:01Z", 100, cwd=repo, session="s-1", msg_id="msg_1"
                ),
                _assistant(
                    "2026-01-01T10:01:00Z", 300, cwd=repo, session="s-1", msg_id="msg_2"
                ),
            ],
        )

        proc = _run_report(repo, projects)

        assert proc.returncode == 0, proc.stderr
        orchestrator = _report(repo)["roles"]["orchestrator"]
        assert (
            orchestrator["calls"],
            orchestrator["mean_context"],
            orchestrator["peak_context"],
        ) == (2, 200, 300)

    def test_lte_ec_02_sessions_outside_the_window_are_excluded(
        self, tmp_path: Path
    ) -> None:
        """[LTE-EC-02] Sessions outside the epic's time window are excluded."""
        repo = _fixture_repo(tmp_path)
        projects = tmp_path / "projects"
        _write_gate_ledger(
            repo,
            [
                ("2026-01-01T00:00:00+00:00", "demo"),
                ("2026-01-02T00:00:00+00:00", "demo"),
            ],
        )
        for number, ts in ((1, "2026-01-01T12:00:00Z"), (2, "2026-01-05T00:00:00Z")):
            slot = repo / ".worktrees" / f"demo-slot-{number}"
            _write_session(
                projects,
                f"-slot{number}",
                f"s-{number}",
                [
                    _assistant(
                        ts, 50, cwd=slot, session=f"s-{number}", msg_id=f"m{number}"
                    )
                ],
            )

        assert _run_report(repo, projects).returncode == 0
        first = _report(repo)
        assert (
            _run_report(repo, projects, "--until", "2026-01-06T00:00:00Z").returncode
            == 0
        )
        second = _report(repo)

        assert first["roles"]["headless"]["sessions"] == 1
        assert second["roles"]["headless"]["sessions"] == 2
        assert first["window"] == {
            "since": "2026-01-01T00:00:00+00:00",
            "until": "2026-01-02T00:00:00+00:00",
        }
        assert second["window"]["until"] == "2026-01-06T00:00:00+00:00"

    def test_lte_ec_03_epic_name_prefix_is_not_mixed_with_another_epic(
        self, tmp_path: Path
    ) -> None:
        """[LTE-EC-03] An epic whose name is a prefix of another is not mixed with it."""
        repo = _fixture_repo(tmp_path)
        projects = tmp_path / "projects"
        for number, name in enumerate(["demo-slot-2", "demo_v2", "demo_v2-slot-1"]):
            cwd = repo / ".worktrees" / name
            _write_session(
                projects,
                f"-wt{number}",
                f"s-wt{number}",
                [
                    _assistant(
                        "2026-01-01T10:00:00Z",
                        50,
                        cwd=cwd,
                        session=f"s-wt{number}",
                        msg_id="m",
                    )
                ],
            )
        for number, epic_arg in enumerate(["--epic demo", "--epic demo_v2"]):
            _write_session(
                projects,
                "-repo",
                f"s-primary{number}",
                [
                    _assistant(
                        "2026-01-01T10:00:00Z",
                        50,
                        cwd=repo,
                        session=f"s-primary{number}",
                        msg_id="m",
                        tool_inputs=[{"command": f"d3nexus x {epic_arg}"}],
                    )
                ],
            )

        proc = _run_report(repo, projects)

        assert proc.returncode == 0, proc.stderr
        roles = _report(repo)["roles"]
        assert (roles["headless"]["sessions"], roles["orchestrator"]["sessions"]) == (
            1,
            1,
        )

    @pytest.mark.parametrize(
        "extra",
        [[], ["--since", "2026-01-01T08:00:00Z"]],
        ids=["ledger-window", "since-override"],
    )
    def test_lte_ec_13_calls_are_counted_by_their_own_timestamp(
        self, tmp_path: Path, extra: list[str]
    ) -> None:
        """[LTE-EC-13] Calls are counted by their own timestamp, so a session that starts before the window is kept."""
        repo = _fixture_repo(tmp_path)
        projects = tmp_path / "projects"
        _write_gate_ledger(
            repo,
            [
                ("2026-01-01T10:00:00.123456+00:00", "demo"),
                ("2026-01-01T12:00:00.000000+00:00", "demo"),
            ],
        )
        quoted = [{"command": 'd3nexus run-checks --epic "demo" task_01'}]
        early = ["2026-01-01T09:00:00Z", "2026-01-01T09:30:00Z"]
        inside = [
            "2026-01-01T10:30:00Z",
            "2026-01-01T11:00:00Z",
            "2026-01-01T11:30:00Z",
        ]
        lines = [
            _assistant(
                ts,
                500,
                cwd=repo,
                session="s-1",
                msg_id=f"e{n}",
                tool_inputs=quoted if n == 0 else None,
            )
            for n, ts in enumerate(early)
        ] + [
            _assistant(ts, 100, cwd=repo, session="s-1", msg_id=f"i{n}")
            for n, ts in enumerate(inside)
        ]
        _write_session(projects, "-repo", "s-1", lines)

        assert _run_report(repo, projects, *extra).returncode == 0

        orchestrator = _report(repo)["roles"]["orchestrator"]
        if extra:
            assert orchestrator["calls"] == 5
        else:
            assert (
                orchestrator["sessions"],
                orchestrator["calls"],
                orchestrator["mean_context"],
            ) == (1, 3, 100)

    def test_lte_ec_12_explicit_session_survives_a_stale_gate_ledger(
        self, tmp_path: Path
    ) -> None:
        """[LTE-EC-12] A stale gate ledger does not hide an explicit session."""
        repo = _fixture_repo(tmp_path)
        projects = tmp_path / "projects"
        _write_gate_ledger(repo, [("2025-01-01T00:00:00+00:00", "other_epic")])
        _write_session(
            projects,
            "-elsewhere",
            "s-9",
            [
                _assistant(
                    "2026-03-01T10:00:00Z",
                    70,
                    cwd=tmp_path / "elsewhere",
                    session="s-9",
                    msg_id="n1",
                )
            ],
        )

        proc = _run_report(repo, projects, "--session", "s-9")

        assert proc.returncode == 0, proc.stderr
        report = _report(repo)
        assert report["roles"]["orchestrator"]["sessions"] == 1
        assert report["reason"] is None

    def test_lte_ec_12_explicit_session_is_filtered_only_by_explicit_bounds(
        self, tmp_path: Path
    ) -> None:
        """[LTE-EC-12] An explicit session in an epic worktree is headless and ignores the ledger window."""
        repo = _fixture_repo(tmp_path)
        projects = tmp_path / "projects"
        _write_gate_ledger(
            repo,
            [
                ("2026-01-01T00:00:00+00:00", "demo"),
                ("2026-01-02T00:00:00+00:00", "demo"),
            ],
        )
        slot = repo / ".worktrees" / "demo-slot-1"
        _write_session(
            projects,
            "-slot",
            "s-late",
            [
                _assistant(
                    "2026-02-01T10:00:00Z", 70, cwd=slot, session="s-late", msg_id="n1"
                ),
                _assistant(
                    "2026-02-02T10:00:00Z", 90, cwd=slot, session="s-late", msg_id="n2"
                ),
            ],
        )

        assert _run_report(repo, projects, "--session", "s-late").returncode == 0
        unbounded = _report(repo)["roles"]["headless"]
        assert (
            _run_report(
                repo, projects, "--session", "s-late", "--until", "2026-02-01T23:00:00Z"
            ).returncode
            == 0
        )
        bounded = _report(repo)["roles"]["headless"]

        assert (unbounded["sessions"], unbounded["calls"]) == (1, 2)
        assert (bounded["sessions"], bounded["calls"]) == (1, 1)

    def test_lte_ar_01_report_holds_counts_and_no_transcript_text(
        self, tmp_path: Path
    ) -> None:
        """[LTE-AR-01] The token report holds counts and no transcript text."""
        repo = _fixture_repo(tmp_path)
        projects = tmp_path / "projects"
        sentinel = "SENTINEL-7f3a"
        flag = [
            {"command": f"d3nexus run-checks --epic demo {sentinel}", "note": sentinel}
        ]
        _write_session(
            projects,
            "-repo",
            "s-1",
            [
                _user("2026-01-01T09:59:00Z", cwd=repo, session="s-1", text=sentinel),
                _assistant(
                    "2026-01-01T10:00:00Z",
                    100,
                    cwd=repo,
                    session="s-1",
                    msg_id="m1",
                    tool_inputs=flag,
                    text=sentinel,
                ),
            ],
        )

        proc = _run_report(repo, projects)

        assert proc.returncode == 0, proc.stderr
        out = repo / ".devtool" / "epic" / "demo" / "token_report.json"
        text = out.read_text(encoding="utf-8")
        assert sentinel not in text
        assert list(json.loads(text)) == REPORT_KEYS

    def test_lte_ar_02_recording_never_writes_into_the_kit_or_fails_the_dispatch(
        self,
        harness: dict[str, ModuleType],
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """[LTE-AR-02] Recording a dispatch never writes into the kit under a test harness and never fails the dispatch."""
        envelope, dispatch, persona = (
            harness["envelope"],
            harness["dispatch"],
            harness["persona"],
        )
        kit = _init_repo(tmp_path / "kit")
        known = kit / ".devtool" / "logs" / "events_demo.jsonl"
        known.parent.mkdir(parents=True)
        known.write_text('{"ts":"x"}\n', encoding="utf-8")
        before = {
            p: p.read_bytes() for p in (kit / ".devtool").rglob("*") if p.is_file()
        }
        monkeypatch.setattr(envelope, "KIT_ROOT", kit)
        monkeypatch.setenv("PYTEST_CURRENT_TEST", "lte::ar_02 (call)")
        prompt = tmp_path / "prompt.txt"
        prompt.write_text("go\n", encoding="utf-8")
        binding = persona.PersonaBinding(
            persona="programmer",
            alias="a",
            cli="claude",
            model_id="m",
            effort="none",
            quota_pool="p",
            fallback_alias=None,
            sources={},
        )

        def run(cwd: Path) -> Any:
            return dispatch.run_on_pool(
                binding,
                "write",
                prompt_file=prompt,
                cwd=cwd,
                log=tmp_path / "x.log",
                owner={"epic": "demo", "task": "task_01", "slot": 1},
                launcher=lambda argv, **kw: (0, "ok\n", ""),
            )

        in_kit = run(kit)
        consumer = _init_repo(tmp_path / "consumer")
        (consumer / ".devtool").mkdir()
        (consumer / ".devtool" / "logs").write_text(
            "a regular file\n", encoding="utf-8"
        )
        blocked = run(consumer)
        circular: dict[str, Any] = {}
        circular["self"] = circular
        envelope.append_dispatch_record(consumer, "demo", circular)
        envelope.append_dispatch_record(consumer, "", {"a": 1})
        envelope.append_dispatch_record(consumer, None, {"a": 1})

        after = {
            p: p.read_bytes() for p in (kit / ".devtool").rglob("*") if p.is_file()
        }
        assert after == before
        assert (in_kit.status, blocked.status) == ("ok", "ok")
        assert (consumer / ".devtool" / "logs").read_text(
            encoding="utf-8"
        ) == "a regular file\n"

    def test_lte_ar_02_string_owner_and_unserialisable_record_write_nothing_or_stringify(
        self,
        harness: dict[str, ModuleType],
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """[LTE-AR-02] An owner without an epic is not recorded, an unusual value is stored as text and a failing write leaves the result alone."""
        envelope, dispatch, persona = (
            harness["envelope"],
            harness["dispatch"],
            harness["persona"],
        )
        monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
        monkeypatch.delenv("VERIFY_SH_ACTIVE", raising=False)
        repo = _init_repo(tmp_path / "repo")
        prompt = tmp_path / "prompt.txt"
        prompt.write_text("go\n", encoding="utf-8")
        binding = persona.PersonaBinding(
            persona="programmer",
            alias="a",
            cli="claude",
            model_id="m",
            effort="none",
            quota_pool="p",
            fallback_alias=None,
            sources={},
        )

        for owner in ("runner", {"task": "task_01"}, {"epic": 7}):
            result = dispatch.run_on_pool(
                binding,
                "write",
                prompt_file=prompt,
                cwd=repo,
                log=tmp_path / "x.log",
                owner=owner,
                launcher=lambda argv, **kw: (0, "ok\n", ""),
            )
            assert result.status == "ok"
        envelope.append_dispatch_record(repo, "demo", {"cwd": repo, "n": 1})

        def failing_append(*args: Any, **kwargs: Any) -> None:
            raise RuntimeError("ledger broke")

        monkeypatch.setattr(
            dispatch._state_envelope, "append_dispatch_record", failing_append
        )
        survived = dispatch.run_on_pool(
            binding,
            "write",
            prompt_file=prompt,
            cwd=repo,
            log=tmp_path / "x.log",
            owner={"epic": "demo"},
            launcher=lambda argv, **kw: (3, "", "failed"),
        )
        assert (survived.status, survived.exit_code) == ("task_failure", 3)

        ledgers = sorted((repo / ".devtool" / "logs").glob("dispatch_*.jsonl"))
        assert [p.name for p in ledgers] == ["dispatch_demo.jsonl"]
        assert json.loads(ledgers[0].read_text(encoding="utf-8")) == {
            "cwd": str(repo),
            "n": 1,
        }

    def test_lte_fr_01_missing_store_yields_a_report(self, tmp_path: Path) -> None:
        """[LTE-FR-01] A missing or damaged transcript store yields a report, not an error."""
        repo = _fixture_repo(tmp_path)

        proc = _run_report(repo, tmp_path / "does-not-exist")

        assert proc.returncode == 0, proc.stderr
        report = _report(repo)
        assert report["totals"]["sessions"] == 0
        assert report["reason"] == "no_transcripts"

    def test_lte_fr_01_damaged_lines_and_unreadable_files_are_skipped(
        self, tmp_path: Path
    ) -> None:
        """[LTE-FR-01] A damaged transcript line is counted and skipped; an unreadable file is ignored."""
        repo = _fixture_repo(tmp_path)
        projects = tmp_path / "projects"
        slot = repo / ".worktrees" / "demo-slot-1"
        _write_session(
            projects,
            "-slot",
            "s-1",
            [
                _assistant(
                    "2026-01-01T10:00:00Z", 50, cwd=slot, session="s-1", msg_id="m1"
                ),
                "{this is not json",
                "",
                "[1, 2]",
                json.dumps({"timestamp": "2026-01-01T10:00:02Z", "message": "text"}),
                json.dumps(
                    {
                        "timestamp": "2026-01-01T10:00:03Z",
                        "message": {"role": "assistant", "usage": "none"},
                    }
                ),
                _assistant(
                    "2026-01-01T10:01:00Z", 70, cwd=slot, session="s-1", msg_id="m2"
                ),
            ],
        )
        (projects / "-slot" / "unreadable.jsonl").mkdir()

        proc = _run_report(repo, projects)

        assert proc.returncode == 0, proc.stderr
        report = _report(repo)
        assert report["totals"]["calls"] == 2
        assert report["skipped_lines"] == 2
        assert report["reason"] is None

    def test_lte_fr_02_session_id_that_is_a_path_is_rejected(
        self, tmp_path: Path
    ) -> None:
        """[LTE-FR-02] A session id that is a path is rejected."""
        repo = _fixture_repo(tmp_path)
        projects = tmp_path / "projects"
        projects.mkdir()

        for bad in ("../other/s-1", "a/b", "a\\b", ".."):
            proc = _run_report(repo, projects, "--session", bad)

            assert proc.returncode == 2, bad
            assert "invalid session id" in proc.stderr
            assert not (repo / ".devtool").exists()

    @pytest.mark.parametrize("flag", ["--since", "--until"])
    def test_lte_fr_02_malformed_bound_is_a_usage_error(
        self, tmp_path: Path, flag: str
    ) -> None:
        """[LTE-FR-02] A bound that is not an ISO timestamp is a usage error and writes no report."""
        repo = _fixture_repo(tmp_path)

        proc = _run_report(repo, tmp_path / "projects", flag, "yesterday")

        assert proc.returncode == 2
        assert not (repo / ".devtool").exists()

    def test_lte_hp_01_default_projects_dir_follows_the_claude_config_dir(
        self, report_mod: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[LTE-HP-01] Without --projects-dir the report reads $CLAUDE_CONFIG_DIR/projects, else ~/.claude/projects."""
        config = tmp_path / "config"
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))
        assert report_mod.default_projects_dir() == config / "projects"

        monkeypatch.delenv("CLAUDE_CONFIG_DIR")
        monkeypatch.setenv("HOME", str(tmp_path / "home"))
        assert (
            report_mod.default_projects_dir()
            == tmp_path / "home" / ".claude" / "projects"
        )

    def test_lte_hp_01_report_goes_to_the_requested_out_path(
        self, report_mod: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[LTE-HP-01] --out overrides the report path and --root defaults to the current directory."""
        repo = _fixture_repo(tmp_path)
        monkeypatch.chdir(repo)
        out = tmp_path / "nested" / "dir" / "report.json"

        code = report_mod.main(
            [
                "--epic",
                "demo",
                "--projects-dir",
                str(tmp_path / "absent"),
                "--out",
                str(out),
            ]
        )

        assert code == 0
        assert json.loads(out.read_text(encoding="utf-8"))["epic"] == "demo"
        assert not (repo / ".devtool").exists()

    def test_lte_ec_13_ledger_window_ignores_other_epics_and_damaged_rows(
        self, report_mod: ModuleType, tmp_path: Path
    ) -> None:
        """[LTE-EC-13] The default window spans the epic's own ledger records, tolerating '-' and '_' and damaged rows."""
        repo = _fixture_repo(tmp_path)
        _write_gate_ledger(
            repo,
            [
                ("2026-01-03T00:00:00+00:00", "my-demo"),
                ("2026-01-01T00:00:00Z", "my_demo"),
                ("not a time", "my_demo"),
                ("2026-02-01T00:00:00+00:00", "unrelated"),
            ],
        )
        ledger = repo / ".devtool" / "GATE_LEDGER.md"
        ledger.write_text(
            ledger.read_text(encoding="utf-8") + "| only-one-cell |\nplain text row\n",
            encoding="utf-8",
        )

        report = report_mod.build_report(
            "my_demo", repo, tmp_path / "absent", [], None, None
        )

        assert report["window"] == {
            "since": "2026-01-01T00:00:00+00:00",
            "until": "2026-01-03T00:00:00+00:00",
        }

    def test_lte_ec_13_window_is_open_without_ledger_records(
        self, report_mod: ModuleType, tmp_path: Path
    ) -> None:
        """[LTE-EC-13] With no gate ledger and no overrides the window is open."""
        repo = _fixture_repo(tmp_path)
        projects = tmp_path / "projects"
        slot = repo / ".worktrees" / "demo-slot-1"
        _write_session(
            projects,
            "-slot",
            "s-1",
            [
                _assistant(
                    "2020-01-01T10:00:00Z", 50, cwd=slot, session="s-1", msg_id="a"
                ),
                {
                    **_assistant(
                        "2020-01-01T10:00:00Z", 90, cwd=slot, session="s-1", msg_id="b"
                    ),
                    "timestamp": "garbled",
                },
            ],
        )

        report = report_mod.build_report("demo", repo, projects, [], None, None)

        assert report["window"] == {"since": None, "until": None}
        assert report["roles"]["headless"]["calls"] == 2
        bounded = report_mod.build_report(
            "demo", repo, projects, [], datetime(2019, 1, 1, tzinfo=timezone.utc), None
        )
        assert bounded["roles"]["headless"]["calls"] == 1

    def test_lte_ec_01_session_without_calls_in_the_window_is_not_counted(
        self, report_mod: ModuleType, tmp_path: Path
    ) -> None:
        """[LTE-EC-01] A call without usage counts nothing, and a session with no counted call is not a session."""
        repo = _fixture_repo(tmp_path)
        projects = tmp_path / "projects"
        slot = repo / ".worktrees" / "demo-slot-1"
        no_usage = _assistant(
            "2026-01-01T10:00:00Z", 50, cwd=slot, session="s-1", msg_id="a"
        )
        del no_usage["message"]["usage"]
        _write_session(projects, "-slot", "s-1", [no_usage])

        report = report_mod.build_report("demo", repo, projects, [], None, None)

        assert report["totals"]["sessions"] == 0
        assert report["reason"] == "no_transcripts"
        assert report["roles"]["headless"]["first_call_context_median"] == 0
        assert report["roles"]["headless"]["mean_context"] == 0

    def test_lte_ec_03_session_without_cwd_is_only_attributed_when_explicit(
        self, report_mod: ModuleType, tmp_path: Path
    ) -> None:
        """[LTE-EC-03] A session with no cwd line belongs to no epic unless it is named explicitly."""
        repo = _fixture_repo(tmp_path)
        projects = tmp_path / "projects"
        line = _assistant(
            "2026-01-01T10:00:00Z", 50, cwd=repo, session="s-1", msg_id="a"
        )
        del line["cwd"]
        _write_session(projects, "-x", "s-1", [line])

        implicit = report_mod.build_report("demo", repo, projects, [], None, None)
        explicit = report_mod.build_report("demo", repo, projects, ["s-1"], None, None)

        assert implicit["totals"]["sessions"] == 0
        assert explicit["roles"]["orchestrator"]["sessions"] == 1

    def test_lte_ec_03_session_naming_two_epics_counts_for_both(
        self, report_mod: ModuleType, tmp_path: Path
    ) -> None:
        """[LTE-EC-03] A session whose tool inputs name two epics is attributed to both."""
        repo = _fixture_repo(tmp_path)
        projects = tmp_path / "projects"
        inputs: list[dict[str, Any]] = [
            {"args": ["--epic", "alpha"], "command": "run --epic=alpha"},
            {"command": "run --epic beta"},
        ]
        _write_session(
            projects,
            "-repo",
            "s-1",
            [
                _assistant(
                    "2026-01-01T10:00:00Z",
                    50,
                    cwd=repo,
                    session="s-1",
                    msg_id="a",
                    tool_inputs=inputs,
                )
            ],
        )

        for epic in ("alpha", "beta", "gamma"):
            report = report_mod.build_report(epic, repo, projects, [], None, None)
            assert report["roles"]["orchestrator"]["sessions"] == (
                0 if epic == "gamma" else 1
            )

    def test_lte_hp_01_peak_and_mean_are_integers(
        self, report_mod: ModuleType, tmp_path: Path
    ) -> None:
        """[LTE-HP-01] The mean context is an integer and an odd median is the middle session."""
        repo = _fixture_repo(tmp_path)
        projects = tmp_path / "projects"
        for number, (first, second) in enumerate(
            [(10, 21), (30, 31), (50, 51)], start=1
        ):
            slot = repo / ".worktrees" / f"demo-slot-{number}"
            _write_session(
                projects,
                f"-slot{number}",
                f"s-{number}",
                [
                    _assistant(
                        "2026-01-01T10:00:00Z",
                        first,
                        cwd=slot,
                        session=f"s-{number}",
                        msg_id="a",
                    ),
                    _assistant(
                        "2026-01-01T10:01:00Z",
                        second,
                        cwd=slot,
                        session=f"s-{number}",
                        msg_id="b",
                    ),
                ],
            )

        headless = report_mod.build_report("demo", repo, projects, [], None, None)[
            "roles"
        ]["headless"]

        assert headless["first_call_context_median"] == 30
        assert headless["mean_context"] == (10 + 21 + 30 + 31 + 50 + 51) // 6
        assert isinstance(headless["mean_context"], int)
