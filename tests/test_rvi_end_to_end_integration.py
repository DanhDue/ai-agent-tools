"""Task 11 of reviewer_isolation: the parts fit together, the suites are registered and the change log names every change.

Covers BDD Scenarios:
- RVI-HP-12: one epic is reviewed in the sandbox and lands beside another epic
- RVI-ST-12: every new suite is part of the verification of the kit

The first test uses the commands as an agent does: one run of `run_external_review.py`, then `sync_task_status.py
archive-done`, a commit and `integrate_branch.py land`, all in a temporary repository. The only agent CLI on the
`PATH` is a stand-in for Kiro, so no real reviewer starts.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

import rvi_support

KIT = rvi_support.KIT
SYNC = rvi_support.DEV_SCRIPTS / "sync_task_status.py"
INTEGRATE = (
    KIT
    / "skills"
    / "finishing-a-development-branch"
    / "resources"
    / "scripts"
    / "integrate_branch.py"
)

GATE = ".devtool/GATE_LEDGER.md"
PROJECT = ".devtool/PROJECT_LEDGER.md"
SEED_GATE = "# Gate ledger\n| gate | epic |\n| 1 | seed |\n"
SEED_PROJECT = "# Project ledger\n- seed milestone\n"
DEMO_GATE_ROW = "- gate row of demo"
FOREIGN_ROW = "- foreign row of other"
TITLE = "[DEMO] Land the demo epic"
REPORT = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<testsuites>\n  <testsuite name="demo" tests="1">\n'
    '    <testcase name="test_demo_hp_01" classname="test_demo"/>\n  </testsuite>\n</testsuites>\n'
)

SECTION = "67"
SUITE_ENTRY = re.compile(
    r'^[ \t]*\(\s*"(?P<section>\d+)",\s*"(?P<mode>[a-z]+)",\s*"(?P<path>tests/test_rvi_[a-z0-9_]+\.py)",'
    r"\s*(?P<seconds>\d+),\s*(?P<quick>True|False)\s*\)",
    re.MULTILINE,
)


def _suites(text: str) -> list[dict[str, str]]:
    """The entries of `SUITES` that `text` holds."""
    return [found.groupdict() for found in SUITE_ENTRY.finditer(text)]


QUICK_SUITES = frozenset(
    {
        "tests/test_rvi_texts_integration.py",
        "tests/test_rvi_end_to_end_integration.py",
    }
)
CHANGELOG_TERMS = ("reviewer_sandbox", "restore-ledgers", "--quiet-hours", "kiro-sol")


@pytest.fixture(autouse=True)
def _own_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`HOME` and `REAL_HOME` of every test lie under its `tmp_path`, and no git pointer of the host reaches it."""
    env = rvi_support.environment(
        tmp_path,
        D3NEXUS_LOCK_DIR=str(tmp_path / "locks"),
        D3NEXUS_WORKER_DIR=str(tmp_path / "workers"),
    )
    for name in ("HOME", "REAL_HOME", "D3NEXUS_LOCK_DIR", "D3NEXUS_WORKER_DIR"):
        monkeypatch.setenv(name, env[name])
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)


