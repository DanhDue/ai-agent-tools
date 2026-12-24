"""Tier C integration tests for Task 03 of dispatch_truthfulness: the runner asks the reviewer again.

Covers BDD Scenarios:
- DTF-HP-03: A refused reviewer is asked again and no implementer runs for it
- DTF-EC-03: A review that holds JSON keeps today's handling
- DTF-ST-03: Asking again uses no review pass
- DTF-AR-03: Both replies of a reviewer stay readable
- DTF-FR-03: A second unusable reply stops the task and a halted dispatch is not repeated
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import shutil
import subprocess
import sys
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
RUNNER_SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"
DEV_IMPL_SCRIPTS_DIR = (
    REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
)

EPIC = "dtf_demo"
TASK = "task_01_a"
REFUSAL_LINE = (
    'jetski: no output produced — a tool required the "read_file" permission '
    "that headless mode cannot prompt for, so it was auto-denied."
)
NO_JSON_NOTE = "gave no usable review (no JSON verdict); asking it again"
OTHER_COMMIT = "0" * 40
RUNNER_FILES = (
    "_epic_docs.py",
    "_stack_lifecycle_registry.py",
    "check_bdd_traceability.py",
    "compute_execution_order.py",
    "manage_worker_pool.py",
    "result_reports.py",
    "slug_utils.py",
    "sync_task_status.py",
    "task_contract.py",
)


@pytest.fixture(autouse=True)
def real_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The temporary home: `REAL_HOME` and `HOME` both name it, so no test reaches the host's state."""
    home = tmp_path / "temporary_home"
    home.mkdir()
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("HOME", str(home))
    for name in (
        "AGY_PROFILE",
        "ANTIGRAVITY_PROFILE",
        "AGY_PROGRAMMER_MODEL",
        "AGY_PROGRAMMER_EFFORT",
        "AGY_ASSISTANT_MODEL",
    ):
        monkeypatch.delenv(name, raising=False)
    return home


@dataclass(frozen=True)
class Reply:
    """What one stubbed dispatch answers: the text it writes to its log, its exit code, or a halt."""

    text: str = ""
    exit_code: int = 0
    no_profile: bool = False


@dataclass
class Run:
    """The outcome of `_execute_single_task` and what the stubbed dispatcher saw."""

    ok: bool
    runner: Any
    repo: Path
    impl_prompts: list[str]
    rev_prompts: list[str]


def _modules() -> tuple[ModuleType, ModuleType]:
    """`(lifecycle_runner, agy_dispatch)`, imported in the test body so a missing one fails the test and not the collection."""
    for path in (DEV_IMPL_SCRIPTS_DIR, RUNNER_SCRIPTS_DIR, SCRIPTS_DIR):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    import agy_dispatch
    import lifecycle_runner

    return lifecycle_runner, agy_dispatch


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=False
    )
    assert res.returncode == 0, (args, res.stderr or res.stdout)
    return res.stdout.strip()


