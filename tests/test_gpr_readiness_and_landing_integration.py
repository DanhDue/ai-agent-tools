"""Task 06 of gate_parity_round2: readiness shows the stored result of the base, and a landing stores the result for the next epic.

Covers: GPR-HP-06, GPR-EC-06, GPR-ST-06, GPR-ST-10, GPR-AR-06, GPR-FR-06.

Every repository lives in `tmp_path` and the kit scripts run as subprocesses in it. The scripts under test are
never imported at the top of this file, so a missing script or function fails a test and not the collection.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

import dtrp_support
import gpr_support
import vint_support as support

BASE = "main"
TITLE = "[DEMO] Land the epic"
OWNER = "Base gate owner: python:test -> {task}"
UNKNOWN_NOTE = "R11 NOTE BASE_GATE: UNKNOWN (no stored result for this code)"
IN_PROGRESS = "base-gate: a run for the code of main is in progress"
BEHIND = "main has {n} commit(s) that epic/demo lacks; run preflight and rebase again before you verify"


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


def _output(proc: subprocess.CompletedProcess[str]) -> str:
    return f"exit {proc.returncode}\n{proc.stdout}{proc.stderr}"


def _design(root: Path, owner: str | None = None) -> Path:
    """The epic `demo` that passes readiness, on a base whose registry lists no provider; `owner` names the task of a `Base gate owner:` line."""
    registry = {"schema_version": 1, "providers": []}
    line = f"\n{OWNER.format(task=owner)}\n" if owner else ""
    return dtrp_support.make_design_repo(
        root,
        hld=dtrp_support.feature_hld(append=line),
        base_files={gpr_support.REGISTRY: json.dumps(registry) + "\n"},
    )


def _readiness_lines(repo: Path) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    result = dtrp_support.readiness(repo)
    return result, result.stdout.splitlines()


def _certified(
    tmp_path: Path,
    checks: Mapping[str, Sequence[str]] | None = None,
    *,
    mark: bool = True,
) -> Path:
    """The epic branch `epic/demo` after a passing epic run and the proof; with `mark` the receipt is complete."""
    repo = gpr_support.epic_repo(tmp_path, checks)
    ran = gpr_support.epic_run(tmp_path, repo)
    assert ran.returncode == 0, _output(ran)
    support.write_proof_receipt(repo, epic_dir="demo")
    if mark:
        marked = gpr_support.run(
            tmp_path,
            repo,
            gpr_support.VERIFY,
            "--mark-gate4-complete",
            "--base-ref",
            BASE,
        )
        assert marked.returncode == 0, _output(marked)
    return repo


def _land(tmp_path: Path, repo: Path) -> subprocess.CompletedProcess[str]:
    """`integrate_branch.py land` of the current commit of `repo` onto `main`."""
    return gpr_support.run(
        tmp_path,
        repo,
        gpr_support.INTEGRATE,
        "land",
        "--base",
        BASE,
        "--verified",
        support.git(repo, "rev-parse", "HEAD"),
        "--title",
        TITLE,
        "--format",
        "json",
    )


def _landed(proc: subprocess.CompletedProcess[str], repo: Path) -> dict[str, Any]:
    """The report of a landing that exited 0; `main` holds a merge whose second parent is the verified commit."""
    assert proc.returncode == 0, _output(proc)
    report: dict[str, Any] = json.loads(proc.stdout)
    assert support.git(repo, "rev-parse", "main^2") == report["verified_sha"]
    assert support.git(repo, "rev-parse", "main") == report["merge_commit"]
    return report


def _show(tmp_path: Path, repo: Path) -> subprocess.CompletedProcess[str]:
    return gpr_support.run(
        tmp_path, repo, gpr_support.BASE_GATE, "show", "--base", BASE
    )


def _stored(repo: Path) -> dict[str, Any]:
    """The one result file of the store, parsed."""
    files = gpr_support.stored(repo)
    assert len(files) == 1, files
    data: dict[str, Any] = json.loads(files[0].read_text(encoding="utf-8"))
    return data


def _verify_tier(tmp_path: Path, repo: Path) -> dict[str, Any]:
    proc = gpr_support.run(
        tmp_path,
        repo,
        gpr_support.INTEGRATE,
        "verify-tier",
        "--base",
        BASE,
        "--format",
        "json",
    )
    assert proc.returncode == 0, _output(proc)
    report: dict[str, Any] = json.loads(proc.stdout)
    return report


def test_gpr_hp_06_readiness_shows_the_stored_result_of_the_base(
    tmp_path: Path,
) -> None:
    """[GPR-HP-06] [Tier C - Integration] readiness shows the stored result of the base"""
    repo = _design(tmp_path, owner="task_02")
    states: list[tuple[tuple[str, ...] | None, str]] = [
        (None, UNKNOWN_NOTE),
        ((), "R11 NOTE BASE_GATE: PASS"),
        (("python:test",), "R11 NOTE BASE_GATE: RED python:test (owner task_02)"),
    ]

    for red, note in states:
        if red is not None:
            gpr_support.put_state(repo, red=red)

        result, lines = _readiness_lines(repo)

        assert result.returncode == 0, _output(result)
        assert [ln for ln in lines if ln.startswith("R11 ")] == ["R11 PASS", note]
        assert lines.index("R10 PASS") < lines.index("R11 PASS") < lines.index(note)
        assert lines[-1].endswith("— PASS"), lines[-1]
        if red is None:
            assert gpr_support.stored(repo) == []


def test_gpr_ec_06_readiness_refuses_a_red_check_without_a_real_owner(
    tmp_path: Path,
) -> None:
    """[GPR-EC-06] [Tier C - Integration] readiness refuses a red check without a real owner"""
    no_owner = "R11 FAIL python:test is red on the base and has no owner"
    missing = "R11 FAIL python:test: owner task_09 is not a task of this epic"
    cases = [
        ("no_owner", None, ("python:test",), no_owner),
        ("missing_task", "task_09", ("python:test",), missing),
        ("stored_pass", "task_09", (), missing),
    ]

    for name, owner, red, expected in cases:
        root = tmp_path / name
        root.mkdir()
        repo = _design(root, owner=owner)
        gpr_support.put_state(repo, red=red)

        result, lines = _readiness_lines(repo)

        assert result.returncode == 1, f"{name}: {_output(result)}"
        assert expected in lines, f"{name}: {_output(result)}"
        assert "R11 PASS" not in lines, name
        assert lines[-1].endswith("— FAIL"), lines[-1]


def test_gpr_st_06_a_landing_stores_the_result_for_the_next_epic(
    tmp_path: Path,
) -> None:
    """[GPR-ST-06] [Tier C - Integration] a landing stores the result for the next epic"""
    repo = _certified(tmp_path)

    report = _landed(_land(tmp_path, repo), repo)
    shown = _show(tmp_path, repo)

    assert report["base_gate"] == "base-gate: stored"
    assert shown.returncode == 0, _output(shown)
    assert shown.stdout.splitlines()[0] == "BASE_GATE: PASS"
    data = _stored(repo)
    assert data["source"] == "land"
    assert data["base_sha"] == support.git(repo, "rev-parse", BASE)
    assert data["base_sha"] == report["merge_commit"]


def test_gpr_st_10_a_landing_neither_waits_for_a_base_run_nor_replaces_a_newer_result(
    tmp_path: Path,
) -> None:
    """[GPR-ST-10] [Tier C - Integration] a landing neither waits for a base run nor replaces a newer result"""
    counter, flag, command = gpr_support.waiting_check(tmp_path)
    flag.write_text("go", encoding="utf-8")
    repo = _certified(tmp_path, {"test": command})
    flag.unlink()
    runs_before = len(counter.read_text(encoding="utf-8").splitlines())
    linked = tmp_path / "linked"
    support.git(repo, "worktree", "add", "-q", "--detach", str(linked), "epic/demo")
    base_run = gpr_support.start(
        tmp_path, linked, gpr_support.BASE_GATE, "run", "--base", "epic/demo"
    )
    try:
        gpr_support.until(
            lambda: (
                counter.exists()
                and len(counter.read_text(encoding="utf-8").splitlines()) > runs_before
            ),
            180,
        )
        landing = _land(tmp_path, repo)
        waiting_during_landing = not flag.exists()
        flag.write_text("go", encoding="utf-8")
        base_out, _ = base_run.communicate(timeout=120)
    finally:
        flag.write_text("go", encoding="utf-8")
        if base_run.poll() is None:
            base_run.kill()
            base_run.communicate()
    late = gpr_support.run(
        tmp_path, repo, gpr_support.BASE_GATE, "store", "--base", BASE
    )

    report = _landed(landing, repo)
    assert waiting_during_landing
    assert report["base_gate"] == IN_PROGRESS
    assert base_run.returncode == 0, base_out
    assert _stored(repo)["source"] == "run"
    assert late.returncode == 0, _output(late)
    assert late.stdout == "base-gate: a newer result is stored\n"
    assert _stored(repo)["source"] == "run"


def test_gpr_ar_06_verify_tier_reports_how_far_the_base_has_moved_and_keeps_the_tier(
    tmp_path: Path,
) -> None:
    """[GPR-AR-06] [Tier C - Integration] verify-tier reports how far the base has moved and keeps the tier"""
    repo = gpr_support.epic_repo(tmp_path)

    level = _verify_tier(tmp_path, repo)
    support.git(repo, "checkout", "-q", BASE)
    support.commit(repo, "[DEMO] Move the base", {"notes.txt": "newer\n"})
    support.git(repo, "checkout", "-q", "epic/demo")
    moved = _verify_tier(tmp_path, repo)

    assert level["base_behind"] == 0
    assert level["warnings"] == []
    assert moved["base_behind"] == 1
    assert moved["warnings"] == [BEHIND.format(n=1)]
    assert moved["tier"] == level["tier"]


def test_gpr_fr_06_a_landing_stays_valid_when_its_result_cannot_be_stored(
    tmp_path: Path,
) -> None:
    """[GPR-FR-06] [Tier C - Integration] a landing stays valid when its result cannot be stored"""
    unmarked = tmp_path / "unmarked"
    unmarked.mkdir()
    repo = _certified(unmarked, mark=False)

    first = _landed(_land(unmarked, repo), repo)

    assert first["base_gate"] == "base-gate: no complete receipt"

    blocked = tmp_path / "blocked"
    blocked.mkdir()
    repo = _certified(blocked)
    folder = gpr_support.store_dir(repo)
    folder.parent.mkdir(parents=True, exist_ok=True)
    folder.write_text("a plain file", encoding="utf-8")

    second = _landed(_land(blocked, repo), repo)

    assert second["base_gate"].startswith("warning: not stored: ")
    assert folder.is_file()
