"""Tier C tests of `sync_task_status.py render` and the readiness stop for cards of a person."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest
import vint_support

import dtrp_support as ds

EPIC = "demo"
EPIC_DIR = f".devtool/epic/{EPIC}"
FEATURES = ".devtool/features"
NO_RECORD = "but git has no record of it in the epic folder"
NOT_ASKED = "and git could not be asked"
READINESS_HINT = (
    "(give each card another epic label, move it into the epic, "
    "or delete it when it is the copy of a renamed task)"
)


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    for name in ("HOME", "REAL_HOME"):
        monkeypatch.setenv(name, str(home))
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))


def card(stem: str, label: str = EPIC) -> str:
    """One task card with the frontmatter that render and the planner read."""
    return (
        f'---\nid: "{stem}"\nstatus: "todo"\npriority: "high"\nassignee: null\n'
        f'epic: "{label}"\nlabels: ["{EPIC}"]\norder: "a01"\n---\n\n'
        f"# {stem}\n\nEpic: [{EPIC}]({EPIC}.md)\n\nBody of {stem}.\n"
    )


def epic_repo(tmp_path: Path, *, git: bool = True) -> Path:
    """`<tmp_path>/repo` holding the epic overview and two tasks; a git repository when `git`."""
    files = {
        f"{EPIC_DIR}/{EPIC}.md": f"# {EPIC}\n",
        f"{EPIC_DIR}/task_01_first.md": card("task_01_first"),
        f"{EPIC_DIR}/task_02_second.md": card("task_02_second"),
    }
    if git:
        return vint_support.make_repo(tmp_path, files)
    repo = tmp_path / "repo"
    repo.mkdir()
    vint_support.write_files(repo, files)
    return repo


def short_id(repo: Path, rev: str) -> str:
    """The `%h` of `rev`, as `git log --format=%h` prints it."""
    return vint_support.git(repo, "log", "-1", "--format=%h", rev)


def render(repo: Path) -> tuple[int, str, str]:
    done = vint_support.run_script("sync_task_status", "render", EPIC, cwd=repo)
    return done.returncode, done.stdout, done.stderr


def unchanged(repo: Path, relative: str, text: str) -> bool:
    """True when the file is still there with the text that the test wrote."""
    path = repo / relative
    return path.is_file() and path.read_text(encoding="utf-8") == text


def kept_line(path: str, reason: str = NO_RECORD) -> str:
    return f"Kept: {path} has the label of epic {EPIC}, {reason}"


def test_cer_hp_04_render_removes_the_copy_of_a_renamed_task_and_keeps_a_card_that_a_person_wrote(
    tmp_path: Path,
) -> None:
    """[CER-HP-04] [Tier C - Integration] render removes the copy of a renamed task and keeps a card that a person wrote"""
    repo = epic_repo(tmp_path)
    old = f"{EPIC_DIR}/task_02_old.md"
    vint_support.commit(
        repo,
        "[DEMO] Add the old task",
        {old: card("task_02_old"), f"{FEATURES}/task_02_old.md": card("task_02_old")},
    )
    vint_support.git(repo, "mv", old, f"{EPIC_DIR}/task_02_renamed.md")
    renamed = vint_support.commit(repo, "[DEMO] Rename the task", {})
    pattern_match = f"{EPIC_DIR}/task_w_notes.md"
    vint_support.commit(
        repo, "[DEMO] Add a notes task", {pattern_match: card("task_w_notes")}
    )
    vint_support.commit(repo, "[DEMO] Remove the notes task", {pattern_match: None})
    assert (
        vint_support.git(
            repo, "log", "-1", "--format=%h", "--", f"{EPIC_DIR}/task_[wip]_notes.md"
        )
        != ""
    ), "the fixture needs a name that git reads as a pattern of a file with history"
    kept = {
        f"{FEATURES}/task_03_draft.md": card("task_03_draft"),
        f"{FEATURES}/task_[wip]_notes.md": card("task_[wip]_notes"),
        f"{FEATURES}/task_90_by_hand.md": card("task_90_by_hand"),
        f"{FEATURES}/task_90_by_hand.vi.md": card("task_90_by_hand"),
    }
    vint_support.write_files(repo, kept)

    code, out, err = render(repo)

    assert code == 0, f"render exited {code}: {err}"
    assert not (repo / FEATURES / "task_02_old.md").exists(), "the copy stayed"
    for relative, text in kept.items():
        assert unchanged(repo, relative, text), f"{relative} was removed or changed"
    lines = out.splitlines()
    removed = (
        f"Removed stale copy: {FEATURES}/task_02_old.md "
        f"(its epic file was last changed in {short_id(repo, renamed)})"
    )
    expected = [
        removed,
        kept_line(f"{FEATURES}/task_03_draft.md"),
        kept_line(f"{FEATURES}/task_[wip]_notes.md"),
        kept_line(f"{FEATURES}/task_90_by_hand.md"),
    ]
    for line in expected:
        assert line in lines, f"no line {line!r} in {out!r}"
    assert "task_90_by_hand.vi.md" not in out, "a Vietnamese mirror was named"
    rendered = next(i for i, line in enumerate(lines) if line.startswith("Rendered "))
    assert all(lines.index(line) < rendered for line in expected), (
        f"the card lines come after the Rendered line: {out!r}"
    )


def test_cer_ec_02_render_finds_the_history_of_a_task_on_a_merged_side_branch_and_in_done(
    tmp_path: Path,
) -> None:
    """[CER-EC-02] [Tier C - Integration] render finds the history of a task on a merged side branch and in "done" """
    repo = epic_repo(tmp_path)
    side = f"{EPIC_DIR}/task_03_side.md"
    vint_support.git(repo, "checkout", "-q", "-b", "side")
    vint_support.commit(repo, "[DEMO] Add the side task", {side: card("task_03_side")})
    deleted = vint_support.commit(repo, "[DEMO] Remove the side task", {side: None})
    vint_support.git(repo, "checkout", "-q", "main")
    vint_support.commit(repo, "[DEMO] Work on main", {"notes.txt": "main\n"})
    vint_support.git(repo, "merge", "-q", "--no-ff", "-m", "[DEMO] Merge", "side")
    assert vint_support.git(repo, "log", "-1", "--format=%h", "--", side) == "", (
        "the fixture needs a file that the plain git log cannot see"
    )
    by_hand = f"{FEATURES}/done/task_91_done_by_hand.md"
    vint_support.write_files(
        repo,
        {
            f"{FEATURES}/task_03_side.md": card("task_03_side"),
            by_hand: card("task_91_done_by_hand"),
        },
    )

    code, out, err = render(repo)

    assert code == 0, f"render exited {code}: {err}"
    assert not (repo / FEATURES / "task_03_side.md").exists(), "the copy stayed"
    removed = (
        f"Removed stale copy: {FEATURES}/task_03_side.md "
        f"(its epic file was last changed in {short_id(repo, deleted)})"
    )
    assert removed in out.splitlines(), f"no line {removed!r} in {out!r}"
    assert unchanged(repo, by_hand, card("task_91_done_by_hand")), (
        "the card under done/ was removed or changed"
    )
    assert kept_line(by_hand) in out.splitlines(), f"the card is not named: {out!r}"


def test_cer_st_02_readiness_names_the_card_that_it_cannot_plan_and_passes_when_the_card_is_moved(
    tmp_path: Path,
) -> None:
    """[CER-ST-02] [Tier C - Integration] readiness names the card that it cannot plan, and passes when the card is moved"""
    tasks = ds.default_tasks()
    repo = ds.make_design_repo(
        tmp_path, tasks={stem: tasks[stem] for stem in ds.STEMS[:2]}
    )
    cards = {
        "task_90_by_hand.md": EPIC,
        "task_notes.md": f"[{EPIC}](../epic/{EPIC}/{EPIC}.md)",
    }
    prefix = "R1 FAIL task mirror count: "

    def mirror_count_lines() -> list[str]:
        out = ds.readiness(repo).stdout
        return [line for line in out.splitlines() if "task mirror count" in line]

    for name, label in cards.items():
        vint_support.write_files(repo, {f"{FEATURES}/{name}": card(name, label)})
    first = mirror_count_lines()
    for name in cards:
        vint_support.write_files(repo, {f"{FEATURES}/{name}": card(name, "other")})
    second = mirror_count_lines()
    many = [f"task_9{n}_extra.md" for n in range(1, 6)]
    for name in many:
        vint_support.write_files(repo, {f"{FEATURES}/{name}": card(name)})
    third = mirror_count_lines()

    names = "task_90_by_hand.md, task_notes.md"
    assert first == [
        f"{prefix}4 matched, 2 in the epic directory; without an epic file: "
        f"{names} {READINESS_HINT}"
    ], f"unexpected mirror count lines: {first}"
    assert second == [], f"readiness still stops after the labels changed: {second}"
    assert third == [
        f"{prefix}7 matched, 2 in the epic directory; without an epic file: "
        f"{', '.join(many[:3])} and 2 more {READINESS_HINT}"
    ], f"unexpected mirror count lines: {third}"


def test_cer_fr_01_render_deletes_nothing_when_git_cannot_answer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[CER-FR-01] [Tier C - Integration] render deletes nothing when git cannot answer"""
    real_git = shutil.which("git")
    assert real_git is not None, "git is not on PATH"

    def fake_git_dir(name: str, failing_argument: str) -> Path:
        """A folder with a `git` that exits 128 on `failing_argument` and is the real git otherwise."""
        folder = tmp_path / name
        folder.mkdir()
        fake = folder / "git"
        fake.write_text(
            f'#!/bin/sh\nfor arg in "$@"; do [ "$arg" = {failing_argument} ] && exit 128; done\n'
            f'exec "{real_git}" "$@"\n',
            encoding="utf-8",
        )
        fake.chmod(0o755)
        return folder

    fake_bin = fake_git_dir("fake_bin", "log")
    history_bin = fake_git_dir("history_bin", "--full-history")
    empty_bin = tmp_path / "empty_bin"
    empty_bin.mkdir()
    path = os.environ["PATH"]
    cases = {
        "no repository": (False, path),
        "failing git log": (True, f"{fake_bin}{os.pathsep}{path}"),
        "failing history query": (True, f"{history_bin}{os.pathsep}{path}"),
        "no git program": (True, str(empty_bin)),
    }
    module = vint_support.load_script_module("sync_task_status")
    extra = f"{FEATURES}/task_92_extra.md"
    extra_epic = f"{EPIC_DIR}/task_92_extra.md"
    for name, (with_git, case_path) in cases.items():
        case_dir = tmp_path / name.replace(" ", "_")
        case_dir.mkdir()
        repo = epic_repo(case_dir, git=with_git)
        if with_git:
            vint_support.commit(
                repo, "[DEMO] Add it", {extra_epic: card("task_92_extra")}
            )
            vint_support.commit(repo, "[DEMO] Remove it", {extra_epic: None})
        vint_support.write_files(repo, {extra: card("task_92_extra")})
        capsys.readouterr()
        with monkeypatch.context() as patch:
            patch.setenv("PATH", case_path)
            rendered = module.render_epic_tasks(repo, EPIC)
        out = capsys.readouterr().out.splitlines()

        assert unchanged(repo, extra, card("task_92_extra")), (
            f"{name}: the card changed or was removed"
        )
        assert kept_line(extra, NOT_ASKED) in out, (
            f"{name}: the card is not named: {out}"
        )
        assert [p.name for p in rendered] == [
            "task_01_first.md",
            "task_02_second.md",
        ], f"{name}: unexpected return value {rendered}"
