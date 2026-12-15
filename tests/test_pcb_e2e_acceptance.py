"""End-to-end acceptance of the Project Charter and Back-Pressure epic and suite registration.

Covers BDD scenarios:
- PCB-HP-12: A load-bearing change is carried from readiness to the Gate 5 report
- PCB-HP-13: The wrapper exposes the back-pressure command

Every repository, home directory and state directory lives inside `tmp_path`, with `HOME`,
`REAL_HOME`, and `GIT_CONFIG_GLOBAL` isolated from the host environment.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import dtrp_support as ds
import pcb_support as ps
import pytest
import vint_support

VERIFY_SH = ps.KIT_ROOT / "scripts" / "verify.sh"
WRAPPER = ps.KIT_ROOT / "bin" / "d3nexus"
SECTION_48_ENTRY = re.compile(r'\(\s*"48"\s*,\s*"pytest"\s*,\s*"([^"]+)"')
EXPECTED_PCB_SUITES: tuple[str, ...] = (
    "tests/test_pcb_charter_unit.py",
    "tests/test_pcb_charter_git_integration.py",
    "tests/test_pcb_kit_charter_integration.py",
    "tests/test_pcb_readiness_r10_integration.py",
    "tests/test_pcb_classifier_integration.py",
    "tests/test_pcb_audit_load_bearing_integration.py",
    "tests/test_pcb_back_pressure_integration.py",
    "tests/test_pcb_full_auto_stamp_integration.py",
    "tests/test_pcb_runner_integration.py",
    "tests/test_pcb_docs_contract_integration.py",
    "tests/test_pcb_e2e_acceptance.py",
)

R10_LEDGER_FAILURE = 'R10 FAIL task_02_beta: may edit load-bearing path src/pay/ledger.py and is not review_tier "full"'
HUMAN_READ_LOAD_BEARING = "HUMAN_READ_REQUIRED: yes reasons=load-bearing-path"
GATE5_LOAD_BEARING_SENTENCE = (
    "This epic changed load-bearing paths; read these diffs line by line:"
)
EXPECTED_BACK_PRESSURE_LINE = "BACK_PRESSURE: status=warn awaiting=3 limit=3 tier=oss epics=alpha,beta,gamma release=none"


@pytest.fixture(autouse=True)
def isolated_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Isolate home, cache, and git environment variables inside `tmp_path`."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("D3NEXUS_CACHE_ROOT", str(tmp_path / "cache"))
    for name in (*vint_support.AMBIENT_GIT, "AGY_PROFILE", "ANTIGRAVITY_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    for name, value in vint_support.GIT_ENV.items():
        monkeypatch.setenv(name, value)


def _isolated_env(base_dir: Path) -> dict[str, str]:
    home = base_dir / "subproc-home"
    home.mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in vint_support.AMBIENT_GIT}
    env.update(
        {
            "HOME": str(home),
            "REAL_HOME": str(home),
            "GIT_CONFIG_GLOBAL": "/dev/null",
        }
    )
    return env


def test_pcb_suites_are_registered_in_verify_script() -> None:
    """[Tier A - Unit] Every `tests/test_pcb_*.py` suite is registered in section 48 of `scripts/verify.sh`."""
    text = VERIFY_SH.read_text(encoding="utf-8")
    root = ps.KIT_ROOT
    registered = SECTION_48_ENTRY.findall(text)
    on_disk = sorted(
        path.relative_to(root).as_posix()
        for path in (root / "tests").glob("test_pcb_*.py")
    )

    assert registered, 'no ("48", "pytest", ...) tuple found in scripts/verify.sh'
    assert tuple(registered) == EXPECTED_PCB_SUITES
    assert sorted(registered) == on_disk
    assert {path: text.count(f'"{path}"') for path in EXPECTED_PCB_SUITES} == (
        dict.fromkeys(EXPECTED_PCB_SUITES, 1)
    )
    assert [path for path in registered if not (root / path).is_file()] == []


def test_pcb_hp_12_load_bearing_change_carried_from_readiness_to_gate5_report(
    tmp_path: Path,
) -> None:
    """[PCB-HP-12] [Tier C - Integration] A load-bearing change is carried from readiness to the Gate 5 report."""
    tasks = dict(ds.default_tasks())
    tasks["task_02_beta"] = ds.task_text(
        "task_02_beta",
        allowed=["src/pay/ledger.py"],
        blocked_by=["task_01_alpha"],
        review_tier=None,
        mention="Carries LCD-2.",
    )
    design_dir = tmp_path / "design"
    design_dir.mkdir()
    design_root = ps.design_repo(design_dir, tasks=tasks)

    readiness = ds.readiness(design_root)

    assert readiness.returncode == 1, readiness.stdout + readiness.stderr
    assert R10_LEDGER_FAILURE in readiness.stdout.splitlines()

    audit_dir = tmp_path / "audit"
    audit_dir.mkdir()
    epic = ps.audit_epic(
        audit_dir,
        main_charter=ps.charter_text(),
        files={
            "src/pay/ledger.py": "def post(amount: int) -> int:\n    return amount + 1\n"
        },
    )
    ds.commit_critic_record(epic.worktree)

    audited = ps.run_audit(epic, "--critic-not-due")

    assert audited.returncode == 0, audited.stdout + audited.stderr
    assert HUMAN_READ_LOAD_BEARING in audited.stdout.splitlines()

    runner_mod = ds.lifecycle_runner_module()
    runner = runner_mod.LifecycleRunner(
        root=epic.worktree,
        epic_slug=epic.epic_dir,
        config=runner_mod.RunnerConfig(base_branch=epic.base),
    )
    report = runner.render_final_executive_report()
    report_lines = report.splitlines()

    assert HUMAN_READ_LOAD_BEARING in report_lines, report
    flag_idx = report_lines.index(HUMAN_READ_LOAD_BEARING)
    assert report_lines[flag_idx + 1 : flag_idx + 3] == [
        GATE5_LOAD_BEARING_SENTENCE,
        "- src/pay/ledger.py",
    ], report


def test_pcb_hp_13_wrapper_exposes_back_pressure_command(tmp_path: Path) -> None:
    """[PCB-HP-13] [Tier C - Integration] The wrapper exposes the back-pressure command."""
    repo = ps.queue_repo(tmp_path)

    completed = subprocess.run(
        [sys.executable, str(WRAPPER), "back-pressure", "--epic", "demo"],
        cwd=repo,
        env=_isolated_env(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout == f"{EXPECTED_BACK_PRESSURE_LINE}\n"
