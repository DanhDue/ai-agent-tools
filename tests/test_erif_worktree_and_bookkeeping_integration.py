"""Integration tests for detached review worktrees and monotonic GATE_LEDGER bookkeeping (ERIF Task 01)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import fnmatch
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
PROOF_WORKSPACE_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "dev-implementation"
    / "resources"
    / "scripts"
    / "proof_workspace.py"
)
BOOKKEEPING_SCRIPT = REPO_ROOT / "scripts" / "_bookkeeping_paths.py"
VERIFY_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "quality_check"
    / "resources"
    / "scripts"
    / "verify_polyglot_registry.py"
)

_AMBIENT_GIT_VARS: tuple[str, ...] = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
_AMBIENT_STATE_EXCLUSIONS: tuple[str, ...] = (
    "quality_active.json",
    ".quality_active.lock",
    "*.lock",
    "*.tmp",
)

_LEDGER_HEADER = (
    "# Gate Ledger\n\n"
    "| Timestamp | Epic | Gate | SHA | Actor | Verdict |\n"
    "|---|---|---|---|---|---|\n"
)
_GATE_1_ROW = "| 2026-12-17T10:00:00Z | demo_epic | 1 | 1111111 | user | Approved |\n"
_GATE_2_ROW = "| 2026-12-17T11:30:00Z | demo_epic | 2 | 2222222 | user | Approved |\n"
_GATE_3_ROW = "| 2026-12-17T12:00:00Z | demo_epic | 3 | 3333333 | user | Approved |\n"


def _load_module(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    if str(path.parent) not in sys.path:
        sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


pw: Any = _load_module("proof_workspace", PROOF_WORKSPACE_SCRIPT)
bk: Any = _load_module("_bookkeeping_paths", BOOKKEEPING_SCRIPT)
vpr: Any = _load_module("verify_polyglot_registry", VERIFY_SCRIPT)


@dataclass(frozen=True)
class HermeticRepo:
    """Isolated git repository rooted strictly inside tmp_path."""

    repo: Path
    sim_real_home: Path
    git_env: dict[str, str]


def _build_hermetic_env(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    sim_real_home = tmp_path / "simulated_real_home"
    lease_file = sim_real_home / ".d3nexus" / "agy_profile_leases.json"
    lease_file.parent.mkdir(parents=True, exist_ok=True)
    lease_file.write_text('{"leases": []}\n', encoding="utf-8")
    base_env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    git_env = {
        **base_env,
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "HOME": str(sim_real_home),
        "REAL_HOME": str(sim_real_home),
        "GIT_AUTHOR_NAME": "ERIF Test",
        "GIT_AUTHOR_EMAIL": "erif@example.com",
        "GIT_COMMITTER_NAME": "ERIF Test",
        "GIT_COMMITTER_EMAIL": "erif@example.com",
    }
    return sim_real_home, git_env


def _git(cwd: Path, env: Mapping[str, str], *args: str) -> str:
    done = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=dict(env),
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def _write_files(root: Path, files: Mapping[str, str]) -> None:
    for rel_path, content in files.items():
        target = root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def _snapshot_tree(
    root: Path, *, exclude_patterns: tuple[str, ...] = ()
) -> dict[str, bytes] | None:
    if not root.exists():
        return None
    snapshot: dict[str, bytes] = {}
    for item in sorted(root.rglob("*")):
        if exclude_patterns and any(
            fnmatch.fnmatch(item.name, pattern) for pattern in exclude_patterns
        ):
            continue
        if item.is_file() and not item.is_symlink():
            snapshot[item.relative_to(root).as_posix()] = item.read_bytes()
    return snapshot


def _init_repo(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    files: Mapping[str, str],
) -> HermeticRepo:
    sim_real_home, git_env = _build_hermetic_env(tmp_path)
    repo = tmp_path / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, git_env, "init", "-q", "-b", "main")
    _write_files(repo, files)
    _git(repo, git_env, "add", "-A")
    _git(repo, git_env, "commit", "-q", "-m", "Initial commit")
    for var in _AMBIENT_GIT_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("HOME", str(sim_real_home))
    monkeypatch.setenv("REAL_HOME", str(sim_real_home))
    return HermeticRepo(repo=repo, sim_real_home=sim_real_home, git_env=git_env)


def _worktree_paths(repo: Path, env: Mapping[str, str]) -> list[str]:
    listing = _git(repo, env, "worktree", "list", "--porcelain")
    return [
        line.removeprefix("worktree ")
        for line in listing.splitlines()
        if line.startswith("worktree ")
    ]


def test_erif_hp_01_review_worktree_lifecycle_reset_and_live_store_sentinel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[ERIF-HP-01] [Tier C - Integration] review_worktree creates a PID-salted detached worktree and reset_detached_worktree clears staged, committed, and untracked dirtiness without escaping tmp_path."""
    fixture = _init_repo(
        tmp_path,
        monkeypatch,
        {
            ".gitignore": ".worktrees/\n.venv\n",
            ".agents/quality/check_quality.json": (
                '{"pool_mounts": [{"path": ".venv", "mode": "symlink"}]}\n'
            ),
            "src/app.py": "VALUE = 1\n",
        },
    )
    venv_marker = fixture.repo / ".venv" / "bin" / "python"
    venv_marker.parent.mkdir(parents=True, exist_ok=True)
    venv_marker.write_text("#!/bin/sh\n", encoding="utf-8")
    head_sha = _git(fixture.repo, fixture.git_env, "rev-parse", "HEAD")

    live_state_dir = REPO_ROOT / ".devtool" / "state"
    live_state_before = _snapshot_tree(
        live_state_dir, exclude_patterns=_AMBIENT_STATE_EXCLUSIONS
    )
    real_home_before = _snapshot_tree(fixture.sim_real_home)
    expected_name = f"demo-epic-review-{os.getpid()}"
    worktrees_before = _worktree_paths(fixture.repo, fixture.git_env)

    with pw.review_worktree(
        fixture.repo, "demo/epic", sha=head_sha, seed_caches=True
    ) as ws:
        assert ws.path.name == expected_name
        assert ws.path.parent == fixture.repo / ".worktrees"
        assert ws.head_sha == head_sha
        assert ws.cache_seed == "seeded"
        assert ".venv" in ws.cache_mounts
        assert (ws.path / ".venv").is_symlink()
        assert (ws.path / ".venv").resolve() == (fixture.repo / ".venv").resolve()
        assert _git(ws.path, fixture.git_env, "branch", "--show-current") == ""

        # Create a rogue commit advancing HEAD inside ws.path.
        (ws.path / "src" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
        _git(ws.path, fixture.git_env, "add", "src/app.py")
        _git(ws.path, fixture.git_env, "commit", "-q", "-m", "Rogue commit")
        assert _git(ws.path, fixture.git_env, "rev-parse", "HEAD") != head_sha

        # Create a staged index edit and a rogue untracked file in :memory:/.
        (ws.path / "src" / "app.py").write_text("VALUE = 3\n", encoding="utf-8")
        _git(ws.path, fixture.git_env, "add", "src/app.py")
        rogue_file = ws.path / ":memory:" / "scratch.txt"
        rogue_file.parent.mkdir(parents=True, exist_ok=True)
        rogue_file.write_text("rogue sqlite artifact\n", encoding="utf-8")

        pw.reset_detached_worktree(ws.path, head_sha, ws.cache_mounts)

        assert _git(ws.path, fixture.git_env, "rev-parse", "HEAD") == head_sha
        assert _git(ws.path, fixture.git_env, "status", "--porcelain", "-uall") == ""
        assert (ws.path / "src" / "app.py").read_text(encoding="utf-8") == "VALUE = 1\n"
        assert not rogue_file.parent.exists()
        assert (ws.path / ".venv").is_symlink()
        assert (ws.path / ".venv").resolve() == (fixture.repo / ".venv").resolve()
        ws_path = ws.path

    assert not ws_path.exists()
    assert _worktree_paths(fixture.repo, fixture.git_env) == worktrees_before
    assert _git(fixture.repo, fixture.git_env, "status", "--porcelain", "-uall") == ""
    assert venv_marker.read_text(encoding="utf-8") == "#!/bin/sh\n"
    assert (
        _snapshot_tree(live_state_dir, exclude_patterns=_AMBIENT_STATE_EXCLUSIONS)
        == live_state_before
    )
    assert _snapshot_tree(fixture.sim_real_home) == real_home_before


@pytest.mark.parametrize(
    ("raw_name", "expected_prefix"),
    [
        ("///", "review-review-"),
        ("epic..v1/sub", "epic..v1-sub-review-"),
    ],
    ids=["fallback-default-name", "sanitized-slash-name"],
)
def test_erif_hp_01_review_worktree_cold_linked_stale_and_exception_cleanup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    raw_name: str,
    expected_prefix: str,
) -> None:
    """[ERIF-HP-01] [Tier C - Integration] review_worktree sanitizes names, defaults to cold caches and HEAD from linked worktrees, refuses a folder without a marker, replaces the copy of a dead review whose process number is used again, and cleans up on exception."""
    fixture = _init_repo(
        tmp_path,
        monkeypatch,
        {".gitignore": ".worktrees/\n", "src/app.py": "VALUE = 1\n"},
    )
    linked = fixture.repo / ".worktrees" / "slot-linked"
    _git(
        fixture.repo,
        fixture.git_env,
        "worktree",
        "add",
        "-q",
        "-b",
        "epic/linked",
        str(linked),
        "main",
    )
    (linked / "src" / "app.py").write_text("VALUE = 9\n", encoding="utf-8")
    _git(linked, fixture.git_env, "add", "src/app.py")
    _git(linked, fixture.git_env, "commit", "-q", "-m", "Linked change")
    linked_head = _git(linked, fixture.git_env, "rev-parse", "HEAD")

    expected_path = fixture.repo / ".worktrees" / f"{expected_prefix}{os.getpid()}"
    expected_path.mkdir(parents=True, exist_ok=True)
    (expected_path / "stale.txt").write_text("leftover\n", encoding="utf-8")

    # A folder without a marker is not a review copy: the review stops and leaves it alone.
    with (
        pytest.raises(pw.ProofBlocked, match="exists and is not a review copy"),
        pw.review_worktree(linked, raw_name),
    ):
        raise AssertionError("the review must not start")
    assert (expected_path / "stale.txt").read_text(encoding="utf-8") == "leftover\n"

    # The copy of a dead review whose process number is used again by this process is replaced.
    (expected_path / pw.REVIEW_WORKTREE_MARKER).write_text(
        json.dumps(
            {
                "kind": "review_worktree",
                "owner_pid": os.getpid(),
                "owner_started": "Thu Jan  1 00:00:00 1970",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    with (
        pytest.raises(RuntimeError, match="boom"),
        pw.review_worktree(linked, raw_name) as ws,
    ):
        assert ws.path == expected_path
        assert ws.head_sha == linked_head
        assert ws.cache_seed == "cold"
        assert ws.cache_mounts == ()
        assert not (ws.path / "stale.txt").exists()
        raise RuntimeError("boom")

    assert not expected_path.exists()
    assert capsys.readouterr().err == ""


def test_erif_hp_01_reset_detached_worktree_preserves_unignored_cache_mount_and_guards_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[ERIF-HP-01] [Tier C - Integration] reset_detached_worktree preserves unignored cache mounts via -e and fails closed when HEAD or status checks fail."""
    fixture = _init_repo(
        tmp_path,
        monkeypatch,
        {
            ".gitignore": ".worktrees/\n",
            ".agents/quality/check_quality.json": (
                '{"pool_mounts": [{"path": ".venv", "mode": "symlink"}]}\n'
            ),
            "src/app.py": "VALUE = 1\n",
        },
    )
    venv_dir = fixture.repo / ".venv"
    (venv_dir / "pyvenv.cfg").parent.mkdir(parents=True, exist_ok=True)
    (venv_dir / "pyvenv.cfg").write_text("home = /usr/bin\n", encoding="utf-8")
    head_sha = _git(fixture.repo, fixture.git_env, "rev-parse", "HEAD")

    with pw.review_worktree(
        fixture.repo, "unignored_cache", sha=head_sha, seed_caches=True
    ) as ws:
        assert ".venv" in ws.cache_mounts
        (ws.path / "rogue.txt").write_text("delete me\n", encoding="utf-8")
        (ws.path / ".venv_extra").write_text("also delete me\n", encoding="utf-8")

        pw.reset_detached_worktree(ws.path, head_sha, ws.cache_mounts)

        assert (ws.path / ".venv").is_symlink()
        assert not (ws.path / "rogue.txt").exists()
        assert not (ws.path / ".venv_extra").exists()

        # Verify defensive fail-closed guards on HEAD mismatch and residual dirty entries.
        real_git = pw._git

        def fake_git_head_mismatch(cwd: Path, *args: str, check: bool = True) -> str:
            if args == ("rev-parse", "HEAD"):
                return "0" * 40
            return str(real_git(cwd, *args, check=check))

        monkeypatch.setattr(pw, "_git", fake_git_head_mismatch)
        with pytest.raises(RuntimeError, match="HEAD"):
            pw.reset_detached_worktree(ws.path, head_sha, ws.cache_mounts)

        def fake_git_dirty_status(cwd: Path, *args: str, check: bool = True) -> str:
            if args == ("status", "--porcelain", "-uall"):
                return "?? .venv\n?? .venv_extra\n M src/app.py"
            return str(real_git(cwd, *args, check=check))

        monkeypatch.setattr(pw, "_git", fake_git_dirty_status)
        with pytest.raises(RuntimeError, match="dirty"):
            pw.reset_detached_worktree(ws.path, head_sha, ws.cache_mounts)

        monkeypatch.setattr(pw, "_git", real_git)


@pytest.mark.parametrize(
    "mode",
    [
        "unstaged-append",
        "partially-staged-plus-worktree-append",
        "fully-staged-append",
        "new-untracked-ledger",
        "no-trailing-newline-base",
    ],
)
def test_erif_hp_02_monotonic_append_only_gate_ledger_passes_clean_tree_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    """[ERIF-HP-02] [Tier C - Integration] Monotonic append-only .devtool/GATE_LEDGER.md table rows pass both _bookkeeping_paths and verify_polyglot_registry clean-tree checks."""
    initial_files: dict[str, str] = {"src/app.py": "VALUE = 1\n"}
    if mode == "no-trailing-newline-base":
        initial_files[bk.GATE_LEDGER_REL_PATH] = (_LEDGER_HEADER + _GATE_1_ROW).rstrip(
            "\n"
        )
    elif mode != "new-untracked-ledger":
        initial_files[bk.GATE_LEDGER_REL_PATH] = _LEDGER_HEADER + _GATE_1_ROW

    fixture = _init_repo(tmp_path, monkeypatch, initial_files)
    ledger = fixture.repo / bk.GATE_LEDGER_REL_PATH
    ledger.parent.mkdir(parents=True, exist_ok=True)

    if mode == "unstaged-append":
        ledger.write_text(_LEDGER_HEADER + _GATE_1_ROW + _GATE_2_ROW, encoding="utf-8")
    elif mode == "partially-staged-plus-worktree-append":
        ledger.write_text(_LEDGER_HEADER + _GATE_1_ROW + _GATE_2_ROW, encoding="utf-8")
        _git(fixture.repo, fixture.git_env, "add", bk.GATE_LEDGER_REL_PATH)
        ledger.write_text(
            _LEDGER_HEADER + _GATE_1_ROW + _GATE_2_ROW + _GATE_3_ROW,
            encoding="utf-8",
        )
    elif mode == "fully-staged-append":
        ledger.write_text(_LEDGER_HEADER + _GATE_1_ROW + _GATE_2_ROW, encoding="utf-8")
        _git(fixture.repo, fixture.git_env, "add", bk.GATE_LEDGER_REL_PATH)
    elif mode == "new-untracked-ledger":
        ledger.write_text(_LEDGER_HEADER + _GATE_1_ROW, encoding="utf-8")
    elif mode == "no-trailing-newline-base":
        ledger.write_text(_LEDGER_HEADER + _GATE_1_ROW + _GATE_2_ROW, encoding="utf-8")

    # Ambient git env vars must be stripped by is_append_only_gate_ledger_change.
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "nonexistent.git"))
    assert bk.is_append_only_gate_ledger_change(fixture.repo) is True
    monkeypatch.delenv("GIT_DIR", raising=False)

    is_clean, dirty = vpr._check_clean_working_tree(fixture.repo)
    assert is_clean is True
    assert dirty == []

    # A separate dirty source file must still block while GATE_LEDGER stays exempt.
    (fixture.repo / "src" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    is_clean_mixed, dirty_mixed = vpr._check_clean_working_tree(fixture.repo)
    assert is_clean_mixed is False
    assert dirty_mixed == ["src/app.py"]


@pytest.mark.parametrize(
    "case",
    [
        "staged-edit-then-worktree-append",
        "staged-row-delete-then-worktree-append",
        "staged-rm-cached-then-recreate-with-append",
        "staged-append-then-worktree-revert",
        "worktree-prose-append",
        "worktree-separator-row-append",
        "worktree-blank-line-only-append",
        "worktree-deleted-from-disk",
        "worktree-invalid-utf8",
        "new-ledger-prose-only",
        "new-ledger-heading-only",
        "new-ledger-separator-only",
        "unchanged-committed-ledger",
    ],
)
def test_erif_ec_01_staged_mutation_or_deletion_of_gate_ledger_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    """[ERIF-EC-01] [Tier C - Integration] Partially staged GATE_LEDGER.md mutation or staged deletion in git index is rejected even when working tree appends valid rows."""
    is_new_case = case.startswith("new-ledger-")
    initial_files: dict[str, str] = {"src/app.py": "VALUE = 1\n"}
    if not is_new_case:
        initial_files[bk.GATE_LEDGER_REL_PATH] = _LEDGER_HEADER + _GATE_1_ROW

    fixture = _init_repo(tmp_path, monkeypatch, initial_files)
    ledger = fixture.repo / bk.GATE_LEDGER_REL_PATH
    ledger.parent.mkdir(parents=True, exist_ok=True)
    expect_dirty_in_vpr = case != "unchanged-committed-ledger"

    if case == "staged-edit-then-worktree-append":
        mutated = _GATE_1_ROW.replace("Approved", "TAMPERED")
        ledger.write_text(_LEDGER_HEADER + mutated, encoding="utf-8")
        _git(fixture.repo, fixture.git_env, "add", bk.GATE_LEDGER_REL_PATH)
        ledger.write_text(_LEDGER_HEADER + mutated + _GATE_2_ROW, encoding="utf-8")
    elif case == "staged-row-delete-then-worktree-append":
        ledger.write_text(_LEDGER_HEADER, encoding="utf-8")
        _git(fixture.repo, fixture.git_env, "add", bk.GATE_LEDGER_REL_PATH)
        ledger.write_text(_LEDGER_HEADER + _GATE_2_ROW, encoding="utf-8")
    elif case == "staged-rm-cached-then-recreate-with-append":
        _git(fixture.repo, fixture.git_env, "rm", "--cached", bk.GATE_LEDGER_REL_PATH)
        ledger.write_text(_LEDGER_HEADER + _GATE_1_ROW + _GATE_2_ROW, encoding="utf-8")
    elif case == "staged-append-then-worktree-revert":
        ledger.write_text(_LEDGER_HEADER + _GATE_1_ROW + _GATE_2_ROW, encoding="utf-8")
        _git(fixture.repo, fixture.git_env, "add", bk.GATE_LEDGER_REL_PATH)
        ledger.write_text(_LEDGER_HEADER + _GATE_1_ROW, encoding="utf-8")
    elif case == "worktree-prose-append":
        ledger.write_text(
            _LEDGER_HEADER + _GATE_1_ROW + "Arbitrary prose line\n", encoding="utf-8"
        )
    elif case == "worktree-separator-row-append":
        ledger.write_text(
            _LEDGER_HEADER + _GATE_1_ROW + "|---|---|---|---|---|---|\n",
            encoding="utf-8",
        )
    elif case == "worktree-blank-line-only-append":
        ledger.write_text(_LEDGER_HEADER + _GATE_1_ROW + "\n\n", encoding="utf-8")
    elif case == "worktree-deleted-from-disk":
        ledger.unlink()
    elif case == "worktree-invalid-utf8":
        ledger.write_bytes(b"\xff\xfe\x00invalid-utf8")
    elif case == "new-ledger-prose-only":
        ledger.write_text("# Gate Ledger\n\nJust prose here.\n", encoding="utf-8")
    elif case == "new-ledger-heading-only":
        ledger.write_text("# Gate Ledger\n", encoding="utf-8")
    elif case == "new-ledger-separator-only":
        ledger.write_text("|---|---|---|\n", encoding="utf-8")

    assert bk.is_append_only_gate_ledger_change(fixture.repo) is False

    is_clean, dirty = vpr._check_clean_working_tree(fixture.repo)
    if expect_dirty_in_vpr:
        assert is_clean is False
        assert bk.GATE_LEDGER_REL_PATH in dirty
    else:
        assert is_clean is True
        assert dirty == []


def test_erif_ec_01_unmerged_conflict_on_gate_ledger_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[ERIF-EC-01] [Tier C - Integration] Unmerged git conflict entries on .devtool/GATE_LEDGER.md fail closed."""
    fixture = _init_repo(
        tmp_path,
        monkeypatch,
        {bk.GATE_LEDGER_REL_PATH: _LEDGER_HEADER + _GATE_1_ROW},
    )
    ledger = fixture.repo / bk.GATE_LEDGER_REL_PATH
    _git(fixture.repo, fixture.git_env, "checkout", "-q", "-b", "branch-a")
    ledger.write_text(_LEDGER_HEADER + _GATE_1_ROW + _GATE_2_ROW, encoding="utf-8")
    _git(fixture.repo, fixture.git_env, "add", bk.GATE_LEDGER_REL_PATH)
    _git(fixture.repo, fixture.git_env, "commit", "-q", "-m", "Append gate 2 on A")

    _git(fixture.repo, fixture.git_env, "checkout", "-q", "main")
    ledger.write_text(_LEDGER_HEADER + _GATE_1_ROW + _GATE_3_ROW, encoding="utf-8")
    _git(fixture.repo, fixture.git_env, "add", bk.GATE_LEDGER_REL_PATH)
    _git(fixture.repo, fixture.git_env, "commit", "-q", "-m", "Append gate 3 on main")

    merge_proc = subprocess.run(
        ["git", "merge", "branch-a"],
        cwd=fixture.repo,
        env=fixture.git_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert merge_proc.returncode != 0

    assert bk.is_append_only_gate_ledger_change(fixture.repo) is False
    is_clean, dirty = vpr._check_clean_working_tree(fixture.repo)
    assert is_clean is False
    assert bk.GATE_LEDGER_REL_PATH in dirty


@pytest.mark.parametrize(
    ("budget_status", "expect_blocked"),
    [
        ("BLOCK", True),
        ("WARN", False),
    ],
    ids=["disk-block-fails-closed", "disk-warn-proceeds"],
)
def test_erif_fr_01_review_worktree_fails_closed_on_disk_budget_block(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    budget_status: str,
    expect_blocked: bool,
) -> None:
    """[ERIF-FR-01] [Tier C - Integration] review_worktree fails closed with ProofBlocked on disk budget breach without leaving partial worktree directories."""
    fixture = _init_repo(
        tmp_path,
        monkeypatch,
        {".gitignore": ".worktrees/\n", "src/app.py": "VALUE = 1\n"},
    )
    worktrees_before = _worktree_paths(fixture.repo, fixture.git_env)
    fake_storage = SimpleNamespace(
        check_disk_budget=lambda _primary: SimpleNamespace(status=budget_status)
    )
    monkeypatch.setattr(pw, "_load_worktree_storage", lambda: fake_storage)

    if expect_blocked:
        with (
            pytest.raises(pw.ProofBlocked) as blocked,
            pw.review_worktree(fixture.repo, "low_disk_epic"),
        ):
            raise AssertionError("review_worktree entered despite BLOCK disk budget")
        assert blocked.value.reason == "disk budget"
        assert str(blocked.value) == "disk budget"
        assert _worktree_paths(fixture.repo, fixture.git_env) == worktrees_before
        worktrees_dir = fixture.repo / ".worktrees"
        matching = (
            list(worktrees_dir.glob("low_disk_epic-review-*"))
            if worktrees_dir.exists()
            else []
        )
        assert matching == []
    else:
        with pw.review_worktree(fixture.repo, "low_disk_epic") as ws:
            assert ws.path.is_dir()
            assert ws.path.name == f"low_disk_epic-review-{os.getpid()}"
        assert not (
            fixture.repo / ".worktrees" / f"low_disk_epic-review-{os.getpid()}"
        ).exists()


def test_reset_detached_worktree_detaches_before_reset_preserving_branch_ref(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """reset_detached_worktree detaches HEAD first so resetting never rewrites a branch ref checked out by a rogue reviewer."""
    fixture = _init_repo(
        tmp_path,
        monkeypatch,
        {".gitignore": ".worktrees/\n", "src/app.py": "VALUE = 1\n"},
    )
    target_sha = _git(fixture.repo, fixture.git_env, "rev-parse", "HEAD")

    # Create a distinct existing branch pointing to a different commit.
    _git(fixture.repo, fixture.git_env, "checkout", "-q", "-b", "other-branch")
    (fixture.repo / "src" / "app.py").write_text("VALUE = 99\n", encoding="utf-8")
    _git(fixture.repo, fixture.git_env, "add", "src/app.py")
    _git(fixture.repo, fixture.git_env, "commit", "-q", "-m", "Divergent branch commit")
    other_sha = _git(fixture.repo, fixture.git_env, "rev-parse", "HEAD")
    assert other_sha != target_sha
    _git(fixture.repo, fixture.git_env, "checkout", "-q", "main")

    with pw.review_worktree(fixture.repo, "rogue_checkout", sha=target_sha) as ws:
        # Simulate a rogue reviewer checking out `other-branch` and dirtying tracked/untracked files.
        _git(ws.path, fixture.git_env, "checkout", "-q", "other-branch")
        assert (
            _git(ws.path, fixture.git_env, "branch", "--show-current") == "other-branch"
        )
        (ws.path / "src" / "app.py").write_text("VALUE = 123\n", encoding="utf-8")
        (ws.path / "rogue.tmp").write_text("junk\n", encoding="utf-8")

        pw.reset_detached_worktree(ws.path, target_sha)

        assert _git(ws.path, fixture.git_env, "branch", "--show-current") == ""
        assert _git(ws.path, fixture.git_env, "rev-parse", "HEAD") == target_sha
        assert (ws.path / "src" / "app.py").read_text(encoding="utf-8") == "VALUE = 1\n"
        assert not (ws.path / "rogue.tmp").exists()

    # The shared `other-branch` ref MUST remain untouched at other_sha.
    assert (
        _git(fixture.repo, fixture.git_env, "rev-parse", "refs/heads/other-branch")
        == other_sha
    )
