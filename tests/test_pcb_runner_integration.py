"""Tier C integration tests for the runner's back-pressure gate, Gate 4 ledger sync, and Gate 5 load-bearing lines.

Covers BDD scenarios:
- PCB-HP-10: The runner's Gate 5 report names the load-bearing paths
- PCB-HP-14: The unified Gate 5 report names the load-bearing paths of each epic
- PCB-ST-05: The runner checks the queue once per epic
- PCB-ST-06: A stop halts the runner before Stage 3
- PCB-ST-07: A runner state written before this epic loads with the check pending
- PCB-ST-10: An expired Full Auto window halts before the queue is checked
- PCB-FR-08: A failing evaluation stops the runner
- PCB-FR-10: An error stop reaches the halt with its reason and without the release advice
- PCB-FR-11: The runner records a gate in a repository that has no scripts directory of its own
- PCB-FR-12: A Gate 4 that cannot be recorded halts the runner
"""

from __future__ import annotations

import fcntl
import importlib
import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

import dtrp_support as ds
import pytest
import vint_support

LOAD_BEARING_HEADER = (
    "This epic changed load-bearing paths; read these diffs line by line:"
)
UNKNOWN_RECEIPT_LINE = "Load-bearing paths: unknown (no current audit receipt)"
UNIFIED_HEADING = "## Red-Team Review Positions and Least-Confident Decisions"


@pytest.fixture(autouse=True)
def isolated_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("D3NEXUS_CACHE_ROOT", str(tmp_path / "cache"))
    for name in vint_support.AMBIENT_GIT:
        monkeypatch.delenv(name, raising=False)
    for name, value in vint_support.GIT_ENV.items():
        monkeypatch.setenv(name, value)


def _eval_stub(
    *,
    status: str,
    awaiting: tuple[str, ...] = ("alpha", "beta", "gamma"),
    limit: int = 3,
    tier: str = "client-production",
    released: bool = False,
    error: str = "",
) -> SimpleNamespace:
    def _line() -> str:
        if error:
            return (
                "BACK_PRESSURE: status=stop awaiting=? limit=? tier=? "
                "epics=? release=none"
            )
        epics = ",".join(awaiting) if awaiting else "none"
        rel = "recorded" if released else "none"
        return (
            f"BACK_PRESSURE: status={status} awaiting={len(awaiting)} "
            f"limit={limit} tier={tier} epics={epics} release={rel}"
        )

    return SimpleNamespace(
        status=status,
        awaiting=awaiting,
        limit=limit,
        tier=tier,
        released=released,
        error=error,
        line=_line,
    )


def _make_runner(repo: Path) -> tuple[Any, Any]:
    module = ds.lifecycle_runner_module()
    runner = module.LifecycleRunner(
        root=repo,
        epic_slug=ds.EPIC,
        config=module.RunnerConfig(base_branch="main"),
    )
    return module, runner


def _make_impl_repo(tmp_path: Path) -> Path:
    return ds.make_design_repo(tmp_path, base_files={".gitignore": ds.RUNNER_IGNORE})


def _state_data(repo: Path) -> dict[str, Any]:
    path = repo / ds.STATE_PATH / f"{ds.EPIC}.pipeline.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _summary(repo: Path, norm_slug: str = ds.EPIC) -> dict[str, Any]:
    return {
        "norm_slug": norm_slug,
        "epic_dir": ds.EPIC,
        "base_ref": "main",
        "candidate_sha": "abc1234",
        "findings": [],
        "worktree": str(repo),
    }


