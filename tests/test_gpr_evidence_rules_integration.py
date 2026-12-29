"""Evidence rules: one scenario ID on one test, the contract acknowledgement commit, and the changed lines of an amended test.

Covers: GPR-HP-02, GPR-EC-02, GPR-ST-02, GPR-AR-02, GPR-FR-02.

Every repository lives in `tmp_path`, and the kit scripts run as subprocesses in it. The scripts and the
sibling test module are imported inside the tests, so a missing module or function fails a test and not
the collection.
"""

from __future__ import annotations

import importlib
import subprocess
from pathlib import Path
from typing import Any

import pytest

import vint_support as support

EPIC = ".devtool/epic/demo"
RESULTS = "build/test-results/demo.xml"
CONTRACT_SYNC = ".agents/contract_sync.json"
ACKNOWLEDGEMENT = '{"acknowledged": []}\n'
FIXED_APP = "def compute() -> int:\n    return 2\n"
DUPLICATE_TEXT = (
    "DEMO-HP-01: duplicate scenario ID tagged on 2 distinct test cases "
    "(tests.test_app_integration::test_demo_hp_01_app, "
    "tests.test_app_integration::test_demo_hp_01_other)"
)
TWO_TESTS = (
    "from src.app import compute\n\n\n"
    "def test_demo_hp_01_app():\n"
    '    """[DEMO-HP-01] [Tier C - Integration] Verify compute."""\n'
    "    assert compute() == 2\n\n\n"
    "def test_demo_hp_01_other():\n"
    '    """[DEMO-HP-01] [Tier C - Integration] Verify compute once more."""\n'
    "    assert compute() == 2\n"
)
THREE_VALUES = (
    "import pytest\n"
    "from src.app import compute\n\n\n"
    '@pytest.mark.parametrize("value", [1, 2, 3])\n'
    "def test_demo_hp_01_app(value):\n"
    '    """[DEMO-HP-01] [Tier C - Integration] Verify compute."""\n'
    "    assert compute() == 2\n"
)
REPEATED_REPORT = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<testsuites><testsuite name="a">\n'
    + '<testcase name="[DEMO-HP-01] opens" classname="tests/integration/a.spec.ts"/>\n'
    * 3
    + "</testsuite></testsuites>\n"
)
OLD_TEST = (
    "def test_low():\n"
    "    value = 1\n"
    "    assert value > 0\n"
    "    assert value < 10\n\n\n"
    "def test_high():\n"
    "    assert 10 < 20\n"
    "    assert True\n"
)
NEW_TEST = (
    OLD_TEST.replace("> 0", ">= 0").replace("< 10", "<= 10").replace("< 20", "<= 20")
)
AMEND_REASON = "the limits are inclusive now"


@pytest.fixture(autouse=True)
def isolated_host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """HOME, REAL_HOME and the lock and worker folders are folders of `tmp_path`."""
    for name, folder in (
        ("HOME", "_home"),
        ("REAL_HOME", "_home"),
        ("D3NEXUS_LOCK_DIR", "_locks"),
        ("D3NEXUS_WORKER_DIR", "_workers"),
    ):
        path = tmp_path / folder
        path.mkdir(exist_ok=True)
        monkeypatch.setenv(name, str(path))


@pytest.fixture
def tpdr() -> Any:
    """The module that builds the demo task repository."""
    return importlib.import_module("test_tpdr_done_gate_and_scope_integration")


def start_task(
    tmp_path: Path, tpdr: Any, name: str, tests: str | None = None
) -> tuple[Path, Path, Path]:
    """The demo task repository, with `tests` as its test file when given, and its RED recorded."""
    repo, mirror, features = tpdr._build_code_task_repo(tmp_path, name)
    if tests is not None:
        tpdr._commit_only(
            repo, "[DEMO] Write the tests", {"tests/test_app_integration.py": tests}
        )
    red = tpdr._run_script(tmp_path, "run_task_checks", "red", str(mirror), cwd=repo)
    assert red.returncode == 0, red.stdout + red.stderr
    return repo, mirror, features


def fix_and_check(
    tmp_path: Path, tpdr: Any, task: tuple[Path, Path, Path]
) -> subprocess.CompletedProcess[str]:
    """Fix the source file, run `verify`, tick the Definition of Done, and return the `status` run."""
    repo, mirror, features = task
    support.write_files(repo, {"src/app.py": FIXED_APP})
    verify = tpdr._run_script(
        tmp_path, "run_task_checks", "verify", str(mirror), cwd=repo
    )
    assert verify.returncode == 0, verify.stdout + verify.stderr
    tpdr._tick_dod(mirror, features)
    return tpdr._run_script(
        tmp_path, "run_task_checks", "status", str(mirror), cwd=repo
    )


def check_results(repo: Path, results: str) -> subprocess.CompletedProcess[str]:
    """`check_bdd_traceability.py tests --results` on one report of the demo epic."""
    return support.run_script(
        "check_bdd_traceability.py",
        "tests",
        "--scenarios",
        f"{EPIC}/bdd_scenarios.md",
        "--roots",
        "tests",
        "--results",
        results,
        cwd=repo,
    )


