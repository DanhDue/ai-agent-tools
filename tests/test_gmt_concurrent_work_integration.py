"""Tier C tests of the conflict check that asks git who works on the same files (Unit 8, LCD-3).

Covers BDD Scenarios:
- GMT-HP-09: a branch and a worktree that change the same files are named
- GMT-HP-10: the conflict check works before an epic exists
- GMT-EC-13: finished, old and own branches are left out
- GMT-EC-14: names with spaces and long lists stay readable
- GMT-EC-15: only recent plans count
- GMT-ST-06: the order of the queue is printed also when files conflict
- GMT-FR-06: a question that git cannot answer becomes a note

Each test builds new git repositories below `tmp_path` and runs `check-conflicts` as a command.
The age of a commit is set relative to now.
"""

from __future__ import annotations

import importlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

KIT = Path(__file__).resolve().parents[1]
SCRIPTS = KIT / "skills" / "dev-implementation" / "resources" / "scripts"
SCRIPT = SCRIPTS / "sync_task_status.py"
CLEAN = "0 conflicts — safe for concurrent execution"
REVIEW_MARKER = ".d3nexus_review_worktree"
PLANS = "docs/superpowers/plans"
PLAN = "# Plan\n\n- Touch `src/app.py`\n"
OTHER_BRANCH = "note: branch feature/other changes src/app.py"
DIRTY_UTIL = "note: worktree .worktrees/dirty has uncommitted changes in src/util.py"


@pytest.fixture(autouse=True)
def _own_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    for name in ("HOME", "REAL_HOME"):
        monkeypatch.setenv(name, str(home))
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))


