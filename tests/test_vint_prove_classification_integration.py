"""Classification, ordering and receipt of the negative proof, on fixture epics.

Every repository lives in `tmp_path`. The commands under proof are `python3 -m pytest` on
files of the fixture and shell built-ins, so no other toolchain is needed.
"""

from __future__ import annotations

import json
import shlex
import subprocess
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

import vint_support as support

FIXTURES = support.KIT_ROOT / "tests" / "fixtures" / "vint_runner_output"
CALC_SRC = "def add(a, b):\n    return a + b\n"
REAL_TEST = "from src.calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n"
VACUOUS_TEST = "def test_add():\n    assert True\n"
INLINE_SRC = CALC_SRC + "\n\ndef test_add_inline():\n    assert add(2, 3) == 5\n"
PYTEST_ADD = "python3 -m pytest -q tests/test_calc.py::test_add"
RED_EXPECT = 'exit 1; contains "FAILED"'
VERDICT = (
    "NEGATIVE_PROOF: status={status} mode={mode} proven={proven} not_proven={not_proven} "
    "unprovable={unprovable} blocked={blocked} exempt={exempt} cached=no"
)
RECEIPT_KEYS = {
    "schema",
    "status",
    "mode",
    "head_sha",
    "code_tree_sha",
    "merge_base_sha",
    "rows_digest",
    "cache_seed",
    "cache_mounts",
    "revert_set",
    "rows",
}
ROW_KEYS = {
    "task",
    "row",
    "command",
    "status",
    "detail",
    "control_exit",
    "revert_exit",
    "matches_red_expect",
    "control_seconds",
    "revert_seconds",
    "output_tail",
}


def proof_module() -> Any:
    return support.load_script_module("prove_epic_tests")


def fixture_body(name: str) -> str:
    """The runner text of a captured fixture, after the header that ends with `# ---`."""
    return (FIXTURES / name).read_text(encoding="utf-8").split("# ---\n", 1)[1]


def verdict(**counts: int | str) -> str:
    values = {
        "status": "PASS",
        "mode": "enforce",
        "proven": 0,
        "not_proven": 0,
        "unprovable": 0,
        "blocked": 0,
        "exempt": 0,
    }
    return VERDICT.format(**{**values, **counts})


def calc_task(
    command: str = PYTEST_ADD,
    *,
    stem: str = "task_01_calc",
    needs: str = "",
    expect: str = RED_EXPECT,
    files: Mapping[str, str | None] | None = None,
) -> support.FixtureTask:
    """A done task with one RED row that adds `src/calc.py` and `tests/test_calc.py`."""
    return support.FixtureTask(
        stem=stem,
        allowed=("src/calc.py", "tests/test_calc.py"),
        rows=(("V1", "RED", command, expect, needs),),
        files=files or {"src/calc.py": CALC_SRC, "tests/test_calc.py": REAL_TEST},
    )


@dataclass(frozen=True)
class Proof:
    epic: support.FixtureEpic
    done: subprocess.CompletedProcess[str]

    @property
    def lines(self) -> list[str]:
        return self.done.stdout.splitlines()

    @property
    def receipt_path(self) -> Path:
        return self.epic.worktree / support.RECEIPT_PATH

    @property
    def receipt(self) -> dict[str, Any]:
        loaded: dict[str, Any] = json.loads(self.receipt_path.read_text("utf-8"))
        return loaded


def run_proof(
    tmp_path: Path,
    tasks: Sequence[support.FixtureTask],
    *extra: str,
    env: Mapping[str, str] | None = None,
    registry: Mapping[str, object] | None = None,
) -> Proof:
    """Build the fixture epic and run `prove_epic_tests.py` in its worktree."""
    epic = support.make_fixture_epic(
        tmp_path, base_files={"README.md": "demo\n"}, tasks=tasks, registry=registry
    )
    done = support.run_script(
        "prove_epic_tests.py",
        "--epic-dir",
        epic.epic_dir,
        "--base",
        epic.base,
        *extra,
        cwd=epic.worktree,
        env={"D3NEXUS_CACHE_ROOT": str(tmp_path / "cache"), **(env or {})},
    )
    return Proof(epic, done)


