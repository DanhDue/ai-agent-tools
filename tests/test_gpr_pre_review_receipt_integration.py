"""Pre-review receipt: the gate before the review has a mark of its own, and the command that checks the review completes it.

Covers: GPR-HP-03, GPR-EC-03, GPR-ST-03, GPR-AR-03, GPR-FR-03, GPR-FR-12.

Every repository lives in `tmp_path`, the kit scripts run as subprocesses in it, and the review is the real
`run_external_review.py` with a stub reviewer. The scripts and the sibling test module are imported inside
the tests, so a missing module or function fails a test and not the collection.
"""

from __future__ import annotations

import importlib
import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import gpr_support
import vint_support as support

BASE = "main"
LEDGER = ".devtool/GATE_LEDGER.md"
REVIEW = ".devtool/epic/demo/review_results.md"
MARK = ("--mark-pre-review-complete", "--base-ref", BASE)
FINALIZE = ("--finalize-pre-review", "--epic-dir", "demo", "--base-ref", BASE)
REBIND = ("--rebind-if-code-unchanged", "--profile", "epic", "--base-ref", BASE)
PRE_REVIEW_REFUSAL = "pre_review_receipt: run --finalize-pre-review after the review, or the epic profile again"
RECORD_HEAD = (
    "# Cross-Model Review: demo\n\n## Round 1\n\n"
    "- **SHA**: {sha}\n"
    "- **Status**: completed\n"
    "- **Family**: anthropic (same-family)\n"
    "- **Position**: approve\n\n"
    "| # | Severity | Location | Problem | Decision |\n"
    "|---|----------|----------|---------|----------|\n"
)
UNDECIDED = "| 1 | Important | src/app.py:1 | The value is wrong | |\n"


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