def _seed_repo(repo: Path) -> str:
    """A repository with one task that needs review; returns its HEAD."""
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "DTF Tester")
    _git(repo, "config", "user.email", "dtf@example.invalid")
    (repo / ".gitignore").write_text(
        ".devtool/state/\n.devtool/logs/\n.devtool/.memory.lock\n.worktrees/\nbuild/\n__pycache__/\n*.pyc\n",
        encoding="utf-8",
    )
    scripts = repo / "skills" / "dev-implementation" / "resources" / "scripts"
    scripts.mkdir(parents=True)
    for name in RUNNER_FILES:
        shutil.copy2(DEV_IMPL_SCRIPTS_DIR / name, scripts / name)
    epic_dir = repo / ".devtool" / "epic" / EPIC
    features = repo / ".devtool" / "features"
    epic_dir.mkdir(parents=True)
    features.mkdir(parents=True)
    (epic_dir / f"{EPIC}.md").write_text("# Epic HLD\n", encoding="utf-8")
    (epic_dir / "bdd_scenarios.md").write_text("# BDD Scenarios\n", encoding="utf-8")
    (repo / "src").mkdir()
    (repo / "src" / "a.py").write_text("A = 0\n", encoding="utf-8")
    task_md = (
        f'---\nid: "{TASK}"\nstatus: "todo"\npriority: "high"\nepic: "{EPIC}"\n'
        'labels: []\nreview_tier: "full"\n---\n\n'
        f"# Task {TASK}\n\n## Dependencies & Blockers\n\nNone.\n\n"
        "## Files\n\nAllowed files:\n- `src/a.py`\n"
    )
    (features / f"{TASK}.md").write_text(task_md, encoding="utf-8")
    (epic_dir / f"{TASK}.md").write_text(task_md, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", f"[{EPIC.upper()}] Seed epic")
    return _git(repo, "rev-parse", "HEAD")


def _review(head: str, verdict: str = "APPROVED", *, blocked: bool = False) -> Reply:
    """A fenced review verdict for the commit `head`, with one blocker when `blocked`."""
    blockers = (
        [
            {
                "id": "BLK-1",
                "category": "BDD_VIOLATION",
                "file": "src/a.py",
                "summary": "Fix the return code",
                "remediation": "Return 0",
            }
        ]
        if blocked
        else []
    )
    payload = {
        "task_id": TASK,
        "pass": 1,
        "verdict": verdict,
        "head_sha": head,
        "done_gate": "PASS",
        "blockers": blockers,
        "observations": [],
    }
    return Reply(f"```json\n{json.dumps(payload)}\n```\n")


def _run_task(repo: Path, real_home: Path, reviewer: list[Reply]) -> Run:
    """Run the task through the real `_dispatch_persona`; a `ModelDispatcher` with a stubbed pool answers.

    The implementer always answers DONE for the current HEAD. The reviewer answers `reviewer[n]` to
    its n-th call, and the last entry to any call after that. Each answer is written to the log path
    that the dispatcher was given, as the pool does.
    """
    runner_module, agy_dispatch = _modules()
    head = _git(repo, "rev-parse", "HEAD")
    impl_prompts: list[str] = []
    rev_prompts: list[str] = []

    def pool_dispatcher(
        binding: Any, mode: str, *, prompt_file: Path, log: Path, **_kwargs: Any
    ) -> Any:
        prompt = Path(prompt_file).read_text(encoding="utf-8")
        if binding.persona == "programmer":
            impl_prompts.append(prompt)
            summary = {
                "task_id": TASK,
                "status": "DONE",
                "head_sha": head,
                "verify": "PASS",
                "finalized": False,
            }
            reply = Reply(f"```json\n{json.dumps(summary)}\n```\n")
        else:
            rev_prompts.append(prompt)
            reply = reviewer[min(len(rev_prompts), len(reviewer)) - 1]
        if reply.no_profile:
            return agy_dispatch.DispatchResult(
                status="no_profile",
                profile_used=None,
                attempts=1,
                exit_code=2,
                reason="pool_exhausted",
                report=["Stopped: all agy profiles are out of quota."],
            )
        Path(log).write_text(reply.text, encoding="utf-8")
        failed = reply.exit_code != 0
        return agy_dispatch.DispatchResult(
            status="task_failure" if failed else "ok",
            profile_used=None,
            attempts=1,
            exit_code=reply.exit_code,
            reason=None,
            report=reply.text.splitlines() if failed else [],
        )

    dispatcher = runner_module.ModelDispatcher(
        repo, timeout_seconds=60, real_home=real_home, pool_dispatcher=pool_dispatcher
    )
    runner = runner_module.LifecycleRunner(root=repo, epic_slug=EPIC)
    ok = runner._execute_single_task(TASK, dispatcher=dispatcher)
    return Run(ok, runner, repo, impl_prompts, rev_prompts)


def test_dtf_hp_03_refused_reviewer_is_asked_again_without_an_implementer_run(
    tmp_path: Path, real_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """[DTF-HP-03] A refused reviewer is asked again and no implementer runs for it."""
    repo = tmp_path / "repo"
    head = _seed_repo(repo)

    run = _run_task(repo, real_home, [Reply(REFUSAL_LINE, exit_code=1), _review(head)])

    assert run.ok is True
    assert len(run.impl_prompts) == 1
    assert len(run.rev_prompts) == 2
    assert run.rev_prompts[0] == run.rev_prompts[1]
    assert (
        "task-reviewer gave no usable review (permission_denied_plan_mode); asking it again"
        in capsys.readouterr().out
    )


def test_dtf_ec_03_review_that_holds_json_keeps_todays_handling(
    tmp_path: Path, real_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """[DTF-EC-03] A review that holds JSON keeps today's handling."""
    repo = tmp_path / "repo"
    head = _seed_repo(repo)

    run = _run_task(repo, real_home, [_review(OTHER_COMMIT), _review(head)])

    assert run.ok is True
    assert len(run.impl_prompts) == 2
    assert len(run.rev_prompts) == 2
    assert "Reviewer feedback to address:" in run.impl_prompts[1]
    assert "asking it again" not in capsys.readouterr().out


def test_dtf_st_03_asking_again_uses_no_review_pass(
    tmp_path: Path, real_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """[DTF-ST-03] Asking again uses no review pass."""
    repo = tmp_path / "repo"
    head = _seed_repo(repo)

    run = _run_task(
        repo,
        real_home,
        [
            _review(head, "CHANGES_REQUESTED", blocked=True),
            Reply("Looks good to me."),
            _review(head),
        ],
    )

    assert run.ok is True
    assert len(run.impl_prompts) == 2
    assert len(run.rev_prompts) == 3
    assert run.rev_prompts[1] == run.rev_prompts[2]
    assert "Pass 2" in run.rev_prompts[1]
    assert "Pass 2" in run.rev_prompts[2]
    assert capsys.readouterr().out.count(NO_JSON_NOTE) == 1


def test_dtf_ar_03_both_replies_of_a_reviewer_stay_readable(
    tmp_path: Path, real_home: Path
) -> None:
    """[DTF-AR-03] Both replies of a reviewer stay readable."""
    repo = tmp_path / "repo"
    head = _seed_repo(repo)

    run = _run_task(repo, real_home, [Reply("first reply"), _review(head)])

    logs = repo / ".devtool" / "logs" / "tasks"
    assert run.ok is True
    assert "first reply" in (logs / f"{TASK}.review.log").read_text(encoding="utf-8")
    assert "APPROVED" in (logs / f"{TASK}.review.retry.log").read_text(encoding="utf-8")


def test_dtf_fr_03_second_unusable_reply_stops_the_task_and_a_halt_is_not_repeated(
    tmp_path: Path, real_home: Path
) -> None:
    """[DTF-FR-03] A second unusable reply stops the task and a halted dispatch is not repeated."""
    refused_repo = tmp_path / "refused"
    _seed_repo(refused_repo)

    refused = _run_task(refused_repo, real_home, [Reply(REFUSAL_LINE, exit_code=1)])

    assert refused.ok is False
    assert len(refused.impl_prompts) == 1
    assert len(refused.rev_prompts) == 2
    assert "permission_denied_plan_mode" in str(refused.runner.state.last_error)

    halted_repo = tmp_path / "halted"
    _seed_repo(halted_repo)

    halted = _run_task(halted_repo, real_home, [Reply(no_profile=True)])

    assert halted.ok is False
    assert len(halted.impl_prompts) == 1
    assert len(halted.rev_prompts) == 1
    assert halted.runner.state.halt_reason == "QUOTA_LOW"