def worktree_paths(repo: Path) -> list[str]:
    listing = support.git(repo, "worktree", "list", "--porcelain")
    return [line for line in listing.splitlines() if line.startswith("worktree ")]


def test_vint_hp_01_genuine_red_row_is_proven_and_a_receipt_is_written(
    tmp_path: Path,
) -> None:
    """[VINT-HP-01] [Tier C - Integration] A genuine RED row is proven and a receipt is written."""
    proof = run_proof(tmp_path, [calc_task()])

    assert proof.done.returncode == 0, proof.done.stderr
    assert "task_01_calc V1 PROVEN" in proof.lines
    assert proof.lines[-1] == verdict(proven=1)
    receipt = proof.receipt
    assert receipt["status"] == "PASS"
    assert receipt["rows"][0]["control_exit"] == 0
    assert receipt["rows"][0]["revert_exit"] != 0


def test_vint_hp_01_receipt_binds_the_code_tree_and_leaves_no_trace(
    tmp_path: Path,
) -> None:
    """[VINT-HP-01] [Tier C - Integration] The receipt has the HLD keys, matches the helper receipt and leaves no worktree."""
    proof = run_proof(tmp_path, [calc_task()])
    worktree = proof.epic.worktree
    receipt = proof.receipt

    assert proof.done.returncode == 0, proof.done.stderr
    assert set(receipt) == RECEIPT_KEYS
    assert set(receipt["rows"][0]) == ROW_KEYS
    assert receipt["schema"] == 1 and receipt["mode"] == "enforce"
    assert receipt["head_sha"] == support.git(worktree, "rev-parse", "HEAD")
    assert receipt["merge_base_sha"] == support.git(worktree, "rev-parse", "main")
    assert receipt["revert_set"] == ["src/calc.py"]
    assert receipt["cache_seed"] in ("seeded", "cold")
    assert 0 < len(receipt["rows"][0]["output_tail"]) <= 20
    assert [p.name for p in proof.receipt_path.parent.iterdir()] == [
        "negative_proof.json"
    ]
    assert not [p for p in worktree_paths(proof.epic.repo) if p.endswith("-proof")]
    assert support.git(worktree, "status", "--porcelain") == ""

    support.write_proof_receipt(
        worktree, epic_dir="demo", rows=receipt["rows"], revert_set=["src/calc.py"]
    )
    helper = proof.receipt
    for key in ("head_sha", "code_tree_sha", "merge_base_sha", "rows_digest"):
        assert helper[key] == receipt[key], key


@pytest.mark.parametrize(
    ("expect", "matches"), [("exit 1", True), ("exit 2", False)], ids=["met", "unmet"]
)
def test_vint_hp_01_matches_red_expect_records_the_rows_expectation(
    tmp_path: Path, expect: str, matches: bool
) -> None:
    """[VINT-HP-01] [Tier C - Integration] `matches_red_expect` says whether the revert run met the row's Expect."""
    task = calc_task("test -f src/calc.py", expect=expect)
    proof = run_proof(tmp_path, [task])

    assert proof.done.returncode == 0, proof.done.stderr
    row = proof.receipt["rows"][0]
    assert (row["status"], row["revert_exit"]) == ("PROVEN", 1)
    assert row["matches_red_expect"] is matches


def test_vint_ec_01_vacuous_test_is_reported_as_not_proven(tmp_path: Path) -> None:
    """[VINT-EC-01] [Tier C - Integration] A vacuous test is reported as not proven."""
    files = {"src/calc.py": CALC_SRC, "tests/test_calc.py": VACUOUS_TEST}
    proof = run_proof(tmp_path, [calc_task(files=files)])

    assert proof.done.returncode == 1, proof.done.stderr
    assert "task_01_calc V1 NOT_PROVEN passes without the change" in proof.lines
    assert proof.lines[-1] == verdict(status="FAIL", not_proven=1)
    assert proof.receipt["status"] == "FAIL"


