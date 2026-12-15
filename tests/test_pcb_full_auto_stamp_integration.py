#!/usr/bin/env python3
"""Tier C integration tests for Full Auto Gate 2 stamp refusal on load-bearing epics.

Covers BDD scenarios:
- PCB-AR-05: Full Auto cannot stamp Gate 2 of a load-bearing epic on the strict tier
- PCB-FR-05: An invalid charter refuses the Full Auto stamp
"""

from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import dtrp_support
import pcb_support
import pytest
import vint_support

KIT_ROOT = Path(__file__).resolve().parents[1]
RESUME_SCRIPT = KIT_ROOT / "scripts" / "resume_context.py"
EPIC = dtrp_support.EPIC
FULL_AUTO_APPROVED = "[FULL-AUTO] Design approved"
DEVELOPER_APPROVED = "Design approved"


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep every home, profile, and git-configuration read inside `tmp_path`."""
    home = tmp_path / "_home"
    home.mkdir(exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    for name in (*vint_support.AMBIENT_GIT, "AGY_PROFILE", "ANTIGRAVITY_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    yield


def _run_resume(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    home = repo.parent / "_sub_home"
    home.mkdir(exist_ok=True)
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in (*vint_support.AMBIENT_GIT, "AGY_PROFILE", "ANTIGRAVITY_PROFILE")
    }
    env.update(
        {
            "HOME": str(home),
            "REAL_HOME": str(home),
            "GIT_CONFIG_GLOBAL": "/dev/null",
        }
    )
    return subprocess.run(
        [sys.executable, str(RESUME_SCRIPT), *args],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _stamp_gate2(
    repo: Path,
    *,
    by: str = "full-auto",
    approved: str = FULL_AUTO_APPROVED,
) -> subprocess.CompletedProcess[str]:
    return _run_resume(
        repo,
        "--gate",
        "2",
        "--epic",
        EPIC,
        "--approved",
        approved,
        "--by",
        by,
    )


def _gate2_entries(repo: Path, epic: str = EPIC) -> list[dict[str, Any]]:
    ledger_path = repo / ".devtool" / "state" / "gate_ledger.jsonl"
    if not ledger_path.is_file():
        return []
    entries = [
        json.loads(line)
        for line in ledger_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return [
        entry
        for entry in entries
        if entry.get("epic") == epic and entry.get("gate") == 2
    ]


def _tasks_with_beta_allowed(allowed: Sequence[str]) -> dict[str, str]:
    tasks = dtrp_support.default_tasks()
    tasks["task_02_beta"] = dtrp_support.task_text(
        "task_02_beta",
        allowed=allowed,
        blocked_by=["task_01_alpha"],
        mention="Carries LCD-2.",
    )
    return tasks


def _prepare_armed_repo(
    base_dir: Path,
    *,
    charter: str | None,
    tasks: Mapping[str, str] | None = None,
) -> Path:
    base_dir.mkdir(parents=True, exist_ok=True)
    repo = pcb_support.design_repo(base_dir, charter=charter, tasks=tasks)
    gate1 = _run_resume(
        repo,
        "--gate",
        "1",
        "--epic",
        EPIC,
        "--by",
        "developer",
        "--approved",
        "Spec ok",
    )
    assert gate1.returncode == 0, gate1.stderr
    dtrp_support.arm_full_auto(repo)
    dtrp_support.commit_critic_record(repo, target="design")
    return repo


def test_pcb_ar_05_full_auto_cannot_stamp_gate_2_of_a_load_bearing_epic_on_the_strict_tier(
    tmp_path: Path,
) -> None:
    """[PCB-AR-05] [Tier C - Integration] Full Auto cannot stamp Gate 2 of a load-bearing epic on the strict tier."""
    tasks = _tasks_with_beta_allowed(["src/pay/ledger.py"])
    strict_repo = _prepare_armed_repo(
        tmp_path / "strict",
        charter=pcb_support.charter_text(tier="client-production"),
        tasks=tasks,
    )

    refused = _stamp_gate2(strict_repo)

    assert refused.returncode != 0
    assert (
        "Gate 2 --by full-auto refused: tier client-production and load-bearing paths "
        "in task_02_beta; Role 1.0 stamps Gate 2 for this epic" in refused.stderr
    )
    assert _gate2_entries(strict_repo) == []

    developer = _stamp_gate2(strict_repo, by="developer", approved=DEVELOPER_APPROVED)

    assert developer.returncode == 0, developer.stderr
    entries = _gate2_entries(strict_repo)
    assert len(entries) == 1
    assert entries[0]["by"] == "developer"

    oss_repo = _prepare_armed_repo(
        tmp_path / "oss",
        charter=pcb_support.OSS_CHARTER_TEXT,
        tasks=tasks,
    )

    accepted = _stamp_gate2(oss_repo)

    assert accepted.returncode == 0, accepted.stderr
    oss_entries = _gate2_entries(oss_repo)
    assert len(oss_entries) == 1
    assert oss_entries[0]["by"] == "full-auto"


def test_pcb_fr_05_an_invalid_charter_refuses_the_full_auto_stamp(
    tmp_path: Path,
) -> None:
    """[PCB-FR-05] [Tier C - Integration] An invalid charter refuses the Full Auto stamp."""
    repo = _prepare_armed_repo(
        tmp_path / "invalid",
        charter="not json\n",
    )

    refused = _stamp_gate2(repo)

    assert refused.returncode != 0
    assert (
        "Gate 2 --by full-auto refused: charter: charter is not valid JSON"
        in refused.stderr
    )
    assert _gate2_entries(repo) == []


def test_pcb_ar_05_restamp_is_also_refused_and_multiple_stems_exclude_vi_mirrors(
    tmp_path: Path,
) -> None:
    """[PCB-AR-05] [Tier C - Integration] Re-stamps are checked and multiple load-bearing tasks are listed in sorted order without `.vi.md` mirrors."""
    tasks = dtrp_support.default_tasks()
    tasks["task_01_alpha"] = dtrp_support.task_text(
        "task_01_alpha",
        allowed=["src/pay/new_refund.py (new)"],
        mention="Carries LCD-1.",
    )
    tasks["task_03_gamma"] = dtrp_support.task_text(
        "task_03_gamma",
        allowed=["src/pay/*.py"],
        blocked_by=["task_02_beta"],
    )
    repo = _prepare_armed_repo(
        tmp_path / "multi",
        charter=pcb_support.charter_text(tier="client-production"),
        tasks=tasks,
    )
    vi_mirror = repo / dtrp_support.EPIC_PATH / "task_02_beta.vi.md"
    vi_mirror.write_text(
        dtrp_support.task_text("task_02_beta", allowed=["src/pay/ledger.py"]),
        encoding="utf-8",
    )

    # Developer stamps Gate 2 first, then full-auto attempts a re-stamp.
    developer = _stamp_gate2(repo, by="developer", approved=DEVELOPER_APPROVED)
    assert developer.returncode == 0, developer.stderr

    restamp = _stamp_gate2(repo, approved="[FULL-AUTO] Principal Review passed")

    assert restamp.returncode != 0
    assert (
        "Gate 2 --by full-auto refused: tier client-production and load-bearing paths "
        "in task_01_alpha, task_03_gamma; Role 1.0 stamps Gate 2 for this epic"
        in restamp.stderr
    )
    assert len(_gate2_entries(repo)) == 1


@pytest.mark.parametrize(
    ("charter", "beta_allowed"),
    [
        (None, ["src/pay/ledger.py"]),
        (pcb_support.charter_text(tier="revival"), ["src/pay/ledger.py"]),
        (pcb_support.charter_text(tier="greenfield"), ["src/pay/ledger.py"]),
        (pcb_support.charter_text(tier="client-production"), ["src/calc.py"]),
    ],
    ids=[
        "absent-charter",
        "revival-tier",
        "greenfield-tier",
        "strict-without-load-bearing",
    ],
)
def test_pcb_ar_05_non_strict_tiers_absent_charter_and_non_load_bearing_epics_pass(
    tmp_path: Path,
    charter: str | None,
    beta_allowed: list[str],
) -> None:
    """[PCB-AR-05] [Tier C - Integration] Non-strict tiers, absent charters, and non-load-bearing epics on the strict tier pass Full Auto Gate 2."""
    repo = _prepare_armed_repo(
        tmp_path / "case",
        charter=charter,
        tasks=_tasks_with_beta_allowed(beta_allowed),
    )

    accepted = _stamp_gate2(repo)

    assert accepted.returncode == 0, accepted.stderr
    entries = _gate2_entries(repo)
    assert len(entries) == 1
    assert entries[0]["by"] == "full-auto"


def test_pcb_ar_05_linked_worktree_charter_and_tasks_are_checked(
    tmp_path: Path,
) -> None:
    """[PCB-AR-05] [Tier C - Integration] Stamping from a linked worktree reads the charter and task mirrors of that worktree."""
    base_dir = tmp_path / "wt_case"
    base_dir.mkdir(parents=True, exist_ok=True)
    # Primary checkout sits on `main` (without epic tasks) while the linked worktree holds `epic/demo`.
    repo = pcb_support.design_repo(
        base_dir,
        charter=pcb_support.charter_text(tier="client-production"),
        tasks=_tasks_with_beta_allowed(["src/pay/ledger.py"]),
    )
    dtrp_support.commit_critic_record(repo, target="design")
    vint_support.git(repo, "checkout", "-q", "main")
    worktree = repo / ".worktrees" / EPIC
    vint_support.git(repo, "worktree", "add", "-q", str(worktree), f"epic/{EPIC}")
    gate1 = _run_resume(
        repo,
        "--gate",
        "1",
        "--epic",
        EPIC,
        "--by",
        "developer",
        "--approved",
        "Spec ok",
    )
    assert gate1.returncode == 0, gate1.stderr
    dtrp_support.arm_full_auto(repo)

    refused = _stamp_gate2(worktree)

    assert refused.returncode != 0
    assert (
        "Gate 2 --by full-auto refused: tier client-production and load-bearing paths "
        "in task_02_beta; Role 1.0 stamps Gate 2 for this epic" in refused.stderr
    )
    assert _gate2_entries(repo) == []


def test_full_auto_gate2_stamp_refused_when_tracked_file_discovery_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Full Auto Gate 2 stamp fails closed when tracked-file discovery fails while keeping Role 1.0 unblocked."""
    repo = _prepare_armed_repo(
        tmp_path / "strict_corrupt",
        charter=pcb_support.charter_text(tier="client-production"),
        tasks=_tasks_with_beta_allowed(["src/**/*.py"]),
    )
    (repo / ".git" / "index").write_bytes(b"corrupt-index")

    refused = _stamp_gate2(repo)

    assert refused.returncode != 0
    assert (
        "Gate 2 --by full-auto refused: charter: cannot list tracked files:"
        in refused.stderr
    )
    assert _gate2_entries(repo) == []

    scripts_dir = str(KIT_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    resume_context = importlib.import_module("resume_context")
    real_run = resume_context.subprocess.run

    def fail_ls_files(cmd: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(cmd, (list, tuple)) and "ls-files" in cmd:
            raise OSError("git unavailable")
        return real_run(cmd, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(resume_context.subprocess, "run", fail_ls_files)
        assert resume_context._load_bearing_stamp_refusal(repo, EPIC, None) == (
            "Gate 2 --by full-auto refused: charter: cannot list tracked files: "
            "git unavailable"
        )

    developer = _stamp_gate2(repo, by="developer", approved=DEVELOPER_APPROVED)

    assert developer.returncode == 0, developer.stderr
    entries = _gate2_entries(repo)
    assert len(entries) == 1
    assert entries[0]["by"] == "developer"
