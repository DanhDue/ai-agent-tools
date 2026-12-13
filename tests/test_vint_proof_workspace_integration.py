"""Proof worktree lifecycle: location, cache seeding, disk budget and stale replacement."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import vint_support as support

manage_worker_pool = support.load_script_module("manage_worker_pool")

COLD_WARNING = "warning: proof cache seed is cold"


def proof_module() -> Any:
    return support.load_script_module("proof_workspace")


def make_epic(tmp_path: Path) -> tuple[Path, Path]:
    """`(repo, epic worktree)`; the epic branch is one commit ahead of `main`."""
    gitignore = support.DEFAULT_GITIGNORE + "node_modules/\n"
    repo = support.make_repo(
        tmp_path, {".gitignore": gitignore, "src/app.py": "VALUE = 1\n"}
    )
    worktree = repo / ".worktrees" / "demo"
    support.git(repo, "worktree", "add", "-q", "-b", "epic/demo", str(worktree), "main")
    support.commit(worktree, "Change the epic", {"src/app.py": "VALUE = 2\n"})
    return repo, worktree


def worktree_paths(repo: Path) -> list[str]:
    listing = support.git(repo, "worktree", "list", "--porcelain")
    return [
        line.removeprefix("worktree ")
        for line in listing.splitlines()
        if line.startswith("worktree ")
    ]


def test_vint_ar_01_proof_worktree_lives_under_worktrees_and_is_removed(
    tmp_path: Path,
) -> None:
    """[VINT-AR-01] [Tier C - Integration] The proof worktree lives under .worktrees and is gone afterwards."""
    repo, worktree = make_epic(tmp_path)
    head = support.git(worktree, "rev-parse", "HEAD")
    proof_path = repo / ".worktrees" / "demo-proof"
    before = worktree_paths(repo)

    with proof_module().proof_worktree(worktree, "demo") as proof:
        assert proof.path == proof_path
        assert str(proof_path) in worktree_paths(repo)
        assert proof.head_sha == head
        assert support.git(proof.path, "rev-parse", "HEAD") == head
        assert support.git(proof.path, "branch", "--show-current") == ""

    assert worktree_paths(repo) == before
    assert not [path for path in worktree_paths(repo) if path.endswith("demo-proof")]
    assert not proof_path.exists()
    assert support.git(worktree, "status", "--porcelain") == ""
    assert support.git(worktree, "rev-parse", "HEAD") == head


@pytest.mark.parametrize("error", [RuntimeError, KeyboardInterrupt])
def test_vint_ar_01_proof_worktree_is_removed_when_the_body_raises(
    tmp_path: Path, error: type[BaseException]
) -> None:
    """[VINT-AR-01] [Tier C - Integration] The proof worktree is gone after an exception, even a dirty one."""
    repo, worktree = make_epic(tmp_path)
    head = support.git(worktree, "rev-parse", "HEAD")
    before = worktree_paths(repo)

    with pytest.raises(error), proof_module().proof_worktree(worktree, "demo") as proof:
        assert proof.path.is_dir()
        (proof.path / "src" / "app.py").write_text("VALUE = 3\n", encoding="utf-8")
        (proof.path / "scratch.txt").write_text("untracked\n", encoding="utf-8")
        raise error("the proof body failed")

    assert worktree_paths(repo) == before
    assert not (repo / ".worktrees" / "demo-proof").exists()
    assert support.git(worktree, "status", "--porcelain") == ""
    assert support.git(worktree, "rev-parse", "HEAD") == head


@pytest.mark.parametrize(
    ("outcome", "seed", "mounts", "cold"),
    [
        (["target"], "seeded", ("target",), False),
        ([], "cold", (), True),
        (OSError("clone failed"), "cold", (), True),
    ],
    ids=["seeded", "empty-return", "helper-raises"],
)
def test_vint_ar_02_caches_are_seeded_from_the_epic_worktree_through_the_pool_helper(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    outcome: list[str] | Exception,
    seed: str,
    mounts: tuple[str, ...],
    cold: bool,
) -> None:
    """[VINT-AR-02] [Tier C - Integration] Caches are seeded from the epic worktree through the pool helper."""
    repo, worktree = make_epic(tmp_path)
    calls: list[tuple[Path, Path, bool]] = []

    def spy(main_wt: Path, slot_wt: Path) -> list[str]:
        calls.append((main_wt, slot_wt, slot_wt.is_dir()))
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(manage_worker_pool, "link_shared_caches", spy)

    with proof_module().proof_worktree(worktree, "demo") as proof:
        seeded = proof

    assert calls == [(worktree, repo / ".worktrees" / "demo-proof", True)]
    assert (seeded.cache_seed, seeded.cache_mounts) == (seed, mounts)
    assert capsys.readouterr().err.splitlines().count(COLD_WARNING) == int(cold)


def test_vint_ar_02_the_real_pool_helper_links_caches_and_removal_keeps_the_source(
    tmp_path: Path,
) -> None:
    """[VINT-AR-02] [Tier C - Integration] The real pool helper links node_modules and removal leaves the source cache."""
    _, worktree = make_epic(tmp_path)
    cached = worktree / "node_modules" / "pkg" / "index.js"
    cached.parent.mkdir(parents=True)
    cached.write_text("module.exports = 1;\n", encoding="utf-8")

    with proof_module().proof_worktree(worktree, "demo") as proof:
        assert (proof.cache_seed, proof.cache_mounts) == ("seeded", ("node_modules",))
        assert (proof.path / "node_modules").resolve() == worktree / "node_modules"

    assert not proof.path.exists()
    assert cached.read_text(encoding="utf-8") == "module.exports = 1;\n"


def test_vint_fr_03_a_blocked_disk_budget_stops_before_any_worktree_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[VINT-FR-03] [Tier C - Integration] A blocked disk budget stops before any worktree exists."""
    repo, worktree = make_epic(tmp_path)
    before = worktree_paths(repo)
    monkeypatch.setenv("D3NEXUS_DISK_MIN_GB", "1e12")

    proof = proof_module()
    with (
        pytest.raises(proof.ProofBlocked) as blocked,
        proof.proof_worktree(worktree, "demo"),
    ):
        raise AssertionError("the proof worktree was entered")

    assert blocked.value.reason == "disk budget"
    assert worktree_paths(repo) == before
    assert not (repo / ".worktrees" / "demo-proof").exists()