def _git(cwd: Path, *args: str, days_ago: int = 0) -> str:
    stamp = f"@{int(time.time()) - days_ago * 86400} +0000"
    done = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env={**os.environ, "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp},
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout


def _write(root: Path, files: Mapping[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")


def _commit(root: Path, files: Mapping[str, str], *, days_ago: int = 0) -> None:
    _write(root, files)
    _git(root, "add", "--", *files)
    _git(root, "commit", "-q", "-m", "change", days_ago=days_ago)


def _repo(folder: Path, trunk: str = "main") -> Path:
    folder.mkdir()
    _git(folder, "init", "-q", "-b", trunk)
    _git(folder, "config", "user.name", f"GMT {folder.name}")
    _git(folder, "config", "user.email", "gmt@example.com")
    _commit(folder, {"src/app.py": "A = 1\n", "src/util.py": "U = 1\n"}, days_ago=40)
    return folder


def _card(epic: str, allowed: Sequence[str], status: str) -> str:
    owner = f'epic: "{epic}"\n' if epic else ""
    listed = "".join(f"- `{pattern}`\n" for pattern in allowed)
    return f'---\nstatus: "{status}"\n{owner}---\n\n# Task\n\n## Files\n\nAllowed files:\n{listed}'


def _task(
    repo: Path, epic: str, allowed: Sequence[str], status: str = "backlog"
) -> None:
    name = f"task_01_{epic}.md"
    card = _card(epic, allowed, status)
    files = {f".devtool/epic/{epic}/{name}": card}
    if status != "backlog":
        files[f".devtool/features/{name}"] = card
    _commit(repo, files, days_ago=30)


def _branch(
    repo: Path,
    name: str,
    files: Mapping[str, str],
    *,
    days_ago: int = 0,
    base: str = "main",
) -> None:
    _git(repo, "checkout", "-q", "-b", name, base)
    _commit(repo, files, days_ago=days_ago)
    _git(repo, "checkout", "-q", base)


def _worktree(
    repo: Path,
    where: str,
    branch: str | None,
    files: Mapping[str, str] | None = None,
) -> Path:
    """A new worktree, on a new branch or detached; `files` stay uncommitted."""
    path = repo / where
    how = ["-b", branch] if branch else ["--detach"]
    _git(repo, "worktree", "add", "-q", *how, str(path))
    _write(path, files or {})
    return path


def _check(
    cwd: Path, *args: str, first_on_path: Path | None = None, script: Path = SCRIPT
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    if first_on_path is not None:
        env["PATH"] = f"{first_on_path}{os.pathsep}{env['PATH']}"
    return subprocess.run(
        [sys.executable, str(script), "check-conflicts", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )


def _clean_lines(
    cwd: Path, *args: str, first_on_path: Path | None = None, script: Path = SCRIPT
) -> list[str]:
    """The lines of a run that found no conflict, without the first one."""
    done = _check(cwd, *args, first_on_path=first_on_path, script=script)
    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    assert lines[:1] == [CLEAN], done.stdout
    return lines[1:]


def _json(cwd: Path, *args: str) -> dict[str, Any]:
    done = _check(cwd, *args, "--json")
    assert done.stdout, done.stderr
    data: dict[str, Any] = json.loads(done.stdout)
    return data


def _git_that_fails(folder: Path, cases: Mapping[str, str]) -> Path:
    """A `git` for `PATH` that runs the given shell text for an argument that matches, else the real one."""
    real = shutil.which("git")
    assert real is not None
    arms = "".join(f"    {glob}) {action} ;;\n" for glob, action in cases.items())
    script = folder / "git"
    folder.mkdir()
    script.write_text(
        f'#!/bin/sh\nfor arg in "$@"; do\n  case "$arg" in\n{arms}  esac\ndone\n'
        f'exec {shlex.quote(real)} "$@"\n',
        encoding="utf-8",
    )
    script.chmod(0o755)
    return folder


def test_gmt_hp_09_a_branch_and_a_worktree_that_change_the_same_files_are_named(
    tmp_path: Path,
) -> None:
    """[GMT-HP-09] [Tier C - Integration] a branch and a worktree that change the same files are named"""
    repo = _repo(tmp_path / "repo")
    _task(repo, "demo", ["src/app.py", "src/util.py"])
    _branch(repo, "feature/other", {"src/app.py": "A = 2\n"})
    _worktree(repo, ".worktrees/dirty", "feature/dirty", {"src/util.py": "U = 2\n"})
    _worktree(
        repo, ".worktrees/other-slot-1", "epic/other-slot-1", {"src/util.py": "U = 3\n"}
    )

    assert _clean_lines(repo, "demo") == [
        OTHER_BRANCH,
        DIRTY_UTIL,
        "note: worktree .worktrees/other-slot-1 has uncommitted changes in src/util.py",
    ]
    data = _json(repo, "demo")
    assert data["epic_dir"] == "demo"
    assert data["branch_overlaps"] == {"feature/other": ["src/app.py"]}
    assert data["worktree_overlaps"] == {
        ".worktrees/dirty": ["src/util.py"],
        ".worktrees/other-slot-1": ["src/util.py"],
    }
    assert data["notes"] == []
    assert {
        "active_conflicts",
        "off_board_overlaps",
        "skipped_backlog_epics",
        "sibling_ordering_notes",
        "runtime_surface_warnings",
    } <= set(data)


def test_gmt_hp_10_the_conflict_check_works_before_an_epic_exists(
    tmp_path: Path,
) -> None:
    """[GMT-HP-10] [Tier C - Integration] the conflict check works before an epic exists"""
    repo = _repo(tmp_path / "repo")
    _branch(repo, "feature/other", {"src/app.py": "A = 2\n"})
    _worktree(repo, ".worktrees/dirty", "feature/dirty", {"src/util.py": "U = 2\n"})
    files = ("--files", "src/app.py", "src/util.py")

    assert _clean_lines(repo, *files) == [OTHER_BRANCH, DIRTY_UTIL]
    assert _json(repo, *files)["epic_dir"] is None

    # Each form of a path names the same files: relative to the current folder, also through a link.
    link = tmp_path / "link"
    link.symlink_to(repo)
    src = repo / "src"
    both = [OTHER_BRANCH, DIRTY_UTIL]
    forms: list[tuple[Path, tuple[str, ...], list[str]]] = [
        (repo, ("./src/app.py",), [OTHER_BRANCH]),
        (src, ("app.py",), [OTHER_BRANCH]),
        (src, ("../src/./app.py",), [OTHER_BRANCH]),
        (repo, (str(src / "app.py"),), [OTHER_BRANCH]),
        (repo, (str(link / "src" / "app.py"),), [OTHER_BRANCH]),
        (link / "src", ("app.py",), [OTHER_BRANCH]),
        (repo, ("src",), both),
        (repo, ("src/",), both),
        (repo, (str(link / "src"),), both),
        (repo, (".",), both),
        (src, (".",), both),
        (repo, ("src/*.py",), both),
        (repo, ("src/app.py", "--files", "src/util.py"), both),
    ]
    unexpected: dict[str, object] = {}
    for cwd, paths, expected in forms:
        done = _check(cwd, "--files", *paths)
        if (done.returncode, done.stdout.splitlines()) != (0, [CLEAN, *expected]):
            unexpected[f"{cwd.relative_to(tmp_path)}: {paths}"] = (
                done.stdout or done.stderr
            )

    # A path outside of the repository is a usage error that names it.
    for outside in ("../elsewhere.py", str(tmp_path / "elsewhere.py")):
        done = _check(repo, "--files", "src/app.py", outside)
        if (done.returncode, done.stdout) != (2, "") or outside not in done.stderr:
            unexpected[outside] = done.stdout or done.stderr

    # A link in the repository is a path of the repository, also when it points outside.
    (tmp_path / "elsewhere.py").write_text("away\n", encoding="utf-8")
    (src / "linked.py").symlink_to(tmp_path / "elsewhere.py")
    _write(repo / ".worktrees" / "dirty", {"src/linked.py": "changed\n"})
    linked = "note: worktree .worktrees/dirty has uncommitted changes in src/linked.py"
    for given in ("src/linked.py", str(link / "src" / "linked.py")):
        done = _check(repo, "--files", given)
        if (done.returncode, done.stdout.splitlines()) != (0, [CLEAN, linked]):
            unexpected[given] = done.stdout or done.stderr
    (repo / ".worktrees" / "dirty" / "src" / "linked.py").unlink()

    # A folder counts with its own name too, and a link also with the place it points to.
    (repo / "shortcut").symlink_to("src")
    (src / "alias.py").symlink_to("app.py")
    for given, expected in (
        ("shortcut", both),
        ("shortcut/app.py", [OTHER_BRANCH]),
        ("src/alias.py", [OTHER_BRANCH]),
        (str(link), both),
    ):
        done = _check(repo, "--files", given)
        if (done.returncode, done.stdout.splitlines()) != (0, [CLEAN, *expected]):
            unexpected[given] = done.stdout or done.stderr
    card = ".devtool/features/task_01_whole.md"
    for given in ("src", "src/", "shortcut"):
        _write(repo, {card: _card("whole", [given.rstrip("/")], "todo")})
        done = _check(repo, "--files", given)
        if done.returncode != 1 or "conflict with whole: " not in done.stderr:
            unexpected[f"whole {given}"] = done.stdout or done.stderr
    (repo / card).unlink()
    assert unexpected == {}

    for wrong in (("demo", "--files", "src/app.py"), ()):
        done = _check(repo, *wrong)
        assert (done.returncode, done.stdout) == (2, ""), wrong
        assert done.stderr.startswith("usage:"), done.stderr
        assert "--files" in done.stderr, done.stderr

    # Without an epic of its own, the active task of every epic counts, also one that names no epic.
    for epic in ("beta", ""):
        _write(
            repo,
            {
                f".devtool/features/task_01_of_{epic}.md": _card(
                    epic, ["src/app.py"], "todo"
                )
            },
        )
    done = _check(repo, *files)
    assert done.returncode == 1, done.stdout
    assert done.stderr.splitlines() == [
        "conflict with beta: src/app.py",
        "conflict with unknown: src/app.py",
    ]
    assert done.stdout.splitlines() == [OTHER_BRANCH, DIRTY_UTIL]


def test_gmt_ec_13_finished_old_and_own_branches_are_left_out(tmp_path: Path) -> None:
    """[GMT-EC-13] [Tier C - Integration] finished, old and own branches are left out"""
    repo = _repo(tmp_path / "repo")
    _task(repo, "demo", ["src/app.py"])
    _branch(repo, "feature/merged", {"src/app.py": "A = 'merged'\n"})
    _git(repo, "merge", "-q", "--no-ff", "-m", "merge", "feature/merged")
    _branch(repo, "feature/picked", {"src/app.py": "A = 'picked'\n"})
    _commit(repo, {"README.md": "main moved on\n"})
    _git(repo, "cherry-pick", "feature/picked")
    _branch(repo, "feature/stale", {"src/app.py": "A = 'stale'\n"}, days_ago=20)
    _branch(repo, "backup/feature-x", {"src/app.py": "A = 'backup'\n"})
    _branch(repo, "worker/demo/slot-2", {"src/app.py": "A = 'worker'\n"})
    for where, branch in (
        (".worktrees/demo", "epic/demo"),
        (".worktrees/demo-slot-1", "epic/demo-slot-1"),
    ):
        own = _worktree(repo, where, branch)
        _commit(own, {"src/app.py": f"A = '{branch}'\n"})
        _write(own, {"src/app.py": "A = 'not committed'\n"})
    _branch(repo, "feature/parked", {"src/app.py": "A = 'parked'\n"}, days_ago=20)
    _git(repo, "worktree", "add", "-q", ".worktrees/parked", "feature/parked")
    parked = "note: branch feature/parked changes src/app.py"

    assert _clean_lines(repo, "demo") == [parked]

    # A copy for a review, a proof copy and a worktree whose folder is gone say nothing.
    changed = {"src/app.py": "A = 'not committed'\n"}
    _worktree(
        repo, ".worktrees/demo-review-1", None, {**changed, REVIEW_MARKER: "{}\n"}
    )
    _worktree(repo, ".worktrees/row-proof", None, changed)
    shutil.rmtree(_worktree(repo, ".worktrees/gone", "feature/gone"))
    assert _clean_lines(repo, "demo") == [parked]

    # The branch and the worktree of the current checkout are own work; the main checkout is not.
    mine = _worktree(repo, ".worktrees/mine", "feature/mine")
    _commit(mine, {"src/app.py": "A = 'mine'\n"})
    _write(mine, changed)
    _worktree(repo, ".worktrees/loose", None, changed)
    _write(repo, changed)
    loose = "note: worktree .worktrees/loose has uncommitted changes in src/app.py"
    assert _clean_lines(repo, "demo") == [
        "note: branch feature/mine changes src/app.py",
        parked,
        loose,
        "note: worktree .worktrees/mine has uncommitted changes in src/app.py",
    ]
    assert _clean_lines(mine, "demo") == [
        parked,
        loose,
        f"note: worktree {repo.resolve()} has uncommitted changes in src/app.py",
    ]

    # Of the current checkout only its own branch is own work, not the worker slots of that name.
    other = _worktree(repo, ".worktrees/other", "epic/other")
    slot = _worktree(repo, ".worktrees/other-slot-1", "epic/other-slot-1")
    _commit(slot, {"src/app.py": "A = 'slot'\n"})
    _write(slot, changed)
    lines = _clean_lines(other, "demo")
    assert "note: branch epic/other-slot-1 changes src/app.py" in lines
    assert (
        "note: worktree .worktrees/other-slot-1 has uncommitted changes in src/app.py"
        in lines
    )

    # A folder without `.git` would answer for the checkout around it; a bare repository has no files.
    before = _clean_lines(repo, "demo")
    unlinked = _worktree(repo, ".worktrees/unlinked", None, changed)
    (unlinked / ".git").unlink()
    bare = tmp_path / "bare.git"
    _git(
        tmp_path,
        "clone",
        "-q",
        "--bare",
        str(_repo(tmp_path / "seed")),
        str(bare),
    )
    _git(bare, "worktree", "add", "-q", str(tmp_path / "of-bare"), "main")
    project = tmp_path / "project"
    _git(tmp_path, "clone", "-q", "--bare", str(bare), str(project / ".git"))
    _git(project, "worktree", "add", "-q", str(project / "main"), "main")

    # For branches and worktrees a pattern that ends in `/` names everything below it; an active
    # task with a file in that folder is compared as before and is no conflict.
    slash = _repo(tmp_path / "slash")
    _task(slash, "demo", ["src/"])
    _task(slash, "beta", ["src/app.py"], status="todo")
    _branch(slash, "feature/other", {"src/app.py": "A = 2\n"})
    _worktree(slash, ".worktrees/dirty", "feature/dirty", {"src/util.py": "U = 2\n"})
    assert [
        _clean_lines(repo, "demo"),
        _clean_lines(tmp_path / "of-bare", "--files", "src/app.py"),
        _clean_lines(project / "main", "--files", "src/app.py"),
        _clean_lines(slash, "demo"),
    ] == [before, [], [], [OTHER_BRANCH, DIRTY_UTIL]]


def test_gmt_ec_14_names_with_spaces_and_long_lists_stay_readable(
    tmp_path: Path,
) -> None:
    """[GMT-EC-14] [Tier C - Integration] names with spaces and long lists stay readable"""
    repo = _repo(tmp_path / "repo")
    _task(repo, "demo", ["src/a file.py", "src/büro.py", "src/many/**"])
    names = ["src/a file.py", "src/büro.py"]
    names += [f"src/many/f{number}.py" for number in range(1, 8)]
    _branch(repo, "feature/wide", {name: f"{name}\n" for name in names})

    assert _clean_lines(repo, "demo") == [
        "note: branch feature/wide changes src/a file.py, src/büro.py, src/many/f1.py, "
        "src/many/f2.py, src/many/f3.py and 4 more"
    ]
    assert _json(repo, "demo")["branch_overlaps"] == {"feature/wide": names}

    # In a worktree: a changed name, a renamed one (its old name counts) and a new one.
    _git(repo, "worktree", "add", "-q", ".worktrees/wide", "feature/wide")
    wide = repo / ".worktrees" / "wide"
    _git(wide, "mv", "src/many/f1.py", "moved.py")
    _write(wide, {"src/büro.py": "changed\n", "src/many/neu ü.py": "new\n"})
    assert _clean_lines(repo, "demo")[1:] == [
        "note: worktree .worktrees/wide has uncommitted changes in src/büro.py, "
        "src/many/f1.py, src/many/neu ü.py"
    ]


def test_gmt_ec_15_only_recent_plans_count(tmp_path: Path) -> None:
    """[GMT-EC-15] [Tier C - Integration] only recent plans count"""
    repo = _repo(tmp_path / "repo")
    _task(repo, "demo", ["src/app.py"])
    state = ".devtool/state/notes.md"
    _commit(repo, {f"{PLANS}/a-old.md": PLAN, state: PLAN}, days_ago=20)
    _commit(repo, {f"{PLANS}/b recent ü.md": PLAN}, days_ago=2)
    _write(repo, {f"{PLANS}/c-untracked.md": PLAN})

    def named(*plans: str) -> list[str]:
        # The state file is as old as the old plan: state files count as before.
        paths = [state, *(f"{PLANS}/{plan}" for plan in plans)]
        return [f"note: off-board overlap in {path}: src/app.py" for path in paths]

    recent = ["b recent ü.md", "c-untracked.md"]
    assert _clean_lines(repo, "demo") == named(*recent)

    # An old plan counts again when it is changed; an ignored plan is not tracked.
    _write(repo, {f"{PLANS}/a-old.md": PLAN + "\nStep two.\n"})
    _write(repo, {f"{PLANS}/d-ignored.md": PLAN})
    (repo / ".git" / "info" / "exclude").write_text(f"{PLANS}/d-ignored.md\n")
    assert _clean_lines(repo, "demo") == named("a-old.md", *recent, "d-ignored.md")

    # When git cannot answer, every plan counts.
    plain = tmp_path / "plain"
    for folder in (".devtool", "docs"):
        shutil.copytree(repo / folder, plain / folder)
    lines = _clean_lines(plain, "demo")
    assert lines[:5] == named("a-old.md", *recent, "d-ignored.md")
    assert [line.split(":")[1] for line in lines[5:]] == [
        " worktrees were not checked",
        " branches were not checked",
    ]


def test_gmt_st_06_the_order_of_the_queue_is_printed_also_when_files_conflict(
    tmp_path: Path,
) -> None:
    """[GMT-ST-06] [Tier C - Integration] the order of the queue is printed also when files conflict"""
    repo = _repo(tmp_path / "repo")
    _task(repo, "demo", ["src/app.py"])
    _task(repo, "epic_beta", ["src/app.py"], status="in-progress")
    hld = ".devtool/epic/epic_beta/epic_beta.md"
    _commit(
        repo,
        {hld: "# Beta\n\n- **Status**: In Progress\n\ndemo runs after epic_beta\n"},
    )
    _branch(repo, "feature/other", {"src/app.py": "A = 2\n"})
    order = (
        "note: sibling ordering (epic_beta [In Progress]): demo runs after epic_beta"
    )

    done = _check(repo, "demo")
    assert done.returncode == 1, done.stdout
    assert done.stderr.splitlines() == ["conflict with epic_beta: src/app.py"]
    assert done.stdout.splitlines() == [OTHER_BRANCH, order]

    # `--files` has no epic, so it has no order of the queue; the active task still counts,
    # and `demo` is a backlog epic like any other.
    done = _check(repo, "--files", "src/app.py")
    assert done.returncode == 1, done.stdout
    assert done.stderr.splitlines() == ["conflict with epic_beta: src/app.py"]
    assert done.stdout.splitlines() == [
        OTHER_BRANCH,
        "note: skipped backlog epics: demo",
    ]

    (repo / ".devtool" / "features" / "task_01_epic_beta.md").unlink()
    _write(
        repo,
        {
            ".devtool/epic/epic_beta/task_01_epic_beta.md": _card(
                "epic_beta", ["src/app.py"], "backlog"
            )
        },
    )
    assert _clean_lines(repo, "demo") == [
        OTHER_BRANCH,
        "note: skipped backlog epics: epic_beta",
        order,
    ]


def test_gmt_fr_06_a_question_that_git_cannot_answer_becomes_a_note(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[GMT-FR-06] [Tier C - Integration] a question that git cannot answer becomes a note"""
    dirty = "note: worktree .worktrees/dirty has uncommitted changes in src/app.py"
    changed = {"src/app.py": "A = 'not committed'\n"}

    # Without a base branch that git can name, the worktrees are still checked.
    trunk = _repo(tmp_path / "trunk", trunk="trunk")
    _task(trunk, "demo", ["src/app.py"])
    _branch(trunk, "feature/other", {"src/app.py": "A = 2\n"}, base="trunk")
    _worktree(trunk, ".worktrees/dirty", "feature/dirty", changed)
    lines = _clean_lines(trunk, "demo")
    assert lines[:1] == [dirty] and len(lines) == 2, lines
    assert lines[1].startswith("note: branches were not checked: Unable to resolve ")

    # The registry of the repository names the base, and also one that does not exist.
    registry = ".agents/quality/check_quality.json"
    _write(trunk, {registry: json.dumps({"base_ref": "trunk"})})
    assert _clean_lines(trunk, "demo") == [OTHER_BRANCH, dirty]
    _write(trunk, {registry: json.dumps({"base_ref": "gone"})})
    assert _clean_lines(trunk, "demo") == [
        dirty,
        "note: branches were not checked: fatal: malformed object name gone",
    ]

    # One branch and one worktree that git cannot compare do not stop the others.
    repo = _repo(tmp_path / "repo")
    _task(repo, "demo", ["src/app.py"])
    _branch(repo, "feature/broken", {"src/app.py": "A = 'broken'\n"})
    _branch(repo, "feature/other", {"src/app.py": "A = 2\n"})
    fail = "printf 'fatal: broken for this test\\nmore text\\n' >&2; exit 128"
    bin_dir = _git_that_fails(tmp_path / "bin", {"*feature/broken*": fail})
    assert _clean_lines(repo, "demo", first_on_path=bin_dir) == [
        OTHER_BRANCH,
        "note: feature/broken was not checked: fatal: broken for this test",
    ]
    _worktree(repo, ".worktrees/broken-wt", "feature/second", changed)
    _worktree(repo, ".worktrees/dirty", "feature/dirty", changed)
    bin_dir = _git_that_fails(tmp_path / "bin-wt", {"*broken-wt": fail})
    assert _clean_lines(repo, "demo", first_on_path=bin_dir) == [
        "note: branch feature/broken changes src/app.py",
        OTHER_BRANCH,
        dirty,
        "note: .worktrees/broken-wt was not checked: fatal: broken for this test",
    ]

    # The runner also starts copies of the skill without `scripts/` of the kit and without the quality
    # skill. A review copy is still known by its marker, and the branches are reported as not checked.
    copy = tmp_path / "copy" / SCRIPTS.relative_to(KIT)
    shutil.copytree(SCRIPTS, copy, ignore=shutil.ignore_patterns("__pycache__"))
    _worktree(
        repo, ".worktrees/demo-review-1", None, {**changed, REVIEW_MARKER: "{}\n"}
    )
    monkeypatch.delenv("PYTHONPATH", raising=False)
    assert _clean_lines(repo, "demo", script=copy / SCRIPT.name) == [
        "note: worktree .worktrees/broken-wt has uncommitted changes in src/app.py",
        dirty,
        "note: branches were not checked: No module named 'verify_polyglot_registry'",
    ]

    # A call that does not end is stopped after its limit of 30 seconds, here shortened.
    monkeypatch.syspath_prepend(str(SCRIPTS))
    status = importlib.import_module("sync_task_status")
    assert status._GIT_LIMIT_SECONDS == 30
    monkeypatch.setattr(status, "_GIT_LIMIT_SECONDS", 1)
    slow = _git_that_fails(tmp_path / "slow", {"*feature/broken*": "exec sleep 30"})
    monkeypatch.setenv("PATH", f"{slow}{os.pathsep}{os.environ['PATH']}")
    branches, _worktrees, notes = status.git_overlaps(repo, ["src/app.py"], "demo")
    assert list(branches) == ["feature/other"]
    assert notes == [
        "feature/broken was not checked: git cherry did not end within 1 seconds"
    ]
