"""Shared bookkeeping-path exemptions for review and Gate 4 dirty-tree checks (obs #2047, #2040)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
EXT_REVIEW_DIR = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
VERIFY_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "quality_check"
    / "resources"
    / "scripts"
    / "verify_polyglot_registry.py"
)
DASHBOARD = "skills/check-quota/resources/dashboard/quota_dashboard.html"


def _load(name: str, path: Path) -> ModuleType:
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


bk: Any = _load("_bookkeeping_paths", REPO_ROOT / "scripts" / "_bookkeeping_paths.py")
rer: Any = _load("run_external_review", EXT_REVIEW_DIR / "run_external_review.py")
vpr: Any = _load("verify_polyglot_registry", VERIFY_SCRIPT)


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    for rel, text in {
        "src/app.py": "x = 1\n",
        ".devtool/epic/active/review_results.md": "# r\n",
        ".devtool/epic/sibling/principal_review.md": "# p\n",
        DASHBOARD: "<html></html>\n",
        ".vscode/settings.json": json.dumps({"editor.tabSize": 2, "window.title": "A"})
        + "\n",
    }.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")
    return root


@pytest.mark.parametrize(
    ("rel_path", "active_epic", "expected"),
    [
        (".devtool/state/demo.md", None, True),
        (DASHBOARD, None, False),
        (".devtool/epic/sibling/principal_review.md", "active", True),
        (".devtool/epic/sibling/", "active", True),
        (".devtool/epic/active/review_results.md", "active", False),
        (".devtool/epic/sibling/principal_review.md", None, False),
        ("src/app.py", "active", False),
        (".vscode/settings.json", "active", False),
    ],
)
def test_is_bookkeeping_path(
    rel_path: str, active_epic: str | None, expected: bool
) -> None:
    assert bk.is_bookkeeping_path(rel_path, active_epic) is expected


def test_review_status_ignores_sibling_epic_but_counts_dashboard_and_active_epic(
    repo: Path,
) -> None:
    (repo / ".devtool/epic/sibling/principal_review.md").write_text(
        "# p2\n", encoding="utf-8"
    )
    assert rer.status_lines(repo, "active") == []
    (repo / DASHBOARD).write_text("<html>changed</html>\n", encoding="utf-8")
    assert rer.status_lines(repo, "active") == [f" M {DASHBOARD}"]
    (repo / ".devtool/epic/active/review_results.md").write_text(
        "# r2\n", encoding="utf-8"
    )
    assert rer.status_lines(repo, "active") == [
        " M .devtool/epic/active/review_results.md",
        f" M {DASHBOARD}",
    ]


@pytest.mark.parametrize(
    ("settings", "blocks"),
    [
        ({"editor.tabSize": 2, "window.title": "B"}, False),
        ({"editor.tabSize": 4, "window.title": "A"}, True),
    ],
)
def test_title_only_settings_change_neither_blocks_review_nor_gate4(
    repo: Path, settings: dict[str, Any], blocks: bool
) -> None:
    (repo / ".vscode/settings.json").write_text(
        json.dumps(settings) + "\n", encoding="utf-8"
    )
    assert bool(rer.blocking_changes(repo, "active")) is blocks
    is_clean, _dirty = vpr._check_clean_working_tree(repo)
    assert is_clean is not blocks