def test_vint_ec_02_row_that_needs_a_live_environment_is_never_executed(
    tmp_path: Path,
) -> None:
    """[VINT-EC-02] [Tier C - Integration] A row that needs a live environment is never executed."""
    ran = tmp_path / "ran.log"
    task = calc_task(f"echo ran >> {shlex.quote(str(ran))}", needs="TEST_DATABASE_URL")
    proof = run_proof(tmp_path, [task], env={"TEST_DATABASE_URL": "postgres://unused"})

    assert proof.done.returncode == 0, proof.done.stderr
    assert "task_01_calc V1 UNPROVABLE needs live environment" in proof.lines
    assert not ran.exists()
    assert proof.lines[-1] == verdict(unprovable=1)
    row = proof.receipt["rows"][0]
    assert (row["control_exit"], row["revert_exit"], row["output_tail"]) == (
        None,
        None,
        [],
    )


def test_vint_ec_03_task_without_red_rows_is_exempt(tmp_path: Path) -> None:
    """[VINT-EC-03] [Tier C - Integration] A task without RED rows is exempt."""
    reason = "pure rename, no behaviour change"
    task = support.FixtureTask(
        stem="task_03_rename",
        allowed=("src/calc.py",),
        rows=(("V1", "GREEN", "true", "exit 0", ""),),
        files={"src/calc.py": CALC_SRC},
        red_na=reason,
    )
    proof = run_proof(tmp_path, [task])

    assert proof.done.returncode == 0, proof.done.stderr
    assert f"task_03_rename - EXEMPT {reason}" in proof.lines
    assert proof.lines[-1] == verdict(exempt=1)


def test_vint_ec_03_collect_units_keeps_done_tasks_and_their_red_rows(
    tmp_path: Path,
) -> None:
    """[VINT-EC-03] [Tier C - Integration] Units come from done tasks only; a task without RED rows is exempt."""
    proof_mod = proof_module()
    green = support.FixtureTask(
        stem="task_04_green_only",
        allowed=("src/other.py",),
        rows=(("V1", "GREEN", "true", "exit 0", ""),),
        files={"src/other.py": "OTHER = 1\n"},
    )
    pending = support.FixtureTask(
        stem="task_05_pending",
        allowed=("src/later.py",),
        rows=(("V1", "RED", "false", "exit non-zero", ""),),
        files={},
        done=False,
    )
    tasks = [
        calc_task(),
        support.FixtureTask(
            stem="task_02_two_reds",
            allowed=("tests/test_two.py",),
            rows=(
                (
                    "V1",
                    "RED",
                    "python3 -m pytest -q tests/test_two.py::test_a",
                    "exit 1",
                    "DB_URL",
                ),
                (
                    "V2",
                    "RED",
                    "python3 -m pytest -q tests/test_two.py::test_b",
                    "exit 1",
                    "",
                ),
            ),
            files={
                "tests/test_two.py": "def test_a():\n    pass\n\n\ndef test_b():\n    pass\n"
            },
        ),
        green,
        pending,
    ]
    epic = support.make_fixture_epic(
        tmp_path, base_files={"README.md": "demo\n"}, tasks=tasks
    )

    units = proof_mod.collect_units(epic.worktree, "demo")

    assert [(u.task, u.row) for u in units] == [
        ("task_01_calc", "V1"),
        ("task_02_two_reds", "V1"),
        ("task_02_two_reds", "V2"),
        ("task_04_green_only", "-"),
    ]
    assert units[0].command == PYTEST_ADD and units[0].exempt_reason is None
    assert units[1].needs == ("DB_URL",) and units[2].needs == ()
    assert units[3].exempt_reason == "no RED row" and units[3].command == ""
    digest = proof_mod.rows_digest(units)
    assert digest == proof_mod.rows_digest(list(reversed(units)))
    assert digest != proof_mod.rows_digest(units[:-1])
    assert digest != proof_mod.rows_digest(
        [proof_mod.ProofUnit(**{**units[0].__dict__, "command": "true"}), *units[1:]]
    )


def test_vint_ec_06_test_that_disappears_with_the_code_is_unprovable(
    tmp_path: Path,
) -> None:
    """[VINT-EC-06] [Tier C - Integration] A test that disappears with the code is unprovable, never proven."""
    task = calc_task(
        "python3 -m pytest -q src/calc.py::test_add_inline",
        files={"src/calc.py": INLINE_SRC, "tests/test_calc.py": REAL_TEST},
    )
    proof = run_proof(tmp_path, [task])

    assert proof.done.returncode == 0, proof.done.stderr
    assert "task_01_calc V1 UNPROVABLE tests removed with the code" in proof.lines
    assert proof.lines[-1] == verdict(unprovable=1)


