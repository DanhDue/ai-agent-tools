"""Unit & contract tests for Tasks 3–4: LifecycleRunner review halts and skill doc alignment."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
from typing import Any
from unittest.mock import patch

import pytest  # type: ignore[import-not-found,unused-ignore]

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


def _read_repo_text(rel_path: str) -> str:
    return (REPO_ROOT / rel_path).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "rel_path",
    (
        "skills/principal-review/SKILL.md",
        "skills/cross-model-review/SKILL.md",
    ),
)
def test_rpe_docs_review_skills_document_candidate_exhaustion(rel_path: str) -> None:
    """Principal and Cross-Model Review skills document nested exhaustion, buckets, verdict-only Profile, --model scope, and exit 3."""
    text = _read_repo_text(rel_path)
    for token in (
        "(provider, profile)",
        "max_headroom",
        "argonWeekly",
        "gemini5h",
        "claude5h",
        "- **Profile**:",
        "build/reviews/",
        "--cli <claude|codex|kiro|agy> [--model <model>]]",
        "EXIT_CANDIDATES_EXHAUSTED",
        "--pending-decision",
    ):
        assert token in text, f"{rel_path} missing {token!r}"
    assert "single-provider" in text
    if rel_path.endswith("cross-model-review/SKILL.md"):
        assert "no automatic fallback, no retry" in text


def test_rpe_docs_dev_config_documents_pool_leases_and_claude5h_cooldown() -> None:
    """dev-config skill documents run_external_review.py max_headroom leasing, claude5h bucket_exhausted cooldown, and persona fail-fast dispatch."""
    text = _read_repo_text("skills/dev-config/SKILL.md")
    for token in (
        "run_external_review.py",
        "max_headroom",
        "argonWeekly",
        "gemini5h",
        "claude5h",
        "bucket_exhausted",
        "pool_order",
    ):
        assert token in text, f"skills/dev-config/SKILL.md missing {token!r}"
    assert "fails fast" in text or "fail-fast" in text


def test_rpe_docs_caps_and_persona_vs_review_exhaustion_scope() -> None:
    """Lifecycle, implementation, and CRITICAL_RULES stay under strict caps while scoping persona no-fallback vs review exhaustion."""
    critical_bytes = len(_read_repo_text("rules/CRITICAL_RULES.md").encode("utf-8"))
    assert critical_bytes <= 8192, (
        f"CRITICAL_RULES.md exceeded 8192 bytes: {critical_bytes}"
    )

    lifecycle_text = _read_repo_text("skills/dev-lifecycle/SKILL.md")
    lifecycle_words = len(lifecycle_text.split())
    assert lifecycle_words <= 2500, (
        f"dev-lifecycle/SKILL.md exceeded 2500 words: {lifecycle_words}"
    )
    assert "(provider, profile)" in lifecycle_text
    assert "exit `3`" in lifecycle_text
    assert "Persona dispatch" in lifecycle_text or "persona dispatch" in lifecycle_text

    impl_text = _read_repo_text("skills/dev-implementation/SKILL.md")
    impl_words = len(impl_text.split())
    assert impl_words <= 4500, (
        f"dev-implementation/SKILL.md exceeded 4500 words: {impl_words}"
    )
    assert "(provider, profile)" in impl_text
    assert "exit `3`" in impl_text or "exits `3`" in impl_text
    assert "--pending-decision" in impl_text


def test_rpe_docs_lifecycle_references_and_spec_status_stamp() -> None:
    """Spec carries Gate 1 Approved stamp and lifecycle reference docs align to REVIEW_PROVIDERS_EXHAUSTED and agy bucket rules."""
    spec_text = _read_repo_text(
        "docs/superpowers/specs/2026-12-04-review-provider-profile-exhaustion-design.md"
    )
    assert (
        "- **Status**: Approved (Gate 1, 2026-12-04)" in spec_text
        or "- **Status**: Done (Gate 1 Approved 2026-12-04" in spec_text
    )

    checklists = _read_repo_text(
        "skills/dev-lifecycle/references/governance-checklists.md"
    )
    for token in (
        "REVIEW_PROVIDERS_EXHAUSTED",
        "max_headroom",
        "argonWeekly",
        "gemini5h",
        "claude5h",
        "bucket_exhausted",
        "persona bindings",
    ):
        assert token in checklists, f"governance-checklists.md missing {token!r}"

    pr_ref = _read_repo_text("skills/dev-lifecycle/references/principal-review.md")
    for token in (
        "/d3nexus:dev-config review",
        "REVIEW_PROVIDERS_EXHAUSTED",
        "- **Profile**:",
        "--pending-decision",
    ):
        assert token in pr_ref, f"principal-review.md missing {token!r}"

    auto_ref = _read_repo_text("skills/dev-lifecycle/references/autonomous-mode.md")
    for token in (
        "REVIEW_PROVIDERS_EXHAUSTED",
        "REVIEW_EXECUTION_FAILED",
        "MODEL_UNAVAILABLE",
        "claude5h",
    ):
        assert token in auto_ref, f"autonomous-mode.md missing {token!r}"


@pytest.mark.parametrize(
    ("case_id", "stderr_body"),
    [
        (
            "kiro_credits_low",
            "error: all review provider/profile candidates exhausted (0 verdicts produced):\n"
            "  - kiro/default: SKIPPED (quota: monthly=1.0% (5.0 credits), status=ACTIVE (KIRO PRO+) — below kiro_min_fraction 3.0%)\n",
        ),
        (
            "kiro_unprefixed_active_low",
            "error: all review provider/profile candidates exhausted (0 verdicts produced):\n"
            "  - kiro/default: SKIPPED (monthly=1.0% (5.0 credits), status=ACTIVE (KIRO PRO+))\n",
        ),
        (
            "non_pooled_agy_claude5h_low",
            "error: all review provider/profile candidates exhausted (0 verdicts produced):\n"
            "  - agy/default: SKIPPED (claude5h=0.0%, status=ACTIVE)\n",
        ),
        (
            "pooled_agy_cooldown_exhausted",
            "error: all review provider/profile candidates exhausted (0 verdicts produced):\n"
            "  - claude/default: SKIPPED (binary not found on PATH)\n"
            "  - agy/prof_1: SKIPPED (exhausted)\n",
        ),
        (
            "status_exhausted_skip",
            "error: all review provider/profile candidates exhausted (0 verdicts produced):\n"
            "  - agy/prof_1: SKIPPED (status:EXHAUSTED)\n",
        ),
    ],
)
def test_exit_3_quota_detection_covers_kiro_agy_cooldown_and_status_exhausted(
    tmp_path: Path, case_id: str, stderr_body: str
) -> None:
    """Exit 3 detects Kiro, non-pooled agy, pooled cooldown SKIPPED (exhausted), and status:EXHAUSTED as quota."""
    runner = _setup_runner(tmp_path / case_id)
    review_calls: list[list[str]] = []
    run_res = subprocess.CompletedProcess(
        args=["run_external_review.py", "run"],
        returncode=3,
        stdout="",
        stderr=stderr_body,
    )
    with patch(
        "subprocess.run", side_effect=_make_subprocess_stub(run_res, review_calls)
    ):
        assert runner.step_cross_model_review() is False

    pd = _read_json(runner.root / ".devtool" / "state" / "pending_decision.json")
    assert pd["decisions"]["demo"]["kind"] == "quota"
    hb = _read_json(runner.root / ".devtool" / "state" / "demo.heartbeat.json")
    assert hb["checkpoint"]["event"] == "quota_low"


def test_exit_3_need_login_and_exhausted_header_do_not_false_match_quota(
    tmp_path: Path,
) -> None:
    """Exit 3 with 'candidates exhausted' header + NEED_LOGIN / DISABLED / missing CLI halts as blocker, not quota."""
    runner = _setup_runner(tmp_path)
    review_calls: list[list[str]] = []
    stderr_body = (
        "error: all review provider/profile candidates exhausted (0 verdicts produced):\n"
        "  - claude/default: SKIPPED (5H=100.0%, 7D=100.0%, status=NEED_LOGIN — status=NEED_LOGIN)\n"
        "  - kiro/default: SKIPPED (monthly=0.0% (0.0 credits), status=NEED_LOGIN)\n"
        "  - agy/prof_1: SKIPPED (status:DISABLED)\n"
        "  - codex/default: SKIPPED (binary not found on PATH)\n"
    )
    run_res = subprocess.CompletedProcess(
        args=["run_external_review.py", "run"],
        returncode=3,
        stdout="",
        stderr=stderr_body,
    )
    with patch(
        "subprocess.run", side_effect=_make_subprocess_stub(run_res, review_calls)
    ):
        assert runner.step_cross_model_review() is False

    pd = _read_json(runner.root / ".devtool" / "state" / "pending_decision.json")
    assert pd["decisions"]["demo"]["kind"] == "blocker"
    hb = _read_json(runner.root / ".devtool" / "state" / "demo.heartbeat.json")
    assert hb["checkpoint"]["event"] == "model_unavailable"


def test_exit_3_ten_line_exhaustion_ledger_preserves_header_and_all_candidates(
    tmp_path: Path,
) -> None:
    """Exit 3 slices from the 'all review provider/profile candidates exhausted' header so 10-line ledgers are unclipped."""
    runner = _setup_runner(tmp_path)
    review_calls: list[list[str]] = []
    ledger_items = [
        "  - claude/default: SKIPPED (binary not found on PATH)",
        "  - codex/default: SKIPPED (binary not found on PATH)",
        "  - kiro/default: SKIPPED (binary not found on PATH)",
        *[f"  - agy/prof_{idx}: SKIPPED (exhausted)" for idx in range(1, 8)],
    ]
    assert len(ledger_items) == 10
    stderr_body = "\n".join(
        [
            "Delta Review (Round 2): reviewing the revision, not the whole epic",
            "error: all review provider/profile candidates exhausted (0 verdicts produced):",
            *ledger_items,
        ]
    )
    run_res = subprocess.CompletedProcess(
        args=["run_external_review.py", "run"],
        returncode=3,
        stdout="",
        stderr=stderr_body,
    )
    with patch(
        "subprocess.run", side_effect=_make_subprocess_stub(run_res, review_calls)
    ):
        assert runner.step_principal_review() is False

    pd = _read_json(runner.root / ".devtool" / "state" / "pending_decision.json")
    reason = pd["decisions"]["demo"]["reason"]
    assert (
        "error: all review provider/profile candidates exhausted (0 verdicts produced):"
        in reason
    )
    assert "Delta Review (Round 2)" not in reason
    for idx in range(1, 8):
        assert f"agy/prof_{idx}: SKIPPED (exhausted)" in reason