def _write_receipt_with_load_bearing(
    repo: Path,
    *,
    human_read: bool,
    reasons: list[str],
    load_bearing: list[str],
    head_sha: str | None = None,
) -> Path:
    path = ds.write_audit_receipt(repo, human_read=human_read, reasons=reasons)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["load_bearing"] = load_bearing
    if head_sha is not None:
        data["head_sha"] = head_sha
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _install_passing_stage3_stubs(module: Any, runner: Any) -> list[str]:
    calls: list[str] = []

    def fake_impl() -> bool:
        calls.append("step_implementation")
        runner.state.active_stage = module.StageName.CROSS_MODEL_REVIEW.value
        return True

    def fake_cross_model() -> bool:
        runner.state.active_stage = module.StageName.AWAITING_FINISH.value
        return True

    runner.step_implementation = fake_impl
    runner.step_cross_model_review = fake_cross_model
    runner.render_final_executive_report = lambda: "# Executive Review Report"
    return calls


def test_pcb_hp_10_the_runners_gate_5_report_names_the_load_bearing_paths(
    tmp_path: Path,
) -> None:
    """[PCB-HP-10] [Tier C - Integration] The runner's Gate 5 report names the load-bearing paths."""
    repo = _make_impl_repo(tmp_path)
    ds.commit_critic_record(repo)
    _, runner = _make_runner(repo)
    audit_head = vint_support.git(repo, "rev-parse", "HEAD")

    _write_receipt_with_load_bearing(
        repo,
        human_read=True,
        reasons=["load-bearing-path"],
        load_bearing=["src/pay/ledger.py", "scripts/verify.sh"],
        head_sha=audit_head,
    )

    report = runner.render_final_executive_report()
    lines = report.splitlines()
    flag = "HUMAN_READ_REQUIRED: yes reasons=load-bearing-path"
    assert flag in lines
    flag_idx = lines.index(flag)
    after_flag = [line for line in lines[flag_idx + 1 :] if line.strip()]
    assert after_flag[:3] == [
        LOAD_BEARING_HEADER,
        "- scripts/verify.sh",
        "- src/pay/ledger.py",
    ]
    assert not any(
        line.startswith("Load-bearing paths: commits after the audit at ")
        for line in lines
    )

    # A docs-only commit leaves code_tree_sha unchanged while advancing HEAD.
    (repo / "docs").mkdir(exist_ok=True)
    (repo / "docs" / "extra.md").write_text("# Extra\n", encoding="utf-8")
    vint_support.git(repo, "add", "docs/extra.md")
    vint_support.git(repo, "commit", "-q", "-m", "Add docs note")

    drifted_report = runner.render_final_executive_report()
    expected_drift = f"Load-bearing paths: commits after the audit at {audit_head[:8]} are not listed"
    assert expected_drift in drifted_report.splitlines()

    # Empty load_bearing omits the header while still noting commits after the audit.
    _write_receipt_with_load_bearing(
        repo,
        human_read=False,
        reasons=[],
        load_bearing=[],
        head_sha=audit_head,
    )
    empty_report = runner.render_final_executive_report()
    assert LOAD_BEARING_HEADER not in empty_report
    assert expected_drift in empty_report.splitlines()


