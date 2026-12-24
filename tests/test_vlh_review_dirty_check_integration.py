"""Integration and unit tests for NUL-delimited review dirty checks (VLH Task 02)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
EXT_REVIEW_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "dev-implementation"
    / "resources"
    / "scripts"
    / "run_external_review.py"
)
BOOKKEEPING_SCRIPT = REPO_ROOT / "scripts" / "_bookkeeping_paths.py"

_AMBIENT_GIT_VARS: tuple[str, ...] = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")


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


rer: Any = _load_module("run_external_review", EXT_REVIEW_SCRIPT)
bk: Any = _load_module("_bookkeeping_paths", BOOKKEEPING_SCRIPT)


@dataclass(frozen=True)
class ScratchRepoFixture:
    """Hermetic git repository fixture rooted strictly inside tmp_path."""

    repo: Path
    home_dir: Path
    git_env: dict[str, str]


def _build_hermetic_git_env(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    home_dir = tmp_path / "home"
    home_dir.mkdir(parents=True, exist_ok=True)
    base_env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    git_env = {
        **base_env,
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "HOME": str(home_dir),
        "REAL_HOME": str(home_dir),
        "GIT_AUTHOR_NAME": "VLH Test",
        "GIT_AUTHOR_EMAIL": "vlh@example.com",
        "GIT_COMMITTER_NAME": "VLH Test",
        "GIT_COMMITTER_EMAIL": "vlh@example.com",
    }
    return home_dir, git_env


def _run_git(cwd: Path, env: Mapping[str, str], *args: str) -> str:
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


def _apply_hermetic_env(
    monkeypatch: pytest.MonkeyPatch, fixture: ScratchRepoFixture
) -> None:
    for var in _AMBIENT_GIT_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("HOME", str(fixture.home_dir))
    monkeypatch.setenv("REAL_HOME", str(fixture.home_dir))


def _init_scratch_repo(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    tracked_files: Mapping[str, str],
    *,
    repo_name: str = "repo",
) -> ScratchRepoFixture:
    """Create a hermetic git repository on main without creating .gitignore."""
    home_dir, git_env = _build_hermetic_git_env(tmp_path)
    repo = tmp_path / repo_name
    repo.mkdir(parents=True, exist_ok=True)
    _run_git(repo, git_env, "init", "-q", "-b", "main")
    _write_files(repo, tracked_files)
    _run_git(repo, git_env, "add", "-A")
    _run_git(repo, git_env, "commit", "-q", "-m", "Initial commit")
    fixture = ScratchRepoFixture(repo=repo, home_dir=home_dir, git_env=git_env)
    _apply_hermetic_env(monkeypatch, fixture)
    return fixture


def test_vlh_hp_02_wholly_untracked_build_quality_and_reviews_do_not_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[VLH-HP-02] [Tier C - Integration] Wholly untracked build/quality and build/reviews files do not block external review admission."""
    fixture = _init_scratch_repo(tmp_path, monkeypatch, {"src/app.py": "VALUE = 1\n"})
    assert not (fixture.repo / ".gitignore").exists()
    assert not (fixture.repo / "build").exists()

    _write_files(
        fixture.repo,
        {
            "build/quality/gate4_receipt.json": '{"status": "PASS"}\n',
            "build/quality/epic_audit.json": '{"result": "PASS"}\n',
            "build/reviews/round1.raw.log": "Verdict: PASS\n",
            ".devtool/logs/dispatch.log": "dispatched\n",
        },
    )

    assert rer.status_lines(fixture.repo) == []
    assert rer.blocking_changes(fixture.repo) == []


