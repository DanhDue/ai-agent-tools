"""Integration tests for Task 06: the brief names the file that the gate reads.

Covers BDD Scenarios:
- CER-HP-08: the brief for a programmer names the file that the gate reads, with the three checks
- CER-HP-09: a fix plan has to say whether the tag of a finding holds (two briefs, two runner prompts)
- CER-HP-10: a fixer is told to stay with the finding, and no worker writes shared memory
- CER-EC-06: the brief fits a satellite repository, a task without a red test, a short task id and no task
- CER-AR-01: two sources for one sentence do not exist
- CER-AR-02: the runner's prompt names one task file
- CER-FR-04: a brief for a task that does not exist says so
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from typing import Any
from unittest.mock import patch

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
LIFECYCLE_SCRIPTS = REPO_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"
RESUME_SCRIPT = SCRIPTS_DIR / "resume_context.py"
RUNNER_SCRIPT = LIFECYCLE_SCRIPTS / "lifecycle_runner.py"
TRIAGE_DOC = (
    REPO_ROOT / "skills" / "cross-model-review" / "references" / "review-triage.md"
)

KIT_SCRIPTS = "skills/dev-implementation/resources/scripts"
TAG_VERDICT = "a verdict on whether the tag holds"
TAG_ASK = f"the behaviour at the previous round's SHA, and {TAG_VERDICT}"


@pytest.fixture(autouse=True)
def _own_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point HOME and REAL_HOME at a folder under tmp_path and clear every profile variable."""
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    for name in (
        "AGY_PROFILE",
        "ANTIGRAVITY_PROFILE",
        "AGY_PROGRAMMER_MODEL",
        "AGY_PROGRAMMER_EFFORT",
        "AGY_ASSISTANT_MODEL",
        "D3NEXUS_KIT",
    ):
        monkeypatch.delenv(name, raising=False)
    return home


@pytest.fixture
def runner_modules(monkeypatch: pytest.MonkeyPatch) -> tuple[Any, Any]:
    """The lifecycle runner and the full-auto module, imported when a test asks for them."""
    for path in (LIFECYCLE_SCRIPTS, DEV_IMPL_SCRIPTS, SCRIPTS_DIR):
        monkeypatch.syspath_prepend(str(path))
    return importlib.import_module("lifecycle_runner"), importlib.import_module(
        "full_auto_mode"
    )


def _git(cwd: Path, *args: str) -> None:
    result = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, f"git {' '.join(args)} failed: {result.stderr}"


def _task_text(
    task_id: str, label: str, *, red_na: bool = False, measure: bool = False
) -> str:
    """A task file whose Verification table the gate can parse."""
    rows = ["| V1 | RED | `python3 -m pytest -q tests/test_demo.py` | exit 1 | — |"]
    if red_na:
        rows = []
    if measure:
        rows.append("| V1 | MEASURE | `python3 scripts/measure_demo.py` | exit 0 | — |")
    rows.append(
        f"| V{len(rows) + 1} | GREEN | `python3 -m pytest -q tests/test_demo.py` | exit 0 | — |"
    )
    reason = "RED: n/a — the task measures and adds no test\n\n" if red_na else ""
    return (
        f'---\nid: "{task_id}"\nstatus: "todo"\nepic: "{label}"\n'
        f'labels: ["{label}"]\n---\n\n# {task_id}\n\n'
        "## Files\n\nAllowed files:\n- `src/demo.py`\n\n"
        f"## Verification\n\n{reason}"
        "| ID | Phase | Command | Expect | Needs |\n"
        "|----|-------|---------|--------|-------|\n" + "\n".join(rows) + "\n\n"
        "## Definition of Done\n\n- [ ] Done (V1)\n"
    )


def _seed_epic(
    repo: Path,
    folder: str,
    label: str,
    tasks: dict[str, str],
    *,
    copies: bool = False,
    in_epic_dir: bool = True,
) -> None:
    epic = repo / ".devtool" / "epic" / folder
    epic.mkdir(parents=True, exist_ok=True)
    (epic / f"{folder}.md").write_text(f"# {folder} HLD\n", encoding="utf-8")
    (epic / "bdd_scenarios.md").write_text("# BDD\n", encoding="utf-8")
    features = repo / ".devtool" / "features"
    features.mkdir(parents=True, exist_ok=True)
    for task_id, text in tasks.items():
        if in_epic_dir:
            (epic / f"{task_id}.md").write_text(text, encoding="utf-8")
        if copies:
            (features / f"{task_id}.md").write_text(text, encoding="utf-8")