@pytest.mark.parametrize(
    ("mode", "expected_lines", "forbidden_substrings"),
    [
        (
            "paths",
            [LOAD_BEARING_HEADER, "- scripts/verify.sh", "- src/pay/ledger.py"],
            [UNKNOWN_RECEIPT_LINE],
        ),
        (
            "empty",
            [],
            ["This epic changed load-bearing paths", UNKNOWN_RECEIPT_LINE],
        ),
        (
            "missing",
            [UNKNOWN_RECEIPT_LINE],
            ["This epic changed load-bearing paths"],
        ),
    ],
    ids=["with-paths", "empty-list", "missing-receipt"],
)
def test_pcb_hp_14_the_unified_gate_5_report_names_the_load_bearing_paths_of_each_epic(
    tmp_path: Path,
    mode: str,
    expected_lines: list[str],
    forbidden_substrings: list[str],
) -> None:
    """[PCB-HP-14] [Tier C - Integration] The unified Gate 5 report names the load-bearing paths of each epic."""
    repo = _make_impl_repo(tmp_path)
    ds.commit_critic_record(repo)
    module = ds.lifecycle_runner_module()
    primary = tmp_path / "primary"
    primary.mkdir()

    if mode == "paths":
        _write_receipt_with_load_bearing(
            repo,
            human_read=True,
            reasons=["load-bearing-path"],
            load_bearing=["src/pay/ledger.py", "scripts/verify.sh"],
        )
    elif mode == "empty":
        _write_receipt_with_load_bearing(
            repo,
            human_read=False,
            reasons=[],
            load_bearing=[],
        )

    unified = module.render_unified_gate5_report(
        primary, [_summary(repo)], base_branch="main"
    )
    section = unified.split(UNIFIED_HEADING)[1]
    section_lines = section.splitlines()

    if expected_lines:
        start = section_lines.index(expected_lines[0])
        assert section_lines[start : start + len(expected_lines)] == expected_lines
    for text in forbidden_substrings:
        assert text not in section

    if mode == "paths":
        audit_head = vint_support.git(repo, "rev-parse", "HEAD")
        _write_receipt_with_load_bearing(
            repo,
            human_read=True,
            reasons=["load-bearing-path"],
            load_bearing=["scripts/verify.sh"],
            head_sha=audit_head,
        )
        (repo / "docs").mkdir(exist_ok=True)
        (repo / "docs" / "note.md").write_text("# Note\n", encoding="utf-8")
        vint_support.git(repo, "add", "docs/note.md")
        vint_support.git(repo, "commit", "-q", "-m", "Add docs note")
        drifted_unified = module.render_unified_gate5_report(
            primary, [_summary(repo)], base_branch="main"
        )
        expected_drift = f"Load-bearing paths: commits after the audit at {audit_head[:8]} are not listed"
        assert expected_drift in drifted_unified.split(UNIFIED_HEADING)[1].splitlines()


@pytest.mark.parametrize("status", ["ok", "warn"], ids=["ok", "warn"])
def test_pcb_st_05_the_runner_checks_the_queue_once_per_epic(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    status: str,
) -> None:
    """[PCB-ST-05] [Tier C - Integration] The runner checks the queue once per epic."""
    repo = _make_impl_repo(tmp_path)
    module, runner = _make_runner(repo)
    runner.state.active_stage = module.StageName.IMPLEMENTATION.value
    runner.state.back_pressure_checked = False
    runner.save_state()

    eval_calls: list[tuple[Path, str]] = []

    def fake_eval(primary_root: Path, epic: str) -> SimpleNamespace:
        eval_calls.append((primary_root, epic))
        return _eval_stub(
            status=status,
            awaiting=("alpha", "beta")
            if status == "ok"
            else ("alpha", "beta", "gamma"),
            tier="oss",
        )

    runner.back_pressure_eval = fake_eval
    impl_calls = _install_passing_stage3_stubs(module, runner)

    rc = runner.run()
    out_lines = [
        line
        for line in capsys.readouterr().out.splitlines()
        if line.startswith(f"BACK_PRESSURE: status={status}")
    ]

    assert rc == 0
    assert len(out_lines) == 1
    assert impl_calls == ["step_implementation"]
    assert len(eval_calls) == 1
    assert _state_data(repo)["back_pressure_checked"] is True

    # Reloading state and re-entering implementation skips a second evaluation.
    _, runner_again = _make_runner(repo)
    assert runner_again.state.back_pressure_checked is True
    runner_again.state.active_stage = module.StageName.IMPLEMENTATION.value
    runner_again.back_pressure_eval = fake_eval
    impl_calls_again = _install_passing_stage3_stubs(module, runner_again)

    rc_again = runner_again.run()
    assert rc_again == 0
    assert len(eval_calls) == 1
    assert impl_calls_again == ["step_implementation"]


