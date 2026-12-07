#!/usr/bin/env python3
"""English-SSOT VS Code workspace synchronization and markdown scanner (Rule 11, #2236)."""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Sequence
import importlib.util
import os
from pathlib import Path
import sys
from types import ModuleType
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
_SKIP_SCAN_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".worktrees",
        ".venv",
        "node_modules",
        "build",
        "target",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
    }
)


def is_vietnamese_mirror_path(path: Path | str) -> bool:
    """Return True when `path` is a `*.vi.md` Vietnamese mirror forbidden under Rule 11."""
    name = path.name if isinstance(path, Path) else Path(path).name
    return name.lower().endswith(".vi.md")


def filter_english_markdown_paths(paths: Iterable[Path]) -> list[Path]:
    """Deterministically exclude dotfiles and `*.vi.md` mirrors from `paths`."""
    return [
        p
        for p in paths
        if not p.name.startswith(".") and not is_vietnamese_mirror_path(p)
    ]


def scan_workspace_markdown_files(root: Path) -> list[Path]:
    """Scan workspace markdown artifacts under `root`, strictly excluding `*.vi.md` mirrors."""
    if not root.is_dir():
        return []
    collected: list[Path] = []
    for cur_root, dirs, files in os.walk(root):
        dirs[:] = sorted(
            d for d in dirs if d not in _SKIP_SCAN_DIRS and not d.startswith(".pytest")
        )
        cur_path = Path(cur_root)
        for fname in sorted(files):
            if not fname.lower().endswith(".md") or fname.startswith("."):
                continue
            cand = cur_path / fname
            if is_vietnamese_mirror_path(cand):
                continue
            collected.append(cand)
    return collected


def _load_resume_context() -> ModuleType:
    existing = sys.modules.get("resume_context")
    if existing is not None:
        return existing
    target = _SCRIPTS_DIR / "resume_context.py"
    spec = importlib.util.spec_from_file_location("resume_context", str(target))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {target}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["resume_context"] = mod
    spec.loader.exec_module(mod)
    return mod


def sync_workspace(
    root: Path,
    *,
    epic_slug: str | None = None,
    stage: str | None = None,
    profile: str | None = None,
    all_repos: bool = False,
) -> dict[str, Any]:
    """Synchronize `.vscode/settings.json` window title and bar colors using English SSOT docs only."""
    rc = _load_resume_context()
    resolved_root = root.resolve()
    synced: list[str] = []
    if all_repos:
        base_dir = (
            resolved_root.parent
            if (resolved_root.parent / "ai-agent-tools").exists()
            else rc._real_home() / "AllProjects"
        )
        for repo_name in rc.REPOS:
            repo_path = base_dir / repo_name
            if repo_path.is_dir():
                rc.sync_window_title(
                    repo_path,
                    epic_slug=epic_slug,
                    stage_override=stage,
                    profile_override=profile,
                )
                synced.append(str(repo_path))
    else:
        rc.sync_window_title(
            resolved_root,
            epic_slug=epic_slug,
            stage_override=stage,
            profile_override=profile,
        )
        synced.append(str(resolved_root))
    return {"synced": synced}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Synchronize VS Code workspace window title and bar colors (English SSOT only)."
    )
    parser.add_argument(
        "--root", type=Path, default=Path.cwd(), help="Target repo/worktree root"
    )
    parser.add_argument("--epic", default=None, help="Explicit epic slug override")
    parser.add_argument("--stage", default=None, help="Explicit stage text override")
    parser.add_argument(
        "--profile", default=None, help="Explicit profile account override"
    )
    parser.add_argument(
        "--all-repos", action="store_true", help="Sync all tracked repositories"
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    sync_workspace(
        args.root,
        epic_slug=args.epic,
        stage=args.stage,
        profile=args.profile,
        all_repos=bool(args.all_repos),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
