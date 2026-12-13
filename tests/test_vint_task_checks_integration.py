"""`run_task_checks.py`: RED rows that cannot run, the existing-test lock in the SCOPE row, the verdict line.

Scenarios VINT-HP-08, VINT-EC-11 and VINT-AR-04, each run as a subprocess on a git fixture.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import vint_support as support

EPIC = ".devtool/epic/demo"
STEM = "task_01_demo"
MIRROR = f"{EPIC}/{STEM}.md"
FEATURES = f".devtool/features/{STEM}.md"
EVIDENCE = f"{EPIC}/evidence/{STEM}.json"
LEGACY = "def test_one():\n    assert 1 == 1\n\n\ndef test_two():\n    assert 2 == 2\n"
LEGACY_EDITED = LEGACY.replace("2 == 2", "2 >= 0")
LEGACY_LINE = "- `tests/test_legacy.py`"
AMEND_SUFFIX = " (amend) — because the assertion was wrong"
MODIFIED = "existing test modified without (amend): tests/test_legacy.py"
UNSET_NEED = "VINT_TASK_04_UNSET"
GREEN_ROW = ("V1", "GREEN", "python3 -c \"print('green ok')\"", "exit 0", "")
STATIC_ROW = ("V2", "TIER-B", "python3 -c \"print('static ok')\"", "exit 0", "")
VERDICT = re.compile(
    r"^TASK_CHECKS: mode=(?P<mode>\w+) result=(?P<result>PASS|FAIL) "
    r"passed=(?P<passed>\d+) failed=(?P<failed>\d+) blocked=(?P<blocked>\d+) "
    r"failing=(?P<failing>\S+)$"
)
RECORD = re.compile(
    r"^(?P<id>V\d+|SCOPE) (?P<phase>\S+) (?P<outcome>PASS|FAIL|BLOCKED) "
)


def build_task(
    tmp_path: Path,
    rows: list[tuple[str, str, str, str, str]],
    *,
    allowed: tuple[str, ...] = ("tests/test_legacy.py",),
    amend: str | None = None,
    registry: dict[str, object] | None = None,
    extra: dict[str, str] | None = None,
) -> tuple[Path, Path]:
    """A committed repository holding the task mirror, its features copy and `tests/test_legacy.py`.

    `amend` names the allowed path whose bullet gets the `(amend)` suffix.
    """
    task = support.FixtureTask(STEM, allowed, rows, {}, done=False)
    text = support.mirror_text(task, "todo")
    if amend is not None:
        text = text.replace(f"- `{amend}`", f"- `{amend}`{AMEND_SUFFIX}")
    files = {
        f"{EPIC}/demo.md": support.hld_text("demo"),
        f"{EPIC}/bdd_scenarios.md": support.SCENARIOS,
        MIRROR: text,
        FEATURES: text,
        "tests/test_legacy.py": LEGACY,
        **(extra or {}),
    }
    if registry is not None:
        files[support.REGISTRY_PATH] = json.dumps(registry) + "\n"
    repo = support.make_repo(tmp_path, files)
    return repo, repo / MIRROR


def run_checks(mode: str, repo: Path, mirror: Path) -> tuple[int, list[str], str]:
    done = support.run_script("run_task_checks", mode, str(mirror), cwd=repo)
    return done.returncode, done.stdout.splitlines(), done.stderr


def evidence_rows(repo: Path, mode: str) -> dict[str, dict[str, object]]:
    data = json.loads((repo / EVIDENCE).read_text(encoding="utf-8"))
    return {row["id"]: row for row in data["runs"][mode]["rows"]}


def test_vint_hp_08_verify_prints_one_verdict_line(tmp_path: Path) -> None:
    """[VINT-HP-08] [Tier C - Integration] run_task_checks prints one verdict line."""
    repo, mirror = build_task(tmp_path, [GREEN_ROW, STATIC_ROW])
    code, lines, stderr = run_checks("verify", repo, mirror)
    assert code == 0, stderr
    assert lines[-1] == (
        "TASK_CHECKS: mode=verify result=PASS passed=3 failed=0 blocked=0 failing=none"
    )
    assert lines[-3] == "Result: PASS"
    assert lines[-2].startswith("Evidence: ")
    assert sum(line.startswith("TASK_CHECKS:") for line in lines) == 1


@pytest.mark.parametrize(
    ("mode", "row", "expected"),
    [
        (
            "red",
            ("V1", "RED", 'python3 -c "raise SystemExit(1)"', "exit non-zero", ""),
            "TASK_CHECKS: mode=red result=PASS passed=1 failed=0 blocked=0 failing=none",
        ),
        (
            "measure",
            ("V1", "MEASURE", "python3 -c \"print('measured')\"", "exit 0", ""),
            "TASK_CHECKS: mode=measure result=PASS passed=1 failed=0 blocked=0 failing=none",
        ),
    ],
    ids=["red", "measure"],
)
def test_vint_hp_08_red_and_measure_end_with_the_verdict_line(
    tmp_path: Path, mode: str, row: tuple[str, str, str, str, str], expected: str
) -> None:
    """[VINT-HP-08] [Tier C - Integration] The red and measure modes end with the verdict line too."""
    repo, mirror = build_task(tmp_path, [row])
    code, lines, stderr = run_checks(mode, repo, mirror)
    assert code == 0, stderr
    assert lines[-1] == expected
    assert lines[-3] == "Result: PASS"
    assert lines[-2].startswith("Evidence: ")


def test_vint_hp_08_verdict_counts_match_the_printed_records(
    tmp_path: Path,
) -> None:
    """[VINT-HP-08] [Tier C - Integration] Failed, blocked and SCOPE records are all counted, in run order."""
    rows = [
        GREEN_ROW,
        ("V2", "REGRESSION", 'python3 -c "raise SystemExit(3)"', "exit 0", ""),
        ("V3", "TIER-B", 'python3 -c "pass"', "exit 0", UNSET_NEED),
    ]
    repo, mirror = build_task(tmp_path, rows)
    support.write_files(repo, {"stray.txt": "outside the Allowed files\n"})
    code, lines, _ = run_checks("verify", repo, mirror)
    records = [m.group("outcome") for m in map(RECORD.match, lines) if m]
    verdict = VERDICT.match(lines[-1])
    assert code == 1
    assert verdict is not None, lines[-1]
    assert records == ["PASS", "FAIL", "BLOCKED", "FAIL"]
    assert verdict.groupdict() == {
        "mode": "verify",
        "result": "FAIL",
        "passed": str(records.count("PASS")),
        "failed": str(records.count("FAIL")),
        "blocked": str(records.count("BLOCKED")),
        "failing": "V2,SCOPE",
    }


def test_vint_ec_11_red_row_with_missing_command_fails(tmp_path: Path) -> None:
    """[VINT-EC-11] [Tier C - Integration] A RED row whose command cannot run fails."""
    row = ("V1", "RED", "definitely-not-a-command --version", "exit non-zero", "")
    repo, mirror = build_task(tmp_path, [row])
    code, lines, _ = run_checks("red", repo, mirror)
    assert code == 1
    assert "V1 RED FAIL command could not run (exit 127)" in lines
    assert lines[-1].startswith("TASK_CHECKS: mode=red result=FAIL ")
    assert evidence_rows(repo, "red")["V1"]["reason"] == (
        "command could not run (exit 127)"
    )


@pytest.mark.parametrize(
    ("command", "expected_exit"),
    [
        ("./not_executable.sh", 126),
        ("env PATH=/nonexistent pytest -q tests", 127),
    ],
    ids=["not-executable", "pytest-not-found"],
)
def test_vint_ec_11_exit_126_and_127_fail_every_kind_of_red_command(
    tmp_path: Path, command: str, expected_exit: int
) -> None:
    """[VINT-EC-11] [Tier C - Integration] Exit 126 and 127 fail a RED row, a pytest one included."""
    repo, mirror = build_task(
        tmp_path,
        [("V1", "RED", command, "exit non-zero", "")],
        extra={"not_executable.sh": "#!/bin/sh\nexit 1\n"},
    )
    code, lines, _ = run_checks("red", repo, mirror)
    assert code == 1
    assert f"V1 RED FAIL command could not run (exit {expected_exit})" in lines


def test_vint_ar_04_scope_row_rejects_unauthorised_edit_and_opt_in_cannot_be_self_granted(
    tmp_path: Path,
) -> None:
    """[VINT-AR-04] [Tier C - Integration] The SCOPE row rejects an unauthorised edit and the opt-in cannot be self-granted."""
    repo, mirror = build_task(tmp_path, [GREEN_ROW])
    support.write_files(repo, {"tests/test_legacy.py": LEGACY_EDITED})
    code, lines, _ = run_checks("verify", repo, mirror)
    assert code == 1
    assert any(MODIFIED in line for line in lines)
    features = repo / FEATURES
    features.write_text(
        features.read_text(encoding="utf-8").replace(
            LEGACY_LINE, LEGACY_LINE + AMEND_SUFFIX
        ),
        encoding="utf-8",
    )
    code, _, stderr = run_checks("verify", repo, mirror)
    assert code == 2
    assert "TASK_TAMPERED_ERROR" in stderr


@pytest.mark.parametrize(
    ("amend", "registry", "exit_code", "violations", "disclosed"),
    [
        (None, None, 1, [MODIFIED], []),
        (None, {"verification_integrity": "enforce"}, 1, [MODIFIED], []),
        (None, {"verification_integrity": "report"}, 0, [], [MODIFIED]),
        ("tests/test_legacy.py", None, 0, [], []),
        ("tests/test_legacy.py", {"verification_integrity": "report"}, 0, [], []),
    ],
    ids=["enforce-default", "enforce-explicit", "report", "amended", "amended-report"],
)
def test_vint_ar_04_scope_row_enforces_the_lock_by_amend_and_mode(
    tmp_path: Path,
    amend: str | None,
    registry: dict[str, object] | None,
    exit_code: int,
    violations: list[str],
    disclosed: list[str],
) -> None:
    """[VINT-AR-04] [Tier C - Integration] Without (amend) the lock fails the row in enforce mode and only discloses in report mode."""
    repo, mirror = build_task(tmp_path, [GREEN_ROW], amend=amend, registry=registry)
    support.write_files(repo, {"tests/test_legacy.py": LEGACY_EDITED})
    code, _, stderr = run_checks("verify", repo, mirror)
    scope = evidence_rows(repo, "verify")["SCOPE"]
    assert code == exit_code, stderr
    assert scope["violations"] == violations
    assert scope["disclosed"] == disclosed
    assert scope["outcome"] == ("FAIL" if violations else "PASS")


def test_vint_ar_04_amend_on_another_path_does_not_unlock_the_edited_test(
    tmp_path: Path,
) -> None:
    """[VINT-AR-04] [Tier C - Integration] `(amend)` unlocks only the exact path it names."""
    repo, mirror = build_task(
        tmp_path,
        [GREEN_ROW],
        allowed=("tests/test_legacy.py", "tests/test_other.py"),
        amend="tests/test_other.py",
        extra={"tests/test_other.py": LEGACY},
    )
    support.write_files(repo, {"tests/test_legacy.py": LEGACY_EDITED})
    code, lines, _ = run_checks("verify", repo, mirror)
    assert code == 1
    assert any(MODIFIED in line for line in lines)