def test_pcb_st_06_a_stop_halts_the_runner_before_stage_3(tmp_path: Path) -> None:
    """[PCB-ST-06] [Tier C - Integration] A stop halts the runner before Stage 3."""
    repo = _make_impl_repo(tmp_path)
    module, runner = _make_runner(repo)
    runner.state.active_stage = module.StageName.IMPLEMENTATION.value
    runner.state.back_pressure_checked = False
    runner.save_state()

    impl_calls: list[str] = []

    def fake_impl() -> bool:
        impl_calls.append("step_implementation")
        runner.state.active_stage = module.StageName.CROSS_MODEL_REVIEW.value
        return True

    runner.back_pressure_eval = lambda root, epic: _eval_stub(status="stop")
    runner.step_implementation = fake_impl

    rc1 = runner.run()
    saved1 = _state_data(repo)
    decision1 = ds.pending_decision(repo)

    assert rc1 == 1
    assert impl_calls == []
    assert runner.state.halt_reason == "BACK_PRESSURE_STOP"
    assert saved1["active_stage"] == module.StageName.IMPLEMENTATION.value
    assert saved1["back_pressure_checked"] is False
    assert decision1 is not None
    assert decision1["kind"] == "blocker"
    assert "--release" in decision1["reason"]

    # Re-running with `warn` and no recorded release halts again without starting Stage 3.
    _, runner2 = _make_runner(repo)
    runner2.back_pressure_eval = lambda root, epic: _eval_stub(
        status="warn", tier="oss", released=False
    )
    runner2.step_implementation = fake_impl

    rc2 = runner2.run()
    saved2 = _state_data(repo)

    assert rc2 == 1
    assert impl_calls == []
    assert saved2["active_stage"] == module.StageName.IMPLEMENTATION.value
    assert saved2["back_pressure_checked"] is False
    assert saved2["halt_reason"] == "BACK_PRESSURE_STOP"

    # Re-running with `warn` and a recorded release clears the halt and pending decision.
    _, runner3 = _make_runner(repo)
    runner3.back_pressure_eval = lambda root, epic: _eval_stub(
        status="warn", tier="oss", released=True
    )
    impl_calls3 = _install_passing_stage3_stubs(module, runner3)

    rc3 = runner3.run()
    saved3 = _state_data(repo)

    assert rc3 == 0
    assert impl_calls3 == ["step_implementation"]
    assert saved3["halt_reason"] is None
    assert saved3["last_error"] is None
    assert saved3["back_pressure_checked"] is True
    assert ds.pending_decision(repo) is None


def test_pcb_st_07_a_runner_state_written_before_this_epic_loads_with_the_check_pending(
    tmp_path: Path,
) -> None:
    """[PCB-ST-07] [Tier C - Integration] A runner state written before this epic loads with the check pending."""
    repo = _make_impl_repo(tmp_path)
    state_dir = repo / ds.STATE_PATH
    state_dir.mkdir(parents=True, exist_ok=True)
    legacy_state = {
        "epic_slug": ds.EPIC,
        "active_stage": "implementation",
        "principal_round": 1,
        "cross_model_round": 0,
        "task_order": ["task_01_alpha"],
        "completed_tasks": [],
    }
    (state_dir / f"{ds.EPIC}.pipeline.json").write_text(
        json.dumps(legacy_state), encoding="utf-8"
    )

    _, runner = _make_runner(repo)
    assert runner.state.active_stage == "implementation"
    assert runner.state.back_pressure_checked is False


def test_pcb_st_10_an_expired_full_auto_window_halts_before_the_queue_is_checked(
    tmp_path: Path,
) -> None:
    """[PCB-ST-10] [Tier C - Integration] An expired Full Auto window halts before the queue is checked."""
    repo = _make_impl_repo(tmp_path)
    module, runner = _make_runner(repo)
    runner.state.active_stage = module.StageName.IMPLEMENTATION.value
    runner.state.back_pressure_checked = False
    runner.save_state()

    eval_calls: list[tuple[Path, str]] = []

    def fail_if_called(primary_root: Path, epic: str) -> SimpleNamespace:
        eval_calls.append((primary_root, epic))
        return _eval_stub(status="ok")

    runner.back_pressure_eval = fail_if_called

    with mock.patch.object(runner, "_check_full_auto_ttl_or_halt", return_value=True):
        rc = runner.run()

    assert rc == 1
    assert eval_calls == []
    assert _state_data(repo)["back_pressure_checked"] is False