def test_vint_ec_13_control_run_that_ran_no_tests_is_blocked() -> None:
    """[VINT-EC-13] [Tier A - Unit] A control run that ran no tests is blocked, never proven."""
    mod = proof_module()
    unit = mod.ProofUnit(
        task="task_01_calc",
        row="V1",
        command="cargo test --lib vint_no_match",
        needs=(),
        expect_text="exit non-zero",
        exempt_reason=None,
    )
    control = mod.RunResult(0, fixture_body("cargo_test_no_match.txt"), 0.1)
    revert = mod.RunResult(101, fixture_body("cargo_test_compile_error.txt"), 0.1)

    assert mod.classify(unit, control, revert, timeout=600) == (
        "BLOCKED",
        "control ran no tests",
    )


PYTEST_PASS = (0, "1 passed in 0.01s")
PYTEST_FAIL = (1, "1 failed in 0.01s")
PYTEST_NO_TESTS = (5, "no tests ran in 0.01s")
CARGO = "cargo test -p cart --lib pricing"
CARGO_PASS = (0, "running 2 tests\ntest result: ok. 2 passed")
CARGO_BUILD_ERROR = (101, "error: could not compile `cart`")
STATUS_TABLE = [
    pytest.param(
        PYTEST_ADD,
        (),
        "pure rename",
        None,
        None,
        (),
        ("EXEMPT", "pure rename"),
        id="exempt",
    ),
    pytest.param(
        PYTEST_ADD,
        ("DB_URL",),
        None,
        None,
        None,
        (),
        ("UNPROVABLE", "needs live environment"),
        id="needs",
    ),
    pytest.param(
        PYTEST_ADD,
        (),
        None,
        (None, ""),
        None,
        (),
        ("BLOCKED", "control failed: timeout after 5 s"),
        id="control-timeout",
    ),
    pytest.param(
        PYTEST_ADD,
        (),
        None,
        PYTEST_NO_TESTS,
        None,
        (),
        ("BLOCKED", "control ran no tests"),
        id="control-no-tests",
    ),
    pytest.param(
        "make check",
        (),
        None,
        (2, "boom"),
        None,
        (),
        ("BLOCKED", "control failed: exit 2"),
        id="control-exit",
    ),
    pytest.param(
        PYTEST_ADD,
        (),
        None,
        PYTEST_PASS,
        (None, ""),
        (),
        ("BLOCKED", "timeout after 5 s"),
        id="revert-timeout",
    ),
    pytest.param(
        PYTEST_ADD,
        (),
        None,
        PYTEST_PASS,
        PYTEST_NO_TESTS,
        (),
        ("UNPROVABLE", "tests removed with the code"),
        id="revert-no-tests",
    ),
    pytest.param(
        PYTEST_ADD,
        (),
        None,
        PYTEST_PASS,
        PYTEST_PASS,
        (),
        ("NOT_PROVEN", "passes without the change"),
        id="revert-passes",
    ),
    pytest.param(
        CARGO,
        (),
        None,
        CARGO_PASS,
        CARGO_PASS,
        ("src/a.rs",),
        ("NOT_PROVEN", "passes without the change"),
        id="revert-passes-beats-unsplittable",
    ),
    pytest.param(
        CARGO,
        (),
        None,
        CARGO_PASS,
        CARGO_BUILD_ERROR,
        ("src/a.rs", "src/b.rs", "src/c.rs"),
        ("UNPROVABLE", "unsplittable inline tests reverted: src/a.rs (+2 more)"),
        id="unsplittable-rust",
    ),
    pytest.param(
        PYTEST_ADD, (), None, PYTEST_PASS, PYTEST_FAIL, (), ("PROVEN", ""), id="proven"
    ),
]


