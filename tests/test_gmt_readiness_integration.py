"""Tier C tests of the R1 line of a failed readiness sub-check on the fixture repository."""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import vint_support

import dtrp_support as ds

DESIGN = "check_task_contract.py --design"
ORDER = "compute_execution_order.py"
COVERAGE = "check_bdd_traceability.py plan"
TASK_FILES = tuple(f"{ds.EPIC_PATH}/{stem}.md" for stem in ds.STEMS)
# The three broken commands of the first task, each with the command that repairs it.
BROKEN = (
    ("python3 tool.py red1", "python3 tools/one.py"),
    ("python3 tool.py green1", "python3 tools/two.py"),
    ("mypy tool.py", "mypy tools/three.py"),
)


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    for name in ("HOME", "REAL_HOME"):
        monkeypatch.setenv(name, str(home))
    monkeypatch.delenv("FORCE_COLOR", raising=False)


def r1_lines(stdout: str, severity: str, name: str) -> list[str]:
    """The texts behind `name` on the R1 lines of one severity."""
    prefix = f"R1 {severity} {name}: "
    return [
        line.removeprefix(prefix)
        for line in stdout.splitlines()
        if line.startswith(prefix)
    ]


def command_line(script: str, *args: str) -> str:
    """The command a reader runs from the repository root; the kit lies outside it."""
    return shlex.join(["python3", str(vint_support.DI_SCRIPTS / script), *args])


def design_command(*options: str) -> str:
    return command_line(
        "check_task_contract.py",
        "--design",
        *options,
        "--hld",
        f"{ds.EPIC_PATH}/{ds.EPIC}.md",
        "--tasks",
        *TASK_FILES,
    )


def coverage_command() -> str:
    return command_line(
        "check_bdd_traceability.py",
        "plan",
        "--scenarios",
        f"{ds.EPIC_PATH}/bdd_scenarios.md",
        "--tasks",
        *TASK_FILES,
    )


def run_shell(command: str, repo: Path) -> subprocess.CompletedProcess[str]:
    """Run `command` in a shell in `repo`; `python3` is the interpreter of the tests."""
    path = f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}"
    return subprocess.run(
        command,
        shell=True,
        cwd=repo,
        env={**os.environ, "PATH": path},
        capture_output=True,
        text=True,
        check=False,
    )


def observed_case(tmp_path: Path) -> Path:
    """The demo epic of the observation: a warned folder and three commands on missing files."""
    tasks = ds.default_tasks()
    first = tasks[ds.STEMS[0]]
    for good, broken in (("ruff check tool.py", "ruff check tests"), *BROKEN):
        assert good in first
        first = first.replace(good, broken)
    tasks[ds.STEMS[0]] = first
    repo = ds.make_design_repo(
        tmp_path,
        tasks=tasks,
        base_files={".gitignore": "build/\n.worktrees/\ntests/gen.py\n"},
    )
    (repo / "tests/gen.py").write_text("GENERATED = 1\n", encoding="utf-8")
    return repo


def repair(repo: Path, broken: str, good: str) -> None:
    """Put the good command back into the first task and into its mirror."""
    for folder in (ds.EPIC_PATH, ds.FEATURES_PATH):
        path = repo / folder / f"{ds.STEMS[0]}.md"
        text = path.read_text(encoding="utf-8")
        assert broken in text
        path.write_text(text.replace(broken, good), encoding="utf-8")


def test_gmt_hp_01_readiness_quotes_the_first_contract_problem_their_number_and_the_command(
    tmp_path: Path,
) -> None:
    """[GMT-HP-01] [Tier C - Integration] readiness quotes the first contract problem, their number and the command."""
    repo = observed_case(tmp_path)
    for args, options in (
        ((), ()),
        (("--post-design",), ("--allow-existing-done-new",)),
    ):
        done = ds.readiness(repo, *args)

        assert done.returncode == 1, done.stdout
        [failure] = r1_lines(done.stdout, "FAIL", DESIGN)
        assert failure.startswith("3 problems; first: "), failure
        warned = [line for line in done.stdout.splitlines() if "gen.py" in line]
        assert warned, done.stdout
        assert all(line.startswith(f"R1 WARN {DESIGN}: ") for line in warned), warned
        command = failure.split("; all: ")[1]
        assert command == design_command(*options)
        listed = run_shell(command, repo)
        assert listed.returncode == 1, listed.stderr
        printed = listed.stdout.splitlines()
        assert "Result: 3 problems — FAIL" in printed
        assert failure == f"3 problems; first: {printed[0]}; all: {command}"


