"""Tier C tests of the runner's critic step, the Pre-Review flag and the critic block of both Gate 5 reports.

Covers BDD scenarios:
- DTRP-HP-10: Both Gate 5 reports show the critic block and the LCD titles
- DTRP-ST-08: The runner runs the critic before Gate 4 only when the record is not current
- DTRP-ST-09: A production fix inside the Gate 4 retry loop refreshes the critic before the next attempt
- DTRP-FR-09: The runner reaches Gate 4 when the critic produces no record
- DTRP-FR-10: The runner stops when the critic run reports a dirty or modified tree

Every repository, home directory and state directory lives in `tmp_path`. The runner runs on the
design fixture repository with its `subprocess.run` recorded and the critic subprocess, the
Gate 4 verifier and the fixer replaced by stubs, so the order of the commands is what the tests read.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from unittest import mock

import pytest
import vint_support

import dtrp_support as ds

RESUME_SCRIPT = vint_support.KIT_ROOT / "scripts" / "resume_context.py"
UNIFIED_HEADING = "## Critic Positions and Least-Confident Decisions"
POSITION_LINE = "position=concerns provider=codex family=openai"
OBJECTION_LINE = f"Strongest objection: {ds.CRITIC_OBJECTION}"
LCD_LINES = [f"- LCD-{n}: {title}" for n, title in enumerate(ds.LCD_TITLES, start=1)]
MISSING_SENTENCE = "No critic covers this code tree; read the diff as the critic would."
CONCERNS_FLAG = "HUMAN_READ_REQUIRED: yes reasons=critic-concerns"
MISSING_FLAG = "HUMAN_READ_REQUIRED: yes reasons=critic-missing"
CLEAN_FLAG = "HUMAN_READ_REQUIRED: no reasons=none"
GATE4_COMMANDS = (ds.FAST_PATH_REBIND, ds.VERIFIER_DISPATCH)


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


def head(repo: Path) -> str:
    return vint_support.git(repo, "rev-parse", "HEAD")


def gate4_commands(commands: list[str]) -> list[int]:
    """Indexes of the recorded commands that belong to Gate 4."""
    return [i for i, line in enumerate(commands) if line in GATE4_COMMANDS]


def line_after_title(report: str) -> str:
    return next(line for line in report.splitlines()[1:] if line.strip())


def summary(norm_slug: str = ds.EPIC, **extra: Any) -> dict[str, Any]:
    return {
        "norm_slug": norm_slug,
        "epic_dir": ds.EPIC,
        "base_ref": "main",
        "candidate_sha": "abc1234",
        "findings": [],
        **extra,
    }


def test_dtrp_hp_10_both_gate_5_reports_show_the_critic_block_and_the_lcd_titles(
    tmp_path: Path,
) -> None:
    """[DTRP-HP-10] [Tier C - Integration] Both Gate 5 reports show the critic block and the LCD titles."""
    fx = ds.make_critic_runner(tmp_path)
    ds.commit_critic_record(
        fx.repo, position="concerns", strongest_objection=ds.CRITIC_OBJECTION
    )
    ds.write_audit_receipt(fx.repo, human_read=True, reasons=["critic-concerns"])

    final = fx.runner.render_final_executive_report()
    unified = fx.module.render_unified_gate5_report(
        fx.repo, [summary()], base_branch="main"
    )

    lines = final.splitlines()
    flag = lines.index(CONCERNS_FLAG)
    assert lines[flag + 1 : flag + 3] == ["", "**Critic**"]
    for report in (final, unified):
        assert POSITION_LINE in report
        assert OBJECTION_LINE in report
        for lcd in LCD_LINES:
            assert lcd in report.splitlines()
    section = unified.split(UNIFIED_HEADING)[1]
    assert section.index("**demo**") < section.index("**Critic**")


@pytest.mark.parametrize(
    ("with_worktree", "expected"),
    [(True, POSITION_LINE), (False, MISSING_SENTENCE)],
    ids=["worktree-of-the-epic", "no-repository-to-read"],
)
def test_dtrp_hp_10_unified_report_reads_each_epic_from_its_own_worktree(
    tmp_path: Path, with_worktree: bool, expected: str
) -> None:
    """[DTRP-HP-10] [Tier C - Integration] The unified report reads the critic block from the worktree of each epic and fails towards a human read."""
    fx = ds.make_critic_runner(tmp_path)
    ds.commit_critic_record(
        fx.repo, position="concerns", strongest_objection=ds.CRITIC_OBJECTION
    )
    primary = tmp_path / "primary"
    primary.mkdir()
    extra = {"worktree": str(fx.repo)} if with_worktree else {}

    unified = fx.module.render_unified_gate5_report(
        primary, [summary(**extra)], base_branch="main"
    )

    assert expected in unified.split(UNIFIED_HEADING)[1]


def test_dtrp_st_08_the_runner_runs_the_critic_before_gate_4_only_when_the_record_is_not_current(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-08] [Tier C - Integration] The runner runs the critic before Gate 4 only when the record is not current."""
    fx = ds.make_critic_runner(tmp_path)
    fx.verdicts = ["PASS", "PASS"]

    with fx:
        assert fx.runner._complete_post_review_gate4() is True
        critic_runs = fx.critic_commands
        recorded = head(fx.repo)
        assert fx.runner._complete_post_review_gate4() is True

    assert len(critic_runs) == 1
    gate4 = gate4_commands(fx.commands)
    assert gate4
    assert critic_runs[0] < min(gate4)
    assert vint_support.git(fx.repo, "log", "-1", "--format=%s", recorded) == (
        ds.CRITIC_SUBJECT
    )
    changed = vint_support.git(fx.repo, "show", "--name-only", "--format=", recorded)
    assert changed.splitlines() == [ds.CRITIC_RECORD_PATH]
    assert fx.critic_commands == critic_runs
    assert head(fx.repo) == recorded


