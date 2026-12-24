#!/usr/bin/env python3
"""Compare what a worker changed with the Allowed files of its task (dispatch_truthfulness Unit 8).

`plan_scope` takes a tree snapshot before the run and reads the allowed list; `check_scope` takes a second
snapshot and returns the paths that differ and lie outside the list. Committed, uncommitted and new files
all show up, because two trees are compared; a change from before the run is in both and does not.
The parser and the path rules are those of the `SCOPE` row of `run_task_checks.py`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
import sys

_SCRIPTS_DIR = Path(__file__).resolve().parent
for _folder in (_SCRIPTS_DIR, _SCRIPTS_DIR.parents[3] / "scripts"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import _slot_snapshot  # noqa: E402
import run_task_checks  # noqa: E402
import task_contract  # noqa: E402

_NO_LIST_NOTE = "no task file and no --allowed"
_DEVTOOL_PREFIX = ".devtool/"
_GLOB_CHARS = "*?"
# `epic_layout` reads the folder of a task file and never the file itself.
_LAYOUT_ANCHOR = "task_scope.md"


@dataclass(frozen=True)
class ScopePlan:
    """What a write dispatch is held to: the list, the protected paths and the tree before the run."""

    root: Path
    allowed: tuple[str, ...]
    explicit: tuple[str, ...]
    programs: frozenset[str]
    before: str
    ignore: tuple[str, ...]


def _task_in(folder: Path, task: str) -> Path | None:
    """`<task>.md` of `folder`, else the one `<task>_*.md`; a `.vi.md` mirror never counts."""
    if not folder.is_dir():
        return None
    names = sorted(
        entry.name
        for entry in folder.iterdir()
        if entry.is_file() and not entry.name.endswith(".vi.md")
    )
    if f"{task}.md" in names:
        return folder / f"{task}.md"
    matches = [n for n in names if n.startswith(f"{task}_") and n.endswith(".md")]
    return folder / matches[0] if len(matches) == 1 else None


def _epic_folders(root: Path, epic: str) -> list[Path]:
    """`.devtool/epic/<epic>` and, with `-` read as `_`, `.devtool/epic/<epic_dir>`."""
    names = dict.fromkeys((epic, epic.replace("-", "_"))) if epic else {}
    return [root / ".devtool" / "epic" / name for name in names]


def find_task_file(root: Path, epic: str, task: str) -> Path | None:
    """The task file that `epic` and `task` name under `root`, or `None`."""
    if not task:
        return None
    for folder in _epic_folders(root, epic):
        found = _task_in(folder, task)
        if found is not None:
            return found
    return None


def _git_note(exc: BaseException) -> str:
    """`git <reason>` in one line."""
    lines = [line.strip() for line in str(exc).splitlines() if line.strip()]
    reason = lines[0] if lines else "failed"
    return reason if reason.startswith("git ") else f"git {reason}"


def _protected(
    root: Path, epic: str, task_file: Path | None
) -> tuple[list[str], set[str]]:
    """The protected patterns and programs of the epic folder, read as the `SCOPE` row reads them; none without a folder."""
    if task_file is not None:
        anchor = task_file
    else:
        folders = [f for f in _epic_folders(root, epic) if f.is_dir()]
        if not folders:
            return [], set()
        anchor = folders[0] / _LAYOUT_ANCHOR
    layout = task_contract.epic_layout(anchor)
    return run_task_checks.protected_patterns(layout, root)


def _task_patterns(task_file: Path) -> list[str]:
    """`Allowed files` and `Evidence files` of a task file."""
    text = task_file.read_text(encoding="utf-8")
    entries = task_contract.parse_allowed_files(text)
    if not entries:
        return []
    return [e.pattern for e in entries] + [
        e.pattern for e in task_contract.parse_evidence_files(text)
    ]


def plan_scope(
    cwd: Path,
    *,
    epic: str,
    task: str,
    allowed: Sequence[str],
    ignore: Sequence[str],
) -> tuple[ScopePlan | None, str | None]:
    """The plan for a dispatch in `cwd`, or `None` and the note that says why there is none.

    `allowed` replaces the list of the task file, which is its `Allowed files` and `Evidence files`.
    """
    if not allowed and not task:
        return None, _NO_LIST_NOTE
    try:
        top = task_contract.git_run(cwd, "rev-parse", "--show-toplevel")
    except (task_contract.ContractError, OSError) as exc:
        return None, _git_note(exc)
    root = Path(top.decode().strip()).resolve()
    task_file = find_task_file(root, epic, task)
    patterns = list(allowed)
    if not patterns:
        if task_file is None:
            return None, f"no task file for {task}"
        patterns = _task_patterns(task_file)
        if not patterns:
            return None, f"no Allowed files in {task_file.name}"
    try:
        explicit, programs = _protected(root, epic, task_file)
        before = _slot_snapshot.worktree_tree(root, ignore)
    except (task_contract.ContractError, RuntimeError, OSError) as exc:
        return None, _git_note(exc)
    plan = ScopePlan(
        root,
        tuple(patterns),
        tuple(explicit),
        frozenset(programs),
        before,
        tuple(ignore),
    )
    return plan, None


def check_scope(plan: ScopePlan) -> list[str]:
    """The sorted paths that differ between the tree of `plan` and the tree now, and lie outside the list.

    A protected path is outside unless the list names it exactly. Another path is skipped when it is in
    `ignore` or under `.devtool/`, and is outside when no pattern of the list matches it.
    """
    after = _slot_snapshot.worktree_tree(plan.root, plan.ignore)
    raw = task_contract.git_run(
        plan.root,
        "diff-tree",
        "-r",
        "--name-only",
        "-z",
        "--no-renames",
        plan.before,
        after,
    )
    changed = {p for p in raw.decode("utf-8", "surrogateescape").split("\0") if p}
    exact = {p for p in plan.allowed if not any(c in p for c in _GLOB_CHARS)}
    outside: list[str] = []
    for path in sorted(changed):
        if path in plan.programs or any(
            task_contract.path_matches(pattern, path) for pattern in plan.explicit
        ):
            if path not in exact:
                outside.append(path)
        elif path in plan.ignore or path.startswith(_DEVTOOL_PREFIX):
            continue
        elif not any(task_contract.path_matches(p, path) for p in plan.allowed):
            outside.append(path)
    return outside
