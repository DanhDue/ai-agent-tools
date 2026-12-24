"""Tier C integration tests for Task 05: the work of a slot is saved before a reset drops it.

Covers BDD Scenarios:
- DTF-HP-05: a forced reset saves commits, changes and new files, and one command brings them back
- DTF-EC-05: a slot without work saves nothing; ignored files and shared caches are left out
- DTF-ST-05: the next implementer brief of the task names the newest saved work
- DTF-AR-05: saved work stays on the machine and both halt messages name the way out
- DTF-FR-05: work that cannot be saved is not wiped
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
KIT_SCRIPTS_DIR = REPO_ROOT / "scripts"
POOL_SCRIPT = SCRIPTS_DIR / "manage_worker_pool.py"
RESUME_SCRIPT = KIT_SCRIPTS_DIR / "resume_context.py"

EPIC_DIR = "demo_epic"
EPIC_SLUG = "demo-epic"
TASK = "task_02_x"
SAVED_PREFIX = "refs/d3nexus/saved/"
SAVED_AUTHOR = "d3nexus@example.invalid"
AMBIENT_GIT_VARS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "AGY_PROFILE",
    "ANTIGRAVITY_PROFILE",
)


def _pool_module() -> Any:
    """Import the pool script inside the test so a missing symbol fails the test, not the collection."""
    for path in (SCRIPTS_DIR, KIT_SCRIPTS_DIR):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    import manage_worker_pool

    return manage_worker_pool


def _use_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    return home


def _child_env(home: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["HOME"] = str(home)
    env["REAL_HOME"] = str(home)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    for key in AMBIENT_GIT_VARS:
        env.pop(key, None)
    return env


def _git(cwd: Path, *args: str, home: Path) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=_child_env(home),
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    return res.stdout.rstrip("\n")


def _pool(
    main_wt: Path, home: Path, command: str, *args: str
) -> subprocess.CompletedProcess[str]:
    env = _child_env(home)
    env["WORKSPACE_ROOT"] = str(main_wt)
    return subprocess.run(
        [
            sys.executable,
            "-B",
            str(POOL_SCRIPT),
            command,
            "--epic-dir",
            EPIC_DIR,
            "--epic-slug",
            EPIC_SLUG,
            *args,
        ],
        cwd=main_wt,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


def _make_repo(base: Path, home: Path) -> tuple[Path, Path]:
    """Create a repo with an epic worktree `.worktrees/demo_epic` on `epic/demo-epic`."""
    repo = base / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main", home=home)
    _git(repo, "config", "user.name", "DTF Test User", home=home)
    _git(repo, "config", "user.email", "dtf@example.invalid", home=home)
    (repo / ".gitignore").write_text(
        ".worktrees/\n.devtool/.memory.lock\n.devtool/state/\n.devtool/logs/\nbuild/\n",
        encoding="utf-8",
    )
    for name in ("README.md", "b.txt", "c.txt", "d.txt"):
        (repo / name).write_text(f"{name} base\n", encoding="utf-8")
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Initial commit", home=home)
    main_wt = repo / ".worktrees" / EPIC_DIR
    main_wt.parent.mkdir(parents=True, exist_ok=True)
    _git(
        repo,
        "worktree",
        "add",
        "-q",
        str(main_wt),
        "-b",
        f"epic/{EPIC_SLUG}",
        "main",
        home=home,
    )
    return repo, main_wt


def _open_slot(base: Path, home: Path) -> tuple[Path, Path, Path]:
    """Return (repo, epic worktree, slot 1) with the slot `working` on `TASK` and clean."""
    repo, main_wt = _make_repo(base, home)
    assert _pool(main_wt, home, "init", "--pool-size", "1").returncode == 0
    started = _pool(main_wt, home, "sync", "--slot", "1", "--task", TASK)
    assert started.returncode == 0, started.stderr
    slot = _pool_module().get_slot_path(repo, EPIC_DIR, 1)
    return repo, main_wt, slot


def _saved_refs(repo: Path, home: Path) -> list[str]:
    out = _git(
        repo, "for-each-ref", "--format=%(refname)", "refs/d3nexus/saved/", home=home
    )
    return [line for line in out.splitlines() if line]


def _slot_entry(repo: Path) -> dict[str, Any]:
    path = repo / ".devtool" / "state" / f"{EPIC_SLUG}.heartbeat.json"
    return dict(json.loads(path.read_text(encoding="utf-8"))["slots"]["slot-1"])


def _plant_saved_ref(repo: Path, home: Path, task: str, stamp: str) -> str:
    tree = _git(repo, "rev-parse", "HEAD^{tree}", home=home)
    sha = _git(
        repo,
        "commit-tree",
        tree,
        "-p",
        "HEAD",
        "-m",
        f"Saved work of {task}",
        home=home,
    )
    ref = f"{SAVED_PREFIX}{EPIC_DIR}/{task}/{stamp}"
    _git(repo, "update-ref", ref, sha, home=home)
    return ref


def _emit_brief(
    repo: Path, home: Path, task: str, role: str
) -> subprocess.CompletedProcess[str]:
    env = _child_env(home)
    env["WORKSPACE_ROOT"] = str(repo)
    return subprocess.run(
        [
            sys.executable,
            "-B",
            str(RESUME_SCRIPT),
            "--emit-prompt",
            "brief",
            "--brief-role",
            role,
            "--epic",
            EPIC_SLUG,
            "--epic-dir",
            EPIC_DIR,
            "--task",
            task,
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


def test_dtf_hp_05_forced_reset_saves_everything_and_one_command_brings_it_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[DTF-HP-05] [Tier C - Integration] a forced reset saves commits, changes and new files, and one command brings them back"""
    home = _use_home(monkeypatch, tmp_path)
    repo, main_wt, slot = _open_slot(tmp_path, home)
    epic_tip = _git(repo, "rev-parse", f"epic/{EPIC_SLUG}", home=home)

    (slot / "a.txt").write_text("alpha\n", encoding="utf-8")
    _git(slot, "add", "a.txt", home=home)
    _git(slot, "commit", "-q", "-m", "Add a", home=home)
    (slot / "b.txt").write_text("bravo staged\n", encoding="utf-8")
    _git(slot, "add", "b.txt", home=home)
    (slot / "c.txt").write_text("charlie unstaged\n", encoding="utf-8")
    (slot / "d.txt").unlink()
    (slot / "e.txt").write_text("echo new\n", encoding="utf-8")
    assert (
        _pool(main_wt, home, "sync", "--slot", "1", "--status", "failed").returncode
        == 0
    )

    done = _pool(
        main_wt, home, "sync", "--slot", "1", "--status", "idle", "--force-reset"
    )

    out = done.stdout + done.stderr
    assert done.returncode == 0, out
    prefix = f"{SAVED_PREFIX}{EPIC_DIR}/{TASK}/"
    assert f"saved: {prefix}" in out
    assert f"git merge --squash {prefix}" in out
    refs = _saved_refs(repo, home)
    assert len(refs) == 1
    ref = refs[0]
    assert re.fullmatch(re.escape(prefix) + r"\d{8}T\d{12}Z", ref)
    assert f"saved: {ref}" in out
    assert f"git merge --squash {ref}" in out
    assert _git(slot, "status", "--porcelain", home=home) == ""
    assert _git(slot, "rev-parse", "HEAD", home=home) == epic_tip

    _git(slot, "merge", "--squash", ref, home=home)

    changes = _git(slot, "status", "--porcelain", home=home).splitlines()
    assert sorted(changes) == [
        "A  a.txt",
        "A  e.txt",
        "D  d.txt",
        "M  b.txt",
        "M  c.txt",
    ]
    assert (slot / "a.txt").read_text(encoding="utf-8") == "alpha\n"
    assert (slot / "b.txt").read_text(encoding="utf-8") == "bravo staged\n"
    assert (slot / "c.txt").read_text(encoding="utf-8") == "charlie unstaged\n"
    assert (slot / "e.txt").read_text(encoding="utf-8") == "echo new\n"
    assert not (slot / "d.txt").exists()