def test_dtrp_st_09_a_production_fix_inside_the_gate_4_retry_loop_refreshes_the_critic_before_the_next_attempt(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-09] [Tier C - Integration] A production fix inside the Gate 4 retry loop refreshes the critic before the next attempt."""
    fx = ds.make_critic_runner(tmp_path)
    ds.commit_critic_record(fx.repo)
    fx.verdicts = ["FAIL", "PASS"]

    with fx:
        passed, detail = fx.runner.run_gate4(profile="epic")
        epic_critic_runs = fx.critic_commands
        ds.production_change(fx.repo, line="# a later change")
        fx.verdicts = ["PASS"]
        pre_review_passed, _ = fx.runner.run_gate4(profile="pr")

    assert passed, detail
    dispatches = [
        i for i, line in enumerate(fx.commands) if line == ds.VERIFIER_DISPATCH
    ]
    first, second = dispatches[:2]
    fix = fx.commands.index(ds.FIXER_COMMIT)
    assert len(epic_critic_runs) == 1
    assert first < fix < epic_critic_runs[0] < second
    assert pre_review_passed is True
    assert fx.critic_commands == epic_critic_runs


@pytest.mark.parametrize(
    ("profile", "flagged"), [("pr", True), ("epic", False)], ids=["pr", "epic"]
)
def test_dtrp_st_09_only_the_pre_review_prompt_carries_critic_not_due(
    tmp_path: Path, profile: str, flagged: bool
) -> None:
    """[DTRP-ST-09] [Tier C - Integration] The Pre-Review prompt carries `--critic-not-due` and the Gate 4 prompt does not."""
    fx = ds.make_critic_runner(tmp_path)

    prompt = fx.runner._build_gate4_verifier_prompt(1, profile)

    audit = "audit_epic.py --epic-dir demo --base main --require-proof"
    assert (f"{audit} --critic-not-due`" in prompt) is flagged
    assert (f"{audit}`" in prompt) is not flagged
    assert ("--critic-not-due" in prompt) is flagged


def test_dtrp_st_09_the_gate4_verifier_brief_names_the_flag_for_the_pre_review_gate(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-09] [Tier C - Integration] The gate4-verifier brief states which Gate 4 run passes `--critic-not-due`."""
    repo = vint_support.make_repo(tmp_path, {"README.md": "x\n"})
    env = {k: v for k, v in os.environ.items() if k not in vint_support.AMBIENT_GIT}
    env["WORKSPACE_ROOT"] = str(repo)

    done = subprocess.run(
        [
            sys.executable,
            str(RESUME_SCRIPT),
            "--emit-prompt",
            "brief",
            "--brief-role",
            "gate4-verifier",
            "--epic",
            ds.EPIC,
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 0, done.stderr
    assert "`--profile pr`" in done.stdout
    assert "`--critic-not-due`" in done.stdout


def test_dtrp_fr_09_the_runner_reaches_gate_4_when_the_critic_produces_no_record(
    tmp_path: Path,
) -> None:
    """[DTRP-FR-09] [Tier C - Integration] The runner reaches Gate 4 when the critic produces no record."""
    fx = ds.make_critic_runner(tmp_path)
    fx.critic_exit = 3
    fx.verdicts = ["PASS", "PASS"]
    before = head(fx.repo)

    with fx:
        assert fx.runner._complete_post_review_gate4() is True
        assert fx.runner._complete_post_review_gate4() is True

    gate4 = gate4_commands(fx.commands)
    assert len(fx.critic_commands) == 1
    assert gate4 and fx.critic_commands[0] < min(gate4)
    assert head(fx.repo) == before
    assert not (fx.repo / ds.CRITIC_RECORD_PATH).exists()
    ds.write_audit_receipt(fx.repo, human_read=True, reasons=["critic-missing"])
    report = fx.runner.render_final_executive_report()
    assert line_after_title(report) == MISSING_FLAG
    assert MISSING_SENTENCE in report


def test_dtrp_fr_10_the_runner_stops_when_the_critic_run_reports_a_dirty_or_modified_tree(
    tmp_path: Path,
) -> None:
    """[DTRP-FR-10] [Tier C - Integration] The runner stops when the critic run reports a dirty or modified tree."""
    fx = ds.make_critic_runner(tmp_path)
    fx.critic_exit = 2
    fx.message = "error: reviewer modified working tree"

    with fx:
        assert fx.runner._complete_post_review_gate4() is False

    assert gate4_commands(fx.commands) == []
    assert "critic" in fx.runner.state.halt_reason
    assert fx.runner.state.halt_reason.startswith("critic run refused")
    decision = ds.pending_decision(fx.repo)
    assert decision is not None
    assert decision["kind"] == "blocker"
    assert "reviewer modified working tree" in decision["reason"]


def test_dtrp_fr_10_design_critic_oppose_is_a_hard_halt_code(tmp_path: Path) -> None:
    """[DTRP-FR-10] [Tier C - Integration] `DESIGN_CRITIC_OPPOSE` halts the runner under its own code."""
    fx = ds.make_critic_runner(tmp_path)

    fx.runner._hard_halt_full_auto("DESIGN_CRITIC_OPPOSE", "the design critic opposes")

    assert fx.runner.state.halt_reason == "DESIGN_CRITIC_OPPOSE"
    assert "DESIGN_CRITIC_OPPOSE" in fx.module.HARD_HALT_SAFETY_FLOOR_CODES


@pytest.mark.parametrize(
    ("position", "base", "expected"),
    [
        (None, "main", MISSING_FLAG),
        ("concerns", "main", CONCERNS_FLAG),
        ("no-objection", "main", CLEAN_FLAG),
        ("no-objection", "no-such-ref", MISSING_FLAG),
    ],
    ids=["no-record", "concerns", "no-objection", "failed-evaluation"],
)
def test_dtrp_fr_09_a_not_due_audit_receipt_never_hides_a_due_critic(
    tmp_path: Path, position: str | None, base: str, expected: str
) -> None:
    """[DTRP-FR-09] [Tier C - Integration] A receipt written with `--critic-not-due` never hides a due critic at Gate 5."""
    epic = ds.audit_fixture_epic(tmp_path)
    if position is not None:
        ds.commit_critic_record(
            epic.worktree, position=position, strongest_objection=ds.CRITIC_OBJECTION
        )
    home = str(tmp_path / "home")

    audit = vint_support.run_script(
        "audit_epic.py",
        "--epic-dir",
        epic.epic_dir,
        "--base",
        epic.base,
        "--critic-not-due",
        cwd=epic.worktree,
        env={"HOME": home, "REAL_HOME": home},
    )

    assert CLEAN_FLAG in audit.stdout.splitlines(), audit.stdout
    module = ds.lifecycle_runner_module()
    runner = module.LifecycleRunner(
        root=epic.worktree,
        epic_slug=epic.epic_dir,
        config=module.RunnerConfig(base_branch=base),
    )
    report = runner.render_final_executive_report()
    assert runner._human_read_line() == expected
    assert line_after_title(report) == expected
    assert (MISSING_SENTENCE in report) is (expected == MISSING_FLAG)


@pytest.mark.parametrize("case", ["no-repository", "git-dir-from-environment"], ids=str)
def test_dtrp_fr_09_b_the_critic_step_does_nothing_only_where_git_finds_no_repository(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    """[DTRP-FR-09] [Tier C - Integration] The critic step does nothing only where git finds no repository."""
    if case == "no-repository":
        plain = tmp_path / "plain"
        (plain / ".devtool" / "epic" / ds.EPIC).mkdir(parents=True)
        module = ds.lifecycle_runner_module()
        runner = module.LifecycleRunner(
            root=plain,
            epic_slug=ds.EPIC,
            config=module.RunnerConfig(base_branch="main"),
        )
        commands: list[str] = []

        def no_critic(cwd: Path) -> subprocess.CompletedProcess[str]:
            raise AssertionError(f"the critic run started in {cwd}")

        recorder = ds.RecordingSubprocess(commands, no_critic)
        with mock.patch.object(module, "subprocess", recorder):
            assert runner._run_critic_step() is True
            assert commands == []
            report = runner.render_final_executive_report()
        assert "**Critic**" in report.splitlines()
        assert MISSING_SENTENCE in report
    else:
        fx = ds.make_critic_runner(tmp_path)
        fx.critic_exit = 3
        git_dir = tmp_path / "elsewhere.git"
        (fx.repo / ".git").rename(git_dir)
        monkeypatch.setenv("GIT_DIR", str(git_dir))
        monkeypatch.setenv("GIT_WORK_TREE", str(fx.repo))
        with fx:
            assert fx.runner._run_critic_step() is True
        assert len(fx.critic_commands) == 1


def test_a_critic_record_that_git_cannot_commit_halts_the_runner(
    tmp_path: Path,
) -> None:
    """[Tier C - Integration] A critic record that git refuses to commit halts the runner with a blocker."""
    fx = ds.make_critic_runner(tmp_path)
    hook = fx.repo / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)

    with fx:
        assert fx.runner._run_critic_step() is False

    assert fx.runner.state.halt_reason == "critic record not committed"
    decision = ds.pending_decision(fx.repo)
    assert decision is not None
    assert decision["kind"] == "blocker"


def test_a_git_status_failure_halts_instead_of_skipping_the_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[Tier C - Integration] A failing git status halts the runner; only a clean status means there is nothing to commit."""
    fx = ds.make_critic_runner(tmp_path)

    with fx:
        recorder = fx.module.subprocess
        original = recorder.run

        def status_fails(
            cmd: Sequence[str], *args: Any, **kwargs: Any
        ) -> subprocess.CompletedProcess[str]:
            if list(cmd[:2]) == ["git", "status"]:
                return subprocess.CompletedProcess(
                    cmd, 128, "", "fatal: index file corrupt"
                )
            return original(cmd, *args, **kwargs)

        monkeypatch.setattr(recorder, "run", status_fails)
        assert fx.runner._run_critic_step() is False

    assert fx.runner.state.halt_reason == "critic record not committed"
    decision = ds.pending_decision(fx.repo)
    assert decision is not None
    assert decision["kind"] == "blocker"
    assert "index file corrupt" in decision["reason"]


def test_a_fingerprint_that_raises_os_error_still_runs_the_critic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[Tier C - Integration] A code tree fingerprint that cannot be computed does not stop the critic step."""
    fx = ds.make_critic_runner(tmp_path)
    fx.critic_exit = 3

    def no_git(root: Path) -> str:
        raise FileNotFoundError("git")

    monkeypatch.setattr(fx.module._critic_review(), "critic_tree_fingerprint", no_git)

    with fx:
        assert fx.runner._run_critic_step() is True

    assert len(fx.critic_commands) == 1


@pytest.mark.parametrize("case", ["linked-worktree", "parent-repository"])
def test_the_critic_step_runs_wherever_git_finds_a_repository(
    tmp_path: Path, case: str
) -> None:
    """[Tier C - Integration] The critic step runs in a linked worktree, whose `.git` is a file, and below the repository root."""
    fx = ds.make_critic_runner(tmp_path)
    if case == "linked-worktree":
        linked = tmp_path / "linked"
        vint_support.git(
            fx.repo, "worktree", "add", "-q", "--detach", str(linked), "HEAD"
        )
        runner = ds.CriticRunner(linked)
    else:
        (fx.repo / "sub").mkdir()
        runner = ds.CriticRunner(fx.repo / "sub")
    runner.critic_exit = 3

    with runner:
        assert runner.runner._run_critic_step() is True

    assert len(runner.critic_commands) == 1


def test_an_empty_git_dir_does_not_count_as_a_repository(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[Tier C - Integration] A set but empty GIT_DIR does not make the critic step run outside a repository."""
    plain = tmp_path / "plain"
    (plain / ".devtool" / "epic" / ds.EPIC).mkdir(parents=True)
    module = ds.lifecycle_runner_module()
    runner = module.LifecycleRunner(
        root=plain,
        epic_slug=ds.EPIC,
        config=module.RunnerConfig(base_branch="main"),
    )
    commands: list[str] = []

    def no_critic(cwd: Path) -> subprocess.CompletedProcess[str]:
        raise AssertionError(f"the critic run started in {cwd}")

    monkeypatch.setenv("GIT_DIR", "")

    with mock.patch.object(
        module, "subprocess", ds.RecordingSubprocess(commands, no_critic)
    ):
        assert runner._run_critic_step() is True

    assert commands == []
