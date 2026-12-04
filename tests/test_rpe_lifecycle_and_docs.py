"""Unit tests for Task 3: LifecycleRunner halt handling on external review exit 3 and exit 2."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
from typing import Any
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
RUNNER_SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"
if str(RUNNER_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(RUNNER_SCRIPTS_DIR))

from lifecycle_runner import LifecycleRunner, RunnerConfig, StageName  # noqa: E402


def _setup_runner(tmp_path: Path, epic_slug: str = "demo") -> LifecycleRunner:
    fake_home = tmp_path / "home"
    repo = tmp_path / "repo"
    fake_home.mkdir(parents=True, exist_ok=True)
    (repo / ".devtool" / "epic" / epic_slug).mkdir(parents=True, exist_ok=True)
    (repo / ".devtool" / "state").mkdir(parents=True, exist_ok=True)
    cfg = RunnerConfig(real_home=fake_home)
    return LifecycleRunner(root=repo, epic_slug=epic_slug, config=cfg)


def _read_json(path: Path) -> dict[str, Any]:
    return dict(json.loads(path.read_text(encoding="utf-8")))


def _make_subprocess_stub(
    review_run_res: subprocess.CompletedProcess[str],
    review_calls: list[list[str]],
) -> Any:
    def _fake_run(
        cmd: list[str], *args: Any, **kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        str_cmd = [str(part) for part in cmd]
        if any("run_external_review.py" in part for part in str_cmd):
            review_calls.append(str_cmd)
            if "run" in str_cmd:
                return review_run_res
            return subprocess.CompletedProcess(
                args=str_cmd,
                returncode=0,
                stdout="## Auto-Triage Gate\n\n- **Action**: AUTO_PASS_CLEAN\n",
                stderr="",
            )
        return subprocess.CompletedProcess(
            args=str_cmd, returncode=1, stdout="", stderr=""
        )

    return _fake_run


def test_step_principal_review_exit_3_quota_exhausted_halts_without_triage(
    tmp_path: Path,
) -> None:
    """Exit 3 with quota diagnostics in step_principal_review halts cleanly with quota decision."""
    runner = _setup_runner(tmp_path)
    review_calls: list[list[str]] = []
    stderr_diag = (
        "Candidate claude/work skipped: 5h_min_fraction below threshold (0.04 < 0.10)\n"
        "Candidate codex/default skipped: 7d_min_fraction below threshold (0.02 < 0.05)\n"
        "Candidate agy/pool-1 skipped: agy_argon_min_fraction exhausted (0.00 < 0.20)\n"
    )
    run_res = subprocess.CompletedProcess(
        args=["run_external_review.py", "run"],
        returncode=3,
        stdout="",
        stderr=stderr_diag,
    )

    with patch(
        "subprocess.run", side_effect=_make_subprocess_stub(run_res, review_calls)
    ):
        ok = runner.step_principal_review()

    assert ok is False
    assert len(review_calls) == 1
    assert "run" in review_calls[0]
    assert all("triage" not in call for call in review_calls)
    assert runner.state.principal_round == 0
    assert runner.state.active_stage == StageName.HALTED.value
    assert runner.state.halt_reason == "REVIEW_PROVIDERS_EXHAUSTED"

    persisted_state = _read_json(runner.state_file())
    assert persisted_state["principal_round"] == 0
    assert persisted_state["active_stage"] == StageName.HALTED.value
    assert persisted_state["halt_reason"] == "REVIEW_PROVIDERS_EXHAUSTED"

    pd = _read_json(runner.root / ".devtool" / "state" / "pending_decision.json")
    entry = pd["decisions"]["demo"]
    assert entry["active"] is True
    assert entry["kind"] == "quota"
    assert "All external review provider/profile pairs exhausted:" in entry["reason"]
    assert "5h_min_fraction" in entry["reason"]
    assert "agy_argon_min_fraction" in entry["reason"]

    hb = _read_json(runner.root / ".devtool" / "state" / "demo.heartbeat.json")
    assert hb["checkpoint"]["event"] == "quota_low"
    assert hb["checkpoint"]["next_step"] == "REVIEW_PROVIDERS_EXHAUSTED"


def test_step_principal_review_exit_2_execution_failed_halts_without_triage(
    tmp_path: Path,
) -> None:
    """Exit 2 in step_principal_review halts cleanly with REVIEW_EXECUTION_FAILED and blocker decision."""
    runner = _setup_runner(tmp_path)
    review_calls: list[list[str]] = []
    run_res = subprocess.CompletedProcess(
        args=["run_external_review.py", "run"],
        returncode=2,
        stdout="",
        stderr="unparseable_verdict: missing Verdict header in model response\n",
    )

    with patch(
        "subprocess.run", side_effect=_make_subprocess_stub(run_res, review_calls)
    ):
        ok = runner.step_principal_review()

    assert ok is False
    assert len(review_calls) == 1
    assert all("triage" not in call for call in review_calls)
    assert runner.state.principal_round == 0
    assert runner.state.active_stage == StageName.HALTED.value
    assert runner.state.halt_reason == "REVIEW_EXECUTION_FAILED"

    pd = _read_json(runner.root / ".devtool" / "state" / "pending_decision.json")
    entry = pd["decisions"]["demo"]
    assert entry["active"] is True
    assert entry["kind"] == "blocker"
    assert "External review failed before verdict (exit 2):" in entry["reason"]
    assert "unparseable_verdict" in entry["reason"]

    hb = _read_json(runner.root / ".devtool" / "state" / "demo.heartbeat.json")
    assert hb["checkpoint"]["event"] == "model_unavailable"
    assert hb["checkpoint"]["next_step"] == "REVIEW_EXECUTION_FAILED"


def test_step_cross_model_review_exit_3_auth_or_cli_missing_halts_as_blocker(
    tmp_path: Path,
) -> None:
    """Exit 3 without quota failure in step_cross_model_review halts with model_unavailable and blocker."""
    runner = _setup_runner(tmp_path)
    review_calls: list[list[str]] = []
    stderr_diag = (
        "Candidate claude/work failed: auth expired (please sign in)\n"
        "Candidate kiro/default skipped: binary not found on PATH\n"
    )
    run_res = subprocess.CompletedProcess(
        args=["run_external_review.py", "run"],
        returncode=3,
        stdout="",
        stderr=stderr_diag,
    )

    with patch(
        "subprocess.run", side_effect=_make_subprocess_stub(run_res, review_calls)
    ):
        ok = runner.step_cross_model_review()

    assert ok is False
    assert len(review_calls) == 1
    assert all("triage" not in call for call in review_calls)
    assert runner.state.cross_model_round == 0
    assert runner.state.active_stage == StageName.HALTED.value
    assert runner.state.halt_reason == "REVIEW_PROVIDERS_EXHAUSTED"

    pd = _read_json(runner.root / ".devtool" / "state" / "pending_decision.json")
    entry = pd["decisions"]["demo"]
    assert entry["active"] is True
    assert entry["kind"] == "blocker"
    assert "All external review provider/profile pairs exhausted:" in entry["reason"]
    assert "binary not found" in entry["reason"]

    hb = _read_json(runner.root / ".devtool" / "state" / "demo.heartbeat.json")
    assert hb["checkpoint"]["event"] == "model_unavailable"
    assert hb["checkpoint"]["next_step"] == "REVIEW_PROVIDERS_EXHAUSTED"


def test_step_cross_model_review_exit_2_halts_with_execution_failed_without_triage(
    tmp_path: Path,
) -> None:
    """Exit 2 in step_cross_model_review halts with REVIEW_EXECUTION_FAILED without calling triage."""
    runner = _setup_runner(tmp_path)
    review_calls: list[list[str]] = []
    run_res = subprocess.CompletedProcess(
        args=["run_external_review.py", "run"],
        returncode=2,
        stdout="",
        stderr="Review command timed out after 600s\n",
    )

    with patch(
        "subprocess.run", side_effect=_make_subprocess_stub(run_res, review_calls)
    ):
        ok = runner.step_cross_model_review()

    assert ok is False
    assert len(review_calls) == 1
    assert all("triage" not in call for call in review_calls)
    assert runner.state.cross_model_round == 0
    assert runner.state.active_stage == StageName.HALTED.value
    assert runner.state.halt_reason == "REVIEW_EXECUTION_FAILED"

    pd = _read_json(runner.root / ".devtool" / "state" / "pending_decision.json")
    entry = pd["decisions"]["demo"]
    assert entry["kind"] == "blocker"
    assert "External review failed before verdict (exit 2):" in entry["reason"]
    assert "timed out after 600s" in entry["reason"]

    hb = _read_json(runner.root / ".devtool" / "state" / "demo.heartbeat.json")
    assert hb["checkpoint"]["event"] == "model_unavailable"


def test_recorded_review_rounds_and_rc1_round_advancement_contract(
    tmp_path: Path,
) -> None:
    """_recorded_review_rounds counts principal/code rounds and allows rc=1 only when a round is recorded."""
    runner = _setup_runner(tmp_path)
    epic_dir = runner.root / ".devtool" / "epic" / "demo"

    assert runner._recorded_review_rounds("principal") == 0
    assert runner._recorded_review_rounds("code") == 0
    assert runner._recorded_code_rounds() == 0

    (epic_dir / "principal_review.md").write_text(
        "# Principal Review\n\n## Round 1\n\nFindings.\n", encoding="utf-8"
    )
    (epic_dir / "review_results.md").write_text(
        "# Code Review\n\n## Round 1\n\nFindings.\n\n## Round 2\n\nMore findings.\n",
        encoding="utf-8",
    )
    assert runner._recorded_review_rounds("principal") == 1
    assert runner._recorded_review_rounds("code") == 2
    assert runner._recorded_code_rounds() == 2

    # rc=1 with newly recorded round (rounds_before=1 < 2) does not halt
    runner.state.cross_model_round = 2
    ok_round_res = subprocess.CompletedProcess(
        args=["run"], returncode=1, stdout="", stderr=""
    )
    assert runner._handle_review_run_failure("code", ok_round_res, 1) is False
    assert runner.state.cross_model_round == 2

    # rc=1 without a new round (rounds_before=2 == 2) halts as REVIEW_EXECUTION_FAILED
    stalled_res = subprocess.CompletedProcess(
        args=["run"], returncode=1, stdout="", stderr="aborted before writing round"
    )
    assert runner._handle_review_run_failure("code", stalled_res, 2) is True
    assert runner.state.cross_model_round == 1
    assert runner.state.active_stage == StageName.HALTED.value
    assert runner.state.halt_reason == "REVIEW_EXECUTION_FAILED"