def _verify(tmp_path: Path, repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """`verify_polyglot_registry.py <args>` in `repo`."""
    return gpr_support.run(tmp_path, repo, gpr_support.VERIFY, *args)


def _output(proc: subprocess.CompletedProcess[str]) -> str:
    return f"exit {proc.returncode}\n{proc.stdout}{proc.stderr}"


def _head(repo: Path) -> str:
    return support.git(repo, "rev-parse", "HEAD")


def _receipt_bytes(repo: Path) -> bytes:
    return (repo / gpr_support.RECEIPT).read_bytes()


def _gated(tmp_path: Path, *, evidence: bool = True) -> Path:
    """The worktree of the audited epic after a passing epic run, with the proof."""
    worktree = gpr_support.audited_epic(tmp_path, evidence=evidence).worktree
    ran = gpr_support.epic_run(tmp_path, worktree)
    assert ran.returncode == 0, _output(ran)
    support.write_proof_receipt(worktree, epic_dir="demo")
    return worktree


def _marked(tmp_path: Path, *, evidence: bool = True) -> Path:
    """`_gated`, then the mark `--mark-pre-review-complete`."""
    worktree = _gated(tmp_path, evidence=evidence)
    marked = _verify(tmp_path, worktree, *MARK)
    assert marked.returncode == 0, _output(marked)
    return worktree


def _refused(
    tmp_path: Path,
    repo: Path,
    args: tuple[str, ...],
    *,
    status: str,
    reason: str,
) -> None:
    """The call exits 1 with `status` and `reason` on stdout, and the receipt stays as it is."""
    before = _receipt_bytes(repo)
    proc = _verify(tmp_path, repo, *args)
    assert proc.returncode == 1, _output(proc)
    payload = json.loads(proc.stdout)
    assert (payload["status"], payload["reason"]) == (status, reason), _output(proc)
    assert _receipt_bytes(repo) == before


def test_gpr_hp_03_the_gate_before_the_review_is_completed_after_the_review(
    tmp_path: Path,
) -> None:
    """[GPR-HP-03] [Tier C - Integration] the full gate before the review is completed by the command that checks the review."""
    worktree = _gated(tmp_path)
    before_review = _head(worktree)

    marked = _verify(tmp_path, worktree, *MARK)

    assert marked.returncode == 0, _output(marked)
    assert json.loads(marked.stdout)["gate4_complete"] is False
    receipt = gpr_support.receipt(worktree)
    assert receipt["pre_review_complete"] is True
    assert receipt["gate4_complete"] is False
    assert "gate4_completed_at" not in receipt

    gpr_support.record_review(tmp_path, worktree)
    finalized = _verify(tmp_path, worktree, *FINALIZE)

    assert finalized.returncode == 0, _output(finalized)
    receipt = gpr_support.receipt(worktree)
    assert receipt["gate4_complete"] is True
    assert isinstance(receipt["gate4_completed_at"], float)
    assert receipt["repository_sha"] == _head(worktree)
    assert receipt["rebound_from_sha"] == before_review
    assert receipt["repository_sha"] != before_review


def test_gpr_ec_03_only_the_full_profile_admits_the_first_review_round(
    tmp_path: Path,
) -> None:
    """[GPR-EC-03] [Tier C - Integration] only the full profile admits the first review round."""
    from test_g4t_pre_review_gate import _review

    repo = gpr_support.audited_epic(tmp_path).worktree

    for profile in ("pr", "epic"):
        ran = gpr_support.epic_run(tmp_path, repo, profile)
        assert ran.returncode == 0, _output(ran)
        assert gpr_support.receipt(repo)["profile"] == profile
        assert gpr_support.receipt(repo)["repository_sha"] == _head(repo)

        proc, marker = _review(repo, tmp_path)

        if profile == "pr":
            assert proc.returncode == 2, _output(proc)
            assert not marker.exists()
            assert "no passing epic quality receipt for HEAD" in proc.stderr
            assert "--profile epic --execute --base-ref main" in proc.stderr
        else:
            assert marker.exists(), _output(proc)


def test_gpr_st_03_nobody_takes_the_gate_before_the_review_for_the_final_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[GPR-ST-03] [Tier C - Integration] nobody takes the gate before the review for the final one."""
    sync = support.load_script_module("sync_task_status")
    monkeypatch.syspath_prepend(str(gpr_support.INTEGRATE.parent))
    integrate = importlib.import_module("integrate_branch")
    worktree = _gated(tmp_path)
    onto = support.git(worktree, "rev-parse", BASE)
    monkeypatch.chdir(worktree)

    def readers() -> tuple[bool, bool]:
        return (
            sync._is_gate4_receipt_certified_for_head(worktree),
            integrate._has_valid_post_rebase_receipt(onto, integrate.rev("HEAD")),
        )

    assert readers() == (False, False)

    marked = _verify(tmp_path, worktree, *MARK)
    assert marked.returncode == 0, _output(marked)
    assert readers() == (False, False)

    gpr_support.record_review(tmp_path, worktree)
    assert readers() == (False, False)

    finalized = _verify(tmp_path, worktree, *FINALIZE)
    assert finalized.returncode == 0, _output(finalized)
    assert readers() == (True, True)


def test_gpr_ar_03_no_other_command_completes_the_receipt_of_the_gate_before_the_review(
    tmp_path: Path,
) -> None:
    """[GPR-AR-03] [Tier C - Integration] no other command completes the receipt of the gate before the review."""
    worktree = _gated(tmp_path)

    _refused(
        tmp_path,
        worktree,
        REBIND,
        status="REBIND_INELIGIBLE",
        reason="gate4_incomplete",
    )

    marked = _verify(tmp_path, worktree, *MARK)
    assert marked.returncode == 0, _output(marked)
    support.commit(worktree, "[DEMO] Record the gate", {LEDGER: "# Ledger\n"})

    _refused(
        tmp_path,
        worktree,
        REBIND,
        status="REBIND_INELIGIBLE",
        reason="gate4_incomplete",
    )
    _refused(
        tmp_path,
        worktree,
        ("--mark-gate4-complete", "--base-ref", BASE),
        status="FAIL",
        reason=PRE_REVIEW_REFUSAL,
    )


def test_gpr_fr_03_the_mark_before_the_review_is_as_strict_as_the_final_one(
    tmp_path: Path,
) -> None:
    """[GPR-FR-03] [Tier C - Integration] the mark before the review is as strict as the final one."""
    repo = gpr_support.epic_repo(tmp_path)
    ran = gpr_support.epic_run(tmp_path, repo)
    assert ran.returncode == 0, _output(ran)

    def refused(reason: str) -> None:
        proc = _verify(tmp_path, repo, *MARK)
        assert proc.returncode == 1, _output(proc)
        assert json.loads(proc.stdout)["reason"] == reason, _output(proc)
        assert "pre_review_complete" not in gpr_support.receipt(repo)

    refused("negative_proof_missing")

    support.write_proof_receipt(repo)
    (repo / "src" / "app.py").write_text("VALUE = 3\n", encoding="utf-8")
    refused("dirty_working_tree: src/app.py")
    support.git(repo, "checkout", "--", "src/app.py")

    # a passing pr run leaves an epic receipt of the same commit alone, so the receipt goes first
    (repo / gpr_support.RECEIPT).unlink()
    ran = gpr_support.epic_run(tmp_path, repo, "pr")
    assert ran.returncode == 0, _output(ran)
    support.write_proof_receipt(repo)
    refused("receipt_profile_not_epic")


def _case_no_review(tmp_path: Path) -> tuple[Path, str]:
    worktree = _marked(tmp_path)
    support.commit(worktree, "[DEMO] Record the gate", {LEDGER: "# Ledger\n"})
    return worktree, "review_missing"


def _case_undecided_finding(tmp_path: Path) -> tuple[Path, str]:
    worktree = _marked(tmp_path)
    record = RECORD_HEAD.format(sha=_head(worktree)) + UNDECIDED
    support.commit(worktree, "[DEMO] Record review round 1", {REVIEW: record})
    return worktree, "review_check_failed: exit 1"


def _case_review_of_the_base(tmp_path: Path) -> tuple[Path, str]:
    worktree = _marked(tmp_path)
    record = RECORD_HEAD.format(sha=support.git(worktree, "rev-parse", BASE))
    support.commit(worktree, "[DEMO] Record review round 1", {REVIEW: record})
    return worktree, "review_missing"


def _case_code_changed_after_the_review(tmp_path: Path) -> tuple[Path, str]:
    worktree = _marked(tmp_path)
    gpr_support.record_review(tmp_path, worktree)
    support.commit(
        worktree, "[DEMO] Fix review findings", {"src/app.py": "VALUE = 3\n"}
    )
    return worktree, "non_metadata_paths_changed: src/app.py"


def _case_no_mark(tmp_path: Path) -> tuple[Path, str]:
    worktree = _gated(tmp_path)
    gpr_support.record_review(tmp_path, worktree)
    return worktree, "gate4_incomplete"


def _case_no_evidence(tmp_path: Path) -> tuple[Path, str]:
    worktree = _marked(tmp_path, evidence=False)
    record = RECORD_HEAD.format(sha=_head(worktree))
    support.commit(worktree, "[DEMO] Record review round 1", {REVIEW: record})
    audit = gpr_support.run(
        tmp_path,
        worktree,
        support.script_path("audit_epic.py"),
        "--base",
        BASE,
        "--require-proof",
        "--epic-dir",
        "demo",
    )
    evidence = audit.stdout.partition("### Evidence\n")[2].partition("\n###")[0]
    assert audit.returncode == 1, _output(audit)
    assert "task_01_app: missing evidence" in evidence, _output(audit)
    return worktree, "audit_epic_failed: exit 1"


FR_12_CASES: dict[str, Callable[[Path], tuple[Path, str]]] = {
    "no_review": _case_no_review,
    "undecided_finding": _case_undecided_finding,
    "review_of_the_base": _case_review_of_the_base,
    "code_changed_after_the_review": _case_code_changed_after_the_review,
    "no_mark": _case_no_mark,
    "no_evidence": _case_no_evidence,
}


def test_gpr_fr_12_a_receipt_is_not_completed_without_a_decided_review_of_the_same_code(
    tmp_path: Path,
) -> None:
    """[GPR-FR-12] [Tier C - Integration] a receipt is not completed without a decided review of the same code."""
    worktree = tmp_path
    for name, build in FR_12_CASES.items():
        case = tmp_path / name
        case.mkdir()
        worktree, reason = build(case)

        _refused(case, worktree, FINALIZE, status="REBIND_INELIGIBLE", reason=reason)

    before = _receipt_bytes(worktree)
    proc = _verify(tmp_path, worktree, "--finalize-pre-review", "--base-ref", BASE)

    assert proc.returncode == 2, _output(proc)
    assert "--finalize-pre-review needs --epic-dir" in proc.stderr
    assert _receipt_bytes(worktree) == before
