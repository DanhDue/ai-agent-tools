"""Integration tests for readiness rule R10 (charter validity and load-bearing tier)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

import dtrp_support
import pcb_support
import vint_support


def _tasks_with_beta(
    *,
    allowed: Sequence[str],
    review_tier: str | None,
    status: str = "todo",
) -> dict[str, str]:
    tasks = dtrp_support.default_tasks()
    beta_text = dtrp_support.task_text(
        "task_02_beta",
        allowed=allowed,
        blocked_by=["task_01_alpha"],
        review_tier=review_tier,
        mention="Carries LCD-2.",
    )
    if status != "todo":
        beta_text = beta_text.replace('status: "todo"', f'status: "{status}"', 1)
    tasks["task_02_beta"] = beta_text
    return tasks


@pytest.fixture(scope="module")
def oss_repo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Read-only fixture repository with the oss charter and default tasks."""
    return pcb_support.design_repo(tmp_path_factory.mktemp("pcb_r10_oss"))


@pytest.fixture(scope="module")
def invalid_charter_repo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Read-only fixture repository whose charter holds an unknown key."""
    bad_charter = pcb_support.charter_text(load_bearing_path=[])
    return pcb_support.design_repo(
        tmp_path_factory.mktemp("pcb_r10_invalid"),
        charter=bad_charter,
    )


def test_pcb_hp_02_readiness_reports_a_valid_charter_in_rule_r10(
    oss_repo: Path,
) -> None:
    """[PCB-HP-02] [Tier C - Integration] Readiness reports a valid charter in rule R10."""
    result = dtrp_support.readiness(oss_repo)
    assert result.returncode == 0, result.stdout + result.stderr

    lines = result.stdout.splitlines()
    summary_line = (
        "R10 NOTE charter: tier=oss load_bearing_paths=2 "
        "behaviour_doc_paths=1 max_epics_awaiting_finish=3"
    )
    assert "R10 PASS" in lines
    assert summary_line in lines

    r9_idx = lines.index("R9 PASS")
    r10_pass_idx = lines.index("R10 PASS")
    r10_note_idx = lines.index(summary_line)
    risks_idx = next(
        idx for idx, line in enumerate(lines) if line.startswith("DESIGN_RISKS:")
    )
    assert r9_idx < r10_pass_idx < r10_note_idx < risks_idx
    assert lines[-1] == (
        f"Result: 0 FAIL, {dtrp_support.DEFAULT_DESIGN_WARNINGS} WARN — PASS"
    )


def test_pcb_hp_03_a_full_tier_task_may_edit_a_load_bearing_path(
    tmp_path: Path,
) -> None:
    """[PCB-HP-03] [Tier C - Integration] A full-tier task may edit a load-bearing path."""
    repo = pcb_support.design_repo(
        tmp_path,
        tasks=_tasks_with_beta(allowed=["src/pay/ledger.py"], review_tier="full"),
    )
    result = dtrp_support.readiness(repo)
    assert result.returncode == 0, result.stdout + result.stderr

    lines = result.stdout.splitlines()
    assert "R10 PASS" in lines
    assert not any(line.startswith("R10 FAIL") for line in lines)


@pytest.mark.parametrize(
    ("allowed_entry", "expected_path"),
    [
        ("src/pay/ledger.py", "src/pay/ledger.py"),
        ("src/pay/*.py", "src/pay/ledger.py"),
        ("src/pay/refund.py (new)", "src/pay/refund.py"),
        (".agents/config/charter.json", ".agents/config/charter.json"),
    ],
)
def test_pcb_ec_04_non_full_load_bearing_task_fails_r10(
    tmp_path: Path,
    allowed_entry: str,
    expected_path: str,
) -> None:
    """[PCB-EC-04] [Tier C - Integration] A task below the full tier that may edit a load-bearing path fails R10 in every entry form."""
    repo = pcb_support.design_repo(
        tmp_path,
        tasks=_tasks_with_beta(allowed=[allowed_entry], review_tier=None),
    )
    result = dtrp_support.readiness(repo)
    assert result.returncode == 1, result.stdout + result.stderr

    lines = result.stdout.splitlines()
    expected = (
        f"R10 FAIL task_02_beta: may edit load-bearing path {expected_path} "
        'and is not review_tier "full"'
    )
    assert expected in lines
    assert "R10 PASS" not in lines


def test_pcb_ec_05_stale_glob_is_a_warning(tmp_path: Path) -> None:
    """[PCB-EC-05] [Tier C - Integration] A glob that matches no tracked file is a warning."""
    base_load_bearing = pcb_support.OSS_CHARTER["load_bearing_paths"]
    assert isinstance(base_load_bearing, list)
    charter = pcb_support.charter_text(
        load_bearing_paths=[*base_load_bearing, "db/migrations/**"]
    )
    repo = pcb_support.design_repo(tmp_path, charter=charter)
    result = dtrp_support.readiness(repo)
    assert result.returncode == 0, result.stdout + result.stderr

    lines = result.stdout.splitlines()
    assert "R10 PASS" in lines
    assert "R10 WARN charter: glob matches no tracked file: db/migrations/**" in lines
    assert lines[-1] == (
        f"Result: 0 FAIL, {dtrp_support.DEFAULT_DESIGN_WARNINGS + 1} WARN — PASS"
    )


def test_pcb_ec_10_without_charter_readiness_passes_r10_and_reports_absent(
    tmp_path: Path,
) -> None:
    """[PCB-EC-10] [Tier C - Integration] Without a charter readiness passes R10 and says the charter is absent."""
    repo = pcb_support.design_repo(
        tmp_path,
        charter=None,
        tasks=_tasks_with_beta(allowed=["src/pay/ledger.py"], review_tier=None),
    )
    result = dtrp_support.readiness(repo)

    lines = result.stdout.splitlines()
    assert "R10 PASS" in lines
    assert "R10 NOTE charter: absent" in lines
    assert not any(line.startswith("R10 FAIL") for line in lines)


def test_pcb_fr_01_invalid_charter_fails_readiness(
    invalid_charter_repo: Path,
) -> None:
    """[PCB-FR-01] [Tier C - Integration] An invalid charter fails readiness."""
    result = dtrp_support.readiness(invalid_charter_repo)
    assert result.returncode == 1, result.stdout + result.stderr

    lines = result.stdout.splitlines()
    r10_lines = [line for line in lines if line.startswith("R10 ")]
    assert r10_lines == ["R10 FAIL charter: unknown key 'load_bearing_path'"]


def test_r10_skips_done_tasks_and_reports_stale_globs_in_list_order(
    tmp_path: Path,
) -> None:
    """Done task mirrors are skipped by R10; stale globs warn in load_bearing then behaviour_doc order."""
    base_load_bearing = pcb_support.OSS_CHARTER["load_bearing_paths"]
    base_behaviour = pcb_support.OSS_CHARTER["behaviour_doc_paths"]
    assert isinstance(base_load_bearing, list)
    assert isinstance(base_behaviour, list)
    charter = pcb_support.charter_text(
        load_bearing_paths=[*base_load_bearing, "db/migrations/**"],
        behaviour_doc_paths=[*base_behaviour, "prompts/**/*.md"],
    )
    tasks = _tasks_with_beta(
        allowed=["src/pay/ledger.py"],
        review_tier="standard",
        status="done",
    )
    repo = pcb_support.design_repo(tmp_path, charter=charter, tasks=tasks)
    result = dtrp_support.readiness(repo)

    lines = result.stdout.splitlines()
    assert "R10 PASS" in lines
    assert not any(line.startswith("R10 FAIL") for line in lines)
    warn_lines = [line for line in lines if line.startswith("R10 WARN ")]
    assert warn_lines == [
        "R10 WARN charter: glob matches no tracked file: db/migrations/**",
        "R10 WARN charter: glob matches no tracked file: prompts/**/*.md",
    ]


def test_r10_reports_one_fail_per_non_full_task_naming_smallest_path(
    tmp_path: Path,
) -> None:
    """A non-full task matching multiple load-bearing paths gets one R10 FAIL naming the smallest path."""
    tasks = dtrp_support.default_tasks()
    tasks["task_02_beta"] = dtrp_support.task_text(
        "task_02_beta",
        allowed=["src/pay/ledger.py", "scripts/verify.sh"],
        blocked_by=["task_01_alpha"],
        review_tier="standard",
        mention="Carries LCD-2.",
    )
    tasks["task_03_gamma"] = dtrp_support.task_text(
        "task_03_gamma",
        allowed=["src/pay/ledger.py"],
        blocked_by=["task_02_beta"],
        review_tier="standard",
    )
    repo = pcb_support.design_repo(tmp_path, tasks=tasks)
    result = dtrp_support.readiness(repo)
    assert result.returncode == 1

    fail_lines = [
        line for line in result.stdout.splitlines() if line.startswith("R10 FAIL ")
    ]
    assert fail_lines == [
        'R10 FAIL task_02_beta: may edit load-bearing path scripts/verify.sh and is not review_tier "full"',
        'R10 FAIL task_03_gamma: may edit load-bearing path src/pay/ledger.py and is not review_tier "full"',
    ]


def test_r10_fails_closed_when_tracked_file_discovery_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R10 fails closed with a charter error when listing tracked files fails."""
    repo = pcb_support.design_repo(
        tmp_path,
        charter=pcb_support.charter_text(tier="client-production"),
        tasks=_tasks_with_beta(allowed=["src/**/*.py"], review_tier=None),
    )
    (repo / ".git" / "index").write_bytes(b"corrupt-index")

    result = dtrp_support.readiness(repo)
    assert result.returncode == 1, result.stdout + result.stderr

    lines = result.stdout.splitlines()
    assert "R10 PASS" not in lines
    assert not any(
        line.startswith("R10 WARN charter: glob matches no tracked file")
        for line in lines
    )
    assert any(
        line.startswith("R10 FAIL charter: cannot list tracked files:")
        for line in lines
    )

    readiness_mod = vint_support.load_script_module("check_epic_readiness")
    ctx = readiness_mod.load_context(repo, dtrp_support.EPIC)

    def raise_oserror(*args: object, **kwargs: object) -> object:
        raise OSError("git unavailable")

    monkeypatch.setattr(readiness_mod.design_risks.subprocess, "run", raise_oserror)
    findings = readiness_mod.check_charter(ctx)

    assert (
        readiness_mod.Finding(
            "R10", "FAIL", "charter: cannot list tracked files: git unavailable"
        )
        in findings
    )
    assert not any(finding.severity == "WARN" for finding in findings)