def _write(path: Path, text: str) -> Path:
    """Write `text` to `path`, with its folders, and return the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _finished_epic(root: Path, epic: str, extra: str = "") -> None:
    """The epic `epic` in `root` with one finished task, in its folder and in `.devtool/features/done/`."""
    task = f"task_01_{epic}"
    folder = root / ".devtool" / "epic" / epic
    _write(
        folder / f"{epic}.md",
        f"# Epic: {epic}\n\n## Meta Data\n\n- **Epic**: `{epic}`\n"
        f"- **Status**: In Progress\n- **Depends on epic**: none\n{extra}",
    )
    body = (
        f'---\nid: "{task}"\nstatus: "done"\npriority: "high"\nassignee: null\n'
        f'epic: "{epic}"\ndueDate: null\ncreated: "2026-12-01T00:00:00Z"\n'
        'modified: "2026-12-01T00:00:00Z"\ncompletedAt: null\nlabels: ["feature"]\n'
        f'order: "a1"\n---\n\n# Task: {task}\n'
    )
    _write(folder / f"{task}.md", body)
    _write(root / ".devtool" / "features" / "done" / f"{task}.md", body)


def _demo_epic(worktree: Path) -> None:
    """The epic `demo` on its branch: what the review runner needs, a gate row, and one task that is done."""
    fence = "`" * 3
    _finished_epic(
        worktree,
        "demo",
        "\nIntegration test roots: scripts/\n\n"
        "Integration results: true -> build/demo.xml\n",
    )
    _write(
        worktree / ".devtool" / "epic" / "demo" / "bdd_scenarios.md",
        "# Scenarios\n\n"
        f"{fence}gherkin\nScenario: [DEMO-HP-01] [Tier C - Integration] Demo\n  Given a demo\n{fence}\n",
    )
    _write(worktree / ".devtool" / "epic" / "demo" / "design.md", "# Spec\n")
    # The review copy is made from the commit, so the report of the integration results is committed.
    _write(worktree / "build" / "demo.xml", REPORT)
    _write(
        worktree / "scripts" / "test_demo.py",
        "# [DEMO-HP-01]\ndef test_demo_hp_01(): pass\n",
    )
    with (worktree / GATE).open("a", encoding="utf-8") as ledger:
        ledger.write(f"{DEMO_GATE_ROW}\n")
    (worktree / "src" / "feature.py").write_text("FEATURE = 1\n", encoding="utf-8")
    rvi_support.git(worktree, "add", "-A")
    rvi_support.git(worktree, "commit", "-q", "-m", "[DEMO] Finish the demo epic")


def _files(checkout: Path) -> list[str]:
    """Every file of `checkout` apart from the git folder, the worktrees below it and the state of the runner.

    The runner writes its heartbeat, its event log and a lock into `.devtool/state` and `.devtool/logs`, outside
    the sandbox; git ignores both folders.
    """
    found: list[str] = []
    for folder, names, files in os.walk(checkout):
        names[:] = [name for name in names if name not in (".git", ".worktrees")]
        found.extend(
            (Path(folder) / name).relative_to(checkout).as_posix() for name in files
        )
    return sorted(
        name
        for name in found
        if not name.startswith((".devtool/state/", ".devtool/logs/"))
    )


def _run(command: list[str], cwd: Path, case: Path) -> subprocess.CompletedProcess[str]:
    """Run `command` in `cwd` with the environment of the case and the main checkout as the workspace."""
    return subprocess.run(
        command,
        cwd=cwd,
        env=rvi_support.environment(
            case,
            D3NEXUS_LOCK_DIR=str(case / "locks"),
            D3NEXUS_WORKER_DIR=str(case / "workers"),
            WORKSPACE_ROOT=str(case / "repo"),
        ),
        capture_output=True,
        text=True,
        timeout=240,
        check=False,
    )


@rvi_support.needs_sandbox
def test_rvi_hp_12_one_epic_is_reviewed_in_the_sandbox_and_lands_beside_another_epic(
    tmp_path: Path,
) -> None:
    """[RVI-HP-12] [Tier C - Integration] one epic is reviewed in the sandbox and lands beside another epic"""
    repo = rvi_support.repository(tmp_path)
    main = repo.resolve()
    _write(repo / GATE, SEED_GATE)
    _write(repo / PROJECT, SEED_PROJECT)
    _finished_epic(repo, "other")
    rvi_support.git(repo, "add", "-A")
    rvi_support.git(repo, "commit", "-q", "-m", "[SEED] Ledgers and the epic other")
    worktree = rvi_support.worktree(repo, "demo", "epic/demo")
    _demo_epic(worktree)
    _write(worktree / "secureFiles" / "key.jks", "KEY-MATERIAL-7f3a")
    with (repo / GATE).open("a", encoding="utf-8") as ledger:
        ledger.write(f"{FOREIGN_ROW}\n")
    escape = main / "escape.txt"
    bin_dir = rvi_support.stub_bin(
        tmp_path,
        {
            "kiro": (
                f'echo escaped 2>/dev/null > "{escape}" '
                '&& echo written > "@STATE@/attempt.txt" '
                '|| echo refused > "@STATE@/attempt.txt"\n'
                'echo "Verdict: PASS"'
            )
        },
    )
    before = _files(repo)

    reviewed = rvi_support.review(
        worktree, tmp_path, bin_dir, "--cli", "kiro", "--no-receipt-check"
    )

    assert reviewed.returncode == 0, reviewed.stderr
    text = rvi_support.record(worktree)
    for line in (
        "- **Status**: completed",
        "- **Verdict**: PASS",
        "- **CLI**: kiro",
        "- **Sandbox**: sandbox-exec\n",
        "- **Secrets**: 1 removed by name; not searched: files and output of the checks\n",
    ):
        assert line in text, line
    attempt = rvi_support.state_folder(tmp_path / "home", "kiro") / "attempt.txt"
    assert attempt.read_text(encoding="utf-8").strip() == "refused"
    assert not escape.exists()
    assert _files(repo) == before

    archived = _run(
        [sys.executable, "-B", str(SYNC), "archive-done", "--epic-dir", "demo"],
        worktree,
        tmp_path,
    )
    assert archived.returncode == 0, archived.stderr
    rvi_support.git(worktree, "add", "-A")
    rvi_support.git(worktree, "commit", "-q", "-m", "[DEMO] Review and archive demo")
    landed = _run(
        [
            sys.executable,
            str(INTEGRATE),
            "land",
            "--base",
            "main",
            "--verified",
            rvi_support.git(worktree, "rev-parse", "HEAD"),
            "--title",
            TITLE,
            "--no-fetch",
            "--format",
            "json",
        ],
        worktree,
        tmp_path,
    )

    assert landed.returncode == 0, landed.stderr
    done = ".devtool/features/done"
    assert (repo / done / "task_01_other.md").is_file()
    assert not (repo / done / "task_01_demo.md").exists()
    assert "- **Status**: Done" in (
        repo / ".devtool" / "epic" / "demo" / "demo.md"
    ).read_text(encoding="utf-8")
    rows = (repo / GATE).read_text(encoding="utf-8").splitlines()
    assert rows.count(DEMO_GATE_ROW) == 1
    assert rows.count(FOREIGN_ROW) == 1
    # `rvi_support.git` strips its output, so the first column of the unstaged change (" M") is not compared.
    status = rvi_support.git(repo, "status", "--porcelain", "-uall")
    assert status.split() == ["M", GATE]
    added = [
        line[1:]
        for line in rvi_support.git(
            repo, "diff", "HEAD", "--unified=0", "--no-color"
        ).splitlines()
        if line.startswith("+") and not line.startswith("+++")
    ]
    assert added == [FOREIGN_ROW]
    assert not escape.exists()


def test_rvi_st_12_every_new_suite_is_part_of_the_verification_of_the_kit() -> None:
    """[RVI-ST-12] [Tier C - Integration] every new suite is part of the verification of the kit"""
    on_disk = sorted(
        path.relative_to(KIT).as_posix()
        for path in (KIT / "tests").glob("test_rvi_*.py")
    )
    verify = (KIT / "scripts" / "verify.sh").read_text(encoding="utf-8")
    entries = _suites(verify)
    text = (KIT / "CHANGELOG.md").read_text(encoding="utf-8")
    heading = "\n## 1.48.0" if "\n## 1.48.0" in text else "\n## Unreleased\n"
    entry_text = re.split(
        r"^## ", text.split(heading, 1)[1], maxsplit=1, flags=re.MULTILINE
    )[0]

    assert on_disk, "no tests/test_rvi_*.py file on disk"
    assert sorted(entry["path"] for entry in entries) == on_disk
    assert {entry["section"] for entry in entries} == {SECTION}
    assert {entry["seconds"] for entry in entries} == {"20"}
    assert {entry["path"] for entry in entries if entry["quick"] == "True"} == (
        QUICK_SUITES & set(on_disk)
    )
    assert [term for term in CHANGELOG_TERMS if term not in entry_text] == []


def test_the_suite_pattern_takes_real_entries_of_any_mode_and_no_comment() -> None:
    """A commented entry is not a suite, and a suite of another mode than `pytest` is one."""
    sample = (
        '    ("67", "pytest", "tests/test_rvi_a.py", 20, False),\n'
        '    ("67", "unittest", "tests/test_rvi_b.py", 20, True),\n'
        '    # ("67", "pytest", "tests/test_rvi_c.py", 20, False),\n'
    )

    found = [(entry["mode"], entry["path"]) for entry in _suites(sample)]

    assert found == [
        ("pytest", "tests/test_rvi_a.py"),
        ("unittest", "tests/test_rvi_b.py"),
    ]
