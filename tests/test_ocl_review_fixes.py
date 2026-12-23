"""Integration tests for the review fixes of `obs-close-epic` and the landed-epic report.

Every test builds its git repository and its observation log under `tmp_path`.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
OBS_TOOLS_SCRIPT = REPO_ROOT / "scripts" / "observation_log_tools.py"

HEADER = "| Observation | Outcome | Still open |\n| :--- | :--- | :--- |"
PREFIX = "obs-close-epic: "


def _entry(obs_id: int) -> str:
    return (
        "---\n"
        f"id: {obs_id}\n"
        f"title: Entry {obs_id}\n"
        "status: open\n"
        "type: internal\n"
        "skill: [dev-lifecycle]\n"
        "proposes_skill: []\n"
        'siblings_checked: "dev-lifecycle-core: dev-lifecycle - shared"\n'
        "area: Observation tooling\n"
        "date: 2026-12-23\n"
        "session_context: Unit test context\n"
        "parked_until:\n"
        "resolved:\n"
        "resolution:\n"
        'reference: "scripts/observation_log_tools.py:1306"\n'
        "---\n\n"
        "**Issue:** Keep body verbatim.\n"
    )


def _table(*rows: Sequence[str]) -> str:
    lines = ["| " + " | ".join(cells) + " |" for cells in rows]
    return "\n".join([HEADER, *lines])


def _hld(name: str, status: str, section_body: str) -> str:
    return (
        f"# {name} High-Level Design\n\n"
        "## Meta Data\n\n"
        f"- **Epic name**: `{name}`\n"
        f"- **Status**: {status}\n\n"
        "## Observations Addressed\n\n"
        f"{section_body}\n\n"
        "## Rollout\n\nHow it ships.\n"
    )


def _clean_env(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return the environment of a command: no ambient git variables, no pinned log."""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("GIT_")
        and key not in {"D3NEXUS_OBS_LOG", "D3NEXUS_OBS_DIR"}
    }
    env.update(extra or {})
    return env


@dataclass(frozen=True)
class _Workspace:
    """A git repository on branch `main` and an observation log, both under tmp_path."""

    repo: Path
    log_dir: Path

    def git(self, *args: str) -> str:
        proc = subprocess.run(
            ["git", *args],
            cwd=self.repo,
            env=_clean_env(),
            capture_output=True,
            text=True,
            check=True,
        )
        return proc.stdout.strip()

    def commit_hld(self, text: str, *, name: str = "demo.md") -> None:
        path = self.repo / ".devtool" / "epic" / "demo" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "Add the demo HLD")

    def close_epic(
        self, *args: str, env: Mapping[str, str] | None = None, log_dir: bool = True
    ) -> subprocess.CompletedProcess[str]:
        cmd = [sys.executable, str(OBS_TOOLS_SCRIPT), "close-epic", "demo", *args]
        if log_dir:
            cmd += ["--log-dir", str(self.log_dir)]
        return subprocess.run(
            cmd,
            cwd=self.repo,
            env=_clean_env(env),
            capture_output=True,
            text=True,
            check=False,
        )

    def snapshot(self) -> dict[str, bytes]:
        """Every file under the log, by relative name, with its bytes."""
        return {
            str(p.relative_to(self.log_dir)): p.read_bytes()
            for p in sorted(self.log_dir.rglob("*"))
            if p.is_file()
        }


def _workspace(root: Path, entries: Mapping[str, str]) -> _Workspace:
    repo = root / "repo"
    repo.mkdir(parents=True)
    ws = _Workspace(repo=repo, log_dir=root / "obs" / "observation-log")
    ws.git("init", "-q", "-b", "main")
    ws.git("config", "user.name", "Test Author")
    ws.git("config", "user.email", "author@example.invalid")
    ws.git("config", "commit.gpgsign", "false")
    (ws.log_dir / "archive").mkdir(parents=True)
    for name, text in entries.items():
        (ws.log_dir / name).write_text(text, encoding="utf-8")
    return ws


