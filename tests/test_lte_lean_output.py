"""Tier C1 integration tests for Task 02: lean tool output of scripts/resume_context.py.

Covers BDD scenarios:
- LTE-HP-03: The compact summary is the default and --full prints the complete harvest
- LTE-HP-04: State-writing modes print exactly one stdout line
- LTE-EC-04: --full and --compact are mutually exclusive
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
RESUME_SCRIPT = REPO_ROOT / "scripts" / "resume_context.py"

FULL_SECTION_TITLES: tuple[str, ...] = (
    "PROJECT ARCHITECTURAL LEDGER",
    "ACTIVE EPIC STATE",
    "RECENT PROGRAMMER ACTIVITY",
)
DEFAULT_OUTPUT_MAX_BYTES = 2500


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=repo,
        env={**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null"},
        capture_output=True,
        check=True,
    )


def _init_repo(repo: Path) -> Path:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.com")
    (repo / "README.md").write_text("# Test Repo\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-m", "Initial commit")
    return repo


def _seed_ledger_and_state(repo: Path) -> None:
    devtool = repo / ".devtool"
    (devtool / "state").mkdir(parents=True, exist_ok=True)
    milestones = "\n".join(
        f"- **2026-11-{(n % 28) + 1:02d} `milestone_{n:02d}`**: Delivered slice {n}"
        for n in range(40)
    )
    (devtool / "PROJECT_LEDGER.md").write_text(
        f"# Project Ledger\n\n## Milestones\n{milestones}\n", encoding="utf-8"
    )
    (devtool / "state" / "demo.md").write_text(
        "# Active Epic: demo\n"
        "- Role: programmer | Updated: 2026-12-02 01:00\n\n"
        "## Recent Decisions Locked:\n- Keep the fixture small\n\n"
        "## Repo/Task Status:\n- In progress\n\n"
        "## Next Immediate Step:\n- Continue task execution\n",
        encoding="utf-8",
    )


def _run_resume(
    repo: Path, home_dir: Path, *args: str
) -> subprocess.CompletedProcess[str]:
    home_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.pop("AGY_PROFILE", None)
    env.pop("ANTIGRAVITY_PROFILE", None)
    env.update(
        {
            "HOME": str(home_dir),
            "REAL_HOME": str(home_dir),
            "WORKSPACE_ROOT": str(repo),
            "USER": "testuser",
            "GIT_CONFIG_GLOBAL": "/dev/null",
        }
    )
    return subprocess.run(
        [sys.executable, str(RESUME_SCRIPT), *args],
        cwd=str(repo),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _load_resume_module(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    name = "_lte_resume_context"
    spec = importlib.util.spec_from_file_location(name, RESUME_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return _init_repo(tmp_path / "repo")


@pytest.fixture
def home_dir(tmp_path: Path) -> Path:
    return tmp_path / "home"


class TestLteLeanOutput_Integration:
    """Tier C1 scenarios for the lean default output of resume_context.py."""

    def test_lte_hp_03_default_output_is_compact(
        self, repo: Path, home_dir: Path
    ) -> None:
        """[LTE-HP-03] resume_context prints the compact summary by default and the full output on request."""
        _seed_ledger_and_state(repo)

        default = _run_resume(repo, home_dir)
        compact = _run_resume(repo, home_dir, "--compact")
        full = _run_resume(repo, home_dir, "--full")

        for proc in (default, compact, full):
            assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
        assert default.stdout == compact.stdout
        assert len(default.stdout.encode("utf-8")) < DEFAULT_OUTPUT_MAX_BYTES
        for title in FULL_SECTION_TITLES:
            assert title in full.stdout
            assert title not in default.stdout

    def test_lte_hp_03_default_path_migrates_legacy_storage(
        self, repo: Path, home_dir: Path
    ) -> None:
        """[LTE-HP-03] The compact default path still migrates legacy flat state and log files."""
        devtool = repo / ".devtool"
        devtool.mkdir(parents=True, exist_ok=True)
        (devtool / "assistant_state.md").write_text(
            "Legacy state info before partitioning\n", encoding="utf-8"
        )
        (devtool / "activity_stream.log").write_text(
            "[2026-10-29 10:00] [repo/legacy] Legacy log line 1\n", encoding="utf-8"
        )

        proc = _run_resume(repo, home_dir)

        assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
        migrated_state = devtool / "state" / "general.md"
        migrated_log = devtool / "logs" / "activity_general.log"
        assert "Legacy state info" in migrated_state.read_text(encoding="utf-8")
        assert "Legacy log line 1" in migrated_log.read_text(encoding="utf-8")

    def test_lte_hp_03_default_path_syncs_window_title(
        self, repo: Path, home_dir: Path
    ) -> None:
        """[LTE-HP-03] The compact default path still synchronizes the IDE window title."""
        proc = _run_resume(repo, home_dir)

        assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
        settings = repo / ".vscode" / "settings.json"
        assert settings.is_file()
        assert "window.title" in settings.read_text(encoding="utf-8")

    def test_lte_hp_03_default_path_runs_side_effects_before_rendering(
        self, repo: Path, home_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[LTE-HP-03] The compact default path migrates storage, then syncs the title, then renders."""
        _seed_ledger_and_state(repo)
        module = _load_resume_module(monkeypatch)
        calls: list[str] = []
        migrated: list[Path] = []

        def record_migration(devtool_dir: Path) -> None:
            calls.append("migrate")
            migrated.append(devtool_dir.resolve())

        def record_render(*_args: object, **_kwargs: object) -> str:
            calls.append("render")
            return "compact"

        monkeypatch.setattr(module, "migrate_legacy_storage", record_migration)
        monkeypatch.setattr(
            module, "sync_window_title", lambda *_a, **_k: calls.append("title")
        )
        monkeypatch.setattr(module, "build_compact_context", record_render)
        monkeypatch.chdir(repo)
        monkeypatch.setenv("HOME", str(home_dir))
        monkeypatch.setenv("REAL_HOME", str(home_dir))
        monkeypatch.setenv("WORKSPACE_ROOT", str(repo))
        monkeypatch.setattr(sys, "argv", [str(RESUME_SCRIPT)])

        module.main()

        assert calls == ["migrate", "title", "render"]
        assert migrated == [(repo / ".devtool").resolve()]

    def test_lte_hp_04_state_writing_modes_print_one_line(
        self, repo: Path, home_dir: Path
    ) -> None:
        """[LTE-HP-04] State-writing modes print one line."""
        invocations = [
            ("--state", "--epic", "demo", "--status", "S"),
            ("--gate", "1", "--epic", "demo", "--approved", "A"),
            ("--checkpoint", "subagent_returned", "--epic", "demo"),
            (
                "--pending-decision",
                "D",
                "--decision-kind",
                "blocker",
                "--epic",
                "demo",
            ),
            ("--clear-decision", "--epic", "demo"),
        ]

        for args in invocations:
            proc = _run_resume(repo, home_dir, *args)
            assert proc.returncode == 0, f"{args}: stderr={proc.stderr}"
            assert len(proc.stdout.splitlines()) == 1, f"{args}: stdout={proc.stdout!r}"

        with_role = _run_resume(
            repo,
            home_dir,
            "--state",
            "--epic",
            "demo",
            "--status",
            "S",
            "--role",
            "orchestrator",
        )
        assert with_role.returncode == 0, f"stderr={with_role.stderr}"
        assert with_role.stdout == "Recorded state for epic 'demo'\n"

    def test_lte_hp_04_role_banner_moves_to_stderr_for_state_writing_modes(
        self, repo: Path, home_dir: Path
    ) -> None:
        """[LTE-HP-04] The role banner is kept on stderr when a state-writing mode runs with --role."""
        proc = _run_resume(
            repo,
            home_dir,
            "--checkpoint",
            "subagent_returned",
            "--epic",
            "demo",
            "--role",
            "orchestrator",
        )

        assert proc.returncode == 0, f"stderr={proc.stderr}"
        assert (
            proc.stdout == "Recorded checkpoint 'subagent_returned' for epic 'demo'\n"
        )
        assert "Role 2.2 Orchestrator" in proc.stderr

    def test_lte_ec_04_full_and_compact_are_mutually_exclusive(
        self, repo: Path, home_dir: Path
    ) -> None:
        """[LTE-EC-04] The compact alias and the full flag cannot be combined."""
        proc = _run_resume(repo, home_dir, "--full", "--compact")

        assert proc.returncode == 2
        assert "not allowed with argument" in proc.stderr
