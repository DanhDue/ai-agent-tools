"""End-to-end acceptance of the Verification Integrity chain and the registration of its suites.

The chain is the one a Gate 4 verifier runs: the negative proof, the epic audit and the
Gate 4 certification, each as a subprocess in the worktree of a fixture epic. Every
repository lives in `tmp_path`.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import vint_support as support

vpr = support.load_script_module("verify_polyglot_registry")

CALC_SRC = "def add(a, b):\n    return a + b\n"
REAL_TEST = "from src.calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n"
VACUOUS_TEST = "def test_add():\n    assert True\n"
LEGACY_500 = "def test_status():\n    assert status == 500\n"
LEGACY_401 = LEGACY_500.replace("500", "401")
RED_ROW = (
    "V1",
    "RED",
    "python3 -m pytest -q tests/test_calc.py::test_add",
    'exit 1; contains "FAILED"',
    "",
)
GATE4_PATH = "build/quality/gate4_receipt.json"
VERIFY_SH = support.KIT_ROOT / "scripts" / "verify.sh"
SECTION_COMMENT = "# 46. Verification Integrity suites"
QUICK_SUITES = {
    "tests/test_vint_registry_signals.py",
    "tests/test_vint_amend_and_test_lock_integration.py",
    "tests/test_vint_gate4_binding_integration.py",
}
# The suites of the epic's TIER-C row, in the order of that row.
EPIC_SUITES = (
    "tests/test_vint_runner_fixtures.py",
    "tests/test_vint_registry_signals.py",
    "tests/test_vint_amend_and_test_lock_integration.py",
    "tests/test_vint_task_checks_integration.py",
    "tests/test_vint_proof_revert_integration.py",
    "tests/test_vint_proof_workspace_integration.py",
    "tests/test_vint_prove_classification_integration.py",
    "tests/test_vint_prove_reuse_and_faults_integration.py",
    "tests/test_vint_gate4_binding_integration.py",
    "tests/test_vint_audit_and_flag_integration.py",
    "tests/test_vint_reports_and_briefs_integration.py",
    "tests/test_vint_rust_routing_globs_integration.py",
    "tests/test_vint_e2e_acceptance.py",
)


def section_46_entries() -> list[tuple[str, str]]:
    """`(path, quick flag)` of every `("46", "pytest", ...)` line of `scripts/verify.sh`, in file order."""
    entry = re.compile(r'^\s*\("46", "pytest", "([^"]+)", 20, (True|False)\),$')
    lines = VERIFY_SH.read_text(encoding="utf-8").splitlines()
    return [(m.group(1), m.group(2)) for m in map(entry.match, lines) if m]


def test_vint_suites_are_registered_in_verify_script() -> None:
    """Section 46 of `scripts/verify.sh` registers the thirteen suites of the epic, with the quick flags the contract fixes."""
    expected = [(path, str(path in QUICK_SUITES)) for path in EPIC_SUITES]

    assert VERIFY_SH.read_text(encoding="utf-8").count(SECTION_COMMENT) == 1
    assert section_46_entries() == expected


def calc_task(test_text: str) -> support.FixtureTask:
    """A done task that adds `src/calc.py` and `tests/test_calc.py` and has one RED row."""
    return support.FixtureTask(
        stem="task_01_calc",
        allowed=("src/calc.py", "tests/test_calc.py"),
        rows=(RED_ROW,),
        files={"src/calc.py": CALC_SRC, "tests/test_calc.py": test_text},
    )


def write_gate4_receipt(epic: support.FixtureEpic) -> None:
    """A PASS epic receipt for HEAD, in the shape `mark_gate4_complete_on_receipt` expects."""
    worktree = epic.worktree
    receipt = {
        "status": "PASS",
        "profile": "epic",
        "repository_sha": support.git(worktree, "rev-parse", "HEAD"),
        "base_ref": epic.base,
        "base_sha": support.git(worktree, "rev-parse", epic.base),
        "merge_base_sha": support.git(worktree, "merge-base", epic.base, "HEAD"),
        "code_tree_sha": vpr.compute_code_tree_fingerprint(worktree),
    }
    support.write_files(worktree, {GATE4_PATH: json.dumps(receipt, indent=2) + "\n"})


def make_epic(tmp_path: Path, mode: str, test_text: str) -> support.FixtureEpic:
    """A calc epic over a pre-existing `tests/test_legacy.py`, with a PASS Gate 4 receipt."""
    epic = support.make_fixture_epic(
        tmp_path,
        base_files={"tests/test_legacy.py": LEGACY_500},
        tasks=[calc_task(test_text)],
        registry={"verification_integrity": mode},
    )
    write_gate4_receipt(epic)
    return epic


def prove(epic: support.FixtureEpic, cache: Path) -> subprocess.CompletedProcess[str]:
    return support.run_script(
        "prove_epic_tests.py",
        "--epic-dir",
        epic.epic_dir,
        "--base",
        epic.base,
        cwd=epic.worktree,
        env={"D3NEXUS_CACHE_ROOT": str(cache)},
    )


def audit(epic: support.FixtureEpic) -> subprocess.CompletedProcess[str]:
    return support.run_script(
        "audit_epic.py",
        "--epic-dir",
        epic.epic_dir,
        "--base",
        epic.base,
        "--require-proof",
        "--critic-not-due",
        cwd=epic.worktree,
    )


def certify(epic: support.FixtureEpic) -> subprocess.CompletedProcess[str]:
    return support.run_script(
        "verify_polyglot_registry.py",
        "--mark-gate4-complete",
        "--base-ref",
        epic.base,
        cwd=epic.worktree,
    )


def gate4_receipt(epic: support.FixtureEpic) -> dict[str, Any]:
    path = epic.worktree / GATE4_PATH
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def test_vint_st_03_report_mode_discloses_a_failed_proof_without_blocking_certification(
    tmp_path: Path,
) -> None:
    """[VINT-ST-03] [Tier C - Integration] Report mode discloses a failed proof without blocking certification."""
    epic = make_epic(tmp_path, "report", VACUOUS_TEST)

    proved = prove(epic, tmp_path / "cache")
    audited = audit(epic)
    certified = certify(epic)

    assert proved.returncode == 0, proved.stdout + proved.stderr
    assert "task_01_calc V1 NOT_PROVEN passes without the change" in proved.stdout
    assert "status=FAIL mode=report" in proved.stdout.splitlines()[-1]
    assert audited.returncode == 0, audited.stdout
    audit_lines = audited.stdout.splitlines()
    assert "Result: PASS" in audit_lines
    assert "HUMAN_READ_REQUIRED: yes reasons=integrity-report-mode" in audit_lines
    assert certified.returncode == 0, certified.stdout
    assert gate4_receipt(epic)["gate4_complete"] is True


def test_vint_st_04_enforce_mode_certifies_a_sound_epic_and_rejects_an_unauthorised_test_edit(
    tmp_path: Path,
) -> None:
    """[VINT-ST-04] [Tier C - Integration] Enforce mode certifies a sound epic and rejects it after an unauthorised test edit."""
    epic = make_epic(tmp_path, "enforce", REAL_TEST)

    proved = prove(epic, tmp_path / "cache")
    audited = audit(epic)
    certified = certify(epic)

    assert proved.returncode == 0, proved.stdout + proved.stderr
    assert "task_01_calc V1 PROVEN" in proved.stdout.splitlines()
    assert audited.returncode == 0, audited.stdout
    assert certified.returncode == 0, certified.stdout
    assert gate4_receipt(epic)["gate4_complete"] is True

    support.commit(
        epic.worktree,
        "[DEMO] Change a legacy assertion",
        {"tests/test_legacy.py": LEGACY_401},
    )
    reproved = prove(epic, tmp_path / "cache")
    rejected = audit(epic)

    assert reproved.returncode == 0, reproved.stdout + reproved.stderr
    assert rejected.returncode == 1, rejected.stdout
    report = rejected.stdout.splitlines()
    assert "- tests/test_legacy.py — unauthorised (changed-lines)" in report
    assert "- status=PASS mode=enforce" in report
    assert "Result: FAIL" in report
