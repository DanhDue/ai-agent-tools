"""Tests for the worktree isolation tokens.

Covers:
- GHC-HP-05: a slot worktree yields its slot number and a worktree id
- GHC-HP-06: a primary checkout yields a worktree id and no slot
- GHC-EC-06: different worktrees yield different ids; a subdirectory yields its tree's id
- GHC-EC-07: kit environments replace inherited tokens
- GHC-FR-03: an unresolvable path yields no tokens
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
RUN_TASK_CHECKS = (
    REPO_ROOT
    / "skills"
    / "dev-implementation"
    / "resources"
    / "scripts"
    / "run_task_checks.py"
)


def _load(name: str, path: Path) -> ModuleType:
    if str(path.parent) not in sys.path:
        sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _ws() -> ModuleType:
    return _load("_ghc_worktree_storage", SCRIPTS_DIR / "_worktree_storage.py")


def _tree(root: Path) -> Path:
    root.mkdir(parents=True)
    (root / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
    return root


def test_ghc_hp_05_slot_worktree_yields_slot_and_id(tmp_path: Path) -> None:
    tree = _tree(tmp_path / ".worktrees" / "demo_epic-slot-3")

    tokens = _ws().worktree_tokens(tree)

    assert tokens["D3NEXUS_SLOT"] == "3"
    assert re.fullmatch(r"[0-9a-f]{8}", tokens["D3NEXUS_WORKTREE_ID"])


def test_ghc_hp_06_primary_checkout_yields_id_only(tmp_path: Path) -> None:
    tree = _tree(tmp_path / "project")

    tokens = _ws().worktree_tokens(tree)

    assert set(tokens) == {"D3NEXUS_WORKTREE_ID"}


def test_ghc_ec_06_ids_differ_per_tree_and_follow_the_tree_root(tmp_path: Path) -> None:
    ws = _ws()
    one = _tree(tmp_path / ".worktrees" / "demo_epic-slot-1")
    two = _tree(tmp_path / ".worktrees" / "demo_epic-slot-2")
    nested = one / "src" / "pkg"
    nested.mkdir(parents=True)

    assert (
        ws.worktree_tokens(one)["D3NEXUS_WORKTREE_ID"]
        != ws.worktree_tokens(two)["D3NEXUS_WORKTREE_ID"]
    )
    assert ws.worktree_tokens(nested) == ws.worktree_tokens(one)


def test_ghc_ec_07_task_check_env_replaces_inherited_tokens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tree = _tree(tmp_path / ".worktrees" / "demo_epic-slot-2")
    monkeypatch.setenv("D3NEXUS_SLOT", "9")
    monkeypatch.setenv("D3NEXUS_WORKTREE_ID", "stale000")
    checks = _load("_ghc_run_task_checks", RUN_TASK_CHECKS)

    env = checks.kit_env(tree)

    assert env["D3NEXUS_SLOT"] == "2"
    assert env["D3NEXUS_WORKTREE_ID"] != "stale000"


def test_ghc_ec_07_dispatch_env_replaces_inherited_tokens(tmp_path: Path) -> None:
    tree = _tree(tmp_path / "project")
    dispatch = _load("_ghc_agy_dispatch", SCRIPTS_DIR / "agy_dispatch.py")

    env = dispatch._isolate_launch_env(
        tree,
        {
            "D3NEXUS_SLOT": "9",
            "D3NEXUS_WORKTREE_ID": "stale000",
            "PATH": "/usr/bin:/bin",
            "HOME": str(tmp_path),
        },
    )

    assert "D3NEXUS_SLOT" not in env
    assert re.fullmatch(r"[0-9a-f]{8}", env["D3NEXUS_WORKTREE_ID"])
    assert env["D3NEXUS_WORKTREE_ID"] != "stale000"


def test_ghc_fr_03_unresolvable_path_yields_no_tokens(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ws = _ws()

    def _raise(_path: object) -> str:
        raise OSError("cannot resolve")

    with monkeypatch.context() as scoped:
        scoped.setattr(ws.os.path, "realpath", _raise)
        tokens = ws.worktree_tokens(tmp_path)

    assert tokens == {}