def _seed_repo(path: Path, *, kit: bool) -> Path:
    """A git repository; with the kit layout when `kit`, else a satellite repository."""
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "main")
    _git(path, "config", "user.name", "CER Tester")
    _git(path, "config", "user.email", "cer@example.invalid")
    if kit:
        (path / "skills" / "dev-implementation" / "resources" / "scripts").mkdir(
            parents=True
        )
    return path


def _brief(
    repo: Path, home: Path, role: str, *args: str
) -> subprocess.CompletedProcess[str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
    }
    env.update({"HOME": str(home), "REAL_HOME": str(home), "WORKSPACE_ROOT": str(repo)})
    result = subprocess.run(
        [
            sys.executable,
            str(RESUME_SCRIPT),
            "--emit-prompt",
            "brief",
            "--brief-role",
            role,
            *args,
        ],
        cwd=str(repo),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, (
        f"brief for {role} exited {result.returncode}: {result.stderr}"
    )
    return result


def _checks_block(stdout: str) -> str:
    """The lines from `TASK FILE AND CHECKS:` to the next blank line; empty when absent."""
    if "TASK FILE AND CHECKS:" not in stdout:
        return ""
    return (
        "TASK FILE AND CHECKS:"
        + stdout.split("TASK FILE AND CHECKS:", 1)[1].split("\n\n", 1)[0]
    )


def test_cer_hp_08_the_brief_for_a_programmer_names_the_file_that_the_gate_reads(
    tmp_path: Path,
) -> None:
    """[CER-HP-08] [Tier C - Integration] the brief for a programmer names the file that the gate reads."""
    repo = _seed_repo(tmp_path / "kit_repo", kit=True)
    _seed_epic(
        repo, "demo", "demo", {"task_01_first": _task_text("task_01_first", "demo")}
    )

    result = _brief(
        repo,
        tmp_path / "home",
        "task-implementer",
        "--epic",
        "demo",
        "--task",
        "task_01_first",
    )

    block = _checks_block(result.stdout)
    task_file = ".devtool/epic/demo/task_01_first.md"
    assert block, "the brief holds no 'TASK FILE AND CHECKS:' block"
    assert f"- Task file: {task_file}." in block, (
        f"the block does not name the file: {block}"
    )
    for verb in ("red", "verify", "status"):
        command = f"python3 {KIT_SCRIPTS}/run_task_checks.py {verb} {task_file}"
        assert command in block, (
            f"the block lacks the {verb} command {command!r}: {block}"
        )
    assert 'must print "done gate: PASS"' in block, (
        f"the status line lacks its promise: {block}"
    )
    assert ".devtool/features/ follows it" in block, f"the copy is not named: {block}"


def test_cer_hp_09_a_fix_plan_has_to_say_whether_the_tag_of_a_finding_holds(
    tmp_path: Path, runner_modules: tuple[Any, Any]
) -> None:
    """[CER-HP-09] [Tier C - Integration] a fix plan has to say whether the tag of a finding holds."""
    lifecycle_runner, full_auto_mode = runner_modules
    home = tmp_path / "home"
    repo = _seed_repo(tmp_path / "kit_repo", kit=True)
    _seed_epic(
        repo, "demo", "demo", {"task_01_first": _task_text("task_01_first", "demo")}
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Seed")
    fix_planner = ("fix-planner", "--epic", "demo", "--task", "task_01_first")

    texts: dict[str, str] = {}
    texts["brief, model without commands"] = _brief(repo, home, *fix_planner).stdout
    assert "agy --sandbox --mode plan" in texts["brief, model without commands"], (
        "the default reviewer should be the one that may not run commands"
    )
    config = repo / ".agents" / "config" / "personas.json"
    config.parent.mkdir(parents=True)
    config.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "overrides": {
                    "ai_architect_reviewer": {"model": "claude-opus", "effort": "high"}
                },
            }
        ),
        encoding="utf-8",
    )
    texts["brief, model with commands"] = _brief(repo, home, *fix_planner).stdout
    assert "agy --sandbox --mode plan" not in texts["brief, model with commands"], (
        "the override should give a reviewer that may run commands"
    )

    runner = lifecycle_runner.LifecycleRunner(root=repo, epic_slug="demo")
    captured: list[str] = []

    def stop_after_capture(
        persona: str, mode: str, prompt: str, **_kwargs: Any
    ) -> tuple[int, str, str, bool]:
        captured.append(prompt)
        return 1, "", "", False

    full_auto_mode.arm_full_auto(
        repo, epics=["demo"], base_branch="main", ttl_hours=2.0
    )
    with patch.object(runner, "_dispatch_persona", side_effect=stop_after_capture):
        runner._draft_fix_plan(1, "Triage Findings", full_auto_arbiter=False)
        runner._draft_fix_plan(1, "Triage Findings", full_auto_arbiter=True)
    assert len(captured) == 2, f"the runner built {len(captured)} prompts, not 2"
    texts["runner prompt, normal"], texts["runner prompt, automatic"] = captured

    for label, text in texts.items():
        for needle in (
            "## Same-Family Enumeration",
            "## Before/After Trace",
            "## Convergence Options",
            "[INCOMPLETE_FIX]",
            "[NEW_REGRESSION]",
            TAG_ASK,
        ):
            assert needle in text, f"{label}: missing {needle!r}"