def test_vlh_ec_02_nul_delimited_status_lines_preserves_quotes_and_checks_rename_sides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[VLH-EC-02] [Tier C - Integration] NUL-delimited status_lines preserves paths with spaces and quotes and checks both sides of staged renames."""
    fixture = _init_scratch_repo(
        tmp_path,
        monkeypatch,
        {
            "src/old_name.py": "def run() -> int:\n    return 1\n",
            ".vscode/settings.json": json.dumps({"window.title": "Demo"}) + "\n",
        },
    )
    quoted_rel = 'docs/my "quoted" notes.txt'
    _write_files(fixture.repo, {quoted_rel: "hello\n"})
    (fixture.repo / "build" / "quality").mkdir(parents=True, exist_ok=True)
    _run_git(
        fixture.repo,
        fixture.git_env,
        "mv",
        "src/old_name.py",
        "build/quality/sneaky_moved.py",
    )

    lines = rer.status_lines(fixture.repo)
    assert f"?? {quoted_rel}" in lines
    assert "R  src/old_name.py -> build/quality/sneaky_moved.py" in lines

    blocking = rer.blocking_changes(fixture.repo)
    assert f"?? {quoted_rel}" in blocking
    assert "R  src/old_name.py -> build/quality/sneaky_moved.py" in blocking


def test_vlh_fr_01_non_exempt_untracked_files_in_unignored_build_dir_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[VLH-FR-01] [Tier C - Integration] Non-exempt untracked files inside an un-ignored build/ directory fail closed in status_lines and blocking_changes."""
    fixture = _init_scratch_repo(tmp_path, monkeypatch, {"src/app.py": "VALUE = 1\n"})
    assert not (fixture.repo / ".gitignore").exists()
    assert not (fixture.repo / "build").exists()

    _write_files(
        fixture.repo,
        {
            "build/quality/gate4_receipt.json": '{"status": "PASS"}\n',
            "build/reviews/round1.raw.log": "Verdict: PASS\n",
            "build/rogue.txt": "must not be ignored\n",
        },
    )

    assert rer.status_lines(fixture.repo) == ["?? build/rogue.txt"]
    assert rer.blocking_changes(fixture.repo) == ["?? build/rogue.txt"]


