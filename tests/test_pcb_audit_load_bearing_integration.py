"""Integration tests for the audit's `Load-bearing paths` section, reason code, and receipt key.

Covers PCB-HP-04, PCB-EC-06, PCB-EC-07, PCB-EC-12, PCB-ST-08, PCB-AR-02, PCB-AR-03,
PCB-AR-04, and PCB-FR-02. Every repository and home directory lives inside `tmp_path`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import pcb_support
import vint_support

AUDIT_RECEIPT_REL = Path("build/quality/epic_audit.json")


def _section_body(report: str, name: str) -> str:
    header = f"### {name}\n"
    assert header in report, report
    return report.split(header, 1)[1].split("\n\n", 1)[0]


def _section_items(report: str, name: str) -> list[str]:
    text = _section_body(report, name)
    return (
        []
        if text == "None"
        else [line.removeprefix("- ") for line in text.splitlines()]
    )


def _reasons_of(report: str) -> list[str]:
    line = next(
        row for row in report.splitlines() if row.startswith("HUMAN_READ_REQUIRED:")
    )
    value = line.rsplit("reasons=", 1)[1]
    return [] if value == "none" else value.split(",")


def _result_line(report: str) -> str:
    return next(row for row in report.splitlines() if row.startswith("Result:"))


def _headings(report: str) -> list[str]:
    return [
        row.removeprefix("### ")
        for row in report.splitlines()
        if row.startswith("### ")
    ]


def _audit_receipt(epic: vint_support.FixtureEpic) -> dict[str, Any]:
    path = epic.worktree / AUDIT_RECEIPT_REL
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def test_pcb_hp_04_the_audit_lists_a_changed_load_bearing_path_and_raises_the_reason_code(
    tmp_path: Path,
) -> None:
    """[PCB-HP-04] [Tier C - Integration] The audit lists a changed load-bearing path and raises the reason code."""
    epic = pcb_support.audit_epic(
        tmp_path,
        main_charter=pcb_support.OSS_CHARTER_TEXT,
        files={
            "src/pay/ledger.py": "def post(amount: int) -> int:\n    return amount + 1\n"
        },
    )
    short_sha = vint_support.git(
        epic.worktree, "log", "-1", "--format=%h", "--", "src/pay/ledger.py"
    )

    done = pcb_support.run_audit(epic, "--critic-not-due")

    assert done.returncode == 0, (done.stdout, done.stderr)
    assert "Result: PASS" in done.stdout.splitlines()
    assert _section_items(done.stdout, "Load-bearing paths") == [
        f"{short_sha} src/pay/ledger.py"
    ]
    assert (
        "HUMAN_READ_REQUIRED: yes reasons=load-bearing-path" in done.stdout.splitlines()
    )
    receipt = _audit_receipt(epic)
    assert receipt["reasons"] == ["load-bearing-path"]
    assert receipt["load_bearing"] == ["src/pay/ledger.py"]


def test_pcb_ec_06_removing_a_glob_inside_the_epic_does_not_hide_the_change(
    tmp_path: Path,
) -> None:
    """[PCB-EC-06] [Tier C - Integration] Removing a glob inside the epic does not hide the change."""
    weakened_charter = pcb_support.charter_text(
        load_bearing_paths=["scripts/verify.sh"]
    )
    epic = pcb_support.audit_epic(
        tmp_path,
        main_charter=pcb_support.OSS_CHARTER_TEXT,
        files={
            pcb_support.CHARTER_PATH: weakened_charter,
            "src/pay/ledger.py": "def post(amount: int) -> int:\n    return amount + 1\n",
        },
    )

    done = pcb_support.run_audit(epic, "--critic-not-due")

    assert done.returncode == 0, (done.stdout, done.stderr)
    lb_items = _section_items(done.stdout, "Load-bearing paths")
    assert any(item.endswith(" .agents/config/charter.json") for item in lb_items), (
        lb_items
    )
    assert any(item.endswith(" src/pay/ledger.py") for item in lb_items), lb_items
    assert len(lb_items) == 2
    receipt = _audit_receipt(epic)
    assert receipt["load_bearing"] == [
        ".agents/config/charter.json",
        "src/pay/ledger.py",
    ]


def test_pcb_ec_07_without_a_charter_the_audit_says_so_and_adds_no_code(
    tmp_path: Path,
) -> None:
    """[PCB-EC-07] [Tier C - Integration] Without a charter the audit says so and adds no code."""
    epic = pcb_support.audit_epic(
        tmp_path,
        main_charter=None,
        files={
            "src/pay/ledger.py": "def post(amount: int) -> int:\n    return amount + 1\n"
        },
    )

    done = pcb_support.run_audit(epic, "--critic-not-due")

    assert done.returncode == 0, (done.stdout, done.stderr)
    assert _section_items(done.stdout, "Load-bearing paths") == ["charter absent"]
    assert "HUMAN_READ_REQUIRED: no reasons=none" in done.stdout.splitlines()
    receipt = _audit_receipt(epic)
    assert receipt["load_bearing"] == []


def test_pcb_ec_12_a_load_bearing_change_made_in_a_merge_resolution_is_still_listed(
    tmp_path: Path,
) -> None:
    """[PCB-EC-12] [Tier C - Integration] A load-bearing change made in a merge resolution is still listed."""
    epic = pcb_support.audit_epic(
        tmp_path,
        main_charter=pcb_support.OSS_CHARTER_TEXT,
        files={
            "src/calc.py": "def add(a: int, b: int) -> int:\n    return a + b + 1\n"
        },
    )
    epic_branch = vint_support.git(epic.worktree, "rev-parse", "--abbrev-ref", "HEAD")
    vint_support.git(epic.worktree, "checkout", "-q", "-b", "side", epic.base)
    vint_support.commit(
        epic.worktree, "[DEMO] Side note", {".devtool/side_note.md": "side\n"}
    )
    vint_support.git(epic.worktree, "checkout", "-q", epic_branch)
    vint_support.git(epic.worktree, "merge", "-q", "--no-commit", "--no-ff", "side")
    vint_support.write_files(
        epic.worktree, {"scripts/verify.sh": "#!/bin/sh\nexit 0  # merged\n"}
    )
    vint_support.git(epic.worktree, "add", "-A")
    vint_support.git(epic.worktree, "commit", "-q", "-m", "[DEMO] Merge side")

    done = pcb_support.run_audit(epic, "--critic-not-due")

    assert done.returncode == 0, (done.stdout, done.stderr)
    assert _section_items(done.stdout, "Load-bearing paths") == [
        "(merge) scripts/verify.sh"
    ]
    assert "load-bearing-path" in _reasons_of(done.stdout)
    receipt = _audit_receipt(epic)
    assert receipt["load_bearing"] == ["scripts/verify.sh"]


@pytest.mark.parametrize(
    "replacement",
    [pcb_support.OSS_CHARTER_TEXT, None],
    ids=["repair", "delete"],
)
def test_pcb_st_08_an_epic_may_repair_a_broken_charter(
    tmp_path: Path, replacement: str | None
) -> None:
    """[PCB-ST-08] [Tier C - Integration] An epic may repair a broken charter."""
    epic = pcb_support.audit_epic(
        tmp_path,
        main_charter="not json",
        files={pcb_support.CHARTER_PATH: replacement},
    )

    done = pcb_support.run_audit(epic, "--critic-not-due")

    assert done.returncode == 0, (done.stdout, done.stderr)
    lb_items = _section_items(done.stdout, "Load-bearing paths")
    assert len(lb_items) == 1
    assert lb_items[0].endswith(" .agents/config/charter.json")
    assert "load-bearing-path" in _reasons_of(done.stdout)
    receipt = _audit_receipt(epic)
    assert receipt["load_bearing"] == [".agents/config/charter.json"]


@pytest.mark.parametrize(
    "registry",
    [None, {"verification_integrity": "report"}],
    ids=["enforce", "report"],
)
def test_pcb_ar_02_the_load_bearing_section_changes_neither_result_nor_exit_code_and_needs_no_critic(
    tmp_path: Path, registry: dict[str, object] | None
) -> None:
    """[PCB-AR-02] [Tier C - Integration] The load-bearing section changes neither the result nor the exit code, and needs no critic."""
    lb_dir = tmp_path / "lb"
    lb_dir.mkdir()
    plain_dir = tmp_path / "plain"
    plain_dir.mkdir()
    lb_epic = pcb_support.audit_epic(
        lb_dir,
        main_charter=pcb_support.OSS_CHARTER_TEXT,
        files={
            "src/pay/ledger.py": "def post(amount: int) -> int:\n    return amount + 1\n"
        },
        registry=registry,
    )
    plain_epic = pcb_support.audit_epic(
        plain_dir,
        main_charter=pcb_support.OSS_CHARTER_TEXT,
        files={
            "src/calc.py": "def add(a: int, b: int) -> int:\n    return a + b + 1\n"
        },
        registry=registry,
    )

    lb_done = pcb_support.run_audit(lb_epic, "--critic-not-due")
    plain_done = pcb_support.run_audit(plain_epic, "--critic-not-due")

    assert lb_done.returncode == plain_done.returncode == 0
    assert (
        _result_line(lb_done.stdout)
        == _result_line(plain_done.stdout)
        == "Result: PASS"
    )
    assert "load-bearing-path" in _reasons_of(lb_done.stdout)
    assert _reasons_of(plain_done.stdout) == []
    assert not (lb_epic.worktree / ".devtool/epic/demo/critic_review.json").exists()


def test_pcb_ar_03_the_new_code_follows_the_integrity_codes_and_precedes_the_critic_code(
    tmp_path: Path,
) -> None:
    """[PCB-AR-03] [Tier C - Integration] The new code follows the integrity codes and precedes the critic code."""
    epic = pcb_support.audit_epic(
        tmp_path,
        main_charter=pcb_support.OSS_CHARTER_TEXT,
        files={
            "src/pay/ledger.py": "def post(amount: int) -> int:\n    return amount + 1\n",
            ".agents/quality/lint.json": "{}\n",
        },
    )

    done = pcb_support.run_audit(epic)

    assert done.returncode == 0, (done.stdout, done.stderr)
    assert (
        "HUMAN_READ_REQUIRED: yes reasons=protected-paths-changed,load-bearing-path,review-missing"
        in done.stdout.splitlines()
    )
    assert _headings(done.stdout)[-3:] == [
        "Gate 5 items",
        "Load-bearing paths",
        "Red-Team Review",
    ]


def test_pcb_ar_04_the_negative_proof_keeps_treating_a_declared_document_as_documentation(
    tmp_path: Path,
) -> None:
    """[PCB-AR-04] [Tier C - Integration] The negative proof keeps treating a declared document as documentation."""
    epic = pcb_support.audit_epic(
        tmp_path,
        main_charter=pcb_support.OSS_CHARTER_TEXT,
        files={"skills/demo/SKILL.md": "# Demo Skill updated\n"},
    )
    vint_support.write_proof_receipt(
        epic.worktree,
        base=epic.base,
        epic_dir=epic.epic_dir,
        rows=[
            {
                "task": "task_01_demo",
                "row": "-",
                "status": "EXEMPT",
                "detail": "RED n/a",
            }
        ],
        revert_set=["skills/demo/SKILL.md"],
    )

    done = pcb_support.run_audit(epic, "--critic-not-due")

    assert done.returncode == 0, (done.stdout, done.stderr)
    assert "status=PASS mode=enforce" in _section_items(done.stdout, "Negative proof")
    assert "unproven-production-change" not in _reasons_of(done.stdout)


def test_pcb_fr_02_an_invalid_charter_at_head_stops_the_audit(
    tmp_path: Path,
) -> None:
    """[PCB-FR-02] [Tier C - Integration] An invalid charter at HEAD stops the audit."""
    epic = pcb_support.audit_epic(
        tmp_path,
        main_charter=pcb_support.OSS_CHARTER_TEXT,
        files={pcb_support.CHARTER_PATH: "not json"},
    )

    done = pcb_support.run_audit(epic, "--critic-not-due")

    assert done.returncode == 2, (done.stdout, done.stderr)
    assert "error: charter: charter is not valid JSON" in done.stderr
    assert "Result:" not in done.stdout