@pytest.mark.parametrize(
    ("command", "needs", "exempt", "control", "revert", "unsplittable", "expected"),
    STATUS_TABLE,
)
def test_vint_ec_13_classify_returns_the_first_matching_rule_of_the_table(
    command: str,
    needs: tuple[str, ...],
    exempt: str | None,
    control: tuple[int | None, str] | None,
    revert: tuple[int | None, str] | None,
    unsplittable: tuple[str, ...],
    expected: tuple[str, str],
) -> None:
    """[VINT-EC-13] [Tier A - Unit] `classify` returns the status and detail of the first matching rule."""
    mod = proof_module()
    unit = mod.ProofUnit(
        task="task_01_calc",
        row="V1",
        command=command,
        needs=needs,
        expect_text="exit non-zero",
        exempt_reason=exempt,
    )

    def result(spec: tuple[int | None, str] | None) -> Any:
        return None if spec is None else mod.RunResult(spec[0], spec[1], 0.1)

    outcome = mod.classify(
        unit, result(control), result(revert), timeout=5, unsplittable=unsplittable
    )
    assert outcome == expected


def test_vint_ec_14_unsplittable_file_makes_a_failing_rust_row_unprovable() -> None:
    """[VINT-EC-14] [Tier A - Unit] A Rust row is unprovable when an unsplittable file was reverted whole."""
    mod = proof_module()

    def unit(command: str) -> Any:
        return mod.ProofUnit(
            task="task_01_calc",
            row="V1",
            command=command,
            needs=(),
            expect_text="exit non-zero",
            exempt_reason=None,
        )

    rust = unit("cargo test -p cart --lib pricing")
    control = mod.RunResult(0, "running 2 tests\ntest result: ok. 2 passed", 0.1)
    revert = mod.RunResult(101, fixture_body("cargo_test_compile_error.txt"), 0.1)

    assert mod.classify(
        rust, control, revert, timeout=600, unsplittable=["src/pricing.rs"]
    ) == ("UNPROVABLE", "unsplittable inline tests reverted: src/pricing.rs")
    assert mod.classify(rust, control, revert, timeout=600) == (
        "PROVEN",
        "load failure",
    )
    python = unit(PYTEST_ADD)
    assert mod.classify(
        python,
        mod.RunResult(0, "1 passed in 0.01s", 0.1),
        mod.RunResult(1, "1 failed in 0.01s", 0.1),
        timeout=600,
        unsplittable=["src/pricing.rs"],
    ) == ("PROVEN", "")


def test_vint_ar_03_all_control_runs_finish_before_the_tree_is_reverted(
    tmp_path: Path,
) -> None:
    """[VINT-AR-03] [Tier C - Integration] All control runs finish before the tree is reverted."""
    log = shlex.quote(str(tmp_path / "order.log"))
    probe = "test -f src/calc.py && echo present || echo absent"
    labels = ("task_01_calc", "task_02_calc", "task_03_calc")

    def logging_task(label: str, files: Mapping[str, str | None]) -> Any:
        command = f'echo "{label} $({probe})" >> {log} && test -f src/calc.py'
        return calc_task(command, stem=label, files=files)

    tasks = [
        logging_task(labels[0], {"src/calc.py": CALC_SRC}),
        logging_task(labels[1], {"tests/test_two.py": VACUOUS_TEST}),
        logging_task(labels[2], {"tests/test_three.py": VACUOUS_TEST}),
    ]
    proof = run_proof(tmp_path, tasks)

    assert proof.done.returncode == 0, proof.done.stderr
    lines = (tmp_path / "order.log").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 6
    assert all(line.endswith(" present") for line in lines[:3])
    assert all(line.endswith(" absent") for line in lines[3:])
    assert sorted(line.split()[0] for line in lines[:3]) == list(labels)
    assert proof.lines[-1] == verdict(proven=3)


def test_vint_fr_01_command_that_cannot_run_is_blocked(tmp_path: Path) -> None:
    """[VINT-FR-01] [Tier C - Integration] A command that cannot run is blocked, never proven."""
    proof = run_proof(
        tmp_path, [calc_task("definitely-not-a-command tests/test_calc.py")]
    )

    assert proof.done.returncode == 1, proof.done.stderr
    assert "task_01_calc V1 BLOCKED control failed: exit 127" in proof.lines
    assert proof.lines[-1] == verdict(status="BLOCKED", blocked=1)
    row = proof.receipt["rows"][0]
    assert (row["control_exit"], row["revert_exit"]) == (127, None)
    assert row["output_tail"], "the control output is kept when there is no revert run"


