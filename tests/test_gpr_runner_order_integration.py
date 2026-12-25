"""Runner order: the base is tested before Wave 1, the full gate runs before the review, and a review without code changes completes the receipt.

Covers: GPR-HP-05, GPR-EC-05, GPR-ST-05, GPR-AR-05, GPR-FR-05, GPR-FR-11.

Every repository lives in `tmp_path`. The runner is real; only `_dispatch_persona`, the implementation step and the
start of the reviewer are replaced. The verifier stub runs the `epic` profile and writes the proof, the reviewer stub
commits a record for HEAD, and the review check and the audit are the real scripts, so the production code sets the
marks. The runner module and the sibling test modules are imported inside the helpers, so a missing module or function
fails a test and not the collection.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

import gpr_support
import vint_support as support

EPIC_PATH = gpr_support.EPIC_PATH
OWNER_LINE = "Base gate owner: python:test -> task_01\n"
# Fails until the implementation step has written `VALUE = 2`.
UNTIL_DONE = (
    "import pathlib, sys\n"
    "sys.exit(0 if 'VALUE = 2' in pathlib.Path('src/app.py').read_text() else 1)\n"
)
ALWAYS_RED = "raise SystemExit(1)"
CRITIC_FLAG = " --critic-not-due"
HOST_GATES = {
    "D3NEXUS_HOST_LOAD_MAX": "0",
    "D3NEXUS_HOST_MEMORY_GATE": "0",
    "D3NEXUS_HEAVY_QUALITY_SLOTS": "0",
}


@pytest.fixture(autouse=True)
def isolated_host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """HOME, REAL_HOME and the lock and worker folders are folders of `tmp_path`; no git pointer of the caller leaks in."""
    for name, folder in (
        ("HOME", "_home"),
        ("REAL_HOME", "_home"),
        ("D3NEXUS_LOCK_DIR", "_locks"),
        ("D3NEXUS_WORKER_DIR", "_workers"),
    ):
        path = tmp_path / folder
        path.mkdir(exist_ok=True)
        monkeypatch.setenv(name, str(path))
    for name in gpr_support.AMBIENT:
        monkeypatch.delenv(name, raising=False)
    for name, value in HOST_GATES.items():
        monkeypatch.setenv(name, value)


@dataclass
class Driven:
    """The result of one `LifecycleRunner.run`: its exit code, the runner, the events in order, the briefs and the output."""

    code: int
    runner: Any
    worktree: Path
    events: list[str]
    briefs: list[str]
    out: str


def _app_task() -> support.FixtureTask:
    """The task whose implementation step writes `VALUE = 2` and its test, with evidence the audit accepts."""
    import dtrp_support

    return support.FixtureTask(
        stem="task_01_app",
        allowed=("src/app.py", "tests/test_app_integration.py"),
        rows=(dtrp_support.AUDIT_GREEN_ROW,),
        files={
            "src/app.py": "VALUE = 2\n",
            "tests/test_app_integration.py": gpr_support.APP_TEST,
        },
        red_na="the change is covered by the fixture",
    )


def _drive(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    *,
    checks: dict[str, list[str]] | None = None,
    owner: bool = False,
    proof: bool = True,
    reviewer_changes_code: bool = False,
    base_gate_run: Callable[..., Any] | None = None,
) -> Driven:
    """Run `LifecycleRunner.run` from the stage `implementation` in the audited epic whose task is still open."""
    import dtrp_support

    worktree = gpr_support.audited_epic(tmp_path, checks, done=False).worktree
    if owner:
        hld = worktree / EPIC_PATH / "demo.md"
        support.commit(
            worktree,
            "[DEMO] Name the owner of the red check",
            {f"{EPIC_PATH}/demo.md": hld.read_text(encoding="utf-8") + OWNER_LINE},
        )
    module = dtrp_support.lifecycle_runner_module()
    runner = module.LifecycleRunner(
        root=worktree, epic_slug="demo", config=module.RunnerConfig(base_branch="main")
    )
    runner.state.active_stage = module.StageName.IMPLEMENTATION.value
    if base_gate_run is not None:
        runner.base_gate_run = base_gate_run

    events: list[str] = []
    briefs: list[str] = []
    real_run = subprocess.run
    real_ledger = runner.sync_gate_ledger
    reviewing = False

    def implement() -> bool:
        events.append("implementation")
        support.finish_task(worktree, EPIC_PATH, _app_task())
        return True

    def verify(
        persona: str, mode: str, prompt: str, *, brief_role: str = "", **_: Any
    ) -> tuple[int, str, str, bool]:
        assert brief_role == "gate4-verifier", brief_role
        events.append("brief:pre-review" if CRITIC_FLAG in prompt else "brief:gate4")
        briefs.append(prompt)
        ran = gpr_support.epic_run(tmp_path, worktree)
        assert ran.returncode == 0, ran.stdout + ran.stderr
        if proof:
            support.write_proof_receipt(worktree, epic_dir="demo")
        report = {
            "candidate_sha": support.git(worktree, "rev-parse", "HEAD"),
            "verdict": "PASS",
            "audit_exit": 0,
            "quality_check_report": gpr_support.RECEIPT,
            "failures": [],
        }
        return 0, f"```json\n{json.dumps(report)}\n```\n", "", True

    def ledger(gate_num: int, approved_text: str, by: str = "x") -> bool:
        events.append(f"ledger:{gate_num}")
        return bool(real_ledger(gate_num, approved_text, by))

    def subprocess_run(cmd: Any, *args: Any, **kwargs: Any) -> Any:
        nonlocal reviewing
        words = [str(part) for part in cmd]
        if any(word.endswith("audit_epic.py") for word in words):
            events.append("audit")
        starts_review = (
            len(words) > 2
            and words[1].endswith("run_external_review.py")
            and words[2] == "run"
        )
        if starts_review and not reviewing:
            events.append("review")
            reviewing = True
            try:
                gpr_support.record_review(tmp_path, worktree)
                if reviewer_changes_code:
                    support.commit(
                        worktree, "[DEMO] Change the app", {"src/app.py": "VALUE = 3\n"}
                    )
            finally:
                reviewing = False
            return subprocess.CompletedProcess(cmd, 0, "PASS\n", "")
        return real_run(cmd, *args, **kwargs)

    with (
        mock.patch.object(runner, "step_implementation", implement),
        mock.patch.object(runner, "_dispatch_persona", verify),
        mock.patch.object(runner, "sync_gate_ledger", ledger),
        mock.patch.object(subprocess, "run", subprocess_run),
    ):
        code = runner.run()
    return Driven(code, runner, worktree, events, briefs, capsys.readouterr().out)


def _receipt(driven: Driven) -> dict[str, Any]:
    return gpr_support.receipt(driven.worktree)


def _normalized(brief: str) -> str:
    """A brief without the audit flag and the attempt number."""
    return re.sub(r"attempt \d+", "attempt N", brief.replace(CRITIC_FLAG, ""))


def _pending_decision(driven: Driven) -> dict[str, Any]:
    """The pending decision of the epic, from the worktree or from the primary checkout that shares its state."""
    for root in (driven.worktree, driven.worktree.parents[1]):
        path = root / ".devtool" / "state" / "pending_decision.json"
        if path.is_file():
            decision = json.loads(path.read_text(encoding="utf-8"))["decisions"]
            if "demo" in decision:
                return dict(decision["demo"])
    raise AssertionError("no pending decision was recorded for the epic")


def test_gpr_hp_05_a_review_without_code_changes_needs_no_second_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """[GPR-HP-05] [Tier C - Integration] a review without code changes needs no second gate."""
    driven = _drive(tmp_path, capsys)

    assert driven.code == 0, driven.out
    assert driven.runner.state.active_stage == "awaiting_finish"
    assert driven.events == [
        "implementation",
        "brief:pre-review",
        "review",
        "audit",
        "ledger:4",
    ]
    assert "--profile epic --execute" in driven.briefs[0]
    receipt = _receipt(driven)
    assert receipt["gate4_complete"] is True
    assert receipt["pre_review_complete"] is True
    assert receipt["rebound_from_sha"]


def test_gpr_ec_05_a_base_that_cannot_be_read_does_not_stop_the_runner(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """[GPR-EC-05] [Tier C - Integration] a base that cannot be read does not stop the runner."""
    asked: list[tuple[Path, str]] = []

    def unreadable(root: Path, base: str, **_: Any) -> Any:
        asked.append((root, base))
        raise OSError("disk gone")

    driven = _drive(tmp_path, capsys, base_gate_run=unreadable)

    assert "BASE_GATE: UNKNOWN (disk gone)" in driven.out
    assert asked == [(driven.worktree, "main")]
    assert driven.events[0] == "implementation"
    assert driven.code == 0, driven.out
    assert driven.runner.state.active_stage == "awaiting_finish"


def test_gpr_st_05_a_review_that_changes_code_leads_to_a_second_full_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """[GPR-ST-05] [Tier C - Integration] a review that changes code leads to a second full gate."""
    driven = _drive(tmp_path, capsys, reviewer_changes_code=True)

    assert driven.code == 0, driven.out
    assert driven.events == [
        "implementation",
        "brief:pre-review",
        "review",
        "brief:gate4",
        "ledger:4",
    ]
    first, second = driven.briefs
    assert CRITIC_FLAG in first
    assert CRITIC_FLAG not in second
    assert _normalized(first) == _normalized(second)


def test_gpr_ar_05_a_red_base_with_an_owner_does_not_stop_the_runner(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """[GPR-AR-05] [Tier C - Integration] a red base with an owner does not stop the runner."""
    driven = _drive(
        tmp_path, capsys, checks={"test": gpr_support.check(UNTIL_DONE)}, owner=True
    )

    assert "BASE_GATE: RED python:test (owner task_01)" in driven.out
    assert driven.events[0] == "implementation"
    assert driven.code == 0, driven.out
    assert driven.runner.state.active_stage == "awaiting_finish"


def test_gpr_fr_05_a_red_base_without_an_owner_stops_the_runner_before_the_first_wave(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """[GPR-FR-05] [Tier C - Integration] a red base without an owner stops the runner before the first wave."""
    driven = _drive(tmp_path, capsys, checks={"test": gpr_support.check(ALWAYS_RED)})

    assert driven.code == 1, driven.out
    assert driven.runner.state.halt_reason == "BASE_GATE_RED"
    assert driven.events == []
    assert driven.briefs == []
    decision = _pending_decision(driven)
    assert decision["kind"] == "blocker"
    assert "python:test is red on the base and has no owner" in decision["reason"]


def test_gpr_fr_11_a_gate_before_the_review_that_cannot_be_marked_starts_no_review(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """[GPR-FR-11] [Tier C - Integration] a gate before the review that cannot be marked starts no review."""
    driven = _drive(tmp_path, capsys, proof=False)

    assert driven.code == 1, driven.out
    assert driven.briefs
    assert all(CRITIC_FLAG in brief for brief in driven.briefs)
    assert "review" not in driven.events
    assert "pre_review_complete" not in _receipt(driven)