def test_gmt_ec_01_a_sub_check_without_a_problem_line_keeps_its_last_line(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[GMT-EC-01] [Tier C - Integration] a sub-check without a problem line keeps its last line."""
    readiness = vint_support.load_script_module("check_epic_readiness")
    repo = ds.make_design_repo(tmp_path)
    stand_in = tmp_path / "stand_in.py"
    real_run = subprocess.run

    def run(cmd: list[str], *args: Any, **kwargs: Any) -> Any:
        if Path(cmd[1]).name == "check_task_contract.py":
            cmd = [sys.executable, str(stand_in)]
        return real_run(cmd, *args, **kwargs)

    stub = SimpleNamespace(run=run, CalledProcessError=subprocess.CalledProcessError)
    monkeypatch.setattr(readiness, "subprocess", stub)
    monkeypatch.chdir(repo)

    for source, quoted in (
        (
            'raise RuntimeError("the stand-in crashed")\n',
            "RuntimeError: the stand-in crashed",
        ),
        (
            "import sys\n"
            'print("something else")\n'
            'print("warning: from the stand-in", file=sys.stderr)\n'
            "sys.exit(1)\n",
            "something else",
        ),
        ("raise SystemExit(1)\n", "no output"),
    ):
        stand_in.write_text(source, encoding="utf-8")

        assert readiness.main([ds.EPIC]) == 1
        stdout = capsys.readouterr().out
        assert r1_lines(stdout, "FAIL", DESIGN) == [
            f"{quoted}; all: {design_command()}"
        ]


def test_gmt_st_01_the_number_falls_as_the_problems_are_repaired(
    tmp_path: Path,
) -> None:
    """[GMT-ST-01] [Tier C - Integration] the number falls as the problems are repaired."""
    repo = observed_case(tmp_path)

    for (good, broken), left in zip(
        BROKEN, ("2 problems; first: ", "1 problem; first: ", None)
    ):
        repair(repo, broken, good)
        done = ds.readiness(repo)
        failures = r1_lines(done.stdout, "FAIL", DESIGN)

        if left is None:
            assert failures == [], done.stdout
        else:
            assert len(failures) == 1, done.stdout
            assert failures[0].startswith(left), failures[0]
        assert any("gen.py" in text for text in r1_lines(done.stdout, "WARN", DESIGN))


def test_gmt_ar_01_the_order_check_and_the_scenario_coverage_follow_the_same_rule(
    tmp_path: Path,
) -> None:
    """[GMT-AR-01] [Tier C - Integration] the order check and the scenario coverage follow the same rule."""
    alpha, beta, _ = ds.STEMS
    tasks = ds.default_tasks()
    tasks[alpha] = ds.task_text(alpha, mention="Carries LCD-1.", blocked_by=[beta])
    for name in ("cycle", "uncovered"):
        (tmp_path / name).mkdir()
    cycle = ds.make_design_repo(tmp_path / "cycle", tasks=tasks)

    done = ds.readiness(cycle)

    command = command_line(ORDER, ds.EPIC)
    listed = run_shell(command, cycle)
    error = listed.stderr.splitlines()[-1]
    assert listed.returncode == 1 and error.startswith(
        "Cannot compute an execution order: "
    ), listed.stderr
    assert r1_lines(done.stdout, "FAIL", ORDER) == [f"{error}; all: {command}"]

    repo = ds.make_design_repo(tmp_path / "uncovered")
    bdd = repo / ds.EPIC_PATH / "bdd_scenarios.md"
    first_task = repo / ds.EPIC_PATH / f"{alpha}.md"
    document = bdd.read_text(encoding="utf-8")
    task = first_task.read_text(encoding="utf-8")
    block = (
        "\n```gherkin\nScenario: [{0}] [Tier A - Unit] Scenario {0}\n"
        "  Given something\n```\n"
    )
    uncovered = document + block.format("DEMO-HP-04") + block.format("DEMO-HP-05")
    for scenarios, covers, expected, code in (
        (uncovered, "", "2 problems; first: DEMO-HP-04: no task covers it", 1),
        (
            uncovered,
            "\nCovers: DEMO-HP-09\n",
            "3 problems; first: DEMO-HP-04: no task covers it",
            1,
        ),
        (
            document + block.format("DEMO-HP-01"),
            "",
            f"1 problem; first: {bdd}:{len(document.splitlines()) + 3}: "
            "duplicate identifier DEMO-HP-01",
            1,
        ),
        (None, "", f"error: scenario document not found: {bdd}", 2),
    ):
        first_task.write_text(task + covers, encoding="utf-8")
        if scenarios is None:
            bdd.unlink()
        else:
            bdd.write_text(scenarios, encoding="utf-8")

        done = ds.readiness(repo)

        assert r1_lines(done.stdout, "FAIL", COVERAGE) == [
            f"{expected}; all: {coverage_command()}"
        ], done.stdout
        assert run_shell(coverage_command(), repo).returncode == code