def test_pcb_fr_08_a_failing_evaluation_stops_the_runner(tmp_path: Path) -> None:
    """[PCB-FR-08] [Tier C - Integration] A failing evaluation stops the runner."""
    repo = _make_impl_repo(tmp_path)
    module, runner = _make_runner(repo)
    runner.state.active_stage = module.StageName.IMPLEMENTATION.value
    runner.state.back_pressure_checked = False
    runner.save_state()

    impl_calls: list[str] = []

    def fake_impl() -> bool:
        impl_calls.append("step_implementation")
        return True

    def broken_eval(primary_root: Path, epic: str) -> SimpleNamespace:
        raise OSError("ledger mount unavailable")

    runner.back_pressure_eval = broken_eval
    runner.step_implementation = fake_impl

    rc = runner.run()
    saved = _state_data(repo)
    decision = ds.pending_decision(repo)

    assert rc == 1
    assert impl_calls == []
    assert runner.state.halt_reason == "BACK_PRESSURE_STOP"
    assert saved["active_stage"] == module.StageName.IMPLEMENTATION.value
    assert saved["back_pressure_checked"] is False
    assert decision is not None
    assert decision["kind"] == "blocker"
    assert "ledger mount unavailable" in decision["reason"]
    assert "--release" not in decision["reason"]


def test_pcb_fr_10_an_error_stop_reaches_the_halt_with_its_reason_and_without_the_release_advice(
    tmp_path: Path,
) -> None:
    """[PCB-FR-10] [Tier C - Integration] An error stop reaches the halt with its reason and without the release advice."""
    repo = _make_impl_repo(tmp_path)
    module, runner = _make_runner(repo)
    runner.state.active_stage = module.StageName.IMPLEMENTATION.value
    runner.state.back_pressure_checked = False
    runner.save_state()

    impl_calls: list[str] = []

    def fake_impl() -> bool:
        impl_calls.append("called")
        return True

    runner.step_implementation = fake_impl
    runner.back_pressure_eval = lambda root, epic: _eval_stub(
        status="stop", error="charter is not valid JSON"
    )

    rc = runner.run()
    decision = ds.pending_decision(repo)

    assert rc == 1
    assert impl_calls == []
    assert runner.state.halt_reason == "BACK_PRESSURE_STOP"
    assert decision is not None
    assert decision["kind"] == "blocker"
    assert "charter is not valid JSON" in decision["reason"]
    assert "--release" not in decision["reason"]