def test_cer_hp_10_a_fixer_is_told_to_stay_with_the_finding_and_no_worker_writes_shared_memory(
    tmp_path: Path,
) -> None:
    """[CER-HP-10] [Tier C - Integration] a fixer is told to stay with the finding, and no worker writes shared memory."""
    repo = _seed_repo(tmp_path / "kit_repo", kit=True)
    _seed_epic(
        repo, "demo", "demo", {"task_01_first": _task_text("task_01_first", "demo")}
    )
    briefs = {
        role: _brief(
            repo, tmp_path / "home", role, "--epic", "demo", "--task", "task_01_first"
        ).stdout
        for role in ("review-fixer", "task-implementer", "task-reviewer")
    }

    fixer_rule = "Change only what a finding names."
    assert fixer_rule in briefs["review-fixer"], "the fixer brief lacks the scope rule"
    for sentence in (
        "A related case goes into the decision text or a new observation, unless the finding cannot be closed without it.",
        "When a fix adds a list of names to match, one test uses each name where it means something else.",
    ):
        assert sentence in briefs["review-fixer"], f"the fixer brief lacks {sentence!r}"
    for role in ("review-fixer", "task-implementer"):
        assert "NO SHARED MEMORY:" in briefs[role], f"{role}: no memory rule"
        assert "MEMORY.md" in briefs[role], f"{role}: the rule does not name MEMORY.md"
    for needle in (fixer_rule, "NO SHARED MEMORY:", "MEMORY.md"):
        assert needle not in briefs["task-reviewer"], (
            f"the reviewer brief holds {needle!r}"
        )


def test_cer_ec_06_the_brief_fits_a_satellite_a_task_without_a_red_test_a_short_id_and_no_task(
    tmp_path: Path,
) -> None:
    """[CER-EC-06] [Tier C - Integration] the brief fits a satellite repository, a task without a red test, a short task id and a brief without a task."""
    home = tmp_path / "home"
    satellite = _seed_repo(tmp_path / "satellite", kit=False)
    _seed_epic(
        satellite,
        "demo",
        "demo",
        {
            "task_01_first": _task_text("task_01_first", "demo"),
            "task_02_measure": _task_text(
                "task_02_measure", "demo", red_na=True, measure=True
            ),
        },
    )
    _seed_epic(
        satellite,
        "other_demo",
        "other-demo",
        {"task_01_first": _task_text("task_01_first", "other-demo")},
    )

    plain = _brief(
        satellite, home, "task-implementer", "--epic", "demo", "--task", "task_01_first"
    )
    block = _checks_block(plain.stdout)
    kit_scripts = f"$D3NEXUS_KIT/{KIT_SCRIPTS}"
    for verb in ("red", "verify", "status"):
        command = f"python3 {kit_scripts}/run_task_checks.py {verb} .devtool/epic/demo/task_01_first.md"
        assert command in block, (
            f"satellite: no {verb} command {command!r} in {block!r}"
        )

    measuring = _checks_block(
        _brief(
            satellite,
            home,
            "task-implementer",
            "--epic",
            "demo",
            "--task",
            "task_02_measure",
        ).stdout
    )
    measure_command = f"python3 {kit_scripts}/run_task_checks.py measure .devtool/epic/demo/task_02_measure.md"
    verify_command = "run_task_checks.py verify"
    assert measure_command in measuring, f"no measure command in {measuring!r}"
    assert "run_task_checks.py red" not in measuring, (
        f"a red command remains: {measuring!r}"
    )
    assert measuring.index("run_task_checks.py measure") < measuring.index(
        verify_command
    ), f"the measure line does not stand before the verify line: {measuring!r}"

    short = _brief(
        satellite, home, "task-implementer", "--epic", "other-demo", "--task", "task_01"
    )
    assert ".devtool/epic/other_demo/task_01_first.md" in _checks_block(short.stdout), (
        f"the short id does not lead to the file: {_checks_block(short.stdout)!r}"
    )
    assert "does not exist" not in short.stdout, (
        "the second epic's file was called missing"
    )

    without_task = _checks_block(
        _brief(satellite, home, "task-implementer", "--epic", "demo").stdout
    )
    assert ".devtool/epic/demo/<task_id>.md" in without_task, (
        f"no placeholder: {without_task!r}"
    )
    for verb in ("red", "verify", "status"):
        assert (
            f"run_task_checks.py {verb} .devtool/epic/demo/<task_id>.md" in without_task
        ), f"no {verb} command without a task id: {without_task!r}"