def test_vint_fr_03_a_warn_disk_budget_still_creates_the_worktree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[VINT-FR-03] [Tier C - Integration] Only the BLOCK level stops the proof; WARN proceeds."""
    _, worktree = make_epic(tmp_path)
    monkeypatch.setenv("D3NEXUS_DISK_MIN_GB", "0")
    monkeypatch.setenv("D3NEXUS_DISK_WARN_GB", "1e12")

    with proof_module().proof_worktree(worktree, "demo") as proof:
        assert proof.path.is_dir()


@pytest.mark.parametrize("name", ["", "a/b", "a b", "demo\n", "../demo", "démo"])
def test_vint_fr_03_an_invalid_name_is_rejected_before_any_worktree_exists(
    tmp_path: Path, name: str
) -> None:
    """[VINT-FR-03] [Tier C - Integration] A name outside [A-Za-z0-9_.-] raises ValueError and creates nothing."""
    repo, worktree = make_epic(tmp_path)
    before = worktree_paths(repo)

    with pytest.raises(ValueError), proof_module().proof_worktree(worktree, name):
        raise AssertionError("the proof worktree was entered")

    assert worktree_paths(repo) == before
    assert sorted(path.name for path in (repo / ".worktrees").iterdir()) == ["demo"]


def leave_registered_worktree(repo: Path, path: Path) -> None:
    support.git(repo, "worktree", "add", "-q", "--detach", str(path), "main")


def leave_plain_directory(repo: Path, path: Path) -> None:
    path.mkdir(parents=True)


@pytest.mark.parametrize(
    "leave",
    [leave_registered_worktree, leave_plain_directory],
    ids=["registered-worktree", "unregistered-directory"],
)
def test_vint_fr_04_a_worktree_left_by_a_crashed_run_is_replaced(
    tmp_path: Path, leave: Callable[[Path, Path], None]
) -> None:
    """[VINT-FR-04] [Tier C - Integration] A worktree left by a crashed run is replaced."""
    repo, worktree = make_epic(tmp_path)
    head = support.git(worktree, "rev-parse", "HEAD")
    stale = repo / ".worktrees" / "demo-proof"
    leave(repo, stale)
    leftover = stale / "leftover.txt"
    leftover.write_text("crash residue\n", encoding="utf-8")

    with proof_module().proof_worktree(worktree, "demo") as proof:
        assert proof.path == stale
        assert (stale / ".git").is_file()
        assert support.git(stale, "rev-parse", "HEAD") == head
        assert support.git(stale, "branch", "--show-current") == ""
        assert not leftover.exists()
        assert worktree_paths(repo).count(str(stale)) == 1

    assert not stale.exists()
    assert not [path for path in worktree_paths(repo) if path.endswith("demo-proof")]
