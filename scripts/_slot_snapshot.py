"""Store the work of a pool slot as one commit under a private ref, and find it again.

A commit under `refs/d3nexus/saved/` is safe from `git gc`, needs no second copy on disk and is
not published by a normal push. Standard library only; the kit never deletes these refs.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

SAVED_REF_PREFIX = "refs/d3nexus/saved"
_IDENTITY_NAME = "d3nexus"
_IDENTITY_EMAIL = "d3nexus@example.invalid"
_STDERR_CHARS = 300


def _git(cwd: Path, *args: str, env: dict[str, str] | None = None) -> str:
    """Run one git command without a terminal; raise `RuntimeError` with its stderr on failure."""
    res = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        detail = res.stderr.strip()[:_STDERR_CHARS]
        raise RuntimeError(detail or f"git {args[0]} exited {res.returncode}")
    return res.stdout.strip()


def _part(value: str) -> str:
    """Reduce one ref component to letters, digits and `_`; an empty one becomes `unknown`."""
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", value.strip())
    return cleaned or "unknown"


def worktree_tree(root: Path, exclude: Sequence[str] = ()) -> str:
    """Return the tree of everything in `root`, built in a copy of its index.

    The index and files of `root` are not touched. `exclude` paths are left out of the tree.
    """
    index = Path(_git(root, "rev-parse", "--git-path", "index"))
    if not index.is_absolute():
        index = root / index
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_index = Path(tmp_dir) / "index"
        if index.is_file():
            shutil.copy2(index, tmp_index)
        env = {**os.environ, "GIT_INDEX_FILE": str(tmp_index)}
        _git(root, "add", "-A", env=env)
        for rel in exclude:
            _git(
                root,
                "rm",
                "-r",
                "-q",
                "--cached",
                "--ignore-unmatch",
                "--",
                rel.rstrip("/"),
                env=env,
            )
        return _git(root, "write-tree", env=env)


def save_work(slot: Path, *, epic: str, task: str, exclude: Sequence[str] = ()) -> str:
    """Store the work of `slot` as one commit on HEAD and return its new ref.

    The ref is `refs/d3nexus/saved/<epic>/<task>/<time>`; an existing ref is never overwritten.
    """
    tree = worktree_tree(slot, exclude)
    identity = {
        "GIT_AUTHOR_NAME": _IDENTITY_NAME,
        "GIT_AUTHOR_EMAIL": _IDENTITY_EMAIL,
        "GIT_COMMITTER_NAME": _IDENTITY_NAME,
        "GIT_COMMITTER_EMAIL": _IDENTITY_EMAIL,
    }
    sha = _git(
        slot,
        "commit-tree",
        tree,
        "-p",
        "HEAD",
        "-m",
        f"Saved work of {task} from {slot.name}",
        env={**os.environ, **identity},
    )
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    ref = f"{SAVED_REF_PREFIX}/{_part(epic)}/{_part(task)}/{stamp}"
    _git(slot, "update-ref", ref, sha, "")
    return ref


def _same_task(saved: str, wanted: str) -> bool:
    return (
        saved == wanted
        or saved.startswith(f"{wanted}_")
        or wanted.startswith(f"{saved}_")
    )


def saved_refs(repo: Path, *, epic: str, task: str) -> list[str]:
    """Return the saved refs of `task` in `epic`, newest first.

    A ref belongs to the task when its task part equals `task`, extends it or is extended by it
    at a `_`.
    """
    epic_prefix = f"{SAVED_REF_PREFIX}/{_part(epic)}/"
    wanted = _part(task)
    names = _git(repo, "for-each-ref", "--format=%(refname)", epic_prefix).splitlines()
    matches: list[tuple[str, str]] = []
    for name in names:
        saved_task, _, stamp = name[len(epic_prefix) :].partition("/")
        if stamp and _same_task(saved_task, wanted):
            matches.append((stamp, name))
    return [name for _, name in sorted(matches, reverse=True)]
