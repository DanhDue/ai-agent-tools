"""Bookkeeping paths that never count as a change in a review or Gate 4 dirty-tree check.

Host tooling and concurrent sessions write these while a review or gate runs (obs #2047,
#2040). One list, shared by run_external_review.py (principal-review / cross-model-review)
and verify_polyglot_registry.py (Gate 4 receipt clean-tree check).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
from typing import Any

ALWAYS_EXEMPT: tuple[str, ...] = (
    ".devtool/state",
    "skills/check-quota/resources/dashboard/quota_dashboard.html",
)
EPIC_ROOT = ".devtool/epic/"
VSCODE_SETTINGS = ".vscode/settings.json"
GATE_LEDGER_REL_PATH = ".devtool/GATE_LEDGER.md"
_AMBIENT_GIT_VARS: tuple[str, ...] = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
_GATE_LEDGER_HEADING_RE = re.compile(r"^#+\s+\S")
_GATE_LEDGER_ROW_RE = re.compile(r"^\|[^|\n]+(?:\|[^|\n]*)+\|\s*$")
_GATE_LEDGER_SEP_RE = re.compile(r"^\|[\s:\-|]*\|\s*$")
MANAGED_VSCODE_COLOR_KEYS: frozenset[str] = frozenset(
    {
        "titleBar.activeBackground",
        "titleBar.inactiveBackground",
        "statusBar.background",
        "statusBar.inactiveBackground",
        "titleBar.activeForeground",
        "titleBar.inactiveForeground",
        "statusBar.foreground",
        "statusBar.inactiveForeground",
    }
)


def _norm(rel_path: str) -> str:
    return rel_path.strip().strip('"').replace("\\", "/").removeprefix("./").rstrip("/")


def is_bookkeeping_path(rel_path: str, active_epic: str | None = None) -> bool:
    """True for always-exempt paths, and for a sibling epic's files when the active epic is known."""
    path = _norm(rel_path)
    if any(path == p or path.startswith(p + "/") for p in ALWAYS_EXEMPT):
        return True
    if active_epic and path.startswith(EPIC_ROOT):
        owner = path[len(EPIC_ROOT) :].split("/", 1)[0]
        return owner != _norm(active_epic).rsplit("/", 1)[-1]
    return False


def _json_without_title(raw: str) -> dict[str, Any] | None:
    try:
        obj = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    cleaned: dict[str, Any] = dict(obj)
    cleaned.pop("window.title", None)
    colors = cleaned.get("workbench.colorCustomizations")
    if isinstance(colors, dict):
        remaining = {
            k: v for k, v in colors.items() if k not in MANAGED_VSCODE_COLOR_KEYS
        }
        if remaining:
            cleaned["workbench.colorCustomizations"] = remaining
        else:
            cleaned.pop("workbench.colorCustomizations", None)
    return cleaned


def is_title_only_settings_change(root: Path) -> bool:
    """True when `.vscode/settings.json` differs from HEAD in `window.title` / managed bar colors alone."""
    head = subprocess.run(
        ["git", "-C", str(root), "show", f"HEAD:{VSCODE_SETTINGS}"],
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        current = (root / VSCODE_SETTINGS).read_text(encoding="utf-8")
    except OSError:
        return False
    before = _json_without_title(head.stdout if head.returncode == 0 else "{}")
    after = _json_without_title(current)
    return before is not None and after is not None and before == after


def _clean_git_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}


def _run_git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        env=_clean_git_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def _is_valid_ledger_append(base_text: str, next_text: str) -> tuple[bool, bool]:
    if next_text == base_text:
        return True, False
    if not base_text:
        lines = [ln for ln in next_text.splitlines() if ln.strip()]
        has_table_row = False
        for ln in lines:
            if _GATE_LEDGER_HEADING_RE.match(ln):
                continue
            if _GATE_LEDGER_ROW_RE.match(ln):
                if not _GATE_LEDGER_SEP_RE.match(ln):
                    has_table_row = True
                continue
            return False, False
        return (True, True) if has_table_row else (False, False)
    norm_base = base_text if base_text.endswith("\n") else base_text + "\n"
    if not next_text.startswith(norm_base):
        return False, False
    tail_lines = [ln for ln in next_text[len(norm_base) :].splitlines() if ln.strip()]
    if not tail_lines:
        return False, False
    for ln in tail_lines:
        if not _GATE_LEDGER_ROW_RE.match(ln) or _GATE_LEDGER_SEP_RE.match(ln):
            return False, False
    return True, True


def is_append_only_gate_ledger_change(root: Path) -> bool:
    """True when `.devtool/GATE_LEDGER.md` has monotonic table-row appends across HEAD -> INDEX -> WORKTREE."""
    ledger_path = root / GATE_LEDGER_REL_PATH
    if not ledger_path.is_file():
        return False
    try:
        conflicts = _run_git(root, "ls-files", "-u", "--", GATE_LEDGER_REL_PATH)
        if conflicts.returncode != 0 or conflicts.stdout.strip():
            return False
        head_res = _run_git(root, "show", f"HEAD:{GATE_LEDGER_REL_PATH}")
        index_res = _run_git(root, "show", f":{GATE_LEDGER_REL_PATH}")
        worktree_text = ledger_path.read_text(encoding="utf-8")
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return False
    head_exists = head_res.returncode == 0
    index_exists = index_res.returncode == 0
    if head_exists and not index_exists:
        return False
    head_text = head_res.stdout if head_exists else ""
    index_text = index_res.stdout if index_exists else ""
    ok1, app1 = _is_valid_ledger_append(head_text, index_text)
    ok2, app2 = _is_valid_ledger_append(index_text, worktree_text)
    return bool(ok1 and ok2 and (app1 or app2))