def test_pcb_fr_11_the_runner_records_a_gate_in_a_repository_that_has_no_scripts_directory_of_its_own(
    tmp_path: Path,
) -> None:
    """[PCB-FR-11] [Tier C - Integration] The runner records a gate in a repository that has no scripts directory of its own."""
    ledger_md = (
        "# Gate Approval Ledger\n\n"
        "| Timestamp | Epic | Gate | Commit | Approved | Deviations | By |\n"
        "|---|---|---|---|---|---|---|\n"
        "| 2026-12-14T10:00:00Z | alpha | 4 | abc1234 | Gate 4 passed |  | developer |\n"
    )
    repo = ds.make_design_repo(
        tmp_path,
        base_files={
            ".gitignore": ds.RUNNER_IGNORE,
            ".devtool/GATE_LEDGER.md": ledger_md,
        },
    )
    assert not (repo / "scripts" / "resume_context.py").exists()
    assert not (repo / ".devtool" / "state" / "gate_ledger.jsonl").exists()
    assert vint_support.git(repo, "status", "--porcelain") == ""

    _, runner = _make_runner(repo)
    assert runner.sync_gate_ledger(4, "Gate 4 passed") is True

    jsonl_path = repo / ".devtool" / "state" / "gate_ledger.jsonl"
    assert jsonl_path.is_file()
    entries = [
        json.loads(line)
        for line in jsonl_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(entries) == 2
    assert entries[0]["epic"] == "alpha"
    assert int(entries[0]["gate"]) == 4
    assert entries[1]["epic"] == ds.EPIC
    assert entries[1]["gate"] == 4
    assert entries[1]["approved"] == "Gate 4 passed"
    assert entries[1]["deviations"] == ""
    assert entries[1]["by"] == "lifecycle_runner"
    assert entries[1]["commit"] == vint_support.git(
        repo, "rev-parse", "--short", "HEAD"
    )
    assert not (repo / ".devtool" / ".memory.lock").exists()
    assert (repo / ".devtool" / "GATE_LEDGER.md").read_text(
        encoding="utf-8"
    ) == ledger_md
    assert vint_support.git(repo, "status", "--porcelain") == ""

    with mock.patch.object(Path, "open", side_effect=OSError("disk full")):
        assert runner.sync_gate_ledger(4, "Gate 4 passed") is False


@pytest.mark.parametrize("path_kind", ["verification", "fast_path"])
def test_pcb_fr_12_a_gate_4_that_cannot_be_recorded_halts_the_runner(
    tmp_path: Path, path_kind: str
) -> None:
    """[PCB-FR-12] [Tier C - Integration] A Gate 4 that cannot be recorded halts the runner."""
    fx = ds.make_critic_runner(tmp_path)
    ds.commit_critic_record(fx.repo)
    head_sha = vint_support.git(fx.repo, "rev-parse", "HEAD")

    with fx, mock.patch.object(fx.runner, "sync_gate_ledger", return_value=False):
        if path_kind == "verification":
            passed, detail = fx.runner.run_gate4(profile="epic")
            assert passed is False
            assert detail == "GATE_LEDGER_SYNC_FAILED"
        else:
            with mock.patch.object(
                fx.runner,
                "_try_fast_path_gate4_rebind",
                return_value=(True, head_sha),
            ):
                ok = fx.runner._complete_post_review_gate4()
            assert ok is False

    assert fx.runner.state.halt_reason == "GATE_LEDGER_SYNC_FAILED"
    decision = ds.pending_decision(fx.repo)
    assert decision is not None
    assert decision["kind"] == "blocker"


def _load_kit_script(name: str) -> Any:
    scripts_dir = str(ds.KIT_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    return importlib.import_module(name)


def test_sync_gate_ledger_fallback_merges_markdown_entries_when_jsonl_has_more_rows(
    tmp_path: Path,
) -> None:
    """[Tier C - Integration] Fallback gate ledger sync merges Markdown-only rows even when JSONL already has more rows."""
    back_pressure = _load_kit_script("back_pressure")
    resume_context = _load_kit_script("resume_context")

    ledger_md = (
        "# Gate Approval Ledger (Permanent)\n\n"
        "| Timestamp | Epic | Gate | Commit | Approved Scope | Deviations | By |\n"
        "|---|---|---|---|---|---|---|\n"
        "| 2026-12-14T10:00:00Z | alpha | 4 | abc1234 | Gate 4 passed |  | developer |\n"
    )
    base_files: dict[str, str] = {
        ".gitignore": ds.RUNNER_IGNORE,
        ".devtool/GATE_LEDGER.md": ledger_md,
    }
    for slug in ("alpha", "beta", "gamma"):
        base_files[f".devtool/epic/{slug}/{slug}.md"] = (
            f"# {slug} High-Level Design\n\n## Meta Data\n\n"
            f"- **Epic name**: `{slug}`\n- **Status**: Packaged\n"
        )

    repo = ds.make_design_repo(tmp_path, base_files=base_files)
    assert not (repo / "scripts" / "resume_context.py").exists()

    state_dir = repo / ".devtool" / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = state_dir / "gate_ledger.jsonl"
    jsonl_rows = [
        {
            "timestamp": "2026-12-15T10:00:01Z",
            "epic": "beta",
            "gate": 4,
            "commit": "def5678",
            "approved": "Gate 4 passed",
            "deviations": "",
            "by": "developer",
        },
        {
            "timestamp": "2026-12-15T10:00:02Z",
            "epic": "gamma",
            "gate": 4,
            "commit": "9876543",
            "approved": "Gate 4 passed",
            "deviations": "",
            "by": "developer",
        },
    ]
    initial_jsonl = "".join(json.dumps(row) + "\n" for row in jsonl_rows)
    jsonl_path.write_text(initial_jsonl, encoding="utf-8")

    assert back_pressure.awaiting_epics(repo, ds.EPIC) == ["alpha", "beta", "gamma"]

    _, runner = _make_runner(repo)
    assert runner.sync_gate_ledger(4, "Gate 4 passed") is True
    assert vint_support.git(repo, "status", "--porcelain") == ""

    raw_synced_jsonl = jsonl_path.read_text(encoding="utf-8")
    assert raw_synced_jsonl.startswith(initial_jsonl)
    synced_entries = [
        json.loads(line) for line in raw_synced_jsonl.splitlines() if line.strip()
    ]
    assert [entry["epic"] for entry in synced_entries] == [
        "beta",
        "gamma",
        "alpha",
        ds.EPIC,
    ]

    resume_context.render_gate_ledger_markdown(repo / ".devtool")
    rendered_md_entries = resume_context.parse_gate_ledger_markdown(
        repo / ".devtool" / "GATE_LEDGER.md"
    )
    assert [entry["epic"] for entry in rendered_md_entries] == [
        "alpha",
        "beta",
        "gamma",
        ds.EPIC,
    ]
    assert back_pressure.awaiting_epics(repo, ds.EPIC) == ["alpha", "beta", "gamma"]


def test_concurrent_hydration_and_fallback_gate4_append_serialize_without_losing_rows(
    tmp_path: Path,
) -> None:
    """[Tier C - Integration] Concurrent hydration and fallback gate ledger appends serialize without losing rows."""
    back_pressure = _load_kit_script("back_pressure")
    resume_context = _load_kit_script("resume_context")

    ledger_md = (
        "# Gate Approval Ledger (Permanent)\n\n"
        "| Timestamp | Epic | Gate | Commit | Approved Scope | Deviations | By |\n"
        "|---|---|---|---|---|---|---|\n"
        "| 2026-12-14T10:00:00Z | alpha | 4 | abc1234 | Gate 4 passed |  | developer |\n"
    )
    base_files: dict[str, str] = {
        ".gitignore": ds.RUNNER_IGNORE,
        ".devtool/GATE_LEDGER.md": ledger_md,
    }
    for slug in ("alpha", "beta", "gamma"):
        base_files[f".devtool/epic/{slug}/{slug}.md"] = (
            f"# {slug} High-Level Design\n\n## Meta Data\n\n"
            f"- **Epic name**: `{slug}`\n- **Status**: Packaged\n"
        )

    repo = ds.make_design_repo(tmp_path, base_files=base_files)
    assert not (repo / "scripts" / "resume_context.py").exists()

    devtool_dir = repo / ".devtool"
    state_dir = devtool_dir / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = state_dir / "gate_ledger.jsonl"
    beta_row = {
        "timestamp": "2026-12-15T10:00:01Z",
        "epic": "beta",
        "gate": 4,
        "commit": "def5678",
        "approved": "Gate 4 passed",
        "deviations": "",
        "by": "developer",
    }
    beta_jsonl = json.dumps(beta_row) + "\n"
    jsonl_path.write_text(beta_jsonl, encoding="utf-8")

    module, demo_runner = _make_runner(repo)
    gamma_runner = module.LifecycleRunner(
        root=repo,
        epic_slug="gamma",
        config=module.RunnerConfig(base_branch="main"),
    )

    # Sub-check A: Shared lock mutual exclusion + OS fcntl.flock proof
    started_evt = threading.Event()
    done_evt = threading.Event()
    gamma_results: list[bool] = []
    gamma_errors: list[BaseException] = []

    def _run_gamma_sync() -> None:
        started_evt.set()
        try:
            gamma_results.append(gamma_runner.sync_gate_ledger(4, "Gate 4 passed"))
        except BaseException as exc:  # pragma: no cover - defensive capture
            gamma_errors.append(exc)
        finally:
            done_evt.set()

    t_gamma = threading.Thread(target=_run_gamma_sync)
    with resume_context.gate_ledger_lock(devtool_dir):
        with (
            jsonl_path.open("r+", encoding="utf-8") as probe_f,
            pytest.raises(BlockingIOError),
        ):
            fcntl.flock(probe_f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        t_gamma.start()
        assert started_evt.wait(timeout=5.0)
        assert not done_evt.wait(timeout=0.05)

    t_gamma.join(timeout=5.0)
    assert not t_gamma.is_alive()
    assert gamma_errors == []
    assert gamma_results == [True]

    # Sub-check B: Mid-hydration interleaving race proof
    jsonl_path.write_text(beta_jsonl, encoding="utf-8")
    orig_parse_md = resume_context.parse_gate_ledger_markdown
    md_read_evt = threading.Event()
    resume_hydrate_evt = threading.Event()
    hydrate_parse_calls = 0
    hydrate_errors: list[BaseException] = []
    t_hydrate: threading.Thread | None = None

    def _wrapped_parse_md(md_path: Path) -> list[dict[str, object]]:
        nonlocal hydrate_parse_calls
        rows: list[dict[str, object]] = orig_parse_md(md_path)
        if t_hydrate is not None and threading.current_thread() is t_hydrate:
            hydrate_parse_calls += 1
            if hydrate_parse_calls == 1:
                md_read_evt.set()
                if not resume_hydrate_evt.wait(timeout=5.0):
                    raise TimeoutError("Timed out waiting to resume hydration thread")
        return rows

    def _run_hydration() -> None:
        try:
            resume_context.hydrate_gate_ledger_jsonl_if_needed(devtool_dir)
        except BaseException as exc:  # pragma: no cover - defensive capture
            hydrate_errors.append(exc)

    t_hydrate = threading.Thread(target=_run_hydration)
    with mock.patch.object(
        resume_context,
        "parse_gate_ledger_markdown",
        side_effect=_wrapped_parse_md,
    ):
        try:
            t_hydrate.start()
            assert md_read_evt.wait(timeout=5.0)
            assert gamma_runner.sync_gate_ledger(4, "Gate 4 passed") is True
            assert back_pressure.awaiting_epics(repo, ds.EPIC) == [
                "alpha",
                "beta",
                "gamma",
            ]
            resume_hydrate_evt.set()
            assert demo_runner.sync_gate_ledger(4, "Gate 4 passed") is True
        finally:
            resume_hydrate_evt.set()
            t_hydrate.join(timeout=5.0)

    assert not t_hydrate.is_alive()
    assert hydrate_errors == []

    # Sub-check C: Invariants across JSONL, Markdown, git tree, and back-pressure queue
    assert [p.name for p in state_dir.iterdir()] == ["gate_ledger.jsonl"]
    assert not (devtool_dir / ".memory.lock").exists()
    assert vint_support.git(repo, "status", "--porcelain") == ""

    final_jsonl = [
        json.loads(line)
        for line in jsonl_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(final_jsonl) == 4
    assert {entry["epic"] for entry in final_jsonl} == {
        "alpha",
        "beta",
        "gamma",
        ds.EPIC,
    }

    resume_context.render_gate_ledger_markdown(devtool_dir)
    rendered_md_entries = resume_context.parse_gate_ledger_markdown(
        devtool_dir / "GATE_LEDGER.md"
    )
    assert [entry["epic"] for entry in rendered_md_entries] == [
        "alpha",
        "beta",
        "gamma",
        ds.EPIC,
    ]
    assert back_pressure.awaiting_epics(repo, ds.EPIC) == ["alpha", "beta", "gamma"]
