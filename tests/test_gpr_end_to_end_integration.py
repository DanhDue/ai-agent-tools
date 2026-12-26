"""Task 08 of gate_parity_round2: the parts fit together, the suites are registered and the change log names every change.

Covers: GPR-HP-08, GPR-EC-08, GPR-ST-08, GPR-AR-08, GPR-FR-08.

Every repository lives in `tmp_path` and the kit scripts run as subprocesses in it, the way a person or an agent
calls them. The reviewer is the stub of `test_g4t_pre_review_gate`; no test starts a real agent CLI. The kit
scripts are never imported at the top of this file, so a missing script fails a test and not the collection.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

import gpr_support
import vint_support as support

BASE = "main"
EPIC_PATH = gpr_support.EPIC_PATH
TITLE = "[DEMO] Land the epic"
OWNER_LINE = "\nBase gate owner: python:test -> task_01\n"
MARK = ("--mark-pre-review-complete", "--base-ref", BASE)
FINALIZE = ("--finalize-pre-review", "--epic-dir", "demo", "--base-ref", BASE)
PASS_LINE = "BASE_GATE: PASS"
SECTION = "66"
SECTION_COMMENT = "# 66. Gate Parity, Round 2 suites"
SUITE_ENTRY = re.compile(
    r'\(\s*"(?P<section>\d+)",\s*"pytest",\s*"(?P<path>tests/test_gpr_[a-z0-9_]+\.py)",'
    r"\s*(?P<seconds>\d+),\s*(?P<quick>True|False)\s*\)"
)
QUICK_SUITES = frozenset(
    {
        "tests/test_gpr_docs_contract_integration.py",
        "tests/test_gpr_end_to_end_integration.py",
    }
)
CHANGELOG_HEADINGS = ["### Added", "### Changed", "### Fixed", "### After updating"]
CHANGELOG_TERMS = (
    "base-gate",
    "--mark-pre-review-complete",
    "--finalize-pre-review",
    "--repeat-each",
    "(delete)",
    "base_behind",
    "R11",
    "Base gate owner:",
)
REPEATED_PAIR = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<testsuites><testsuite name="a">\n'
    + "".join(
        f'<testcase name="test_demo_hp_01_{name}[{n}]" classname="tests/integration/a.spec.ts"/>\n'
        for name in ("x", "y")
        for n in (1, 2, 3)
    )
    + "</testsuite></testsuites>\n"
)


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


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def _base_gate(
    tmp_path: Path, cwd: Path, mode: str, *args: str
) -> subprocess.CompletedProcess[str]:
    """`base_gate.py <mode> --base main <args>` in `cwd`."""
    return gpr_support.run(
        tmp_path, cwd, gpr_support.BASE_GATE, mode, "--base", BASE, *args
    )


def _verify(tmp_path: Path, repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """`verify_polyglot_registry.py <args>` in `repo`."""
    return gpr_support.run(tmp_path, repo, gpr_support.VERIFY, *args)


def _counting(counter: Path) -> list[str]:
    """A check that appends one line to `counter` and passes; the file lies outside the repository."""
    return gpr_support.check(
        "import pathlib\n"
        f"with pathlib.Path({str(counter)!r}).open('a') as handle:\n"
        "    handle.write('run\\n')\n"
    )


def _red_until_fixed(counter: Path) -> list[str]:
    """A check that counts its runs in `counter` and fails until `src/app.py` holds `VALUE = 2`."""
    return gpr_support.check(
        "import pathlib, sys\n"
        f"with pathlib.Path({str(counter)!r}).open('a') as handle:\n"
        "    handle.write('run\\n')\n"
        "sys.exit(0 if 'VALUE = 2' in pathlib.Path('src/app.py').read_text() else 1)\n"
    )


def _fixing_task() -> support.FixtureTask:
    """The done task that writes `VALUE = 2` and the test of `DEMO-HP-01`, with evidence the audit accepts."""
    import dtrp_support

    return support.FixtureTask(
        stem="task_01_app",
        allowed=("src/app.py", "tests/test_app_integration.py"),
        rows=(dtrp_support.AUDIT_GREEN_ROW,),
        files={
            "src/app.py": "VALUE = 2\n",
            "tests/test_app_integration.py": gpr_support.APP_TEST,
        },
        red_na="the change is covered by the fixture",
    )


def _changelog_entry(changelog: str) -> str:
    """The entry that names the changes: `## 1.48.0` once released, before that `## Unreleased`."""
    heading = "## 1.48.0" if "\n## 1.48.0" in changelog else "## Unreleased"
    found = re.search(
        rf"^{re.escape(heading)}\b[^\n]*\n(.*?)(?=^## )",
        changelog,
        re.DOTALL | re.MULTILINE,
    )
    assert found is not None, f"CHANGELOG.md has no section {heading!r}"
    return found.group(1)


def test_gpr_hp_08_an_epic_repairs_a_red_base_and_leaves_a_green_one_behind(
    tmp_path: Path,
) -> None:
    """[GPR-HP-08] [Tier C - Integration] an epic repairs a red base and leaves a green one behind"""
    counter = tmp_path / "counter.txt"
    fixture = gpr_support.audited_epic(
        tmp_path, {"test": _red_until_fixed(counter)}, done=False
    )
    repo, worktree = fixture.repo, fixture.worktree

    first = _base_gate(tmp_path, worktree, "run", "--epic-dir", "demo")
    hld = worktree / EPIC_PATH / "demo.md"
    support.commit(
        worktree,
        "[DEMO] Name the owner of the red check",
        {f"{EPIC_PATH}/demo.md": hld.read_text(encoding="utf-8") + OWNER_LINE},
    )
    shown = _base_gate(tmp_path, worktree, "show", "--epic-dir", "demo")
    support.finish_task(worktree, EPIC_PATH, _fixing_task())
    ran = gpr_support.epic_run(tmp_path, worktree)
    runs_after_epic_run = _lines(counter)
    support.write_proof_receipt(worktree, epic_dir="demo")
    marked = _verify(tmp_path, worktree, *MARK)
    gpr_support.record_review(tmp_path, worktree)
    finalized = _verify(tmp_path, worktree, *FINALIZE)
    landing = gpr_support.run(
        tmp_path,
        worktree,
        gpr_support.INTEGRATE,
        "land",
        "--base",
        BASE,
        "--verified",
        support.git(worktree, "rev-parse", "HEAD"),
        "--title",
        TITLE,
        "--allow-open-epic",
        "demo",
        "--format",
        "json",
    )
    after = _base_gate(tmp_path, repo, "show")

    assert first.returncode == 1, _output(first)
    assert first.stdout.splitlines()[0].startswith("BASE_GATE: RED python:test")
    assert shown.returncode == 0, _output(shown)
    assert shown.stdout.splitlines()[0] == "BASE_GATE: RED python:test (owner task_01)"
    assert ran.returncode == 0, _output(ran)
    assert len(runs_after_epic_run) == 2
    assert marked.returncode == 0, _output(marked)
    assert finalized.returncode == 0, _output(finalized)
    assert landing.returncode == 0, _output(landing)
    assert json.loads(landing.stdout)["base_gate"] == "base-gate: stored"
    assert after.returncode == 0, _output(after)
    assert after.stdout.splitlines()[0] == PASS_LINE
    assert _lines(counter) == runs_after_epic_run


def test_gpr_ec_08_a_repeated_report_still_shows_a_second_test_with_the_same_id(
    tmp_path: Path,
) -> None:
    """[GPR-EC-08] [Tier C - Integration] a repeated report still shows a second test with the same ID"""
    repo = support.make_repo(
        tmp_path,
        {
            f"{EPIC_PATH}/bdd_scenarios.md": support.SCENARIOS,
            "tests/test_app_integration.py": gpr_support.APP_TEST,
        },
    )
    support.write_files(repo, {"build/playwright/a.xml": REPEATED_PAIR})

    proc = support.run_script(
        "check_bdd_traceability.py",
        "tests",
        "--scenarios",
        f"{EPIC_PATH}/bdd_scenarios.md",
        "--roots",
        "tests",
        "--results",
        "build/playwright/a.xml",
        cwd=repo,
    )

    assert proc.returncode == 1, _output(proc)
    assert (
        "DEMO-HP-01: duplicate scenario ID tagged on 2 distinct test cases"
        in proc.stdout
    )


def test_gpr_st_08_the_next_epic_starts_from_the_stored_result_in_its_own_worktree(
    tmp_path: Path,
) -> None:
    """[GPR-ST-08] [Tier C - Integration] the next epic starts from the stored result in its own worktree"""
    counter = tmp_path / "counter.txt"
    repo = support.make_repo(
        tmp_path, gpr_support.quality_files({"test": _counting(counter)})
    )
    gpr_support.put_state(repo)
    linked = tmp_path / "linked"
    support.git(repo, "worktree", "add", "-q", "-b", "epic/next", str(linked), BASE)

    reused = _base_gate(tmp_path, linked, "run")
    runs_after_reuse = _lines(counter)
    forced = _base_gate(tmp_path, linked, "run", "--force")

    for proc in (reused, forced):
        assert proc.returncode == 0, _output(proc)
        assert proc.stdout.splitlines()[0] == PASS_LINE
    assert runs_after_reuse == []
    assert _lines(counter) == ["run"]
    assert len(gpr_support.stored(repo)) == 1


def test_gpr_ar_08_the_new_suites_are_registered_and_the_change_log_names_every_change() -> (
    None
):
    """[GPR-AR-08] [Tier C - Integration] the new suites are registered and the change log names every change"""
    root = gpr_support.KIT_ROOT
    on_disk = sorted(
        path.relative_to(root).as_posix()
        for path in (root / "tests").glob("test_gpr_*_integration.py")
    )
    verify = (root / "scripts" / "verify.sh").read_text(encoding="utf-8")
    entries = [found.groupdict() for found in SUITE_ENTRY.finditer(verify)]
    changelog = _changelog_entry((root / "CHANGELOG.md").read_text(encoding="utf-8"))
    after_updating = changelog.split("### After updating", 1)[-1]

    assert on_disk, "no tests/test_gpr_*_integration.py file on disk"
    assert SECTION_COMMENT in verify
    assert sorted(entry["path"] for entry in entries) == on_disk
    assert {entry["section"] for entry in entries} == {SECTION}
    assert {entry["seconds"] for entry in entries} == {"20"}
    assert {entry["path"] for entry in entries if entry["quick"] == "True"} == (
        QUICK_SUITES & set(on_disk)
    )
    headings = re.findall(r"^### .*$", changelog, re.MULTILINE)
    # A release adds its known limitations at the end of the entry.
    assert [
        heading for heading in headings if heading != "### Known limitations"
    ] == CHANGELOG_HEADINGS
    assert [term for term in CHANGELOG_TERMS if term not in changelog] == []
    for phrase in ("--finalize-pre-review --epic-dir <name>", "--repeat-each"):
        assert phrase in after_updating, phrase


def test_gpr_fr_08_a_failure_that_only_the_full_profile_sees_is_found_before_the_review(
    tmp_path: Path,
) -> None:
    """[GPR-FR-08] [Tier C - Integration] a failure that only the full profile sees is found before the review"""
    from test_g4t_pre_review_gate import _review

    repo = gpr_support.epic_repo(
        tmp_path,
        {
            "test": gpr_support.check("pass"),
            "test_coverage": gpr_support.check("raise SystemExit(1)"),
        },
        {"pr": ["test"]},
    )

    pr_run = gpr_support.epic_run(tmp_path, repo, "pr")
    epic_run = gpr_support.epic_run(tmp_path, repo)
    review, marker = _review(repo, tmp_path)

    assert pr_run.returncode == 0, _output(pr_run)
    assert epic_run.returncode != 0, _output(epic_run)
    assert not (repo / gpr_support.RECEIPT).exists()
    assert review.returncode == 2, _output(review)
    assert not marker.exists()