class TestVlhReviewDirtyCheckIntegration:
    """Integration and branch coverage for NUL-delimited review dirty-tree parsing."""

    @pytest.mark.parametrize(
        ("rel_path", "active_epic", "expected"),
        [
            ("build/reviews", None, True),
            ("build/reviews/", None, True),
            ("build/reviews/round1.raw.log", None, True),
            ("build/quality", None, True),
            ("build/quality/", None, True),
            ("build/quality/gate4_receipt.json", None, True),
            (".devtool/logs", None, True),
            (".devtool/logs/", None, True),
            (".devtool/logs/dispatch.log", None, True),
            (".devtool/state/runtime.json", None, True),
            (
                "skills/check-quota/resources/dashboard/quota_dashboard.html",
                None,
                False,
            ),
            (".devtool/epic/sibling/hld.md", "active", True),
            (".devtool/epic/active/hld.md", "active", False),
            (".devtool/epic/sibling/hld.md", None, False),
            ("build/rogue.txt", None, False),
            ("build/reviews_extra/round1.log", None, False),
            ("build/quality2/receipt.json", None, False),
            (".devtool/logs_backup/dispatch.log", None, False),
            ("src/app.py", "active", False),
        ],
    )
    def test_is_exempt_review_status_path_branches(
        self, rel_path: str, active_epic: str | None, expected: bool
    ) -> None:
        """[VLH-FR-01] [Tier C - Integration] Exempt prefix and bookkeeping path classification fails closed on near-miss prefixes."""
        assert rer._is_exempt_review_status_path(rel_path, active_epic, bk) is expected

    def test_staged_rename_both_sides_exempt_is_skipped(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[VLH-EC-02] [Tier C - Integration] Staged rename where both origin and destination are exempt is skipped."""
        fixture = _init_scratch_repo(
            tmp_path,
            monkeypatch,
            {"build/quality/old_receipt.json": '{"status": "PASS"}\n'},
        )
        (fixture.repo / "build" / "reviews").mkdir(parents=True, exist_ok=True)
        _run_git(
            fixture.repo,
            fixture.git_env,
            "mv",
            "build/quality/old_receipt.json",
            "build/reviews/moved_receipt.json",
        )

        assert rer.status_lines(fixture.repo) == []
        assert rer.blocking_changes(fixture.repo) == []

    def test_staged_rename_exempt_origin_to_non_exempt_destination_blocks(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[VLH-EC-02] [Tier C - Integration] Staged rename from an exempt origin into a non-exempt destination still blocks."""
        fixture = _init_scratch_repo(
            tmp_path,
            monkeypatch,
            {"build/quality/old_receipt.json": '{"status": "PASS"}\n'},
        )
        (fixture.repo / "src").mkdir(parents=True, exist_ok=True)
        _run_git(
            fixture.repo,
            fixture.git_env,
            "mv",
            "build/quality/old_receipt.json",
            "src/leaked_receipt.json",
        )

        expected = ["R  build/quality/old_receipt.json -> src/leaked_receipt.json"]
        assert rer.status_lines(fixture.repo) == expected
        assert rer.blocking_changes(fixture.repo) == expected

    def test_non_ascii_and_spaces_untracked_path_preserved_without_escaping(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[VLH-EC-02] [Tier C - Integration] Untracked paths containing spaces and non-ASCII characters are returned verbatim."""
        fixture = _init_scratch_repo(tmp_path, monkeypatch, {"src/app.py": "x = 1\n"})
        unicode_rel = "docs/release note \u2014 draft.txt"
        _write_files(fixture.repo, {unicode_rel: "notes\n"})

        assert rer.status_lines(fixture.repo) == [f"?? {unicode_rel}"]
        assert rer.blocking_changes(fixture.repo) == [f"?? {unicode_rel}"]

    def test_untracked_build_receipts_with_vscode_title_edit_and_tree_changes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[VLH-HP-02] [Tier C - Integration] Title-only .vscode/settings.json edit and exempt build receipts allow review while tree_changes catches rogue build files."""
        fixture = _init_scratch_repo(
            tmp_path,
            monkeypatch,
            {
                "src/app.py": "VALUE = 1\n",
                ".vscode/settings.json": json.dumps(
                    {"editor.tabSize": 2, "window.title": "Before"}
                )
                + "\n",
            },
        )
        sha = _run_git(fixture.repo, fixture.git_env, "rev-parse", "HEAD")
        before = rer.status_lines(fixture.repo)
        assert before == []

        _write_files(
            fixture.repo,
            {
                ".vscode/settings.json": json.dumps(
                    {"editor.tabSize": 2, "window.title": "After"}
                )
                + "\n",
                "build/quality/gate4_receipt.json": '{"status": "PASS"}\n',
                "build/reviews/round1.raw.log": "Verdict: PASS\n",
            },
        )
        assert rer.blocking_changes(fixture.repo) == []

        _write_files(fixture.repo, {"build/dist/rogue.js": "console.log(1);\n"})
        assert rer.blocking_changes(fixture.repo) == ["?? build/dist/rogue.js"]
        assert rer.tree_changes(fixture.repo, before, sha) == [
            " M .vscode/settings.json",
            "?? build/dist/rogue.js",
        ]

    def test_nul_parser_handles_copy_pairs_and_empty_tokens(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[VLH-EC-02] [Tier C - Integration] NUL porcelain parser handles staged copy records and skips empty tokens cleanly."""
        raw_stream = (
            b"\x00"
            b"C  build/reviews/copied_receipt.json\x00build/quality/seed.json\x00"
            b"C  build/quality/copied_src.py\x00src/origin.py\x00"
            b"R  src/renamed_only.py\x00\x00"
            b"?? build/rogue.txt\x00"
        )
        recorded_args: list[tuple[str, ...]] = []

        def _fake_git_run(_root: Path, *args: str) -> bytes:
            recorded_args.append(args)
            return raw_stream

        monkeypatch.setattr(rer, "git_run", _fake_git_run)

        assert rer.status_lines(tmp_path) == [
            "C  src/origin.py -> build/quality/copied_src.py",
            "R  src/renamed_only.py",
            "?? build/rogue.txt",
        ]
        assert recorded_args == [
            ("status", "--porcelain", "-z", "--untracked-files=all")
        ]