def test_dtf_ec_05_clean_slot_saves_nothing_and_ignored_files_and_caches_are_left_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[DTF-EC-05] [Tier C - Integration] a slot without work saves nothing, and ignored files and shared caches are left out"""
    home = _use_home(monkeypatch, tmp_path)

    clean_repo, clean_wt, clean_slot = _open_slot(tmp_path / "clean", home)
    clean = _pool(
        clean_wt, home, "sync", "--slot", "1", "--status", "idle", "--force-reset"
    )
    assert clean.returncode == 0, clean.stderr
    assert _saved_refs(clean_repo, home) == []
    assert "saved:" not in clean.stdout + clean.stderr
    assert clean_slot.is_dir()

    repo, main_wt, slot = _open_slot(tmp_path / "dirty", home)
    (slot / "e.txt").write_text("echo new\n", encoding="utf-8")
    (slot / "build").mkdir()
    (slot / "build" / "out.bin").write_bytes(b"\x00\x01")
    (main_wt / "node_modules").mkdir()
    (main_wt / "node_modules" / "dep.js").write_text(
        "module.exports = 1\n", encoding="utf-8"
    )
    (slot / "node_modules").symlink_to(
        main_wt / "node_modules", target_is_directory=True
    )

    dirty = _pool(
        main_wt, home, "sync", "--slot", "1", "--status", "idle", "--force-reset"
    )

    out = dirty.stdout + dirty.stderr
    assert dirty.returncode == 0, out
    refs = _saved_refs(repo, home)
    assert len(refs) == 1
    saved_files = _git(
        repo, "ls-tree", "-r", "--name-only", refs[0], home=home
    ).splitlines()
    assert "e.txt" in saved_files
    assert not any(name.startswith("build/") for name in saved_files)
    assert not any(name.startswith("node_modules") for name in saved_files)
    assert "files that git ignores were not saved" in out


def test_dtf_st_05_next_brief_names_the_newest_saved_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[DTF-ST-05] [Tier C - Integration] the next brief of the task names the newest saved work"""
    home = _use_home(monkeypatch, tmp_path)
    repo, _ = _make_repo(tmp_path, home)
    older = _plant_saved_ref(repo, home, "task_02_x", "20261224T100000000000Z")
    newer = _plant_saved_ref(repo, home, "task_02_x", "20261224T110000000000Z")
    other = _plant_saved_ref(repo, home, "task_03_y", "20261224T120000000000Z")

    for task in ("task_02_x", "task_02"):
        brief = _emit_brief(repo, home, task, "task-implementer")
        assert brief.returncode == 0, brief.stderr
        assert "SAVED WORK OF AN EARLIER ATTEMPT" in brief.stdout
        assert newer in brief.stdout
        assert "do not assume that it works" in brief.stdout
        assert older not in brief.stdout
        assert other not in brief.stdout

    unrelated = _emit_brief(repo, home, "task_04_z", "task-implementer")
    assert unrelated.returncode == 0, unrelated.stderr
    assert SAVED_PREFIX not in unrelated.stdout

    reviewer = _emit_brief(repo, home, "task_02_x", "task-reviewer")
    assert reviewer.returncode == 0, reviewer.stderr
    assert SAVED_PREFIX not in reviewer.stdout