def test_cer_ar_01_two_sources_for_one_sentence_do_not_exist() -> None:
    """[CER-AR-01] [Tier C - Integration] two sources for one sentence do not exist."""
    resume_source = RESUME_SCRIPT.read_text(encoding="utf-8")
    runner_source = RUNNER_SCRIPT.read_text(encoding="utf-8")
    triage = TRIAGE_DOC.read_text(encoding="utf-8")

    assert resume_source.count(TAG_VERDICT) == 1, (
        f"scripts/resume_context.py holds the words {resume_source.count(TAG_VERDICT)} times"
    )
    assert TAG_VERDICT not in runner_source, "lifecycle_runner.py repeats the sentence"
    entry = next(
        (
            line
            for line in triage.splitlines()
            if "Mandatory 3-Section `fix-planner` Contract" in line
        ),
        "",
    )
    assert TAG_VERDICT in entry, (
        f"review-triage.md does not name the duty in its fix-plan entry: {entry!r}"
    )


def test_cer_ar_02_the_runners_prompt_names_one_task_file(
    tmp_path: Path, runner_modules: tuple[Any, Any]
) -> None:
    """[CER-AR-02] [Tier C - Integration] the runner's prompt names one task file."""
    lifecycle_runner, _full_auto_mode = runner_modules
    task_id = "task_01_first"
    cases = {
        "demo": {"in_epic_dir": True},
        "copy_only": {"in_epic_dir": False},
    }
    prompts: dict[str, str] = {}
    for epic, options in cases.items():
        repo = _seed_repo(tmp_path / f"repo_{epic}", kit=True)
        _seed_epic(
            repo,
            epic,
            epic,
            {task_id: _task_text(task_id, epic)},
            copies=True,
            **options,
        )
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "Seed")
        runner = lifecycle_runner.LifecycleRunner(root=repo, epic_slug=epic)
        task_file = runner._find_task_file(task_id)
        assert task_file is not None, f"{epic}: the runner found no task file"
        prompts[epic] = runner._build_task_prompt(task_id, task_file, repo)

    assert f".devtool/epic/demo/{task_id}.md" in prompts["demo"], (
        "the prompt lacks the epic file"
    )
    assert f".devtool/features/{task_id}.md" not in prompts["demo"], (
        "the prompt still names the copy under .devtool/features/"
    )
    assert f".devtool/features/{task_id}.md" in prompts["copy_only"], (
        "the prompt of the copy-only epic does not name the copy"
    )
    copy_only = prompts["copy_only"]
    assert "does not exist" not in copy_only, (
        "the prompt of the copy-only epic calls the copy missing"
    )
    assert f".devtool/epic/copy_only/{task_id}.md" not in copy_only, (
        "the prompt of the copy-only epic names a second task file"
    )
    assert f"- Task file: .devtool/features/{task_id}.md." in _checks_block(
        copy_only
    ), "the block of the copy-only epic does not name the copy"