def test_vint_fr_02_row_that_exceeds_its_timeout_is_blocked(tmp_path: Path) -> None:
    """[VINT-FR-02] [Tier C - Integration] A row that exceeds its timeout is blocked."""
    started = time.monotonic()
    proof = run_proof(tmp_path, [calc_task("sleep 30")], "--row-timeout", "1")
    elapsed = time.monotonic() - started

    assert proof.done.returncode == 1, proof.done.stderr
    assert elapsed < 15, f"the proof took {elapsed:.1f} s"
    assert "task_01_calc V1 BLOCKED control failed: timeout after 1 s" in proof.lines
    assert proof.lines[-1] == verdict(status="BLOCKED", blocked=1)
    assert proof.receipt["rows"][0]["control_exit"] is None


def test_vint_fr_02_revert_run_that_exceeds_its_timeout_is_blocked(
    tmp_path: Path,
) -> None:
    """[VINT-FR-02] [Tier C - Integration] A revert run that exceeds its timeout is blocked."""
    proof = run_proof(
        tmp_path, [calc_task("test -f src/calc.py || sleep 30")], "--row-timeout", "1"
    )

    assert proof.done.returncode == 1, proof.done.stderr
    assert "task_01_calc V1 BLOCKED timeout after 1 s" in proof.lines
    row = proof.receipt["rows"][0]
    assert (row["control_exit"], row["revert_exit"]) == (0, None)


def test_vint_aggregate_status_prefers_fail_over_blocked(tmp_path: Path) -> None:
    """[Tier C - Integration] One NOT_PROVEN row and one BLOCKED row give status FAIL."""
    vacuous = {"src/calc.py": CALC_SRC, "tests/test_calc.py": VACUOUS_TEST}
    tasks = [
        calc_task(files=vacuous),
        calc_task(
            "definitely-not-a-command",
            stem="task_02_missing",
            files={"tests/test_two.py": VACUOUS_TEST},
        ),
    ]
    proof = run_proof(tmp_path, tasks)

    assert proof.done.returncode == 1, proof.done.stderr
    assert proof.lines[-1] == verdict(status="FAIL", not_proven=1, blocked=1)


def test_vint_report_mode_exits_zero_for_a_failed_proof(tmp_path: Path) -> None:
    """[Tier C - Integration] With `verification_integrity` set to report, any status exits 0."""
    files = {"src/calc.py": CALC_SRC, "tests/test_calc.py": VACUOUS_TEST}
    proof = run_proof(
        tmp_path,
        [calc_task(files=files)],
        registry={"verification_integrity": "report"},
    )

    assert proof.done.returncode == 0, proof.done.stderr
    assert proof.lines[-1] == verdict(status="FAIL", mode="report", not_proven=1)
    assert proof.receipt["mode"] == "report"


@pytest.mark.parametrize(
    ("flag", "value"),
    [("--base", "no-such-ref"), ("--base", "-x"), ("--epic-dir", "no-such-epic")],
)
def test_vint_usage_errors_exit_2_and_write_no_receipt(
    tmp_path: Path, flag: str, value: str
) -> None:
    """[Tier C - Integration] An unknown base or a missing epic prints `error:` and exits 2."""
    epic = support.make_fixture_epic(
        tmp_path, base_files={"README.md": "demo\n"}, tasks=[calc_task()]
    )
    args = {"--epic-dir": "demo", "--base": "main", flag: value}
    done = support.run_script(
        "prove_epic_tests.py",
        *[f"{name}={text}" for name, text in args.items()],
        cwd=epic.worktree,
        env={"D3NEXUS_CACHE_ROOT": str(tmp_path / "cache")},
    )

    assert done.returncode == 2
    assert done.stderr.startswith("error: ")
    assert not (epic.worktree / support.RECEIPT_PATH).exists()
    assert not [p for p in worktree_paths(epic.repo) if p.endswith("-proof")]