def test_dtf_ar_05_saved_work_stays_local_and_both_halt_messages_name_the_way_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[DTF-AR-05] [Tier C - Integration] saved work stays on the machine and both halt messages name the way out"""
    home = _use_home(monkeypatch, tmp_path)
    pool = _pool_module()
    import _slot_snapshot

    repo, main_wt, slot = _open_slot(tmp_path, home)
    bare = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", str(bare), home=home)
    _git(repo, "remote", "add", "origin", str(bare), home=home)
    (slot / "e.txt").write_text("echo new\n", encoding="utf-8")
    assert (
        _pool(main_wt, home, "sync", "--slot", "1", "--status", "failed").returncode
        == 0
    )
    saved = _slot_snapshot.save_work(slot, epic=EPIC_DIR, task=TASK)
    assert saved in _saved_refs(repo, home)

    _git(repo, "push", "-q", "origin", "main", home=home)

    assert _git(bare, "for-each-ref", "refs/heads/main", home=home) != ""
    assert _git(bare, "for-each-ref", "refs/d3nexus/", home=home) == ""
    assert _git(repo, "log", "-1", "--format=%ae", saved, home=home) == SAVED_AUTHOR
    assert _git(repo, "log", "-1", "--format=%ce", saved, home=home) == SAVED_AUTHOR

    with pytest.raises(pool.PoolError) as init_refused:
        pool.init_slots(repo, EPIC_DIR, EPIC_SLUG, pool_size=1)
    with pytest.raises(pool.PoolError) as sync_refused:
        pool.sync_slot(repo, EPIC_DIR, EPIC_SLUG, 1, task_id=TASK, status="working")
    for refused in (init_refused, sync_refused):
        assert refused.value.code == "SLOT_PRESERVED_FAILED"
        assert "--force-reset" in str(refused.value)
        assert "saves the work first under refs/d3nexus/saved/" in str(refused.value)
    assert (slot / "e.txt").read_text(encoding="utf-8") == "echo new\n"


def test_dtf_fr_05_work_that_cannot_be_saved_is_not_wiped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """[DTF-FR-05] [Tier C - Integration] work that cannot be saved is not wiped"""
    home = _use_home(monkeypatch, tmp_path)
    pool = _pool_module()
    import _slot_snapshot

    repo, main_wt, slot = _open_slot(tmp_path, home)
    (slot / "e.txt").write_text("echo new\n", encoding="utf-8")
    before = _slot_entry(repo)

    def refuse_to_save(*_args: object, **_kwargs: object) -> str:
        raise RuntimeError("disk full")

    monkeypatch.setattr(_slot_snapshot, "save_work", refuse_to_save)
    monkeypatch.setenv("WORKSPACE_ROOT", str(main_wt))
    monkeypatch.chdir(main_wt)
    capsys.readouterr()

    code = pool.main(
        [
            "sync",
            "--epic-dir",
            EPIC_DIR,
            "--epic-slug",
            EPIC_SLUG,
            "--slot",
            "1",
            "--status",
            "idle",
            "--force-reset",
        ]
    )

    err = capsys.readouterr().err
    assert code == 1
    assert "SLOT_SAVE_FAILED" in err
    assert "disk full" in err
    assert (slot / "e.txt").read_text(encoding="utf-8") == "echo new\n"
    assert _slot_entry(repo) == before
    assert _saved_refs(repo, home) == []