def test_two_prompts_built_at_once_hold_only_their_own_brief(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    runner_modules: tuple[Any, Any],
) -> None:
    """Two slots that build their prompts at once do not swap the briefs (SE-16)."""
    lifecycle_runner, _full_auto_mode = runner_modules
    repo = _seed_repo(tmp_path / "repo", kit=True)
    task_ids = ("task_01_a", "task_02_b")
    _seed_epic(repo, "demo", "demo", {t: _task_text(t, "demo") for t in task_ids})
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Seed")
    runner = lifecycle_runner.LifecycleRunner(root=repo, epic_slug="demo")
    rc_mod = lifecycle_runner._resume_context()
    # A runner that swaps sys.stdout leaves it on a buffer; the guard puts it back.
    monkeypatch.setattr(sys, "stdout", sys.stdout)

    a_in, b_in, a_done = threading.Event(), threading.Event(), threading.Event()
    real_block = rc_mod._task_checks_block

    def slow_block(root: Path, epic_dir: str, task_id: str, prefix: str) -> str:
        if task_id == "task_01_a":
            a_in.set()
            b_in.wait(10)
        else:
            b_in.set()
            a_done.wait(10)
        return real_block(root, epic_dir, task_id, prefix)

    monkeypatch.setattr(rc_mod, "_task_checks_block", slow_block)

    def build(task_id: str) -> str:
        task_file = runner._find_task_file(task_id)
        assert task_file is not None, f"the runner found no task file for {task_id}"
        try:
            return runner._build_task_prompt(task_id, task_file, repo)
        finally:
            if task_id == "task_01_a":
                a_done.set()

    with ThreadPoolExecutor(2) as pool:
        future_a = pool.submit(build, "task_01_a")
        assert a_in.wait(10), "the first prompt never reached the checks block"
        future_b = pool.submit(build, "task_02_b")
        prompt_a, prompt_b = future_a.result(30), future_b.result(30)

    for prompt, own, other in (
        (prompt_a, "task_01_a", "task_02_b"),
        (prompt_b, "task_02_b", "task_01_a"),
    ):
        assert f"- Task file: .devtool/epic/demo/{own}.md." in _checks_block(prompt), (
            f"the prompt of {own} lacks its own checks block: {_checks_block(prompt)!r}"
        )
        assert other not in prompt, f"the prompt of {own} names {other}"


@pytest.mark.parametrize("folder", ["features", "features/done"])
def test_a_brief_for_a_task_held_only_as_a_copy_names_the_copy(
    tmp_path: Path, folder: str
) -> None:
    """The command-line brief of a copy-only task names the copy that `finalize-slot` reads (SE-15)."""
    repo = _seed_repo(tmp_path / "kit_repo", kit=True)
    _seed_epic(repo, "demo", "demo", {})
    copy_dir = repo / ".devtool" / folder
    copy_dir.mkdir(parents=True, exist_ok=True)
    (copy_dir / "task_01_first.md").write_text(
        _task_text("task_01_first", "demo"), encoding="utf-8"
    )

    result = _brief(
        repo,
        tmp_path / "home",
        "task-implementer",
        "--epic",
        "demo",
        "--task",
        "task_01_first",
    )

    task_file = f".devtool/{folder}/task_01_first.md"
    block = _checks_block(result.stdout)
    assert f"- Task file: {task_file}." in block, f"the block lacks the copy: {block!r}"
    verify = f"python3 {KIT_SCRIPTS}/run_task_checks.py verify {task_file}"
    assert verify in block, f"the verify command does not name the copy: {block!r}"
    assert "does not exist" not in result.stdout, "the brief calls the copy missing"
    assert "follows it" not in result.stdout, "the brief names a second copy"


def test_cer_fr_04_a_brief_for_a_task_that_does_not_exist_says_so(
    tmp_path: Path,
) -> None:
    """[CER-FR-04] [Tier C - Integration] a brief for a task that does not exist says so."""
    repo = _seed_repo(tmp_path / "kit_repo", kit=True)
    _seed_epic(
        repo, "demo", "demo", {"task_01_first": _task_text("task_01_first", "demo")}
    )

    result = _brief(
        repo,
        tmp_path / "home",
        "task-implementer",
        "--epic",
        "demo",
        "--task",
        "task_77_missing",
    )

    assert result.returncode == 0, f"the brief exited {result.returncode}"
    assert ".devtool/epic/demo/task_77_missing.md does not exist" in result.stdout, (
        "the brief does not say that the task file is missing"
    )
    assert "run_task_checks.py" not in _checks_block(result.stdout), (
        "a command follows the missing file"
    )
