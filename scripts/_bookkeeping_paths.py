"""Bookkeeping paths that never count as a change in a review or Gate 4 dirty-tree check.

Host tooling and concurrent sessions write these while a review or gate runs (obs #2047,
#2040). One list, shared by run_external_review.py (principal-review / cross-model-review)
and verify_polyglot_registry.py (Gate 4 receipt clean-tree check).
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
from typing import Any

ALWAYS_EXEMPT: tuple[str, ...] = (
    ".devtool/state",
    "skills/check-quota/resources/dashboard/quota_dashboard.html",
)
EPIC_ROOT = ".devtool/epic/"
VSCODE_SETTINGS = ".vscode/settings.json"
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