def test_gpr_hp_02_a_second_test_with_the_same_id_stops_the_done_gate(
    tmp_path: Path, tpdr: Any
) -> None:
    """[GPR-HP-02] [Tier C - Integration] a second test with the same scenario ID stops the task at its done gate."""
    task = start_task(tmp_path, tpdr, "duplicate", TWO_TESTS)

    status = fix_and_check(tmp_path, tpdr, task)

    assert status.returncode != 0, status.stdout + status.stderr
    assert f"condition 6: {DUPLICATE_TEXT}" in status.stdout


def test_gpr_ec_02_cases_and_repeats_of_one_test_are_not_duplicates(
    tmp_path: Path, tpdr: Any
) -> None:
    """[GPR-EC-02] [Tier C - Integration] cases and repeats of one test are not duplicates."""
    task = start_task(tmp_path, tpdr, "parametrised", THREE_VALUES)
    repo = task[0]
    support.write_files(repo, {"build/playwright/a.xml": REPEATED_REPORT})

    status = fix_and_check(tmp_path, tpdr, task)
    repeats = check_results(repo, "build/playwright/a.xml")

    assert "done gate: PASS" in status.stdout, status.stdout + status.stderr
    assert repeats.returncode == 0, repeats.stdout + repeats.stderr
    assert "duplicate" not in repeats.stdout


def test_gpr_st_02_a_contract_acknowledgement_between_red_and_verify_keeps_the_red_proof(
    tmp_path: Path, tpdr: Any
) -> None:
    """[GPR-ST-02] [Tier C - Integration] a contract acknowledgement between RED and verify keeps the RED proof."""
    different_commits = "condition 5: red and verify were recorded on different commits"
    cases = (
        ("alone", {CONTRACT_SYNC: ACKNOWLEDGEMENT}, True),
        (
            "with_devtool",
            {CONTRACT_SYNC: ACKNOWLEDGEMENT, f"{EPIC}/notes.md": "# Notes\n"},
            True,
        ),
        (
            "with_source",
            {
                CONTRACT_SYNC: ACKNOWLEDGEMENT,
                "src/app.py": "def compute() -> int:\n    return 99\n",
            },
            False,
        ),
    )
    for name, committed, keeps_red in cases:
        task = start_task(tmp_path, tpdr, name)
        tpdr._commit_only(task[0], "[DEMO] Acknowledge the contract", committed)

        status = fix_and_check(tmp_path, tpdr, task)

        if keeps_red:
            assert "done gate: PASS" in status.stdout, (name, status.stdout)
            assert different_commits not in status.stdout, name
        else:
            assert status.returncode != 0, (name, status.stdout)
            assert different_commits in status.stdout, (name, status.stdout)


def test_gpr_ar_02_the_done_gate_and_the_final_gate_give_the_same_answer_about_a_duplicate(
    tmp_path: Path, tpdr: Any
) -> None:
    """[GPR-AR-02] [Tier C - Integration] the done gate and the final gate give the same answer about a duplicate."""
    task = start_task(tmp_path, tpdr, "duplicate", TWO_TESTS)
    status = fix_and_check(tmp_path, tpdr, task)

    final = check_results(task[0], RESULTS)

    done_text = next(
        line.split("condition 6: ", 1)[1]
        for line in status.stdout.splitlines()
        if "condition 6: " in line
    )
    assert final.returncode == 1, final.stdout + final.stderr
    assert done_text == DUPLICATE_TEXT
    assert done_text in final.stdout.splitlines()


def test_gpr_fr_02_the_audit_names_the_changed_lines_of_an_amended_test(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[GPR-FR-02] [Tier C - Integration] the audit names the changed lines of an amended test."""
    task = support.FixtureTask(
        stem="task_01_demo",
        allowed=("src/limits.py", "tests/test_old.py"),
        rows=(("V1", "GREEN", "true", "exit 0", ""),),
        files={"src/limits.py": "LIMIT = 10\n", "tests/test_old.py": NEW_TEST},
        red_na="the limits are covered by the old test",
    )
    render = support.mirror_text

    def with_bullet(fixture: support.FixtureTask, status: str) -> str:
        text: str = render(fixture, status)
        return text.replace(
            "- `tests/test_old.py`\n",
            f"- `tests/test_old.py` (amend) — {AMEND_REASON}\n",
        )

    audits = {}
    for name, amended in (("amended", True), ("plain", False)):
        folder = tmp_path / name
        folder.mkdir()
        with monkeypatch.context() as patch:
            if amended:
                patch.setattr(support, "mirror_text", with_bullet)
            epic = support.make_fixture_epic(
                folder, base_files={"tests/test_old.py": OLD_TEST}, tasks=[task]
            )
        audits[name] = support.run_script(
            "audit_epic.py",
            "--epic-dir",
            epic.epic_dir,
            "--base",
            epic.base,
            "--critic-not-due",
            cwd=epic.worktree,
        )

    amended_line = (
        f"- tests/test_old.py — amended, authorised by task_01_demo: {AMEND_REASON} "
        "(base lines 3-4, 8)"
    )
    assert audits["amended"].returncode == 0, audits["amended"].stdout
    assert amended_line in audits["amended"].stdout.splitlines()
    assert audits["plain"].returncode == 1, audits["plain"].stdout
    assert (
        "- tests/test_old.py — unauthorised (changed-lines)"
        in audits["plain"].stdout.splitlines()
    )