@pytest.fixture
def tools(monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleType]:
    """Load `observation_log_tools.py` by path, as the readiness and audit scripts do."""
    name = "obs_tools_ocl_review_fixes"
    spec = importlib.util.spec_from_file_location(name, OBS_TOOLS_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    yield module


def _assert_refused(
    proc: subprocess.CompletedProcess[str], ws: _Workspace, before: dict[str, bytes]
) -> None:
    """A refusal is exit 2, only `obs-close-epic: ` lines on stderr, and nothing written."""
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert proc.stderr.splitlines(), "a refusal writes at least one line to stderr"
    assert all(line.startswith(PREFIX) for line in proc.stderr.splitlines())
    assert "Traceback" not in proc.stderr
    assert ws.snapshot() == before


def test_empty_base_is_refused_and_never_defaults_to_the_current_branch(
    tmp_path: Path,
) -> None:
    """Finding F-02-0: `--base ""` is refused; only an absent --base defaults to the branch.

    Fails if `_landing_base` goes back to `if not base:` and treats an empty base as absent.
    """
    ws = _workspace(tmp_path, {"2600-open-entry.md": _entry(2600)})
    ws.commit_hld(_hld("demo", "Done", _table(("2600", "resolved", ""))))
    before = ws.snapshot()

    proc = ws.close_epic("--base", "")

    _assert_refused(proc, ws, before)
    assert f"{PREFIX}base is empty; pass the branch the epic landed on" in (
        proc.stderr.splitlines()
    )


def test_base_starting_with_a_dash_is_refused_and_never_read_as_a_git_option(
    tmp_path: Path,
) -> None:
    """Finding F-02-1: a base that starts with '-' is refused before any git command reads it.

    Fails if the base reaches `git show <base>:<path>` unchecked: git then reads
    `--output=<file>` as an option and writes the file.
    """
    ws = _workspace(tmp_path, {"2600-open-entry.md": _entry(2600)})
    ws.commit_hld(_hld("demo", "Done", _table(("2600", "resolved", ""))))
    sink = tmp_path / "sink"
    written = Path(f"{sink}:.devtool/epic/demo/demo.md")
    written.parent.mkdir(parents=True)
    before = ws.snapshot()

    proc = ws.close_epic(f"--base=--output={sink}")

    _assert_refused(proc, ws, before)
    assert not written.exists(), "git read the base as the option --output="
    assert f"{PREFIX}base '--output={sink}' starts with '-'; pass a branch name" in (
        proc.stderr.splitlines()
    )


@pytest.mark.parametrize("dry_run", [False, True], ids=["real-run", "dry-run"])
@pytest.mark.parametrize(
    "row",
    [("0", "resolved", ""), ("#0000", "partial", "Rest is open.")],
    ids=["resolved", "partial"],
)
def test_observation_id_zero_is_refused_with_exit_2_and_nothing_written(
    tmp_path: Path, row: tuple[str, str, str], dry_run: bool
) -> None:
    """Finding F-02-4: id 0 in the table is a refusal, not a traceback, even with a 0000 file.

    Fails if the id check is removed and `close_observations` raises its uncaught
    ValueError (exit 1) or the partial id gets a status note.
    """
    ws = _workspace(
        tmp_path,
        {"0000-zero-entry.md": _entry(0), "2600-open-entry.md": _entry(2600)},
    )
    ws.commit_hld(_hld("demo", "Done", _table(("2600", "resolved", ""), row)))
    before = ws.snapshot()

    proc = ws.close_epic("--base", "main", *(["--dry-run"] if dry_run else []))

    _assert_refused(proc, ws, before)
    assert f"{PREFIX}Invalid observation ID: 0" in proc.stderr.splitlines()
    assert proc.stdout == ""


@pytest.mark.parametrize(
    "root_exists", [False, True], ids=["root-missing", "no-observation-log-folder"]
)
def test_close_epic_refuses_when_the_declared_rows_meet_an_unresolvable_log(
    tmp_path: Path, root_exists: bool
) -> None:
    """Finding F-02-2: step 7, rows declared but the log cannot be resolved, is a refusal.

    Fails if `_checked_log_dir` stops turning the FileNotFoundError of
    `validate_resolved_log_dir` into a refusal (exit 1 with a traceback), or if the
    log is resolved after the id checks (the message would then be about the id).
    """
    ws = _workspace(tmp_path, {})
    ws.commit_hld(_hld("demo", "Done", _table(("2600", "resolved", ""))))
    obs_dir = tmp_path / "no-such-folder"
    if root_exists:
        obs_dir.mkdir()
    expected = obs_dir / "observation-log"
    message = (
        f"invalid D3NEXUS_OBS_DIR (missing 'observation-log/' subdirectory): {expected}"
        if root_exists
        else f"invalid D3NEXUS_OBS_DIR (root directory not found): {obs_dir} "
        f"(expected {expected})"
    )
    before_tree = sorted(p.name for p in tmp_path.iterdir())

    proc = ws.close_epic(
        "--base", "main", env={"D3NEXUS_OBS_DIR": str(obs_dir)}, log_dir=False
    )

    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert proc.stderr.splitlines() == [f"{PREFIX}{message}"]
    assert proc.stdout == ""
    assert sorted(p.name for p in tmp_path.iterdir()) == before_tree
    assert not expected.exists()


def test_landed_epic_report_reads_the_plain_hld_name_before_the_legacy_one(
    tmp_path: Path, tools: ModuleType
) -> None:
    """Finding F-03-0: with `<epic>.md` and `<epic>.en.md` both present, `<epic>.md` is read.

    Fails if `landed_epic_warnings` tries `<epic>.en.md` before `<epic>.md`: the report
    would then name #2601 instead of #2600.
    """
    log_dir = tmp_path / "obs" / "observation-log"
    (log_dir / "archive").mkdir(parents=True)
    for obs_id in (2600, 2601):
        (log_dir / f"{obs_id}-entry.md").write_text(_entry(obs_id), encoding="utf-8")
    epic = tmp_path / "repo" / ".devtool" / "epic" / "both"
    epic.mkdir(parents=True)
    (epic / "both.md").write_text(
        _hld("both", "Done", _table(("2600", "resolved", ""))), encoding="utf-8"
    )
    (epic / "both.en.md").write_text(
        _hld("both", "Done", _table(("2601", "resolved", ""))), encoding="utf-8"
    )

    warnings = tools.landed_epic_warnings(tmp_path / "repo", log_dir)

    assert warnings == [
        "  WARN landed epic both lists #2600 as resolved "
        "but it is open: run d3nexus obs-close-epic both"
    ]
