"""TDD integration suite for Full Auto Mode Role 2.1 Circuit-Breaker Arbiter in lifecycle_runner.py.

Covers BDD Scenarios:
- FAM-HP-03: Armed lifecycle_runner dispatches Role 2.1 Arbiter on soft Circuit Breakers, applies the selected plan, and embeds decisions in Gate 5 report
- FAM-EC-03: Post-Round-3 Critical finding allows exactly one Arbiter Convergence Pass and halts if Critical findings persist after Round 4
- FAM-ST-03: Hard-Halt, TTL expiry, startup model-probe failure, and provider/quota stops on a targeted child epic disarm via shared cleanup without affecting unselected epics
- FAM-AR-03: Disarmed lifecycle_runner preserves 100% baseline escalation behavior on high-risk fix plans
- FAM-FR-03: Role 2.1 HARD_HALT on TIER1_CRITICAL_CONFLICT immediately disarms Full Auto Mode and refuses to apply any code edits
"""

from __future__ import annotations

from collections.abc import Sequence
import contextlib
from datetime import datetime, timedelta, timezone
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
LIFECYCLE_SCRIPTS = REPO_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"

for _p in (str(LIFECYCLE_SCRIPTS), str(SCRIPTS_DIR), str(DEV_IMPL_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _load_module(name: str, path: Path) -> Any:
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None) == str(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None, f"Cannot load {path}"
    mod: ModuleType = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception:
        sys.modules.pop(name, None)
        raise
    return mod


full_auto_mode = _load_module("full_auto_mode", SCRIPTS_DIR / "full_auto_mode.py")
lifecycle_runner = _load_module(
    "lifecycle_runner", LIFECYCLE_SCRIPTS / "lifecycle_runner.py"
)
run_external_review = _load_module(
    "run_external_review", DEV_IMPL_SCRIPTS / "run_external_review.py"
)


def _format_review_round(
    round_num: int,
    *,
    verdict: str,
    rows: Sequence[tuple[int, str, str, str, str]] = (),
    sha: str = "abcdef1234567",
) -> str:
    """Format a genuine completed `## Round <N>` section matching run_external_review.py."""
    lines = [
        f"## Round {round_num}",
        "",
        "- **Date**: 2026-12-08T00:00:00Z",
        f"- **SHA**: {sha}",
        "- **Base**: main",
        "- **CLI**: codex",
        "- **Profile**: default",
        "- **Model**: gpt-6.1-sol",
        "- **Thinking**: high",
        "- **Status**: completed",
        f"- **Verdict**: {verdict}",
        "",
    ]
    if rows:
        lines.extend(
            [
                "| # | Severity | Location | Problem | Decision |",
                "|---|----------|----------|---------|----------|",
            ]
        )
        for num, sev, loc, prob, decision in rows:
            lines.append(f"| {num} | {sev} | {loc} | {prob} | {decision} |")
        lines.append("")
    lines.extend(
        [
            "Raw output:",
            "",
            "```text",
            f"Verdict: {verdict}",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def _run_real_triage(
    repo: Path,
    epic: str,
    *,
    kind: str = "code",
    max_rounds: int = 3,
) -> str:
    """Execute genuine run_external_review.py triage in repo and verify Round Comparison header."""
    prev_cwd = Path.cwd()
    buf = io.StringIO()
    try:
        os.chdir(repo)
        with contextlib.redirect_stdout(buf):
            rc = run_external_review.main(
                [
                    "triage",
                    "--kind",
                    kind,
                    "--epic-dir",
                    epic,
                    "--max-rounds",
                    str(max_rounds),
                ]
            )
    finally:
        os.chdir(prev_cwd)
    assert rc == 0, f"run_external_review triage failed with exit {rc}"
    out = buf.getvalue()
    assert "## Round Comparison" in out
    assert "| Critical |" in out
    return out


@pytest.fixture(autouse=True)
def _isolate_host_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolate HOME, REAL_HOME, and profile env vars from live host stores."""
    fake_home = tmp_path / "_isolated_home"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("REAL_HOME", str(fake_home))
    for var in (
        "AGY_PROFILE",
        "ANTIGRAVITY_PROFILE",
        "AGY_PROGRAMMER_MODEL",
        "AGY_PROGRAMMER_EFFORT",
        "AGY_ASSISTANT_MODEL",
    ):
        monkeypatch.delenv(var, raising=False)
    return fake_home


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise AssertionError(
            f"git {' '.join(args)} failed in {cwd}: {res.stderr.strip() or res.stdout.strip()}"
        )
    return res.stdout.strip()


def _init_git_repo(repo_dir: Path, branch: str = "main") -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    _git(repo_dir, "init", "-q", "-b", branch)
    _git(repo_dir, "config", "user.name", "FAM Runner Tester")
    _git(repo_dir, "config", "user.email", "fam-runner@example.invalid")
    (repo_dir / ".gitignore").write_text(
        ".devtool/state/\n.devtool/logs/\n.worktrees/\nbuild/\n",
        encoding="utf-8",
    )


def _persona_from_cli_args(cli: str, args: list[str]) -> tuple[str, str]:
    mode = (
        "read-only"
        if ("--sandbox" in args or "plan" in args or "read-only" in args)
        else "write"
    )
    model_val = args[args.index("--model") + 1] if "--model" in args else ""
    persona = (
        "ai_architect_reviewer"
        if "argon" in model_val or mode == "read-only"
        else "programmer"
    )
    return persona, mode


def _read_pending_decision(root: Path, epic_slug: str) -> dict[str, Any]:
    path = root / ".devtool" / "state" / "pending_decision.json"
    assert path.is_file(), f"Expected pending_decision.json at {path}"
    data = json.loads(path.read_text(encoding="utf-8"))
    decisions = data.get("decisions", {})
    if epic_slug in decisions:
        return dict(decisions[epic_slug])
    norm = full_auto_mode.normalize_epic_slug(epic_slug)
    if norm in decisions:
        return dict(decisions[norm])
    raise AssertionError(
        f"Epic {epic_slug!r} not found in pending_decision.json keys={list(decisions)}"
    )


def _read_ledger_lines(root: Path, epic_slug: str) -> list[dict[str, Any]]:
    norm = full_auto_mode.normalize_epic_slug(epic_slug)
    path = root / ".devtool" / "state" / f"full_auto_decisions.{norm}.jsonl"
    if not path.is_file():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _seed_three_round_cap(repo: Path) -> None:
    """Explicitly configure 3-round review caps for 4-round (3 + 1) trajectory tests."""
    cfg_path = repo / ".agents" / "config" / "personas.json"
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "max_principal_review_passes": 3,
                "max_cross_model_review_passes": 3,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    _git(repo, "add", ".agents/config/personas.json")
    _git(repo, "commit", "-q", "-m", "[TEST] Seed explicit 3-round review caps")


def _seed_epic_repo(
    repo: Path,
    epic: str,
    *,
    src_rel: str = "src/queue.py",
    src_body: str = "def reorder_queue(items):\n    return list(items)\n",
    review_md: str | None = None,
) -> Path:
    _init_git_repo(repo)
    epic_dir = repo / ".devtool" / "epic" / epic
    epic_dir.mkdir(parents=True, exist_ok=True)
    src_path = repo / src_rel
    src_path.parent.mkdir(parents=True, exist_ok=True)
    src_path.write_text(src_body, encoding="utf-8")
    (epic_dir / f"{epic}.md").write_text(
        f"# HLD for {epic}\n\n- **Status**: In Progress\n- **Depends on epic**: none\n",
        encoding="utf-8",
    )
    if review_md is not None:
        (epic_dir / "review_results.md").write_text(review_md, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", f"[{epic.upper()}] Seed epic repo")
    return epic_dir


def _two_options() -> list[dict[str, str]]:
    return [
        {
            "id": "A",
            "summary": "Mutate queue index in place",
            "tradeoffs": "Minimal diff but violates Tier-1 queue ordering invariant",
        },
        {
            "id": "B",
            "summary": "Preserve stable track-ID projection before reorder",
            "tradeoffs": "Slightly larger diff; strictly upholds Tier-1 ordering invariant",
        },
    ]


def _seed_partial_queue_repo(
    tmp_path: Path, name: str, *, expired: bool = False
) -> Path:
    repo = tmp_path / name
    _seed_epic_repo(repo, "album-playback")
    now = datetime.now(timezone.utc)
    if expired:
        arm_time = now - timedelta(hours=5)
        full_auto_mode.arm_full_auto(
            repo,
            epics=["playlist-core", "album-playback"],
            base_branch="main",
            ttl_hours=4.0,
            now_utc=arm_time,
        )
    else:
        full_auto_mode.arm_full_auto(
            repo,
            epics=["playlist-core", "album-playback"],
            base_branch="main",
            ttl_hours=12.0,
            now_utc=now,
        )
    full_auto_mode.complete_epic(repo, "playlist-core", now_utc=now)
    return repo


class TestFamRunnerArbiter_Integration:
    """Tier C integration suite for Full Auto Mode Role 2.1 Arbiter in lifecycle_runner.py."""

    def test_fam_hp_03_armed_runner_dispatches_role21_arbiter_and_embeds_gate5_decisions(
        self,
        tmp_path: Path,
    ) -> None:
        """[FAM-HP-03] Armed lifecycle_runner dispatches Role 2.1 Arbiter on soft Circuit Breakers, applies the selected plan, and embeds decisions in Gate 5 report."""
        repo = tmp_path / "repo_hp03"
        epic = "playlist-core"
        review_md = (
            "# Cross-Model Review\n\n## Round 1\n\n"
            "| ID | Severity | File / Target | Problem | Status |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| CR-01 | Important | `src/queue.py:44` | Debatable trade-off on queue reorder stability | Open |\n"
        )
        epic_dir = _seed_epic_repo(repo, epic, review_md=review_md)
        full_auto_mode.arm_full_auto(
            repo, epics=[epic], base_branch="main", ttl_hours=12.0
        )

        runner = lifecycle_runner.LifecycleRunner(root=repo, epic_slug=epic)
        runner.quota_gate = lambda *_a, **_kw: 0

        triage_r1 = (
            "## Auto-Triage Gate\n\n"
            "- **Action**: AUTO_FIX_ELIGIBLE\n"
            "- **Round**: 1 / 3\n"
            "- **Directive**: 1 Debatable trade-off finding on `src/queue.py:44`.\n"
        )
        triage_r2 = (
            "## Auto-Triage Gate\n\n"
            "- **Action**: AUTO_PASS_CLEAN\n"
            "- **Round**: 2 / 3\n"
            "- **Directive**: 0 findings. Stage review passed cleanly.\n"
        )

        recorded_dispatches: list[dict[str, Any]] = []
        plan_body = (
            "# Fix Plan Round 1\n\n"
            "## Autonomous Circuit-Breaker Decisions\n"
            "- Selected Option B: Preserves Tier-1 queue ordering invariant.\n"
        )
        fix_commit_sha_holder: list[str] = []

        def armed_dispatch(
            cli: str, args: list[str], prompt: str
        ) -> tuple[int, str, str]:
            persona, mode = _persona_from_cli_args(cli, args)
            recorded_dispatches.append(
                {"persona": persona, "mode": mode, "args": list(args), "prompt": prompt}
            )
            if persona == "ai_architect_reviewer":
                summary = {
                    "round": 1,
                    "status": "PLANNED",
                    "halt_criteria": [],
                    "autonomous_decisions": [
                        {
                            "trigger": "Debatable",
                            "reported_location": "src/queue.py:44",
                            "symbol": "reorder_queue",
                            "category": "ORDERING_INVARIANT",
                            "options": _two_options(),
                            "selected_option": "B",
                            "rationale": "Preserves Tier-1 queue ordering invariant",
                            "contract_gap_note": None,
                        }
                    ],
                    "plan_markdown": plan_body,
                }
                return (
                    0,
                    f"Arbiter evaluation\n```json\n{json.dumps(summary)}\n```\n",
                    "",
                )
            if "gate4-verifier" in prompt:
                head_sha = _git(repo, "rev-parse", "HEAD")
                verdict = {
                    "candidate_sha": head_sha,
                    "verdict": "PASS",
                    "audit_exit": 0,
                    "quality_check_report": "ok",
                    "failures": [],
                }
                return 0, f"```json\n{json.dumps(verdict)}\n```\n", ""
            # review-fixer applies code fix and commits directly
            (repo / "src" / "queue.py").write_text(
                "def reorder_queue(items):\n    return sorted(items)\n",
                encoding="utf-8",
            )
            _git(repo, "add", "src/queue.py")
            _git(repo, "commit", "-q", "-m", "[PLAYLIST-CORE] Apply Option B queue fix")
            fix_commit_sha_holder.append(_git(repo, "rev-parse", "HEAD"))
            return 0, '{"status": "FIXED"}', ""

        real_run = subprocess.run

        def route_run(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                return real_run(cmd, **kwargs)
            if isinstance(cmd, list) and any(
                "run_external_review.py" in str(c) for c in cmd
            ):
                if "triage" in cmd:
                    out = (
                        triage_r1 if runner.state.cross_model_round == 1 else triage_r2
                    )
                    return MagicMock(returncode=0, stdout=out, stderr="")
                return MagicMock(returncode=0, stdout="", stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        with (
            patch("subprocess.run", side_effect=route_run),
            patch.object(runner.dispatcher, "dispatch", side_effect=armed_dispatch),
            patch.object(runner, "_run_scoped_tests", return_value=(True, "ok")),
            patch.object(runner, "run_intermediate_check", return_value=(True, "ok")),
        ):
            ok = runner.step_cross_model_review()

        assert ok is True
        assert (
            runner.state.active_stage
            == lifecycle_runner.StageName.AWAITING_FINISH.value
        )
        assert recorded_dispatches[0]["persona"] == "ai_architect_reviewer"
        assert recorded_dispatches[0]["mode"] == "read-only"
        assert "autonomous_decisions" in recorded_dispatches[0]["prompt"]
        assert recorded_dispatches[1]["persona"] == "programmer"
        assert "apply-plan" in recorded_dispatches[1]["prompt"]

        plan_file = epic_dir / "fix_plan_round1.md"
        assert plan_file.is_file()
        assert "Preserves Tier-1 queue ordering invariant" in plan_file.read_text(
            encoding="utf-8"
        )

        records = _read_ledger_lines(repo, epic)
        assert len(records) == 1
        assert records[0]["decision_id"] == "FAD-01"
        assert records[0]["decided_by_persona"] == "ai_architect_reviewer"
        assert records[0]["selected_option"] == "B"
        assert records[0]["rationale"] == "Preserves Tier-1 queue ordering invariant"
        assert fix_commit_sha_holder
        assert records[0]["applied_commit_sha"] == fix_commit_sha_holder[0]

        fam_state = full_auto_mode.read_full_auto_state(repo)
        assert fam_state["armed"] is False
        assert fam_state["disarmed_reason"] == "gate5_reached"
        assert epic in fam_state["completed_epics"]

        report = runner.render_final_executive_report()
        assert "## Autonomous Circuit-Breaker Decisions" in report
        assert "FAD-01" in report
        assert "Preserves Tier-1 queue ordering invariant" in report

    def test_fam_ec_03_post_round3_critical_allows_one_arbiter_convergence_pass_and_halts_after_round4(
        self,
        tmp_path: Path,
    ) -> None:
        """[FAM-EC-03] Post-Round-3 Critical finding allows exactly one Arbiter Convergence Pass and halts if Critical findings persist after Round 4."""
        repo = tmp_path / "repo_ec03"
        epic = "playlist-core"
        review_md = (
            f"# Cross-Model Review: {epic}\n\n"
            + _format_review_round(
                1,
                verdict="CHANGES REQUIRED",
                rows=[
                    (
                        1,
                        "Important",
                        "src/queue.py:5",
                        "Missing empty check",
                        "fixed in 1111111",
                    )
                ],
                sha="1111111",
            )
            + _format_review_round(
                2,
                verdict="CHANGES REQUIRED",
                rows=[
                    (
                        1,
                        "Important",
                        "src/queue.py:8",
                        "Unbounded copy",
                        "fixed in 2222222",
                    )
                ],
                sha="2222222",
            )
        )
        _seed_epic_repo(repo, epic, review_md=review_md)
        _seed_three_round_cap(repo)
        full_auto_mode.arm_full_auto(
            repo, epics=[epic], base_branch="main", ttl_hours=12.0
        )

        runner = lifecycle_runner.LifecycleRunner(root=repo, epic_slug=epic)
        runner.quota_gate = lambda *_a, **_kw: 0
        runner.state.cross_model_round = 2  # Next iteration executes Round 3

        review_run_cmds: list[list[str]] = []
        dispatches: list[str] = []

        def ec03_dispatch(
            cli: str, args: list[str], prompt: str
        ) -> tuple[int, str, str]:
            persona, _ = _persona_from_cli_args(cli, args)
            dispatches.append(persona)
            if persona == "ai_architect_reviewer":
                summary = {
                    "round": runner.state.cross_model_round,
                    "status": "PLANNED",
                    "halt_criteria": [],
                    "autonomous_decisions": [
                        {
                            "trigger": "MAX_ROUNDS_CRITICAL_REMAINING",
                            "reported_location": "src/queue.py:12",
                            "symbol": "reorder_queue",
                            "category": "CONCURRENCY_SAFETY",
                            "options": _two_options(),
                            "selected_option": "B",
                            "rationale": "Single post-Round-3 Arbiter convergence attempt using immutable snapshot.",
                            "contract_gap_note": None,
                        }
                    ],
                    "plan_markdown": "# Fix Plan Round 3\n\n- Apply immutable snapshot guard.\n",
                }
                return 0, f"```json\n{json.dumps(summary)}\n```\n", ""
            (repo / "src" / "queue.py").write_text(
                "def reorder_queue(items):\n    return tuple(items)\n",
                encoding="utf-8",
            )
            return 0, '{"status": "FIXED"}', ""

        real_run = subprocess.run

        def route_run(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                return real_run(cmd, **kwargs)
            if isinstance(cmd, list) and any(
                "run_external_review.py" in str(c) for c in cmd
            ):
                if "run" in cmd:
                    review_run_cmds.append([str(c) for c in cmd])
                    rev_file = repo / ".devtool" / "epic" / epic / "review_results.md"
                    rnd = runner.state.cross_model_round
                    with rev_file.open("a", encoding="utf-8") as fh:
                        fh.write(
                            "\n"
                            + _format_review_round(
                                rnd,
                                verdict="CHANGES REQUIRED",
                                rows=[
                                    (
                                        1,
                                        "Critical",
                                        "src/queue.py:12",
                                        "Unresolved Critical race condition",
                                        "",
                                    )
                                ],
                                sha=f"333333{rnd}",
                            )
                        )
                    return MagicMock(returncode=1, stdout="", stderr="")
                if "triage" in cmd:
                    out = _run_real_triage(repo, epic, kind="code", max_rounds=3)
                    return MagicMock(returncode=0, stdout=out, stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        with (
            patch("subprocess.run", side_effect=route_run),
            patch.object(runner.dispatcher, "dispatch", side_effect=ec03_dispatch),
            patch.object(runner, "_run_scoped_tests", return_value=(True, "ok")),
            patch.object(runner, "run_intermediate_check", return_value=(True, "ok")),
        ):
            ok = runner.step_cross_model_review()

        assert ok is False
        # Exactly Round 3 (no --force) and Round 4 (with --force); zero Round 5
        assert len(review_run_cmds) == 2
        assert "--force" not in review_run_cmds[0]
        assert "--force" in review_run_cmds[1]
        assert runner.state.cross_model_round == 4
        assert runner.state.active_stage == lifecycle_runner.StageName.HALTED.value
        assert runner.state.halt_reason == "PIVOT_EXHAUSTED_FIX_LOOP"

        fam_state = full_auto_mode.read_full_auto_state(repo)
        assert fam_state["arbiter_extra_round_used"].get(epic) is True
        assert fam_state["armed"] is False
        assert fam_state["disarmed_reason"] == "PIVOT_EXHAUSTED_FIX_LOOP"

        pending = _read_pending_decision(repo, epic)
        assert pending["kind"] == "blocker"
        assert pending["active"] is True

    def test_fam_ec_03_fix_loop_structural_pivot_cap_halts_on_second_repeat(
        self,
        tmp_path: Path,
    ) -> None:
        """[FAM-EC-03] Line-shifted FIX_LOOP allows +1 root-cause pivot and halts with PIVOT_EXHAUSTED_FIX_LOOP on repeat."""
        repo = tmp_path / "repo_pivot_cap"
        epic = "playlist-core"
        _seed_epic_repo(repo, epic)
        full_auto_mode.arm_full_auto(
            repo, epics=[epic], base_branch="main", ttl_hours=12.0
        )

        runner = lifecycle_runner.LifecycleRunner(root=repo, epic_slug=epic)
        runner.quota_gate = lambda *_a, **_kw: 0

        triage_loop_r1 = (
            "## Auto-Triage Gate\n\n"
            "- **Action**: CIRCUIT_BREAKER_HALT (FIX_LOOP)\n"
            "- **Round**: 1 / 3\n"
            "- **Directive**: Fix Loop detected on `src/queue.py:142`.\n"
        )
        triage_loop_r2 = (
            "## Auto-Triage Gate\n\n"
            "- **Action**: CIRCUIT_BREAKER_HALT (FIX_LOOP)\n"
            "- **Round**: 2 / 3\n"
            "- **Directive**: Fix Loop detected on shifted `src/queue.py:168`.\n"
        )

        programmer_calls: list[str] = []

        def pivot_dispatch(
            cli: str, args: list[str], prompt: str
        ) -> tuple[int, str, str]:
            persona, _ = _persona_from_cli_args(cli, args)
            if persona == "ai_architect_reviewer":
                loc = (
                    "src/queue.py:142"
                    if runner.state.cross_model_round == 1
                    else "src/queue.py:168"
                )
                summary = {
                    "round": runner.state.cross_model_round,
                    "status": "PLANNED",
                    "halt_criteria": [],
                    "autonomous_decisions": [
                        {
                            "trigger": "FIX_LOOP",
                            "reported_location": loc,
                            "symbol": "reorder_queue",
                            "category": "RUNTIME_SAFETY",
                            "options": _two_options(),
                            "selected_option": "B",
                            "rationale": "Root-cause pivot to immutable track-ID anchoring.",
                            "contract_gap_note": None,
                        }
                    ],
                    "plan_markdown": f"# Pivot Plan Round {runner.state.cross_model_round}\n",
                }
                return 0, f"```json\n{json.dumps(summary)}\n```\n", ""
            programmer_calls.append(prompt)
            (repo / "src" / "queue.py").write_text(
                "def reorder_queue(items):\n    return list(reversed(items))\n",
                encoding="utf-8",
            )
            return 0, '{"status": "FIXED"}', ""

        real_run = subprocess.run

        def route_run(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                return real_run(cmd, **kwargs)
            if isinstance(cmd, list) and any(
                "run_external_review.py" in str(c) for c in cmd
            ):
                if "triage" in cmd:
                    out = (
                        triage_loop_r1
                        if runner.state.cross_model_round == 1
                        else triage_loop_r2
                    )
                    return MagicMock(returncode=0, stdout=out, stderr="")
                return MagicMock(returncode=1, stdout="", stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        with (
            patch("subprocess.run", side_effect=route_run),
            patch.object(runner.dispatcher, "dispatch", side_effect=pivot_dispatch),
            patch.object(runner, "_run_scoped_tests", return_value=(True, "ok")),
            patch.object(runner, "run_intermediate_check", return_value=(True, "ok")),
        ):
            ok = runner.step_cross_model_review()

        assert ok is False
        # Round 1 pivot allowed (1 programmer call); Round 2 shifted repeat halted before programmer!
        assert len(programmer_calls) == 1
        assert runner.state.active_stage == lifecycle_runner.StageName.HALTED.value
        assert runner.state.halt_reason == "PIVOT_EXHAUSTED_FIX_LOOP"
        fam_state = full_auto_mode.read_full_auto_state(repo)
        assert fam_state["armed"] is False
        assert fam_state["disarmed_reason"] == "PIVOT_EXHAUSTED_FIX_LOOP"
        assert fam_state["pivot_counts"]["src/queue.py::reorder_queue"] == 1

    def test_fam_st_03_hard_halt_ttl_probe_and_provider_stops_disarm_targeted_without_affecting_unselected(
        self,
        tmp_path: Path,
    ) -> None:
        """[FAM-ST-03] Hard-Halt, TTL expiry, startup model-probe failure, and provider/quota stops on a targeted child epic disarm via shared cleanup without affecting unselected epics."""
        # 0. Unselected epic failing startup model probe leaves Full Auto armed & baseline untouched
        repo_unselected = _seed_partial_queue_repo(tmp_path, "repo_st03_unselected")
        unselected_runner = lifecycle_runner.LifecycleRunner(
            root=repo_unselected, epic_slug="unrelated-epic"
        )
        with patch.object(
            unselected_runner.dispatcher,
            "probe_model",
            return_value=(False, "CLI binary missing"),
        ):
            rc_unselected = unselected_runner.run()

        assert rc_unselected == 1
        assert (
            unselected_runner.state.active_stage
            == lifecycle_runner.StageName.INITIALIZED.value
        )
        assert full_auto_mode.read_full_auto_state(repo_unselected)["armed"] is True
        assert full_auto_mode.read_full_auto_state(repo_unselected)["target_epics"] == [
            "playlist-core",
            "album-playback",
        ]
        pending_file_unselected = (
            repo_unselected / ".devtool" / "state" / "pending_decision.json"
        )
        assert not pending_file_unselected.exists()

        # (a) Role 2.1 HARD_HALT ("TIER1_CRITICAL_CONFLICT") on targeted child
        repo_a = _seed_partial_queue_repo(tmp_path, "repo_st03_a")
        runner_a = lifecycle_runner.LifecycleRunner(
            root=repo_a, epic_slug="album-playback"
        )
        runner_a.quota_gate = lambda *_a, **_kw: 0
        triage_conflict = (
            "## Auto-Triage Gate\n\n"
            "- **Action**: CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)\n"
            "- **Round**: 1 / 3\n"
            "- **Directive**: Shared-contract conflict detected in finding #1.\n"
        )

        def hard_halt_dispatch(
            cli: str, args: list[str], prompt: str
        ) -> tuple[int, str, str]:
            summary = {
                "round": 1,
                "status": "HARD_HALT",
                "halt_criteria": ["TIER1_CRITICAL_CONFLICT"],
                "conflict_proof": "Breaking shared-contracts/api_contract.md edit required.",
                "plan_markdown": "",
            }
            return 0, f"```json\n{json.dumps(summary)}\n```\n", ""

        real_run = subprocess.run

        def route_a(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                return real_run(cmd, **kwargs)
            if isinstance(cmd, list) and any(
                "run_external_review.py" in str(c) for c in cmd
            ):
                if "triage" in cmd:
                    return MagicMock(returncode=0, stdout=triage_conflict, stderr="")
                return MagicMock(returncode=1, stdout="", stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        with (
            patch("subprocess.run", side_effect=route_a),
            patch.object(
                runner_a.dispatcher, "dispatch", side_effect=hard_halt_dispatch
            ),
        ):
            ok_a = runner_a.step_cross_model_review()

        assert ok_a is False
        assert runner_a.state.active_stage == lifecycle_runner.StageName.HALTED.value
        assert runner_a.state.halt_reason == "TIER1_CRITICAL_CONFLICT"
        state_a = full_auto_mode.read_full_auto_state(repo_a)
        assert state_a["armed"] is False
        assert state_a["disarmed_reason"] == "TIER1_CRITICAL_CONFLICT"
        assert state_a["completed_epics"] == ["playlist-core"]
        pending_a = _read_pending_decision(repo_a, "album-playback")
        assert (
            "## Ready-to-Land Completed Epics (Partial Queue Recovery)"
            in pending_a["reason"]
        )
        assert "playlist-core" in pending_a["reason"]

        # (b) Pre-branch runner TTL expiry ("TTL_EXPIRED") on targeted child
        repo_b = _seed_partial_queue_repo(tmp_path, "repo_st03_b", expired=True)
        runner_b = lifecycle_runner.LifecycleRunner(
            root=repo_b, epic_slug="album-playback"
        )
        with patch.object(
            runner_b.dispatcher, "probe_model", return_value=(True, "")
        ) as mock_probe_b:
            rc_b = runner_b.run()

        assert rc_b == 1
        mock_probe_b.assert_not_called()
        assert runner_b.state.active_stage == lifecycle_runner.StageName.HALTED.value
        assert runner_b.state.halt_reason == "TTL_EXPIRED"
        state_b = full_auto_mode.read_full_auto_state(repo_b)
        assert state_b["armed"] is False
        assert state_b["disarmed_reason"] == "TTL_EXPIRED"
        assert state_b["completed_epics"] == ["playlist-core"]
        pending_b = _read_pending_decision(repo_b, "album-playback")
        assert (
            "## Ready-to-Land Completed Epics (Partial Queue Recovery)"
            in pending_b["reason"]
        )
        assert "playlist-core" in pending_b["reason"]

        # (c) Startup programmer model-probe failure at INITIALIZED ("MODEL_UNAVAILABLE")
        repo_c = _seed_partial_queue_repo(tmp_path, "repo_st03_c")
        runner_c = lifecycle_runner.LifecycleRunner(
            root=repo_c, epic_slug="album-playback"
        )
        with patch.object(
            runner_c.dispatcher,
            "probe_model",
            return_value=(False, "agy model unavailable"),
        ):
            rc_c = runner_c.run()

        assert rc_c == 1
        assert runner_c.state.active_stage == lifecycle_runner.StageName.HALTED.value
        assert runner_c.state.halt_reason == "MODEL_UNAVAILABLE"
        state_c = full_auto_mode.read_full_auto_state(repo_c)
        assert state_c["armed"] is False
        assert state_c["disarmed_reason"] == "MODEL_UNAVAILABLE"
        assert state_c["completed_epics"] == ["playlist-core"]
        pending_c = _read_pending_decision(repo_c, "album-playback")
        assert (
            "## Ready-to-Land Completed Epics (Partial Queue Recovery)"
            in pending_c["reason"]
        )
        assert "playlist-core" in pending_c["reason"]

        # (d) Review provider exhaustion routed through _halt_with_decision ("REVIEW_PROVIDERS_EXHAUSTED")
        repo_d = _seed_partial_queue_repo(tmp_path, "repo_st03_d")
        runner_d = lifecycle_runner.LifecycleRunner(
            root=repo_d, epic_slug="album-playback"
        )

        def route_d(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                return real_run(cmd, **kwargs)
            if isinstance(cmd, list) and any(
                "run_external_review.py" in str(c) for c in cmd
            ):
                return MagicMock(
                    returncode=3,
                    stdout="",
                    stderr="All review provider/profile candidates exhausted: SKIPPED (exhausted) status=EXHAUSTED",
                )
            return MagicMock(returncode=0, stdout="", stderr="")

        with patch("subprocess.run", side_effect=route_d):
            ok_d = runner_d.step_cross_model_review()

        assert ok_d is False
        assert runner_d.state.active_stage == lifecycle_runner.StageName.HALTED.value
        assert runner_d.state.halt_reason == "REVIEW_PROVIDERS_EXHAUSTED"
        state_d = full_auto_mode.read_full_auto_state(repo_d)
        assert state_d["armed"] is False
        assert state_d["disarmed_reason"] == "REVIEW_PROVIDERS_EXHAUSTED"
        assert state_d["completed_epics"] == ["playlist-core"]
        pending_d = _read_pending_decision(repo_d, "album-playback")
        assert pending_d["kind"] == "quota"
        assert (
            "## Ready-to-Land Completed Epics (Partial Queue Recovery)"
            in pending_d["reason"]
        )
        assert "playlist-core" in pending_d["reason"]

        # (e) Top-level run() post-exit guard disarms direct non-zero step exit
        repo_e = _seed_partial_queue_repo(tmp_path, "repo_st03_e")
        runner_e = lifecycle_runner.LifecycleRunner(
            root=repo_e, epic_slug="album-playback"
        )
        runner_e.state.active_stage = lifecycle_runner.StageName.IMPLEMENTATION.value
        runner_e.state.last_error = "Task execution failed: task_02"
        runner_e.save_state()
        with patch.object(runner_e, "step_implementation", return_value=False):
            rc_e = runner_e.run()

        assert rc_e == 1
        assert runner_e.state.active_stage == lifecycle_runner.StageName.HALTED.value
        state_e = full_auto_mode.read_full_auto_state(repo_e)
        assert state_e["armed"] is False
        assert state_e["completed_epics"] == ["playlist-core"]
        pending_e = _read_pending_decision(repo_e, "album-playback")
        assert (
            "## Ready-to-Land Completed Epics (Partial Queue Recovery)"
            in pending_e["reason"]
        )
        assert "playlist-core" in pending_e["reason"]

    def test_fam_ar_03_disarmed_runner_preserves_baseline_escalation_on_high_risk_fix_plan(
        self,
        tmp_path: Path,
    ) -> None:
        """[FAM-AR-03] Disarmed lifecycle_runner preserves 100% baseline escalation behavior on high-risk fix plans."""
        repo = tmp_path / "repo_ar03"
        epic = "baseline-epic"
        review_md = (
            "# Cross-Model Review\n\n## Round 1\n\n"
            "| ID | Severity | File / Target | Problem | Status |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| CR-01 | Important | `src/queue.py:1` | Debatable trade-off | Open |\n"
        )
        _seed_epic_repo(repo, epic, review_md=review_md)
        assert not (repo / ".devtool" / "state" / "full_auto_mode.json").exists()

        runner = lifecycle_runner.LifecycleRunner(root=repo, epic_slug=epic)
        runner.quota_gate = lambda *_a, **_kw: 0

        triage_r1 = (
            "## Auto-Triage Gate\n\n"
            "- **Action**: AUTO_FIX_ELIGIBLE\n"
            "- **Round**: 1 / 3\n"
            "- **Directive**: 1 Debatable finding.\n"
        )

        def escalate_dispatch(
            cli: str, args: list[str], prompt: str
        ) -> tuple[int, str, str]:
            assert "autonomous_decisions" not in prompt
            summary = {
                "round": 1,
                "status": "ESCALATE",
                "halt_criteria": ["Debatable"],
                "plan_markdown": "",
            }
            return 0, f"```json\n{json.dumps(summary)}\n```\n", ""

        real_run = subprocess.run

        def route_run(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                return real_run(cmd, **kwargs)
            if isinstance(cmd, list) and any(
                "run_external_review.py" in str(c) for c in cmd
            ):
                if "triage" in cmd:
                    return MagicMock(returncode=0, stdout=triage_r1, stderr="")
                return MagicMock(returncode=0, stdout="", stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        with (
            patch("subprocess.run", side_effect=route_run),
            patch.object(runner.dispatcher, "dispatch", side_effect=escalate_dispatch),
            patch.object(
                runner, "_escalate_fix_plan", wraps=runner._escalate_fix_plan
            ) as spy_escalate,
        ):
            ok = runner.step_cross_model_review()

        assert ok is False
        spy_escalate.assert_called_once()
        assert runner.state.active_stage == lifecycle_runner.StageName.HALTED.value
        assert runner.state.halt_reason == "FIX_PLAN_ESCALATE"

        pending = _read_pending_decision(repo, epic)
        assert pending["kind"] == "blocker"
        assert "FIX_PLAN_ESCALATE" in pending["reason"]

        state_dir = repo / ".devtool" / "state"
        assert list(state_dir.glob("full_auto_decisions.*.jsonl")) == []
        assert not (state_dir / "full_auto_mode.json").exists()
        assert (
            "## Autonomous Circuit-Breaker Decisions"
            not in runner.render_final_executive_report()
        )

    def test_fam_fr_03_role21_hard_halt_on_tier1_critical_conflict_disarms_with_zero_code_edits(
        self,
        tmp_path: Path,
    ) -> None:
        """[FAM-FR-03] Role 2.1 HARD_HALT on TIER1_CRITICAL_CONFLICT immediately disarms Full Auto Mode and refuses to apply any code edits."""
        repo = tmp_path / "repo_fr03"
        epic = "playlist-core"
        review_md = (
            "# Cross-Model Review\n\n## Round 1\n\n"
            "| ID | Severity | File / Target | Problem | Status |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| CR-01 | Critical | `shared-contracts/api_contract.md:10` | Requires breaking wire change | Open |\n"
        )
        _seed_epic_repo(repo, epic, review_md=review_md)
        full_auto_mode.arm_full_auto(
            repo, epics=[epic], base_branch="main", ttl_hours=12.0
        )
        initial_head = _git(repo, "rev-parse", "HEAD")

        runner = lifecycle_runner.LifecycleRunner(root=repo, epic_slug=epic)
        runner.quota_gate = lambda *_a, **_kw: 0

        triage_r1 = (
            "## Auto-Triage Gate\n\n"
            "- **Action**: CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)\n"
            "- **Round**: 1 / 3\n"
            "- **Directive**: Shared-contract conflict in read-only shared-contracts/.\n"
        )

        conflict_proof = (
            "Finding requires breaking field rename in read-only shared-contracts/api_contract.md; "
            "no backward-compatible internal adapter satisfies Tier-1 Spec."
        )
        dispatched_personas: list[str] = []

        def conflict_dispatch(
            cli: str, args: list[str], prompt: str
        ) -> tuple[int, str, str]:
            persona, mode = _persona_from_cli_args(cli, args)
            dispatched_personas.append(f"{persona}:{mode}")
            summary = {
                "round": 1,
                "status": "HARD_HALT",
                "halt_criteria": ["TIER1_CRITICAL_CONFLICT"],
                "conflict_proof": conflict_proof,
                "plan_markdown": "",
            }
            return 0, f"Conflict analysis\n```json\n{json.dumps(summary)}\n```\n", ""

        real_run = subprocess.run

        def route_run(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                return real_run(cmd, **kwargs)
            if isinstance(cmd, list) and any(
                "run_external_review.py" in str(c) for c in cmd
            ):
                if "triage" in cmd:
                    return MagicMock(returncode=0, stdout=triage_r1, stderr="")
                return MagicMock(returncode=0, stdout="", stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        with (
            patch("subprocess.run", side_effect=route_run),
            patch.object(runner.dispatcher, "dispatch", side_effect=conflict_dispatch),
        ):
            ok = runner.step_cross_model_review()

        assert ok is False
        assert dispatched_personas == ["ai_architect_reviewer:read-only"]
        assert _git(repo, "rev-parse", "HEAD") == initial_head
        assert runner.state.active_stage == lifecycle_runner.StageName.HALTED.value
        assert runner.state.halt_reason == "TIER1_CRITICAL_CONFLICT"

        fam_state = full_auto_mode.read_full_auto_state(repo)
        assert fam_state["armed"] is False
        assert fam_state["disarmed_reason"] == "TIER1_CRITICAL_CONFLICT"

        pending = _read_pending_decision(repo, epic)
        assert pending["kind"] == "blocker"
        assert conflict_proof in pending["reason"]

    def test_fam_principal_review_armed_arbiter_resolves_conflict_without_human_prompt(
        self,
        tmp_path: Path,
    ) -> None:
        """Armed Principal Review routes domain/critical conflicts to Role 2.1 Arbiter without interactive prompt."""
        repo = tmp_path / "repo_pr_armed"
        epic = "playlist-core"
        _seed_epic_repo(repo, epic)
        full_auto_mode.arm_full_auto(
            repo, epics=[epic], base_branch="main", ttl_hours=12.0
        )

        runner = lifecycle_runner.LifecycleRunner(root=repo, epic_slug=epic)
        triage_r1 = (
            "## Auto-Triage Gate\n\n"
            "- **Action**: AUTO_FIX_ELIGIBLE\n"
            "- **Round**: 1 / 3\n"
            "- **Directive**: Domain conflict on retry backoff strategy.\n"
        )
        triage_r2 = (
            "## Auto-Triage Gate\n\n"
            "- **Action**: AUTO_PASS_CLEAN\n"
            "- **Round**: 2 / 3\n"
            "- **Directive**: 0 findings.\n"
        )

        def pr_dispatch(cli: str, args: list[str], prompt: str) -> tuple[int, str, str]:
            _, mode = _persona_from_cli_args(cli, args)
            if mode == "read-only":
                summary = {
                    "round": 1,
                    "status": "PLANNED",
                    "halt_criteria": [],
                    "autonomous_decisions": [
                        {
                            "trigger": "DOMAIN_OR_CRITICAL_CONFLICT",
                            "reported_location": ".devtool/epic/playlist-core/playlist-core.md:12",
                            "symbol": "retry_backoff_policy",
                            "category": "DESIGN_TRADEOFF",
                            "options": _two_options(),
                            "selected_option": "B",
                            "rationale": "Capped exponential backoff preserves latency SLA.",
                            "contract_gap_note": None,
                        }
                    ],
                    "plan_markdown": "# Principal Fix Plan Round 1\n\n- Use capped exponential backoff.\n",
                }
                return 0, f"```json\n{json.dumps(summary)}\n```\n", ""
            return 0, "revised", ""

        real_run = subprocess.run

        def route_run(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                return real_run(cmd, **kwargs)
            if isinstance(cmd, list) and any(
                "run_external_review.py" in str(c) for c in cmd
            ):
                if "triage" in cmd:
                    out = triage_r1 if runner.state.principal_round == 1 else triage_r2
                    return MagicMock(returncode=0, stdout=out, stderr="")
                return MagicMock(returncode=0, stdout="", stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        with (
            patch("subprocess.run", side_effect=route_run),
            patch.object(runner.dispatcher, "dispatch", side_effect=pr_dispatch),
            patch.object(runner, "prompt_human_principal_fixes") as mock_human_prompt,
        ):
            ok = runner.step_principal_review()

        assert ok is True
        mock_human_prompt.assert_not_called()
        assert (
            runner.state.active_stage == lifecycle_runner.StageName.IMPLEMENTATION.value
        )
        records = _read_ledger_lines(repo, epic)
        assert len(records) == 1
        assert records[0]["decision_id"] == "FAD-01"
        assert records[0]["stage"] == "principal_review"

    def test_fam_queue_coordinator_stacks_multi_parent_epics_and_emits_unified_gate5_report(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """Multi-epic run_full_auto_queue orders topologically, builds combined stacked base, suppresses intermediate Finish banners, auto-disarms, and emits Unified Gate 5 report."""
        repo = tmp_path / "repo_queue"
        _init_git_repo(repo, branch="main")

        # Seed three packaged epics: core_auth, playlist_core, album_playback (depends on both)
        for epic_dir_name, deps in (
            ("core_auth", "none"),
            ("playlist_core", "none"),
            ("album_playback", "core_auth, playlist_core"),
        ):
            e_dir = repo / ".devtool" / "epic" / epic_dir_name
            e_dir.mkdir(parents=True, exist_ok=True)
            (e_dir / f"{epic_dir_name}.md").write_text(
                f"# {epic_dir_name}\n\n- **Status**: In Progress\n- **Depends on epic**: {deps}\n",
                encoding="utf-8",
            )
            (e_dir / "task_01_impl.md").write_text(
                f'---\nid: "task_01_impl"\nstatus: "todo"\nepic: "{epic_dir_name.replace("_", "-")}"\n---\n\n# Task 01\n',
                encoding="utf-8",
            )
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "[QUEUE] Seed three epics")
        main_sha_before = _git(repo, "rev-parse", "main")

        full_auto_mode.arm_full_auto(
            repo,
            epics=["core-auth", "playlist-core", "album-playback"],
            base_branch="main",
            ttl_hours=12.0,
        )

        execution_order: list[str] = []
        suppress_flags: list[bool] = []

        base_runner_cls: Any = lifecycle_runner.LifecycleRunner

        class _FakeQueueRunner(base_runner_cls):
            def run(
                self,
                resume: bool = False,
                confirm_fixes: bool = False,
                reject_fixes: bool = False,
                reset_stage: str | None = None,
                dry_run: bool = False,
                suppress_intermediate_finish: bool = False,
            ) -> int:
                execution_order.append(self.epic_slug)
                suppress_flags.append(suppress_intermediate_finish)
                # Simulate task completion + distinct file commit + Gate 4 PASS receipt in epic worktree
                mod_file = self.root / f"{self.epic_slug}_feature.py"
                mod_file.write_text(f"EPIC = {self.epic_slug!r}\n", encoding="utf-8")
                t_file = (
                    self.root / ".devtool" / "epic" / self.epic_slug / "task_01_impl.md"
                )
                t_file.write_text(
                    t_file.read_text(encoding="utf-8").replace(
                        'status: "todo"', 'status: "done"'
                    ),
                    encoding="utf-8",
                )
                _git(self.root, "add", "-A")
                _git(
                    self.root,
                    "commit",
                    "-q",
                    "-m",
                    f"[{self.epic_slug.upper()}] Complete",
                )
                head_sha = _git(self.root, "rev-parse", "HEAD")

                receipt = self.root / "build" / "quality" / "gate4_receipt.json"
                receipt.parent.mkdir(parents=True, exist_ok=True)
                receipt.write_text(
                    json.dumps(
                        {
                            "status": "PASS",
                            "profile": "epic",
                            "gate4_complete": True,
                            "repository_sha": head_sha,
                        }
                    )
                    + "\n",
                    encoding="utf-8",
                )

                if self.epic_slug == "playlist_core":
                    full_auto_mode.log_decision(
                        self.root,
                        "playlist-core",
                        {
                            "stage": "cross_model_review",
                            "round": 1,
                            "trigger": "FIX_LOOP",
                            "reported_location": "src/queue.py:44",
                            "symbol": "reorder_queue",
                            "category": "ORDERING_INVARIANT",
                            "decided_by_persona": "ai_architect_reviewer",
                            "options": _two_options(),
                            "selected_option": "B",
                            "rationale": "Preserves Tier-1 queue ordering invariant",
                        },
                        commit_sha=head_sha,
                    )

                self.state.last_commit_sha = head_sha
                self.state.active_stage = (
                    lifecycle_runner.StageName.AWAITING_FINISH.value
                )
                self.save_state()
                self._maybe_complete_full_auto_epic()
                return 0

        # Pass intentionally unsorted order to verify topological ordering puts child last!
        rc = lifecycle_runner.run_full_auto_queue(
            root=repo,
            epics=["album-playback", "core-auth", "playlist-core"],
            config=lifecycle_runner.RunnerConfig(base_branch="main"),
            runner_factory=_FakeQueueRunner,
        )
        out = capsys.readouterr().out

        assert rc == 0
        assert execution_order == ["core_auth", "playlist_core", "album_playback"]
        assert all(suppress_flags)

        # Verify git ancestry: both parents are ancestors of epic/album-playback
        for parent_branch in ("epic/core-auth", "epic/playlist-core"):
            anc = subprocess.run(
                [
                    "git",
                    "merge-base",
                    "--is-ancestor",
                    parent_branch,
                    "epic/album-playback",
                ],
                cwd=repo,
                capture_output=True,
                check=False,
            )
            assert anc.returncode == 0, (
                f"{parent_branch} not ancestor of epic/album-playback"
            )

        # Base branch untouched
        assert _git(repo, "rev-parse", "main") == main_sha_before

        fam_state = full_auto_mode.read_full_auto_state(repo)
        assert fam_state["armed"] is False
        assert fam_state["disarmed_reason"] == "gate5_reached"
        assert fam_state["completed_epics"] == [
            "core-auth",
            "playlist-core",
            "album-playback",
        ]
        assert "album-playback" in fam_state["stacked_bases"]

        assert "Unified Gate 5" in out
        assert "epic/core-auth -> epic/playlist-core -> epic/album-playback" in out
        assert "FAD-01" in out
        assert "Preserves Tier-1 queue ordering invariant" in out

    def test_fam_cli_epics_option_and_cyclic_dag_hard_halt(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """CLI --epics dispatches run_full_auto_queue and cyclic Depends on epic halts with CYCLIC_OR_BROKEN_DAG."""
        repo = tmp_path / "repo_cycle"
        _init_git_repo(repo, branch="main")
        for epic_dir_name, dep in (("epic_a", "epic_b"), ("epic_b", "epic_a")):
            e_dir = repo / ".devtool" / "epic" / epic_dir_name
            e_dir.mkdir(parents=True, exist_ok=True)
            (e_dir / f"{epic_dir_name}.md").write_text(
                f"# {epic_dir_name}\n\n- **Status**: In Progress\n- **Depends on epic**: {dep}\n",
                encoding="utf-8",
            )
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "[CYCLE] Seed cyclic epics")

        full_auto_mode.arm_full_auto(
            repo, epics=["epic-a", "epic-b"], base_branch="main", ttl_hours=12.0
        )

        rc = lifecycle_runner.main(
            ["--epics", "epic-a,epic-b", "--base", "main", "--root", str(repo)]
        )
        out = capsys.readouterr().out

        assert rc == 1
        assert "CYCLIC_OR_BROKEN_DAG" in out
        fam_state = full_auto_mode.read_full_auto_state(repo)
        assert fam_state["armed"] is False
        assert fam_state["disarmed_reason"] == "CYCLIC_OR_BROKEN_DAG"

    def test_fam_arbiter_rejects_invalid_planned_payload_fail_closed(
        self,
        tmp_path: Path,
    ) -> None:
        """Role 2.1 PLANNED response without valid autonomous_decisions fails closed with HARD_HALT and zero Role 2.3 calls."""
        repo = tmp_path / "repo_invalid_arbiter"
        epic = "playlist-core"
        _seed_epic_repo(repo, epic)
        full_auto_mode.arm_full_auto(
            repo, epics=[epic], base_branch="main", ttl_hours=12.0
        )

        runner = lifecycle_runner.LifecycleRunner(root=repo, epic_slug=epic)
        runner.quota_gate = lambda *_a, **_kw: 0
        triage_cb = (
            "## Auto-Triage Gate\n\n"
            "- **Action**: CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)\n"
            "- **Round**: 1 / 3\n"
            "- **Directive**: Shared-contract conflict.\n"
        )
        dispatches: list[str] = []

        def bad_arbiter_dispatch(
            cli: str, args: list[str], prompt: str
        ) -> tuple[int, str, str]:
            persona, _ = _persona_from_cli_args(cli, args)
            dispatches.append(persona)
            summary = {
                "round": 1,
                "status": "PLANNED",
                "halt_criteria": [],
                "autonomous_decisions": [],
                "plan_markdown": "# Missing decisions\n",
            }
            return 0, f"```json\n{json.dumps(summary)}\n```\n", ""

        real_run = subprocess.run

        def route_run(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                return real_run(cmd, **kwargs)
            if isinstance(cmd, list) and any(
                "run_external_review.py" in str(c) for c in cmd
            ):
                if "triage" in cmd:
                    return MagicMock(returncode=0, stdout=triage_cb, stderr="")
                return MagicMock(returncode=0, stdout="", stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        with (
            patch("subprocess.run", side_effect=route_run),
            patch.object(
                runner.dispatcher, "dispatch", side_effect=bad_arbiter_dispatch
            ),
        ):
            ok = runner.step_cross_model_review()

        assert ok is False
        assert dispatches == ["ai_architect_reviewer"]
        assert runner.state.active_stage == lifecycle_runner.StageName.HALTED.value
        assert runner.state.halt_reason == "TIER1_CRITICAL_CONFLICT"
        fam_state = full_auto_mode.read_full_auto_state(repo)
        assert fam_state["armed"] is False
        assert fam_state["disarmed_reason"] == "TIER1_CRITICAL_CONFLICT"
        assert "INVALID_ARBITER_PAYLOAD" in _read_pending_decision(repo, epic)["reason"]

    def test_fam_round4_convergence_pass_succeeds_and_auto_disarms(
        self,
        tmp_path: Path,
    ) -> None:
        """Post-Round-3 Arbiter Convergence Pass converges cleanly on Round 4 (--force) with real triage output and auto-disarms at Gate 5."""
        repo = tmp_path / "repo_r4_pass"
        epic = "playlist-core"
        review_md = (
            f"# Cross-Model Review: {epic}\n\n"
            + _format_review_round(
                1,
                verdict="CHANGES REQUIRED",
                rows=[
                    (
                        1,
                        "Important",
                        "src/queue.py:5",
                        "Initial edge case",
                        "fixed in 1111111",
                    )
                ],
                sha="1111111",
            )
            + _format_review_round(
                2,
                verdict="CHANGES REQUIRED",
                rows=[
                    (
                        1,
                        "Important",
                        "src/queue.py:8",
                        "Second edge case",
                        "fixed in 2222222",
                    )
                ],
                sha="2222222",
            )
        )
        _seed_epic_repo(repo, epic, review_md=review_md)
        _seed_three_round_cap(repo)
        full_auto_mode.arm_full_auto(
            repo, epics=[epic], base_branch="main", ttl_hours=12.0
        )

        runner = lifecycle_runner.LifecycleRunner(root=repo, epic_slug=epic)
        runner.quota_gate = lambda *_a, **_kw: 0
        runner.state.cross_model_round = 2

        run_cmds: list[list[str]] = []

        def r4_dispatch(cli: str, args: list[str], prompt: str) -> tuple[int, str, str]:
            persona, _ = _persona_from_cli_args(cli, args)
            if persona == "ai_architect_reviewer":
                summary = {
                    "round": 3,
                    "status": "PLANNED",
                    "halt_criteria": [],
                    "autonomous_decisions": [
                        {
                            "trigger": "MAX_ROUNDS_CRITICAL_REMAINING",
                            "reported_location": "src/queue.py:12",
                            "symbol": "reorder_queue",
                            "category": "CONCURRENCY_SAFETY",
                            "options": _two_options(),
                            "selected_option": "B",
                            "rationale": "Converge Critical concurrency issue on single extra pass.",
                            "contract_gap_note": None,
                        }
                    ],
                    "plan_markdown": "# Convergence Plan Round 3\n",
                }
                return 0, f"```json\n{json.dumps(summary)}\n```\n", ""
            if "gate4-verifier" in prompt:
                head_sha = _git(repo, "rev-parse", "HEAD")
                verdict = {
                    "candidate_sha": head_sha,
                    "verdict": "PASS",
                    "audit_exit": 0,
                    "quality_check_report": "ok",
                    "failures": [],
                }
                return 0, f"```json\n{json.dumps(verdict)}\n```\n", ""
            (repo / "src" / "queue.py").write_text(
                "def reorder_queue(items):\n    return list(dict.fromkeys(items))\n",
                encoding="utf-8",
            )
            _git(repo, "add", "src/queue.py")
            _git(repo, "commit", "-q", "-m", "[PLAYLIST-CORE] Round 3 convergence fix")
            return 0, '{"status": "FIXED"}', ""

        real_run = subprocess.run

        def route_run(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                return real_run(cmd, **kwargs)
            if isinstance(cmd, list) and any(
                "run_external_review.py" in str(c) for c in cmd
            ):
                if "run" in cmd:
                    run_cmds.append([str(c) for c in cmd])
                    rev_file = repo / ".devtool" / "epic" / epic / "review_results.md"
                    rnd = runner.state.cross_model_round
                    if rnd == 3:
                        with rev_file.open("a", encoding="utf-8") as fh:
                            fh.write(
                                "\n"
                                + _format_review_round(
                                    3,
                                    verdict="CHANGES REQUIRED",
                                    rows=[
                                        (
                                            1,
                                            "Critical",
                                            "src/queue.py:12",
                                            "Critical concurrency issue",
                                            "",
                                        )
                                    ],
                                    sha="3333333",
                                )
                            )
                        return MagicMock(returncode=1, stdout="", stderr="")
                    # Mark Round 3 row fixed and append clean Round 4 PASS
                    text = rev_file.read_text(encoding="utf-8").replace(
                        "| Critical concurrency issue |  |",
                        "| Critical concurrency issue | fixed in 4444444 |",
                    )
                    rev_file.write_text(
                        text
                        + "\n"
                        + _format_review_round(
                            4, verdict="PASS", rows=(), sha="4444444"
                        ),
                        encoding="utf-8",
                    )
                    return MagicMock(returncode=0, stdout="", stderr="")
                if "triage" in cmd:
                    out = _run_real_triage(repo, epic, kind="code", max_rounds=3)
                    return MagicMock(returncode=0, stdout=out, stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        with (
            patch("subprocess.run", side_effect=route_run),
            patch.object(runner.dispatcher, "dispatch", side_effect=r4_dispatch),
            patch.object(runner, "_run_scoped_tests", return_value=(True, "ok")),
            patch.object(runner, "run_intermediate_check", return_value=(True, "ok")),
        ):
            ok = runner.step_cross_model_review()

        assert ok is True
        assert len(run_cmds) == 2
        assert "--force" in run_cmds[1]
        assert (
            runner.state.active_stage
            == lifecycle_runner.StageName.AWAITING_FINISH.value
        )
        fam_state = full_auto_mode.read_full_auto_state(repo)
        assert fam_state["arbiter_extra_round_used"].get(epic) is True
        assert fam_state["armed"] is False
        assert fam_state["disarmed_reason"] == "gate5_reached"

    def test_fam_ec_03_round4_fix_loop_incomplete_fix_halts_with_zero_round4_dispatches(
        self,
        tmp_path: Path,
    ) -> None:
        """[FAM-EC-03] Round 4 CIRCUIT_BREAKER_HALT (FIX_LOOP) ([INCOMPLETE_FIX]) halts immediately with zero Round 4 Role 2.1/2.3 dispatches, and Round 3 non-MAX_ROUNDS cb checks extra-round cap up front."""
        # (a) Cross-Model Review: Round 3 MAX_ROUNDS -> Round 4 FIX_LOOP ([INCOMPLETE_FIX]) via real triage
        repo = tmp_path / "repo_ec03_r4_fix_loop"
        epic = "playlist-core"
        review_md = (
            f"# Cross-Model Review: {epic}\n\n"
            + _format_review_round(
                1,
                verdict="CHANGES REQUIRED",
                rows=[
                    (
                        1,
                        "Important",
                        "src/queue.py:5",
                        "Initial edge case",
                        "fixed in 1111111",
                    )
                ],
                sha="1111111",
            )
            + _format_review_round(
                2,
                verdict="CHANGES REQUIRED",
                rows=[
                    (
                        1,
                        "Important",
                        "src/queue.py:8",
                        "Second edge case",
                        "fixed in 2222222",
                    )
                ],
                sha="2222222",
            )
        )
        _seed_epic_repo(repo, epic, review_md=review_md)
        _seed_three_round_cap(repo)
        full_auto_mode.arm_full_auto(
            repo, epics=[epic], base_branch="main", ttl_hours=12.0
        )

        runner = lifecycle_runner.LifecycleRunner(root=repo, epic_slug=epic)
        runner.quota_gate = lambda *_a, **_kw: 0
        runner.state.cross_model_round = 2  # Next iteration executes Round 3

        dispatches: list[tuple[int, str]] = []
        decision_rounds: list[int] = []

        def r4_fix_loop_dispatch(
            cli: str, args: list[str], prompt: str
        ) -> tuple[int, str, str]:
            persona, _ = _persona_from_cli_args(cli, args)
            dispatches.append((runner.state.cross_model_round, persona))
            if persona == "ai_architect_reviewer":
                summary = {
                    "round": runner.state.cross_model_round,
                    "status": "PLANNED",
                    "halt_criteria": [],
                    "autonomous_decisions": [
                        {
                            "trigger": "MAX_ROUNDS_CRITICAL_REMAINING",
                            "reported_location": "src/queue.py:12",
                            "symbol": "reorder_queue",
                            "category": "CONCURRENCY_SAFETY",
                            "options": _two_options(),
                            "selected_option": "B",
                            "rationale": "Single post-Round-3 Arbiter convergence attempt.",
                            "contract_gap_note": None,
                        }
                    ],
                    "plan_markdown": "# Fix Plan Round 3\n\n- Guard reorder_queue.\n",
                }
                return 0, f"```json\n{json.dumps(summary)}\n```\n", ""
            (repo / "src" / "queue.py").write_text(
                "def reorder_queue(items):\n    return tuple(items)\n",
                encoding="utf-8",
            )
            return 0, '{"status": "FIXED"}', ""

        real_run = subprocess.run

        def route_run(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                return real_run(cmd, **kwargs)
            if isinstance(cmd, list) and any(
                "run_external_review.py" in str(c) for c in cmd
            ):
                if "run" in cmd:
                    rev_file = repo / ".devtool" / "epic" / epic / "review_results.md"
                    rnd = runner.state.cross_model_round
                    if rnd == 3:
                        with rev_file.open("a", encoding="utf-8") as fh:
                            fh.write(
                                "\n"
                                + _format_review_round(
                                    3,
                                    verdict="CHANGES REQUIRED",
                                    rows=[
                                        (
                                            1,
                                            "Critical",
                                            "src/queue.py:12",
                                            "Unresolved Critical race condition",
                                            "",
                                        )
                                    ],
                                    sha="3333333",
                                )
                            )
                    else:
                        text = rev_file.read_text(encoding="utf-8").replace(
                            "| Unresolved Critical race condition |  |",
                            "| Unresolved Critical race condition | fixed in 3333334 |",
                        )
                        rev_file.write_text(
                            text
                            + "\n"
                            + _format_review_round(
                                rnd,
                                verdict="CHANGES REQUIRED",
                                rows=[
                                    (
                                        1,
                                        "Critical",
                                        "src/queue.py:12",
                                        "[INCOMPLETE_FIX] Critical race condition",
                                        "",
                                    )
                                ],
                                sha="4444444",
                            ),
                            encoding="utf-8",
                        )
                    return MagicMock(returncode=1, stdout="", stderr="")
                if "triage" in cmd:
                    out = _run_real_triage(repo, epic, kind="code", max_rounds=3)
                    return MagicMock(returncode=0, stdout=out, stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        def spy_record_decisions(round_num: int) -> None:
            decision_rounds.append(round_num)

        with (
            patch("subprocess.run", side_effect=route_run),
            patch.object(
                runner.dispatcher, "dispatch", side_effect=r4_fix_loop_dispatch
            ),
            patch.object(
                runner, "_record_review_decisions", side_effect=spy_record_decisions
            ),
            patch.object(runner, "_run_scoped_tests", return_value=(True, "ok")),
            patch.object(runner, "run_intermediate_check", return_value=(True, "ok")),
        ):
            ok = runner.step_cross_model_review()

        assert ok is False
        assert runner.state.cross_model_round == 4
        # Strictly Round 3 Role 2.1 + Role 2.3; zero Round 4 dispatches and zero Round 4 decision rewrites!
        assert dispatches == [(3, "ai_architect_reviewer"), (3, "programmer")]
        assert decision_rounds == [3]
        assert runner.state.active_stage == lifecycle_runner.StageName.HALTED.value
        assert runner.state.halt_reason == "PIVOT_EXHAUSTED_FIX_LOOP"
        fam_state = full_auto_mode.read_full_auto_state(repo)
        assert fam_state["armed"] is False
        assert fam_state["disarmed_reason"] == "PIVOT_EXHAUSTED_FIX_LOOP"

        # (b) Round 3 non-MAX_ROUNDS cb halts BEFORE _draft_fix_plan if extra round was already consumed
        repo_b = tmp_path / "repo_ec03_r3_upfront"
        review_b = (
            f"# Cross-Model Review: {epic}\n\n"
            + _format_review_round(
                1,
                verdict="CHANGES REQUIRED",
                rows=[
                    (
                        1,
                        "Important",
                        "src/queue.py:5",
                        "Minor check",
                        "fixed in 1111111",
                    )
                ],
                sha="1111111",
            )
            + _format_review_round(
                2,
                verdict="CHANGES REQUIRED",
                rows=[
                    (
                        1,
                        "Important",
                        "src/queue.py:8",
                        "Second check",
                        "fixed in 2222222",
                    )
                ],
                sha="2222222",
            )
        )
        _seed_epic_repo(repo_b, epic, review_md=review_b)
        _seed_three_round_cap(repo_b)
        full_auto_mode.arm_full_auto(
            repo_b, epics=[epic], base_branch="main", ttl_hours=12.0
        )
        assert full_auto_mode.consume_arbiter_extra_round(repo_b, epic) is True
        runner_b = lifecycle_runner.LifecycleRunner(root=repo_b, epic_slug=epic)
        runner_b.quota_gate = lambda *_a, **_kw: 0
        runner_b.state.cross_model_round = 2
        dispatches_b: list[str] = []

        def route_run_b(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                return real_run(cmd, **kwargs)
            if isinstance(cmd, list) and any(
                "run_external_review.py" in str(c) for c in cmd
            ):
                if "run" in cmd:
                    rev_file = repo_b / ".devtool" / "epic" / epic / "review_results.md"
                    with rev_file.open("a", encoding="utf-8") as fh:
                        fh.write(
                            "\n"
                            + _format_review_round(
                                3,
                                verdict="CHANGES REQUIRED",
                                rows=[
                                    (
                                        1,
                                        "Important",
                                        "shared-contracts/api_contract.md:10",
                                        "Breaking shared-contracts wire change",
                                        "",
                                    )
                                ],
                                sha="3333333",
                            )
                        )
                    return MagicMock(returncode=1, stdout="", stderr="")
                if "triage" in cmd:
                    out = _run_real_triage(repo_b, epic, kind="code", max_rounds=3)
                    assert "CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)" in out
                    return MagicMock(returncode=0, stdout=out, stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        def unexpected_dispatch_b(
            _cli: str, _args: list[str], _prompt: str
        ) -> tuple[int, str, str]:
            dispatches_b.append("called")
            return 0, "", ""

        with (
            patch("subprocess.run", side_effect=route_run_b),
            patch.object(
                runner_b.dispatcher,
                "dispatch",
                side_effect=unexpected_dispatch_b,
            ),
        ):
            ok_b = runner_b.step_cross_model_review()

        assert ok_b is False
        assert dispatches_b == []
        assert runner_b.state.active_stage == lifecycle_runner.StageName.HALTED.value
        assert runner_b.state.halt_reason == "PIVOT_EXHAUSTED_FIX_LOOP"
        assert full_auto_mode.read_full_auto_state(repo_b)["armed"] is False

        # (c) Principal Review: Round 3 FIX_LOOP -> Round 4 FIX_LOOP ([INCOMPLETE_FIX]) halts with zero Round 4 dispatches
        repo_c = tmp_path / "repo_ec03_pr_r4_fix_loop"
        epic_dir_c = _seed_epic_repo(repo_c, epic)
        pr_file_c = epic_dir_c / "principal_review.md"
        pr_file_c.write_text(
            f"# Principal Review: {epic}\n\n"
            + _format_review_round(
                1,
                verdict="CHANGES REQUIRED",
                rows=[
                    (
                        1,
                        "Important",
                        f".devtool/epic/{epic}/{epic}.md:5",
                        "Initial HLD ambiguity",
                        "fixed in 1111111",
                    )
                ],
                sha="1111111",
            )
            + _format_review_round(
                2,
                verdict="CHANGES REQUIRED",
                rows=[
                    (
                        1,
                        "Important",
                        f".devtool/epic/{epic}/{epic}.md:10",
                        "Retry policy mismatch",
                        "fixed in 2222222",
                    )
                ],
                sha="2222222",
            ),
            encoding="utf-8",
        )
        _git(repo_c, "add", "-A")
        _git(
            repo_c, "commit", "-q", "-m", "[PLAYLIST-CORE] Seed principal review rounds"
        )
        _seed_three_round_cap(repo_c)
        full_auto_mode.arm_full_auto(
            repo_c, epics=[epic], base_branch="main", ttl_hours=12.0
        )
        runner_c = lifecycle_runner.LifecycleRunner(root=repo_c, epic_slug=epic)
        runner_c.state.principal_round = 2
        pr_dispatches: list[tuple[int, str]] = []

        def pr_r4_dispatch(
            cli: str, args: list[str], prompt: str
        ) -> tuple[int, str, str]:
            _, mode = _persona_from_cli_args(cli, args)
            pr_dispatches.append((runner_c.state.principal_round, mode))
            if mode == "read-only":
                summary = {
                    "round": runner_c.state.principal_round,
                    "status": "PLANNED",
                    "halt_criteria": [],
                    "autonomous_decisions": [
                        {
                            "trigger": "FIX_LOOP",
                            "reported_location": ".devtool/epic/playlist-core/playlist-core.md:10",
                            "symbol": "retry_policy",
                            "category": "DESIGN_TRADEOFF",
                            "options": _two_options(),
                            "selected_option": "B",
                            "rationale": "Single post-Round-3 Principal convergence pivot.",
                            "contract_gap_note": None,
                        }
                    ],
                    "plan_markdown": "# Principal Plan Round 3\n",
                }
                return 0, f"```json\n{json.dumps(summary)}\n```\n", ""
            return 0, "revised", ""

        def route_run_c(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                return real_run(cmd, **kwargs)
            if isinstance(cmd, list) and any(
                "run_external_review.py" in str(c) for c in cmd
            ):
                if "run" in cmd:
                    rnd = runner_c.state.principal_round
                    if rnd == 3:
                        with pr_file_c.open("a", encoding="utf-8") as fh:
                            fh.write(
                                "\n"
                                + _format_review_round(
                                    3,
                                    verdict="CHANGES REQUIRED",
                                    rows=[
                                        (
                                            1,
                                            "Important",
                                            f".devtool/epic/{epic}/{epic}.md:10",
                                            "[INCOMPLETE_FIX] Retry policy mismatch",
                                            "",
                                        )
                                    ],
                                    sha="3333333",
                                )
                            )
                    else:
                        text = pr_file_c.read_text(encoding="utf-8").replace(
                            "| [INCOMPLETE_FIX] Retry policy mismatch |  |",
                            "| [INCOMPLETE_FIX] Retry policy mismatch | fixed in 3333334 |",
                        )
                        pr_file_c.write_text(
                            text
                            + "\n"
                            + _format_review_round(
                                rnd,
                                verdict="CHANGES REQUIRED",
                                rows=[
                                    (
                                        1,
                                        "Important",
                                        f".devtool/epic/{epic}/{epic}.md:10",
                                        "[INCOMPLETE_FIX] Retry policy mismatch persists",
                                        "",
                                    )
                                ],
                                sha="4444444",
                            ),
                            encoding="utf-8",
                        )
                    return MagicMock(returncode=1, stdout="", stderr="")
                if "triage" in cmd:
                    out = _run_real_triage(repo_c, epic, kind="principal", max_rounds=3)
                    assert "CIRCUIT_BREAKER_HALT (FIX_LOOP)" in out
                    return MagicMock(returncode=0, stdout=out, stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        with (
            patch("subprocess.run", side_effect=route_run_c),
            patch.object(runner_c.dispatcher, "dispatch", side_effect=pr_r4_dispatch),
        ):
            ok_c = runner_c.step_principal_review()

        assert ok_c is False
        assert runner_c.state.principal_round == 4
        assert pr_dispatches == [(3, "read-only"), (3, "write")]
        assert runner_c.state.active_stage == lifecycle_runner.StageName.HALTED.value
        assert runner_c.state.halt_reason == "PIVOT_EXHAUSTED_FIX_LOOP"
        assert full_auto_mode.read_full_auto_state(repo_c)["armed"] is False

    def test_fam_queue_requires_armed_epic_enforces_ttl_and_stops_on_mid_queue_off(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """run_full_auto_queue enforces TTL before armed check, refuses disarmed/unselected or mid-queue /full-auto-off epics, and never disarms unrelated active queues."""
        # (a) Unselected queue fails closed without creating worktrees or disarming unrelated active queue
        repo_a = tmp_path / "repo_queue_unselected"
        _init_git_repo(repo_a, branch="main")
        for epic_dir_name in ("core_auth", "playlist_core"):
            e_dir = repo_a / ".devtool" / "epic" / epic_dir_name
            e_dir.mkdir(parents=True, exist_ok=True)
            (e_dir / f"{epic_dir_name}.md").write_text(
                f"# {epic_dir_name}\n\n- **Status**: In Progress\n- **Depends on epic**: none\n",
                encoding="utf-8",
            )
        _git(repo_a, "add", "-A")
        _git(repo_a, "commit", "-q", "-m", "[QUEUE] Seed epics")

        full_auto_mode.arm_full_auto(
            repo_a, epics=["unrelated-active"], base_branch="main", ttl_hours=12.0
        )
        invoked_a: list[str] = []

        def fail_factory_a(*_a: Any, **_kw: Any) -> Any:
            invoked_a.append("called")
            raise AssertionError("Runner should never be instantiated for unarmed epic")

        rc_a = lifecycle_runner.run_full_auto_queue(
            root=repo_a,
            epics=["core-auth", "playlist-core"],
            config=lifecycle_runner.RunnerConfig(base_branch="main"),
            runner_factory=fail_factory_a,
        )
        out_a = capsys.readouterr().out
        assert rc_a == 1
        assert "FULL_AUTO_NOT_ARMED" in out_a
        assert "gate5_reached" not in out_a
        assert invoked_a == []
        assert not (repo_a / ".worktrees").exists()
        state_a = full_auto_mode.read_full_auto_state(repo_a)
        assert state_a["armed"] is True
        assert state_a["target_epics"] == ["unrelated-active"]

        # (b) Expired TTL on armed queued epic runs enforce_ttl_or_halt before is_full_auto_armed
        repo_b = tmp_path / "repo_queue_ttl"
        _init_git_repo(repo_b, branch="main")
        e_dir_b = repo_b / ".devtool" / "epic" / "core_auth"
        e_dir_b.mkdir(parents=True, exist_ok=True)
        (e_dir_b / "core_auth.md").write_text(
            "# core_auth\n\n- **Status**: In Progress\n- **Depends on epic**: none\n",
            encoding="utf-8",
        )
        _git(repo_b, "add", "-A")
        _git(repo_b, "commit", "-q", "-m", "[QUEUE] Seed core_auth")
        full_auto_mode.arm_full_auto(
            repo_b,
            epics=["core-auth"],
            base_branch="main",
            ttl_hours=2.0,
            now_utc=datetime.now(timezone.utc) - timedelta(hours=3),
        )

        rc_b = lifecycle_runner.run_full_auto_queue(
            root=repo_b,
            epics=["core-auth"],
            config=lifecycle_runner.RunnerConfig(base_branch="main"),
            runner_factory=fail_factory_a,
        )
        out_b = capsys.readouterr().out
        assert rc_b == 1
        assert "TTL_EXPIRED" in out_b
        assert not (repo_b / ".worktrees").exists()
        state_b = full_auto_mode.read_full_auto_state(repo_b)
        assert state_b["armed"] is False
        assert state_b["disarmed_reason"] == "TTL_EXPIRED"

        # (c) Mid-queue /full-auto-off after Epic 1 halts before Epic 2 worktree creation
        repo_c = tmp_path / "repo_queue_mid_off"
        _init_git_repo(repo_c, branch="main")
        for epic_dir_name in ("core_auth", "playlist_core"):
            e_dir = repo_c / ".devtool" / "epic" / epic_dir_name
            e_dir.mkdir(parents=True, exist_ok=True)
            (e_dir / f"{epic_dir_name}.md").write_text(
                f"# {epic_dir_name}\n\n- **Status**: In Progress\n- **Depends on epic**: none\n",
                encoding="utf-8",
            )
        _git(repo_c, "add", "-A")
        _git(repo_c, "commit", "-q", "-m", "[QUEUE] Seed two independent epics")
        full_auto_mode.arm_full_auto(
            repo_c,
            epics=["core-auth", "playlist-core"],
            base_branch="main",
            ttl_hours=12.0,
        )

        ran_epics: list[str] = []
        base_runner_cls: Any = lifecycle_runner.LifecycleRunner

        class _MidOffRunner(base_runner_cls):
            def run(self, *_a: Any, **_kw: Any) -> int:
                ran_epics.append(self.epic_slug)
                self.state.last_commit_sha = _git(self.root, "rev-parse", "HEAD")
                self.state.active_stage = (
                    lifecycle_runner.StageName.AWAITING_FINISH.value
                )
                self.save_state()
                self._maybe_complete_full_auto_epic()
                # Simulate user invoking /full-auto-off right after Epic 1 completes
                full_auto_mode.disarm_full_auto(repo_c, reason="manual_off")
                return 0

        rc_c = lifecycle_runner.run_full_auto_queue(
            root=repo_c,
            epics=["core-auth", "playlist-core"],
            config=lifecycle_runner.RunnerConfig(base_branch="main"),
            runner_factory=_MidOffRunner,
        )
        out_c = capsys.readouterr().out
        assert rc_c == 1
        assert ran_epics == ["core_auth"]
        assert "FULL_AUTO_NOT_ARMED" in out_c
        assert "gate5_reached" not in out_c
        assert not (repo_c / ".worktrees" / "playlist_core").exists()
        state_c = full_auto_mode.read_full_auto_state(repo_c)
        assert state_c["armed"] is False
        assert state_c["disarmed_reason"] == "manual_off"

    def test_fam_halt_queue_with_recovery_preserves_unrelated_armed_queue_on_cycle(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """Cyclic --epics on unselected slugs halts without disarming an unrelated active Full Auto queue."""
        repo = tmp_path / "repo_unrelated_cycle"
        _init_git_repo(repo, branch="main")
        for epic_dir_name, dep in (
            ("unrelated_a", "unrelated_b"),
            ("unrelated_b", "unrelated_a"),
        ):
            e_dir = repo / ".devtool" / "epic" / epic_dir_name
            e_dir.mkdir(parents=True, exist_ok=True)
            (e_dir / f"{epic_dir_name}.md").write_text(
                f"# {epic_dir_name}\n\n- **Status**: In Progress\n- **Depends on epic**: {dep}\n",
                encoding="utf-8",
            )
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "[CYCLE] Seed unrelated cyclic epics")

        full_auto_mode.arm_full_auto(
            repo,
            epics=["playlist-core", "album-playback"],
            base_branch="main",
            ttl_hours=12.0,
        )

        rc = lifecycle_runner.main(
            [
                "--epics",
                "unrelated-a,unrelated-b",
                "--base",
                "main",
                "--root",
                str(repo),
            ]
        )
        out = capsys.readouterr().out
        assert rc == 1
        assert "CYCLIC_OR_BROKEN_DAG" in out
        fam_state = full_auto_mode.read_full_auto_state(repo)
        assert fam_state["armed"] is True
        assert fam_state["target_epics"] == ["playlist-core", "album-playback"]

    def test_fam_fix_loop_cb_normalizes_incomplete_fix_and_fails_closed_on_evaded_trigger(
        self,
        tmp_path: Path,
    ) -> None:
        """Mechanical FIX_LOOP circuit breaker normalizes INCOMPLETE_FIX/NEW_REGRESSION to FIX_LOOP for pivot caps and fails closed with INVALID_ARBITER_PAYLOAD if no FIX_LOOP entry is returned."""
        # (a) INCOMPLETE_FIX in Round 1 + NEW_REGRESSION in Round 2 both normalize to FIX_LOOP and enforce +1 pivot cap
        repo_a = tmp_path / "repo_norm_fix_loop"
        epic = "playlist-core"
        _seed_epic_repo(repo_a, epic)
        full_auto_mode.arm_full_auto(
            repo_a, epics=[epic], base_branch="main", ttl_hours=12.0
        )
        runner_a = lifecycle_runner.LifecycleRunner(root=repo_a, epic_slug=epic)
        runner_a.quota_gate = lambda *_a, **_kw: 0

        triage_r1 = (
            "## Auto-Triage Gate\n\n"
            "- **Action**: CIRCUIT_BREAKER_HALT (FIX_LOOP)\n"
            "- **Round**: 1 / 3\n"
            "- **Directive**: Fix Loop on `src/queue.py:44` ([INCOMPLETE_FIX]).\n"
        )
        triage_r2 = (
            "## Auto-Triage Gate\n\n"
            "- **Action**: CIRCUIT_BREAKER_HALT (FIX_LOOP)\n"
            "- **Round**: 2 / 3\n"
            "- **Directive**: Fix Loop on `src/queue.py:88` ([NEW_REGRESSION]).\n"
        )
        prog_calls_a: list[int] = []

        def norm_dispatch(
            cli: str, args: list[str], prompt: str
        ) -> tuple[int, str, str]:
            persona, _ = _persona_from_cli_args(cli, args)
            if persona == "ai_architect_reviewer":
                is_r1 = runner_a.state.cross_model_round == 1
                summary = {
                    "round": runner_a.state.cross_model_round,
                    "status": "PLANNED",
                    "halt_criteria": [],
                    "autonomous_decisions": [
                        {
                            "trigger": "[INCOMPLETE_FIX]"
                            if is_r1
                            else "[NEW_REGRESSION]",
                            "reported_location": "src/queue.py:44"
                            if is_r1
                            else "src/queue.py:88",
                            "symbol": "reorder_queue",
                            "category": "RUNTIME_SAFETY",
                            "options": _two_options(),
                            "selected_option": "B",
                            "rationale": "Structural root-cause pivot.",
                            "contract_gap_note": None,
                        }
                    ],
                    "plan_markdown": f"# Plan Round {runner_a.state.cross_model_round}\n",
                }
                return 0, f"```json\n{json.dumps(summary)}\n```\n", ""
            prog_calls_a.append(runner_a.state.cross_model_round)
            return 0, '{"status": "FIXED"}', ""

        real_run = subprocess.run

        def route_a(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                return real_run(cmd, **kwargs)
            if isinstance(cmd, list) and any(
                "run_external_review.py" in str(c) for c in cmd
            ):
                if "triage" in cmd:
                    out = (
                        triage_r1
                        if runner_a.state.cross_model_round == 1
                        else triage_r2
                    )
                    return MagicMock(returncode=0, stdout=out, stderr="")
                return MagicMock(returncode=1, stdout="", stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        with (
            patch("subprocess.run", side_effect=route_a),
            patch.object(runner_a.dispatcher, "dispatch", side_effect=norm_dispatch),
            patch.object(runner_a, "_run_scoped_tests", return_value=(True, "ok")),
            patch.object(runner_a, "run_intermediate_check", return_value=(True, "ok")),
        ):
            ok_a = runner_a.step_cross_model_review()

        assert ok_a is False
        assert prog_calls_a == [1]
        assert runner_a.state.active_stage == lifecycle_runner.StageName.HALTED.value
        assert runner_a.state.halt_reason == "PIVOT_EXHAUSTED_FIX_LOOP"
        fam_a = full_auto_mode.read_full_auto_state(repo_a)
        assert fam_a["armed"] is False
        assert fam_a["pivot_counts"]["src/queue.py::reorder_queue"] == 1
        records_a = _read_ledger_lines(repo_a, epic)
        assert len(records_a) == 1
        assert records_a[0]["trigger"] == "FIX_LOOP"

        # (b) Mechanical FIX_LOOP circuit breaker with only 'Debatable' decision fails closed with INVALID_ARBITER_PAYLOAD
        repo_b = tmp_path / "repo_evaded_fix_loop"
        _seed_epic_repo(repo_b, epic)
        full_auto_mode.arm_full_auto(
            repo_b, epics=[epic], base_branch="main", ttl_hours=12.0
        )
        runner_b = lifecycle_runner.LifecycleRunner(root=repo_b, epic_slug=epic)
        runner_b.quota_gate = lambda *_a, **_kw: 0
        dispatches_b: list[str] = []

        def evasive_dispatch(
            cli: str, args: list[str], prompt: str
        ) -> tuple[int, str, str]:
            persona, _ = _persona_from_cli_args(cli, args)
            dispatches_b.append(persona)
            summary = {
                "round": 1,
                "status": "PLANNED",
                "halt_criteria": [],
                "autonomous_decisions": [
                    {
                        "trigger": "Debatable",
                        "reported_location": "src/queue.py:44",
                        "symbol": "reorder_queue",
                        "category": "RUNTIME_SAFETY",
                        "options": _two_options(),
                        "selected_option": "B",
                        "rationale": "Attempting to mislabel mechanical FIX_LOOP as Debatable.",
                        "contract_gap_note": None,
                    }
                ],
                "plan_markdown": "# Evasive Plan\n",
            }
            return 0, f"```json\n{json.dumps(summary)}\n```\n", ""

        def route_b(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                return real_run(cmd, **kwargs)
            if isinstance(cmd, list) and any(
                "run_external_review.py" in str(c) for c in cmd
            ):
                if "triage" in cmd:
                    return MagicMock(returncode=0, stdout=triage_r1, stderr="")
                return MagicMock(returncode=1, stdout="", stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        with (
            patch("subprocess.run", side_effect=route_b),
            patch.object(runner_b.dispatcher, "dispatch", side_effect=evasive_dispatch),
        ):
            ok_b = runner_b.step_cross_model_review()

        assert ok_b is False
        assert dispatches_b == ["ai_architect_reviewer"]
        assert runner_b.state.active_stage == lifecycle_runner.StageName.HALTED.value
        assert runner_b.state.halt_reason == "TIER1_CRITICAL_CONFLICT"
        fam_b = full_auto_mode.read_full_auto_state(repo_b)
        assert fam_b["armed"] is False
        assert fam_b["disarmed_reason"] == "TIER1_CRITICAL_CONFLICT"
        assert (
            "INVALID_ARBITER_PAYLOAD" in _read_pending_decision(repo_b, epic)["reason"]
        )
        assert _read_ledger_lines(repo_b, epic) == []

    def test_fam_mid_review_disarm_blocks_arbiter_ledger_append_and_code_fixes(
        self,
        tmp_path: Path,
    ) -> None:
        """Disarming Full Auto Mode during external review or Role 2.1 dispatch blocks arbitration, ledger mutation, and code fixes."""
        real_run = subprocess.run
        epic = "playlist-core"

        # Sub-case A: disarmed during external review subprocess on FIX_LOOP and AUTO_FIX_ELIGIBLE (code + principal)
        cases = (
            (
                "code_fix_loop",
                "code",
                "## Auto-Triage Gate\n\n"
                "- **Action**: CIRCUIT_BREAKER_HALT (FIX_LOOP)\n"
                "- **Round**: 1 / 3\n"
                "- **Directive**: Fix Loop on `src/queue.py:12`.\n",
            ),
            (
                "code_auto_fix",
                "code",
                "## Auto-Triage Gate\n\n"
                "- **Action**: AUTO_FIX_ELIGIBLE\n"
                "- **Round**: 1 / 3\n"
                "- **Directive**: 1 Valid Important finding on `src/queue.py:12`.\n",
            ),
            (
                "principal_fix_loop",
                "principal",
                "## Auto-Triage Gate\n\n"
                "- **Action**: CIRCUIT_BREAKER_HALT (FIX_LOOP)\n"
                "- **Round**: 1 / 3\n"
                "- **Directive**: Fix Loop on `.devtool/epic/playlist-core/playlist-core.md:10`.\n",
            ),
            (
                "principal_auto_fix",
                "principal",
                "## Auto-Triage Gate\n\n"
                "- **Action**: AUTO_FIX_ELIGIBLE\n"
                "- **Round**: 1 / 3\n"
                "- **Directive**: Domain conflict on retry backoff strategy.\n",
            ),
        )
        for name, kind, triage_out in cases:
            repo = tmp_path / f"repo_mid_disarm_{name}"
            _seed_epic_repo(repo, epic)
            full_auto_mode.arm_full_auto(
                repo, epics=[epic], base_branch="main", ttl_hours=12.0
            )
            runner = lifecycle_runner.LifecycleRunner(root=repo, epic_slug=epic)
            runner.quota_gate = lambda *_a, **_kw: 0
            dispatches: list[str] = []

            def fail_dispatch(
                cli: str,
                args: list[str],
                prompt: str,
                _dispatches: list[str] = dispatches,
            ) -> tuple[int, str, str]:
                persona, _ = _persona_from_cli_args(cli, args)
                _dispatches.append(persona)
                return 0, "", ""

            def route_disarm(
                cmd: Any,
                _repo: Path = repo,
                _triage: str = triage_out,
                **kwargs: Any,
            ) -> Any:
                if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                    return real_run(cmd, **kwargs)
                if isinstance(cmd, list) and any(
                    "run_external_review.py" in str(c) for c in cmd
                ):
                    if "run" in cmd:
                        full_auto_mode.disarm_full_auto(_repo, reason="manual_off")
                        return MagicMock(returncode=1, stdout="", stderr="")
                    if "triage" in cmd:
                        return MagicMock(returncode=0, stdout=_triage, stderr="")
                return MagicMock(returncode=0, stdout="", stderr="")

            with (
                patch("subprocess.run", side_effect=route_disarm),
                patch.object(runner.dispatcher, "dispatch", side_effect=fail_dispatch),
                patch.object(
                    runner, "prompt_human_principal_fixes"
                ) as mock_human_prompt,
            ):
                ok = (
                    runner.step_cross_model_review()
                    if kind == "code"
                    else runner.step_principal_review()
                )

            assert ok is False, name
            assert dispatches == [], name
            mock_human_prompt.assert_not_called()
            assert _read_ledger_lines(repo, epic) == [], name
            assert runner.state.active_stage == lifecycle_runner.StageName.HALTED.value
            fam_state = full_auto_mode.read_full_auto_state(repo)
            assert fam_state["armed"] is False
            assert fam_state["disarmed_reason"] == "manual_off"

        # Sub-case B: disarmed inside Role 2.1 _dispatch_persona during _draft_fix_plan (code + principal)
        for kind in ("code", "principal"):
            repo_b = tmp_path / f"repo_mid_disarm_dispatch_{kind}"
            epic_dir_b = _seed_epic_repo(repo_b, epic)
            full_auto_mode.arm_full_auto(
                repo_b, epics=[epic], base_branch="main", ttl_hours=12.0
            )
            runner_b = lifecycle_runner.LifecycleRunner(root=repo_b, epic_slug=epic)
            runner_b.quota_gate = lambda *_a, **_kw: 0
            dispatches_b: list[str] = []

            triage_fix_loop = (
                "## Auto-Triage Gate\n\n"
                "- **Action**: CIRCUIT_BREAKER_HALT (FIX_LOOP)\n"
                "- **Round**: 1 / 3\n"
                "- **Directive**: Fix Loop detected on `src/queue.py:44`.\n"
            )

            def disarm_during_arbiter(
                cli: str,
                args: list[str],
                prompt: str,
                _repo: Path = repo_b,
                _dispatches: list[str] = dispatches_b,
            ) -> tuple[int, str, str]:
                persona, _ = _persona_from_cli_args(cli, args)
                _dispatches.append(persona)
                full_auto_mode.disarm_full_auto(_repo, reason="manual_off")
                summary = {
                    "round": 1,
                    "status": "PLANNED",
                    "halt_criteria": [],
                    "autonomous_decisions": [
                        {
                            "trigger": "FIX_LOOP",
                            "reported_location": "src/queue.py:44",
                            "symbol": "reorder_queue",
                            "category": "RUNTIME_SAFETY",
                            "options": _two_options(),
                            "selected_option": "B",
                            "rationale": "Should never be persisted after disarm.",
                            "contract_gap_note": None,
                        }
                    ],
                    "plan_markdown": "# Plan Should Not Persist\n",
                }
                return 0, f"```json\n{json.dumps(summary)}\n```\n", ""

            def route_b(cmd: Any, _triage: str = triage_fix_loop, **kwargs: Any) -> Any:
                if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                    return real_run(cmd, **kwargs)
                if isinstance(cmd, list) and any(
                    "run_external_review.py" in str(c) for c in cmd
                ):
                    if "triage" in cmd:
                        return MagicMock(returncode=0, stdout=_triage, stderr="")
                    return MagicMock(returncode=1, stdout="", stderr="")
                return MagicMock(returncode=0, stdout="", stderr="")

            with (
                patch("subprocess.run", side_effect=route_b),
                patch.object(
                    runner_b.dispatcher, "dispatch", side_effect=disarm_during_arbiter
                ),
            ):
                ok_b = (
                    runner_b.step_cross_model_review()
                    if kind == "code"
                    else runner_b.step_principal_review()
                )

            assert ok_b is False, kind
            assert dispatches_b == ["ai_architect_reviewer"], kind
            expected_plan_name = (
                "fix_plan_round1.md"
                if kind == "code"
                else "fix_plan_round1_principal.md"
            )
            assert not (epic_dir_b / expected_plan_name).exists(), kind
            assert not (epic_dir_b / "fix_plan_round1.md").exists(), kind
            assert _read_ledger_lines(repo_b, epic) == [], kind
            assert (
                runner_b.state.active_stage == lifecycle_runner.StageName.HALTED.value
            )
            fam_b = full_auto_mode.read_full_auto_state(repo_b)
            assert fam_b["pivot_counts"] == {}, kind
            assert fam_b["armed"] is False
            assert fam_b["disarmed_reason"] == "manual_off"

    def test_fam_completion_enforces_ttl_before_completing_or_disarming_as_gate5(
        self,
        tmp_path: Path,
    ) -> None:
        """Completion enforces TTL before marking an epic complete or auto-disarming as gate5_reached."""
        epic = "playlist-core"
        now = datetime.now(timezone.utc)
        arm_time = now - timedelta(hours=5)

        # (a) Direct _maybe_complete_full_auto_epic on expired TTL
        repo_a = tmp_path / "repo_ttl_complete_direct"
        _seed_epic_repo(repo_a, epic)
        full_auto_mode.arm_full_auto(
            repo_a,
            epics=[epic],
            base_branch="main",
            ttl_hours=4.0,
            now_utc=arm_time,
        )
        runner_a = lifecycle_runner.LifecycleRunner(root=repo_a, epic_slug=epic)
        assert runner_a._maybe_complete_full_auto_epic() is False
        assert runner_a.state.active_stage == lifecycle_runner.StageName.HALTED.value
        assert runner_a.state.halt_reason == "TTL_EXPIRED"
        state_a = full_auto_mode.read_full_auto_state(repo_a)
        assert state_a["armed"] is False
        assert state_a["disarmed_reason"] == "TTL_EXPIRED"
        assert state_a["completed_epics"] == []

        # (b) runner.run() starting at AWAITING_FINISH with expired TTL
        repo_b = tmp_path / "repo_ttl_complete_run"
        _seed_epic_repo(repo_b, epic)
        full_auto_mode.arm_full_auto(
            repo_b,
            epics=[epic],
            base_branch="main",
            ttl_hours=4.0,
            now_utc=arm_time,
        )
        runner_b = lifecycle_runner.LifecycleRunner(root=repo_b, epic_slug=epic)
        runner_b.state.active_stage = lifecycle_runner.StageName.AWAITING_FINISH.value
        runner_b.save_state()

        rc_b = runner_b.run()
        assert rc_b == 1
        assert runner_b.state.active_stage == lifecycle_runner.StageName.HALTED.value
        assert runner_b.state.halt_reason == "TTL_EXPIRED"
        state_b = full_auto_mode.read_full_auto_state(repo_b)
        assert state_b["armed"] is False
        assert state_b["disarmed_reason"] == "TTL_EXPIRED"
        assert state_b["completed_epics"] == []

    def test_fam_unhandled_exceptions_in_run_stages_and_queue_init_disarm_scoped_targets(
        self,
        tmp_path: Path,
    ) -> None:
        """Unhandled exceptions in LifecycleRunner._run_stages and run_full_auto_queue disarm targeted state while leaving unselected state armed."""
        # (a) Targeted epic OSError inside _run_stages disarms & records partial recovery
        repo_a = _seed_partial_queue_repo(tmp_path, "repo_exc_targeted")
        runner_a = lifecycle_runner.LifecycleRunner(
            root=repo_a, epic_slug="album-playback"
        )
        with (
            patch.object(
                runner_a.dispatcher,
                "probe_model",
                side_effect=OSError("disk read error"),
            ),
            pytest.raises(OSError, match="disk read error"),
        ):
            runner_a.run()

        state_a = full_auto_mode.read_full_auto_state(repo_a)
        assert state_a["armed"] is False
        assert state_a["disarmed_reason"] == "RUNNER_UNHANDLED_EXCEPTION"
        assert state_a["completed_epics"] == ["playlist-core"]
        pending_a = _read_pending_decision(repo_a, "album-playback")
        assert (
            "## Ready-to-Land Completed Epics (Partial Queue Recovery)"
            in pending_a["reason"]
        )
        assert "playlist-core" in pending_a["reason"]

        # Same OSError on unselected epic propagates while leaving Full Auto armed
        repo_u = _seed_partial_queue_repo(tmp_path, "repo_exc_unselected")
        runner_u = lifecycle_runner.LifecycleRunner(
            root=repo_u, epic_slug="unrelated-epic"
        )
        with (
            patch.object(
                runner_u.dispatcher,
                "probe_model",
                side_effect=OSError("disk read error"),
            ),
            pytest.raises(OSError, match="disk read error"),
        ):
            runner_u.run()

        state_u = full_auto_mode.read_full_auto_state(repo_u)
        assert state_u["armed"] is True
        assert state_u["target_epics"] == ["playlist-core", "album-playback"]

        # (b) Queue init OSError inside _topological_order_queue_epics disarms armed target
        repo_q1 = _seed_partial_queue_repo(tmp_path, "repo_exc_queue_topo")
        with (
            patch.object(
                lifecycle_runner,
                "_topological_order_queue_epics",
                side_effect=OSError("queue init failure"),
            ),
            pytest.raises(OSError, match="queue init failure"),
        ):
            lifecycle_runner.run_full_auto_queue(
                root=repo_q1,
                epics=["album-playback"],
                config=lifecycle_runner.RunnerConfig(base_branch="main"),
            )

        state_q1 = full_auto_mode.read_full_auto_state(repo_q1)
        assert state_q1["armed"] is False
        assert state_q1["disarmed_reason"] == "RUNNER_UNHANDLED_EXCEPTION"
        assert state_q1["completed_epics"] == ["playlist-core"]

        # Queue init OSError inside runner_factory disarms armed target
        repo_q2 = _seed_partial_queue_repo(tmp_path, "repo_exc_queue_factory")

        def broken_factory(**_kw: Any) -> Any:
            raise OSError("runner factory init failure")

        with pytest.raises(OSError, match="runner factory init failure"):
            lifecycle_runner.run_full_auto_queue(
                root=repo_q2,
                epics=["album-playback"],
                config=lifecycle_runner.RunnerConfig(base_branch="main"),
                runner_factory=broken_factory,
            )

        state_q2 = full_auto_mode.read_full_auto_state(repo_q2)
        assert state_q2["armed"] is False
        assert state_q2["disarmed_reason"] == "RUNNER_UNHANDLED_EXCEPTION"
        assert state_q2["completed_epics"] == ["playlist-core"]

    def test_fam_resume_after_round3_fix_restores_round4_verification_for_both_review_kinds(
        self,
        tmp_path: Path,
    ) -> None:
        """Restarting a fresh LifecycleRunner after Round 3 Arbiter fixes restores Round 4 (--force) verification for both Cross-Model and Principal Review using real triage output."""
        real_run = subprocess.run
        epic = "playlist-core"

        class _SimulatedRestart(BaseException):
            pass

        # (a) Cross-Model Review: Round 3 fix -> fresh LifecycleRunner resume -> Round 4 (--force) AUTO_PASS_CLEAN
        repo_cm = tmp_path / "repo_resume_r4_code"
        cm_seed_md = (
            f"# Cross-Model Review: {epic}\n\n"
            + _format_review_round(
                1,
                verdict="CHANGES REQUIRED",
                rows=[
                    (
                        1,
                        "Important",
                        "src/queue.py:5",
                        "Initial issue",
                        "fixed in 1111111",
                    )
                ],
                sha="1111111",
            )
            + _format_review_round(
                2,
                verdict="CHANGES REQUIRED",
                rows=[
                    (
                        1,
                        "Important",
                        "src/queue.py:8",
                        "Second issue",
                        "fixed in 2222222",
                    )
                ],
                sha="2222222",
            )
        )
        _seed_epic_repo(repo_cm, epic, review_md=cm_seed_md)
        _seed_three_round_cap(repo_cm)
        full_auto_mode.arm_full_auto(
            repo_cm, epics=[epic], base_branch="main", ttl_hours=12.0
        )

        runner_cm1 = lifecycle_runner.LifecycleRunner(root=repo_cm, epic_slug=epic)
        runner_cm1.quota_gate = lambda *_a, **_kw: 0
        runner_cm1.state.cross_model_round = 2
        runner_cm1.save_state()

        def cm_dispatch(cli: str, args: list[str], prompt: str) -> tuple[int, str, str]:
            persona, _ = _persona_from_cli_args(cli, args)
            if persona == "ai_architect_reviewer":
                summary = {
                    "round": 3,
                    "status": "PLANNED",
                    "halt_criteria": [],
                    "autonomous_decisions": [
                        {
                            "trigger": "MAX_ROUNDS_CRITICAL_REMAINING",
                            "reported_location": "src/queue.py:12",
                            "symbol": "reorder_queue",
                            "category": "CONCURRENCY_SAFETY",
                            "options": _two_options(),
                            "selected_option": "B",
                            "rationale": "Apply immutable snapshot guard before Round 4.",
                            "contract_gap_note": None,
                        }
                    ],
                    "plan_markdown": "# Fix Plan Round 3\n\n- Guard reorder_queue.\n",
                }
                return 0, f"```json\n{json.dumps(summary)}\n```\n", ""
            if "gate4-verifier" in prompt:
                head_sha = _git(repo_cm, "rev-parse", "HEAD")
                verdict = {
                    "candidate_sha": head_sha,
                    "verdict": "PASS",
                    "audit_exit": 0,
                    "quality_check_report": "ok",
                    "failures": [],
                }
                return 0, f"```json\n{json.dumps(verdict)}\n```\n", ""
            (repo_cm / "src" / "queue.py").write_text(
                "def reorder_queue(items):\n    return tuple(items)\n",
                encoding="utf-8",
            )
            _git(repo_cm, "add", "src/queue.py")
            _git(repo_cm, "commit", "-q", "-m", "[PLAYLIST-CORE] Round 3 fix")
            return 0, '{"status": "FIXED"}', ""

        def route_cm1(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                return real_run(cmd, **kwargs)
            if isinstance(cmd, list) and any(
                "run_external_review.py" in str(c) for c in cmd
            ):
                if "run" in cmd:
                    rev_file = (
                        repo_cm / ".devtool" / "epic" / epic / "review_results.md"
                    )
                    with rev_file.open("a", encoding="utf-8") as fh:
                        fh.write(
                            "\n"
                            + _format_review_round(
                                3,
                                verdict="CHANGES REQUIRED",
                                rows=[
                                    (
                                        1,
                                        "Critical",
                                        "src/queue.py:12",
                                        "Critical snapshot guard defect",
                                        "",
                                    )
                                ],
                                sha="3333333",
                            )
                        )
                    return MagicMock(returncode=1, stdout="", stderr="")
                if "triage" in cmd:
                    out = _run_real_triage(repo_cm, epic, kind="code", max_rounds=3)
                    assert "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)" in out
                    return MagicMock(returncode=0, stdout=out, stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        real_set_pending_cm = runner_cm1._set_pending_arbiter_extra_round

        def interrupt_after_r3_pending(kind: str, pending: bool) -> None:
            real_set_pending_cm(kind, pending)
            if kind == "code" and pending:
                raise _SimulatedRestart("crash right before Round 4")

        with (
            patch("subprocess.run", side_effect=route_cm1),
            patch.object(runner_cm1.dispatcher, "dispatch", side_effect=cm_dispatch),
            patch.object(runner_cm1, "_run_scoped_tests", return_value=(True, "ok")),
            patch.object(
                runner_cm1, "run_intermediate_check", return_value=(True, "ok")
            ),
            patch.object(
                runner_cm1,
                "_set_pending_arbiter_extra_round",
                side_effect=interrupt_after_r3_pending,
            ),
            pytest.raises(_SimulatedRestart),
        ):
            runner_cm1.step_cross_model_review()

        # Instantiate a brand-new LifecycleRunner loading persisted .pipeline.json
        runner_cm2 = lifecycle_runner.LifecycleRunner(root=repo_cm, epic_slug=epic)
        runner_cm2.quota_gate = lambda *_a, **_kw: 0
        assert runner_cm2.state.cross_model_round == 3
        assert runner_cm2.state.cross_model_extra_round_pending is True

        r4_cmds_cm: list[list[str]] = []

        def route_cm2(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                return real_run(cmd, **kwargs)
            if isinstance(cmd, list) and any(
                "run_external_review.py" in str(c) for c in cmd
            ):
                if "run" in cmd:
                    r4_cmds_cm.append([str(c) for c in cmd])
                    rev_file = (
                        repo_cm / ".devtool" / "epic" / epic / "review_results.md"
                    )
                    text = rev_file.read_text(encoding="utf-8").replace(
                        "| Critical snapshot guard defect |  |",
                        "| Critical snapshot guard defect | fixed in 4444444 |",
                    )
                    rev_file.write_text(
                        text
                        + "\n"
                        + _format_review_round(
                            4, verdict="PASS", rows=(), sha="4444444"
                        ),
                        encoding="utf-8",
                    )
                    return MagicMock(returncode=0, stdout="", stderr="")
                if "triage" in cmd:
                    out = _run_real_triage(repo_cm, epic, kind="code", max_rounds=3)
                    assert "AUTO_PASS_CLEAN" in out
                    return MagicMock(returncode=0, stdout=out, stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        with (
            patch("subprocess.run", side_effect=route_cm2),
            patch.object(runner_cm2.dispatcher, "dispatch", side_effect=cm_dispatch),
            patch.object(runner_cm2, "_run_scoped_tests", return_value=(True, "ok")),
        ):
            ok_cm2 = runner_cm2.step_cross_model_review()

        assert ok_cm2 is True
        assert len(r4_cmds_cm) == 1
        assert "--force" in r4_cmds_cm[0]
        assert runner_cm2.state.cross_model_round == 4
        assert runner_cm2.state.cross_model_extra_round_pending is False
        assert (
            runner_cm2.state.active_stage
            == lifecycle_runner.StageName.AWAITING_FINISH.value
        )
        fam_cm = full_auto_mode.read_full_auto_state(repo_cm)
        assert fam_cm["armed"] is False
        assert fam_cm["disarmed_reason"] == "gate5_reached"

        # (b) Principal Review: Round 3 fix -> fresh LifecycleRunner resume -> Round 4 (--force) AUTO_PASS_CLEAN
        repo_pr = tmp_path / "repo_resume_r4_principal"
        epic_dir_pr = _seed_epic_repo(repo_pr, epic)
        pr_file = epic_dir_pr / "principal_review.md"
        pr_file.write_text(
            f"# Principal Review: {epic}\n\n"
            + _format_review_round(
                1,
                verdict="CHANGES REQUIRED",
                rows=[
                    (
                        1,
                        "Important",
                        f".devtool/epic/{epic}/{epic}.md:5",
                        "Initial HLD note",
                        "fixed in 1111111",
                    )
                ],
                sha="1111111",
            )
            + _format_review_round(
                2,
                verdict="CHANGES REQUIRED",
                rows=[
                    (
                        1,
                        "Important",
                        f".devtool/epic/{epic}/{epic}.md:8",
                        "Second HLD note",
                        "fixed in 2222222",
                    )
                ],
                sha="2222222",
            ),
            encoding="utf-8",
        )
        _git(repo_pr, "add", "-A")
        _git(repo_pr, "commit", "-q", "-m", "[PLAYLIST-CORE] Seed principal review")
        _seed_three_round_cap(repo_pr)
        full_auto_mode.arm_full_auto(
            repo_pr, epics=[epic], base_branch="main", ttl_hours=12.0
        )

        runner_pr1 = lifecycle_runner.LifecycleRunner(root=repo_pr, epic_slug=epic)
        runner_pr1.state.principal_round = 2
        runner_pr1.save_state()

        def pr_dispatch(cli: str, args: list[str], prompt: str) -> tuple[int, str, str]:
            _, mode = _persona_from_cli_args(cli, args)
            if mode == "read-only":
                summary = {
                    "round": 3,
                    "status": "PLANNED",
                    "halt_criteria": [],
                    "autonomous_decisions": [
                        {
                            "trigger": "MAX_ROUNDS_CRITICAL_REMAINING",
                            "reported_location": ".devtool/epic/playlist-core/playlist-core.md:10",
                            "symbol": "retry_policy",
                            "category": "DESIGN_TRADEOFF",
                            "options": _two_options(),
                            "selected_option": "B",
                            "rationale": "Converge HLD retry policy before Round 4.",
                            "contract_gap_note": None,
                        }
                    ],
                    "plan_markdown": "# Principal Fix Plan Round 3\n",
                }
                return 0, f"```json\n{json.dumps(summary)}\n```\n", ""
            return 0, "revised", ""

        def route_pr1(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                return real_run(cmd, **kwargs)
            if isinstance(cmd, list) and any(
                "run_external_review.py" in str(c) for c in cmd
            ):
                if "run" in cmd:
                    with pr_file.open("a", encoding="utf-8") as fh:
                        fh.write(
                            "\n"
                            + _format_review_round(
                                3,
                                verdict="CHANGES REQUIRED",
                                rows=[
                                    (
                                        1,
                                        "Critical",
                                        f".devtool/epic/{epic}/{epic}.md:10",
                                        "Critical HLD retry contradiction",
                                        "",
                                    )
                                ],
                                sha="3333333",
                            )
                        )
                    return MagicMock(returncode=1, stdout="", stderr="")
                if "triage" in cmd:
                    out = _run_real_triage(
                        repo_pr, epic, kind="principal", max_rounds=3
                    )
                    assert "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)" in out
                    return MagicMock(returncode=0, stdout=out, stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        real_set_pending_pr = runner_pr1._set_pending_arbiter_extra_round

        def interrupt_after_pr_r3_pending(kind: str, pending: bool) -> None:
            real_set_pending_pr(kind, pending)
            if kind == "principal" and pending:
                raise _SimulatedRestart("crash right before Principal Round 4")

        with (
            patch("subprocess.run", side_effect=route_pr1),
            patch.object(runner_pr1.dispatcher, "dispatch", side_effect=pr_dispatch),
            patch.object(
                runner_pr1,
                "_set_pending_arbiter_extra_round",
                side_effect=interrupt_after_pr_r3_pending,
            ),
            pytest.raises(_SimulatedRestart),
        ):
            runner_pr1.step_principal_review()

        runner_pr2 = lifecycle_runner.LifecycleRunner(root=repo_pr, epic_slug=epic)
        assert runner_pr2.state.principal_round == 3
        assert runner_pr2.state.principal_extra_round_pending is True

        r4_cmds_pr: list[list[str]] = []

        def route_pr2(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                return real_run(cmd, **kwargs)
            if isinstance(cmd, list) and any(
                "run_external_review.py" in str(c) for c in cmd
            ):
                if "run" in cmd:
                    r4_cmds_pr.append([str(c) for c in cmd])
                    text = pr_file.read_text(encoding="utf-8").replace(
                        "| Critical HLD retry contradiction |  |",
                        "| Critical HLD retry contradiction | fixed in 4444444 |",
                    )
                    pr_file.write_text(
                        text
                        + "\n"
                        + _format_review_round(
                            4, verdict="PASS", rows=(), sha="4444444"
                        ),
                        encoding="utf-8",
                    )
                    return MagicMock(returncode=0, stdout="", stderr="")
                if "triage" in cmd:
                    out = _run_real_triage(
                        repo_pr, epic, kind="principal", max_rounds=3
                    )
                    assert "AUTO_PASS_CLEAN" in out
                    return MagicMock(returncode=0, stdout=out, stderr="")
            return MagicMock(returncode=0, stdout="", stderr="")

        with (
            patch("subprocess.run", side_effect=route_pr2),
            patch.object(runner_pr2.dispatcher, "dispatch", side_effect=pr_dispatch),
        ):
            ok_pr2 = runner_pr2.step_principal_review()

        assert ok_pr2 is True
        assert len(r4_cmds_pr) == 1
        assert "--force" in r4_cmds_pr[0]
        assert runner_pr2.state.principal_round == 4
        assert runner_pr2.state.principal_extra_round_pending is False
        assert (
            runner_pr2.state.active_stage
            == lifecycle_runner.StageName.IMPLEMENTATION.value
        )

    def test_fam_queue_dry_run_produces_plan_with_zero_git_or_state_mutations(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """Queue --dry-run prints a read-only topological plan without executing mutating git commands or emitting completion banners."""
        repo = tmp_path / "repo_queue_dry_run"
        _init_git_repo(repo, branch="main")
        for epic_dir_name, deps in (
            ("core_auth", "none"),
            ("playlist_core", "none"),
            ("album_playback", "core_auth, playlist_core"),
        ):
            e_dir = repo / ".devtool" / "epic" / epic_dir_name
            e_dir.mkdir(parents=True, exist_ok=True)
            (e_dir / f"{epic_dir_name}.md").write_text(
                f"# {epic_dir_name}\n\n- **Status**: In Progress\n- **Depends on epic**: {deps}\n",
                encoding="utf-8",
            )
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "[QUEUE] Seed dry-run epics")

        full_auto_mode.arm_full_auto(
            repo,
            epics=["core-auth", "playlist-core", "album-playback"],
            base_branch="main",
            ttl_hours=12.0,
        )

        real_run = subprocess.run
        mutating_git_subcommands = {"worktree", "merge", "branch", "commit", "checkout"}

        def guard_no_git_mutations(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd and str(cmd[0]) == "git":
                for token in cmd[1:]:
                    if str(token) in mutating_git_subcommands:
                        raise AssertionError(
                            f"Mutating git command executed during --dry-run: {cmd}"
                        )
            return real_run(cmd, **kwargs)

        with patch("subprocess.run", side_effect=guard_no_git_mutations):
            rc = lifecycle_runner.main(
                [
                    "--epics",
                    "album-playback,core-auth,playlist-core",
                    "--base",
                    "main",
                    "--root",
                    str(repo),
                    "--dry-run",
                ]
            )

        out = capsys.readouterr().out
        assert rc == 0
        assert "[DRY-RUN]" in out
        idx_core = out.index("core-auth")
        idx_playlist = out.index("playlist-core")
        idx_album = out.index("album-playback")
        assert idx_core < idx_album and idx_playlist < idx_album
        assert "Unified Gate 5 Ready" not in out
        assert "gate5_reached" not in out
        assert not (repo / ".worktrees").exists()

        branches = _git(repo, "branch", "--list", "epic/*")
        assert branches == ""

        fam_state = full_auto_mode.read_full_auto_state(repo)
        assert fam_state["armed"] is True
        assert fam_state["completed_epics"] == []

    def test_fam_queue_rejects_partial_target_subset_before_unified_gate5(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """run_full_auto_queue fails closed on partial subsets of uncompleted target_epics and permits valid partial resume of remaining targets."""
        # (a) Partial subset [alpha] when armed for [alpha, beta] fails closed with INCOMPLETE_TARGET_QUEUE
        repo_a = tmp_path / "repo_partial_reject"
        _init_git_repo(repo_a, branch="main")
        for epic_dir_name in ("alpha", "beta"):
            e_dir = repo_a / ".devtool" / "epic" / epic_dir_name
            e_dir.mkdir(parents=True, exist_ok=True)
            (e_dir / f"{epic_dir_name}.md").write_text(
                f"# {epic_dir_name}\n\n- **Status**: In Progress\n- **Depends on epic**: none\n",
                encoding="utf-8",
            )
        _git(repo_a, "add", "-A")
        _git(repo_a, "commit", "-q", "-m", "[QUEUE] Seed alpha and beta")

        full_auto_mode.arm_full_auto(
            repo_a, epics=["alpha", "beta"], base_branch="main", ttl_hours=12.0
        )

        def fail_factory(**_kw: Any) -> Any:
            raise AssertionError("Partial target subset must halt before runner launch")

        rc_a = lifecycle_runner.run_full_auto_queue(
            root=repo_a,
            epics=["alpha"],
            config=lifecycle_runner.RunnerConfig(base_branch="main"),
            runner_factory=fail_factory,
        )
        out_a = capsys.readouterr().out
        assert rc_a == 1
        assert "INCOMPLETE_TARGET_QUEUE" in out_a
        assert "Unified Gate 5" not in out_a
        assert "gate5_reached" not in out_a

        state_a = full_auto_mode.read_full_auto_state(repo_a)
        assert state_a["armed"] is False
        assert state_a["disarmed_reason"] == "INCOMPLETE_TARGET_QUEUE"
        assert "beta" not in state_a["completed_epics"]

        # (b) Valid partial resume when alpha is already completed and --epics beta covers remaining targets
        repo_b = tmp_path / "repo_partial_resume_ok"
        _init_git_repo(repo_b, branch="main")
        for epic_dir_name in ("alpha", "beta"):
            e_dir = repo_b / ".devtool" / "epic" / epic_dir_name
            e_dir.mkdir(parents=True, exist_ok=True)
            (e_dir / f"{epic_dir_name}.md").write_text(
                f"# {epic_dir_name}\n\n- **Status**: In Progress\n- **Depends on epic**: none\n",
                encoding="utf-8",
            )
        _git(repo_b, "add", "-A")
        _git(repo_b, "commit", "-q", "-m", "[QUEUE] Seed alpha and beta for resume")

        full_auto_mode.arm_full_auto(
            repo_b, epics=["alpha", "beta"], base_branch="main", ttl_hours=12.0
        )
        full_auto_mode.complete_epic(repo_b, "alpha")

        base_runner_cls: Any = lifecycle_runner.LifecycleRunner

        class _BetaFinishRunner(base_runner_cls):
            def run(self, *_a: Any, **_kw: Any) -> int:
                self.state.last_commit_sha = _git(self.root, "rev-parse", "HEAD")
                self.state.active_stage = (
                    lifecycle_runner.StageName.AWAITING_FINISH.value
                )
                self.save_state()
                assert self._maybe_complete_full_auto_epic() is True
                return 0

        rc_b = lifecycle_runner.run_full_auto_queue(
            root=repo_b,
            epics=["beta"],
            config=lifecycle_runner.RunnerConfig(base_branch="main"),
            runner_factory=_BetaFinishRunner,
        )
        out_b = capsys.readouterr().out
        assert rc_b == 0
        assert "Unified Gate 5" in out_b
        assert "gate5_reached" in out_b
        state_b = full_auto_mode.read_full_auto_state(repo_b)
        assert state_b["armed"] is False
        assert state_b["disarmed_reason"] == "gate5_reached"
        assert state_b["completed_epics"] == ["alpha", "beta"]

    def test_armed_round3_clean_and_final_sweep_real_triage_do_not_consume_extra_round(
        self,
        tmp_path: Path,
    ) -> None:
        """Armed max-round AUTO_PASS_CLEAN and AUTO_PASS_FINAL_MINOR_SWEEP converge without consuming the extra round, while open Important halts as MAX_ROUNDS_BLOCKERS_REMAINING."""
        real_run = subprocess.run
        epic = "playlist-core"

        cases = (
            ("code_clean", "code", "PASS", (), "AUTO_PASS_CLEAN"),
            (
                "code_minor_sweep",
                "code",
                "PASS",
                ((1, "Minor", "src/queue.py:2", "Minor docstring nit", ""),),
                "AUTO_PASS_FINAL_MINOR_SWEEP",
            ),
            ("principal_clean", "principal", "PASS", (), "AUTO_PASS_CLEAN"),
            (
                "principal_minor_sweep",
                "principal",
                "PASS",
                (
                    (
                        1,
                        "Minor",
                        f".devtool/epic/{epic}/{epic}.md:4",
                        "Minor wording nit",
                        "",
                    ),
                ),
                "AUTO_PASS_FINAL_MINOR_SWEEP",
            ),
        )

        for label, kind, verdict, r3_rows, expected_action in cases:
            repo = tmp_path / f"repo_r3_{label}"
            epic_dir = _seed_epic_repo(repo, epic)
            _seed_three_round_cap(repo)
            review_filename = (
                "principal_review.md" if kind == "principal" else "review_results.md"
            )
            review_file = epic_dir / review_filename
            history = (
                f"# Review: {epic}\n\n"
                + _format_review_round(
                    1,
                    verdict="CHANGES REQUIRED",
                    rows=[
                        (
                            1,
                            "Critical",
                            "src/queue.py:1",
                            "Old resolved critical",
                            "fixed in 1111111",
                        )
                    ],
                    sha="1111111",
                )
                + _format_review_round(
                    2,
                    verdict="CHANGES REQUIRED",
                    rows=[
                        (
                            1,
                            "Important",
                            "src/queue.py:2",
                            "Old resolved important",
                            "fixed in 2222222",
                        )
                    ],
                    sha="2222222",
                )
            )
            review_file.write_text(history, encoding="utf-8")
            _git(repo, "add", "-A")
            _git(repo, "commit", "-q", "-m", f"[{epic.upper()}] Seed rounds 1-2")

            full_auto_mode.arm_full_auto(
                repo, epics=[epic], base_branch="main", ttl_hours=12.0
            )
            runner = lifecycle_runner.LifecycleRunner(root=repo, epic_slug=epic)
            runner.quota_gate = lambda *_a, **_kw: 0
            if kind == "code":
                runner.state.cross_model_round = 2
            else:
                runner.state.principal_round = 2

            run_cmds: list[list[str]] = []
            dispatches: list[tuple[str, str]] = []

            def dispatch_stub(
                cli: str,
                args: list[str],
                prompt: str,
                _repo: Path = repo,
                _dispatches: list[tuple[str, str]] = dispatches,
            ) -> tuple[int, str, str]:
                persona, mode = _persona_from_cli_args(cli, args)
                _dispatches.append((persona, mode))
                if "gate4-verifier" in prompt:
                    head_sha = _git(_repo, "rev-parse", "HEAD")
                    verdict_obj = {
                        "candidate_sha": head_sha,
                        "verdict": "PASS",
                        "audit_exit": 0,
                        "quality_check_report": "ok",
                        "failures": [],
                    }
                    return 0, f"```json\n{json.dumps(verdict_obj)}\n```\n", ""
                return 0, '{"status": "FIXED"}', ""

            def route_r3(
                cmd: Any,
                _label: str = label,
                _repo: Path = repo,
                _review_file: Path = review_file,
                _kind: str = kind,
                _verdict: str = verdict,
                _r3_rows: tuple[tuple[int, str, str, str, str], ...] = r3_rows,
                _expected_action: str = expected_action,
                _run_cmds: list[list[str]] = run_cmds,
                **kwargs: Any,
            ) -> Any:
                if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                    return real_run(cmd, **kwargs)
                if isinstance(cmd, list) and any(
                    "run_external_review.py" in str(c) for c in cmd
                ):
                    if "run" in cmd:
                        _run_cmds.append([str(c) for c in cmd])
                        with _review_file.open("a", encoding="utf-8") as fh:
                            fh.write(
                                "\n"
                                + _format_review_round(
                                    3,
                                    verdict=_verdict,
                                    rows=_r3_rows,
                                    sha="3333333",
                                )
                            )
                        return MagicMock(
                            returncode=0 if _verdict == "PASS" else 1,
                            stdout="",
                            stderr="",
                        )
                    if "triage" in cmd:
                        out = _run_real_triage(_repo, epic, kind=_kind, max_rounds=3)
                        assert _expected_action in out, f"{_label}: {out}"
                        return MagicMock(returncode=0, stdout=out, stderr="")
                return MagicMock(returncode=0, stdout="", stderr="")

            with (
                patch("subprocess.run", side_effect=route_r3),
                patch.object(runner.dispatcher, "dispatch", side_effect=dispatch_stub),
                patch.object(runner, "_run_scoped_tests", return_value=(True, "ok")),
                patch.object(
                    runner, "run_intermediate_check", return_value=(True, "ok")
                ),
            ):
                ok = (
                    runner.step_cross_model_review()
                    if kind == "code"
                    else runner.step_principal_review()
                )

            assert ok is True, label
            assert len(run_cmds) == 1, label
            assert "--force" not in run_cmds[0], label
            # Role 2.1 Arbiter (read-only fix-planner) must NEVER be dispatched
            assert all(mode != "read-only" for _, mode in dispatches), (
                f"{label} unexpectedly dispatched read-only Role 2.1: {dispatches}"
            )
            fam_state = full_auto_mode.read_full_auto_state(repo)
            assert not fam_state["arbiter_extra_round_used"].get(epic), label
            if kind == "code":
                assert (
                    runner.state.active_stage
                    == lifecycle_runner.StageName.AWAITING_FINISH.value
                ), label
                assert fam_state["armed"] is False, label
                assert fam_state["disarmed_reason"] == "gate5_reached", label
            else:
                assert (
                    runner.state.active_stage
                    == lifecycle_runner.StageName.IMPLEMENTATION.value
                ), label

        # Open Important findings at max_rounds emit MAX_ROUNDS_BLOCKERS_REMAINING instead of auto-passing
        for kind, target_loc in (
            ("code", "src/queue.py:2"),
            ("principal", f".devtool/epic/{epic}/{epic}.md:4"),
        ):
            repo_imp = tmp_path / f"repo_imp_blocker_{kind}"
            epic_dir_imp = _seed_epic_repo(repo_imp, epic)
            _seed_three_round_cap(repo_imp)
            r_name = (
                "principal_review.md" if kind == "principal" else "review_results.md"
            )
            (epic_dir_imp / r_name).write_text(
                f"# Review: {epic}\n\n"
                + _format_review_round(
                    3,
                    verdict="CHANGES REQUIRED",
                    rows=((1, "Important", target_loc, "Guard empty input", ""),),
                    sha="3333333",
                ),
                encoding="utf-8",
            )
            out_imp = _run_real_triage(repo_imp, epic, kind=kind, max_rounds=3)
            assert "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)" in out_imp
            imp_runner = lifecycle_runner.LifecycleRunner(root=repo_imp, epic_slug=epic)
            assert (
                imp_runner._evaluate_armed_circuit_breaker(
                    kind, 3, triage_stdout=out_imp
                )
                == "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)"
            )

    def test_stage_scoped_fix_plan_filenames_commit_titles_and_queue_armed_base_default(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """Stage-scoped fix plans isolate filenames/commit titles/extra-round checks, and --epics uses armed base_branch unless --base overrides it."""
        # 1. Stage-scoped fix plan filenames, commit titles, and _has_pending_arbiter_extra_round isolation
        repo_fp = tmp_path / "repo_stage_fix_plan"
        epic = "playlist-core"
        epic_dir = _seed_epic_repo(repo_fp, epic)
        full_auto_mode.arm_full_auto(
            repo_fp, epics=[epic], base_branch="main", ttl_hours=12.0
        )
        runner = lifecycle_runner.LifecycleRunner(root=repo_fp, epic_slug=epic)

        def arbiter_plan_dispatch(
            cli: str, args: list[str], prompt: str
        ) -> tuple[int, str, str]:
            summary = {
                "round": 1,
                "status": "PLANNED",
                "halt_criteria": [],
                "autonomous_decisions": [
                    {
                        "trigger": "DOMAIN_OR_CRITICAL_CONFLICT",
                        "reported_location": f".devtool/epic/{epic}/{epic}.md:10",
                        "symbol": "retry_policy",
                        "category": "DESIGN_TRADEOFF",
                        "options": _two_options(),
                        "selected_option": "B",
                        "rationale": "Select bounded retry policy in Principal Review.",
                        "contract_gap_note": None,
                    }
                ],
                "plan_markdown": "# Principal Review Plan Round 1\n",
            }
            return 0, f"```json\n{json.dumps(summary)}\n```\n", ""

        with patch.object(
            runner.dispatcher, "dispatch", side_effect=arbiter_plan_dispatch
        ):
            st_pr, _, _ = runner._draft_fix_plan(
                1,
                "Principal review conflict",
                full_auto_arbiter=True,
                stage_name="principal_review",
                circuit_breaker_trigger="DOMAIN_OR_CRITICAL_CONFLICT",
            )
            st_g4, _, _ = runner._draft_fix_plan(
                2,
                "Gate 4 repeated failure",
                full_auto_arbiter=False,
                stage_name="gate4",
            )

        assert st_pr == "PLANNED"
        assert st_g4 == "PLANNED"
        assert (epic_dir / "fix_plan_round1_principal.md").is_file()
        assert (epic_dir / "fix_plan_round2_gate4.md").is_file()
        assert not (epic_dir / "fix_plan_round1.md").exists()

        log_subjects = _git(repo_fp, "log", "-n", "2", "--format=%s").splitlines()
        assert (
            log_subjects[1]
            == f"[{epic.upper()}] Add fix plan for Principal Review round 1"
        )
        assert log_subjects[0] == f"[{epic.upper()}] Add fix plan for Gate 4 round 2"

        # Cross-Model extra-round detection ignores a Principal Round 3 plan file
        assert full_auto_mode.consume_arbiter_extra_round(repo_fp, epic) is True
        runner.state.cross_model_round = 3
        runner.state.principal_round = 3
        (epic_dir / "fix_plan_round3_principal.md").write_text(
            "# Principal Round 3 Plan\n", encoding="utf-8"
        )
        assert runner._has_pending_arbiter_extra_round("code", 3) is False
        assert runner._has_pending_arbiter_extra_round("principal", 3) is True

        # 2. --epics uses armed base_branch='develop' by default, while explicit --base main overrides it
        repo_base = tmp_path / "repo_armed_base"
        _init_git_repo(repo_base, branch="main")
        e_dir = repo_base / ".devtool" / "epic" / "core_auth"
        e_dir.mkdir(parents=True, exist_ok=True)
        (e_dir / "core_auth.md").write_text(
            "# core_auth\n\n- **Status**: In Progress\n- **Depends on epic**: none\n",
            encoding="utf-8",
        )
        _git(repo_base, "add", "-A")
        _git(repo_base, "commit", "-q", "-m", "[CORE-AUTH] Seed epic on main")
        _git(repo_base, "checkout", "-q", "-b", "develop")
        (repo_base / "develop_marker.txt").write_text("develop\n", encoding="utf-8")
        _git(repo_base, "add", "develop_marker.txt")
        _git(repo_base, "commit", "-q", "-m", "[CORE-AUTH] Develop branch commit")
        _git(repo_base, "checkout", "-q", "main")

        full_auto_mode.arm_full_auto(
            repo_base, epics=["core-auth"], base_branch="develop", ttl_hours=12.0
        )

        # Dry-run without --base picks armed base_branch='develop'
        rc_default_dry = lifecycle_runner.main(
            ["--epics", "core-auth", "--root", str(repo_base), "--dry-run"]
        )
        out_default_dry = capsys.readouterr().out
        assert rc_default_dry == 0
        assert "- Target Base Branch: develop" in out_default_dry
        assert "base=develop" in out_default_dry

        # Dry-run with explicit --base main overrides armed base_branch
        rc_override_dry = lifecycle_runner.main(
            [
                "--epics",
                "core-auth",
                "--base",
                "main",
                "--root",
                str(repo_base),
                "--dry-run",
            ]
        )
        out_override_dry = capsys.readouterr().out
        assert rc_override_dry == 0
        assert "- Target Base Branch: main" in out_override_dry
        assert "base=main" in out_override_dry

        # Live queue execution without --base passes armed base_branch='develop' to runner
        seen_bases: list[str] = []
        base_runner_cls: Any = lifecycle_runner.LifecycleRunner

        class _BaseCapturingRunner(base_runner_cls):
            def run(self, *_a: Any, **_kw: Any) -> int:
                seen_bases.append(self.config.base_branch)
                self.state.last_commit_sha = _git(self.root, "rev-parse", "HEAD")
                self.state.active_stage = (
                    lifecycle_runner.StageName.AWAITING_FINISH.value
                )
                self.save_state()
                self._maybe_complete_full_auto_epic()
                return 0

        with patch.object(lifecycle_runner, "LifecycleRunner", _BaseCapturingRunner):
            rc_live_default = lifecycle_runner.main(
                ["--epics", "core-auth", "--root", str(repo_base)]
            )
        capsys.readouterr()
        assert rc_live_default == 0
        assert seen_bases == ["develop"]
        assert (repo_base / ".worktrees" / "core_auth" / "develop_marker.txt").is_file()

    def test_disarmed_fix_plan_naming_and_triage_parsing_preserve_baseline(
        self,
        tmp_path: Path,
    ) -> None:
        """Disarmed _draft_fix_plan, _parse_finding_rows, and _extract_cross_model_findings match baseline behavior."""
        repo = tmp_path / "repo_disarmed_baseline"
        epic = "playlist-core"
        epic_dir = _seed_epic_repo(repo, epic)
        runner = lifecycle_runner.LifecycleRunner(root=repo, epic_slug=epic)
        assert runner._is_full_auto_armed() is False

        def baseline_plan_dispatch(
            cli: str, args: list[str], prompt: str
        ) -> tuple[int, str, str]:
            summary = {
                "round": 2,
                "status": "PLANNED",
                "halt_criteria": [],
                "plan_markdown": "# Disarmed Gate 4 Plan Round 2\n",
            }
            return 0, f"```json\n{json.dumps(summary)}\n```\n", ""

        with patch.object(
            runner.dispatcher, "dispatch", side_effect=baseline_plan_dispatch
        ):
            status, criteria, _ = runner._draft_fix_plan(
                2,
                "Gate 4 repeated failure",
                full_auto_arbiter=False,
                stage_name="gate4",
            )

        assert status == "PLANNED"
        assert criteria == []
        assert (epic_dir / "fix_plan_round2.md").is_file()
        assert not (epic_dir / "fix_plan_round2_gate4.md").exists()
        last_subject = _git(repo, "log", "-n", "1", "--format=%s")
        assert (
            last_subject
            == f"[{epic.upper()}] Add fix plan for Cross-Model Review round 2"
        )

        # Disarmed _parse_finding_rows keeps baseline cells[-1] status & header rules (no 7-col Open remapping)
        seven_col_triage = (
            "## Round 1\n\n"
            "| # | Severity | Location | Problem | Status | Disposition | Proposed Action |\n"
            "|---|----------|----------|---------|--------|-------------|-----------------|\n"
            "| 1 | Important | src/a.py:10 | Issue A | Open | New | fix now |\n"
            "| 2 | Minor | src/b.py:20 | Issue B | Deferred | Carry | deferred: follow-up |\n"
        )
        disarmed_rows = runner._parse_finding_rows(
            seven_col_triage, "Cross-Model", target_round=1
        )
        assert len(disarmed_rows) == 2
        assert disarmed_rows[0]["status"] == "fix now"
        assert disarmed_rows[1]["status"] == "deferred: follow-up"

        armed_rows = runner._parse_finding_rows(
            seven_col_triage, "Cross-Model", target_round=1, armed_triage=True
        )
        assert [r["status"] for r in armed_rows] == ["Open", "deferred: follow-up"]

        # Disarmed _extract_cross_model_findings does NOT treat 'deferred:' as closed, whereas armed mode does
        review_md = (
            f"# Cross-Model Review: {epic}\n\n"
            "## Round 1\n\n"
            "| # | Severity | Location | Problem | Decision |\n"
            "|---|----------|----------|---------|----------|\n"
            "| 1 | Minor | src/b.py:20 | Issue B | deferred: next sprint |\n"
        )
        (epic_dir / "review_results.md").write_text(review_md, encoding="utf-8")
        disarmed_open = runner._extract_cross_model_findings(1, "")
        assert len(disarmed_open) == 1
        assert disarmed_open[0]["status"] == "deferred: next sprint"

        armed_open = runner._extract_cross_model_findings(1, "", armed_mode=True)
        assert armed_open == []

    def test_hard_halt_normalizes_arbiter_criteria_to_safety_floor_preserving_raw_detail(
        self,
        tmp_path: Path,
    ) -> None:
        """Armed HARD_HALT maps non-floor Arbiter criteria to TIER1_CRITICAL_CONFLICT while keeping raw criteria in pending_decision."""
        real_run = subprocess.run
        epic = "playlist-core"
        triage_cb = (
            "## Auto-Triage Gate\n\n"
            "- **Action**: CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)\n"
            "- **Round**: 1 / 3\n"
            "- **Directive**: Wire schema conflict on shared-contracts/api_contract.md.\n"
        )

        cases = (
            (
                "shared_contract_conflict",
                "SHARED_CONTRACT_CONFLICT",
                (
                    "```json\n"
                    + json.dumps(
                        {
                            "round": 1,
                            "status": "HARD_HALT",
                            "halt_criteria": ["SHARED_CONTRACT_CONFLICT"],
                            "conflict_proof": "Requires breaking wire contract change.",
                            "autonomous_decisions": [],
                            "plan_markdown": "",
                        }
                    )
                    + "\n```\n"
                ),
            ),
            (
                "unparseable_output",
                "UNPARSEABLE",
                "Arbiter failed to emit fenced JSON block.",
            ),
        )

        for label, expected_raw_token, arbiter_stdout in cases:
            repo = tmp_path / f"repo_norm_{label}"
            _seed_epic_repo(repo, epic)
            full_auto_mode.arm_full_auto(
                repo, epics=[epic], base_branch="main", ttl_hours=12.0
            )
            runner = lifecycle_runner.LifecycleRunner(root=repo, epic_slug=epic)
            runner.quota_gate = lambda *_a, **_kw: 0

            def fake_dispatch(
                cli: str,
                args: list[str],
                prompt: str,
                _out: str = arbiter_stdout,
            ) -> tuple[int, str, str]:
                return 0, _out, ""

            def route_run(cmd: Any, **kwargs: Any) -> Any:
                if isinstance(cmd, list) and cmd and cmd[0] in ("git", "ps"):
                    return real_run(cmd, **kwargs)
                if isinstance(cmd, list) and any(
                    "run_external_review.py" in str(c) for c in cmd
                ):
                    if "triage" in cmd:
                        return MagicMock(returncode=0, stdout=triage_cb, stderr="")
                    return MagicMock(returncode=1, stdout="", stderr="")
                return MagicMock(returncode=0, stdout="", stderr="")

            with (
                patch("subprocess.run", side_effect=route_run),
                patch.object(runner.dispatcher, "dispatch", side_effect=fake_dispatch),
            ):
                ok = runner.step_cross_model_review()

            assert ok is False, label
            assert runner.state.active_stage == lifecycle_runner.StageName.HALTED.value
            assert runner.state.halt_reason == "TIER1_CRITICAL_CONFLICT", label
            fam_state = full_auto_mode.read_full_auto_state(repo)
            assert fam_state["armed"] is False, label
            assert fam_state["disarmed_reason"] == "TIER1_CRITICAL_CONFLICT", label
            pending_reason = _read_pending_decision(repo, epic)["reason"]
            assert expected_raw_token in pending_reason, label
            assert expected_raw_token in (runner.state.last_error or ""), label
