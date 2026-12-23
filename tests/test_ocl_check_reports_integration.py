"""Integration tests for the landed-epic and staged-batch reports of `obs-check`.

Covers: OCL-HP-03, OCL-EC-03, OCL-ST-03, OCL-AR-03, OCL-FR-03.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
OBS_TOOLS_SCRIPT = REPO_ROOT / "scripts" / "observation_log_tools.py"

BATCH = "2026-11-18"
LOG_DIR = "skill-observations/observation-log"
HEADER = "| Observation | Outcome | Still open |\n| :--- | :--- | :--- |"
OK_LINE = "  ok   checked {count} active observation files"


def _landed_line(epic: str, obs_id: int) -> str:
    return (
        f"  WARN landed epic {epic} lists #{obs_id:04d} as resolved "
        f"but it is open: run d3nexus obs-close-epic {epic}"
    )


def _batch_age_line(batch: str = BATCH) -> str:
    days = (date.today() - date.fromisoformat(batch)).days
    return f"  WARN staged batch {batch} is {days} days old"


def _entry(obs_id: int, *, status: str = "open") -> str:
    return (
        "---\n"
        f"id: {obs_id}\n"
        f"title: Entry {obs_id}\n"
        f"status: {status}\n"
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
        'reference: "scripts/observation_log_tools.py:1599"\n'
        "---\n\n"
        "**Issue:** Keep body verbatim.\n"
    )


def _table(*rows: Sequence[str]) -> str:
    """Return the section body: the header, one separator and one line per row."""
    lines = ["| " + " | ".join(cells) + " |" for cells in rows]
    return "\n".join([HEADER, *lines])


def _hld(name: str, status: str, section_body: str | None) -> str:
    """Return an HLD whose Observations Addressed section sits between two others."""
    text = (
        f"# {name} High-Level Design\n\n"
        "## Meta Data\n\n"
        f"- **Epic name**: `{name}`\n"
        f"- **Status**: {status}\n\n"
        "## Overview\n\nWhat the epic does.\n"
    )
    if section_body is not None:
        text += f"\n## Observations Addressed\n\n{section_body}\n"
    return text + "\n## Rollout\n\nHow it ships.\n"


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


def _run(
    cwd: Path, *args: str, env: Mapping[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Run `observation_log_tools.py` in `cwd`; the caller names the log."""
    return subprocess.run(
        [sys.executable, str(OBS_TOOLS_SCRIPT), *args],
        cwd=cwd,
        env=_clean_env(env),
        capture_output=True,
        text=True,
        check=False,
    )


@dataclass(frozen=True)
class _Workspace:
    """A git repository whose `skill-observations/observation-log/` sits inside it, under tmp_path."""

    repo: Path

    @property
    def log_dir(self) -> Path:
        return self.repo / LOG_DIR

    def git(self, *args: str, when: str | None = None) -> str:
        extra = {"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when} if when else {}
        proc = subprocess.run(
            ["git", *args],
            cwd=self.repo,
            env=_clean_env(extra),
            capture_output=True,
            text=True,
            check=True,
        )
        return proc.stdout.strip()

    def run(
        self, *args: str, env: Mapping[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        return _run(self.repo, *args, env=env)

    def add_entry(self, obs_id: int, *, status: str = "open") -> None:
        path = self.log_dir / f"{obs_id}-entry-{obs_id}.md"
        path.write_text(_entry(obs_id, status=status), encoding="utf-8")

    def add_archived_entry(self, obs_id: int) -> None:
        path = self.log_dir / "archive" / f"{obs_id}-entry-{obs_id}.md"
        path.write_text(_entry(obs_id, status="actioned"), encoding="utf-8")

    def add_epic(
        self, name: str, status: str, section_body: str | None, *, file: str = ""
    ) -> None:
        path = self.repo / ".devtool" / "epic" / name / (file or f"{name}.md")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_hld(name, status, section_body), encoding="utf-8")

    def commit_skill(self, name: str, text: str, when: str) -> None:
        skill = self.repo / "skills" / name / "SKILL.md"
        skill.parent.mkdir(parents=True, exist_ok=True)
        skill.write_text(text, encoding="utf-8")
        self.git("add", f"skills/{name}")
        self.git("commit", "-q", "-m", f"Write {name}", when=when)

    def stage_batch(self, batch: str, *skills: str) -> None:
        """Create the untracked staged folder `skill-updates/<batch>/<skill>/`."""
        for skill in skills:
            folder = self.repo / "skill-observations" / "skill-updates" / batch / skill
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text("staged\n", encoding="utf-8")


def _workspace(root: Path) -> _Workspace:
    repo = root / "repo"
    repo.mkdir(parents=True)
    ws = _Workspace(repo)
    ws.git("init", "-q", "-b", "main")
    ws.git("config", "user.name", "Test Author")
    ws.git("config", "user.email", "author@example.invalid")
    ws.git("config", "commit.gpgsign", "false")
    (ws.log_dir / "archive").mkdir(parents=True)
    return ws


@pytest.fixture
def tools(monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleType]:
    """Load `observation_log_tools.py` by path, as the readiness and audit scripts do."""
    name = "obs_tools_ocl_task_03"
    spec = importlib.util.spec_from_file_location(name, OBS_TOOLS_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    yield module


def test_ocl_hp_03_obs_check_warns_for_open_id_of_done_epic(tmp_path: Path) -> None:
    """[OCL-HP-03] obs-check warns for an open observation that a Done epic lists as resolved, before the summary line."""
    ws = _workspace(tmp_path)
    ws.add_entry(2600)
    ws.add_epic("demo", "Done", _table(("2600", "resolved", "")))

    proc = ws.run(
        "obs-check", env={"D3NEXUS_OBS_DIR": str(ws.repo / "skill-observations")}
    )

    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    assert _landed_line("demo", 2600) in lines
    assert OK_LINE.format(count=1) in lines
    assert lines.index(_landed_line("demo", 2600)) < lines.index(
        OK_LINE.format(count=1)
    )


def test_ocl_ec_03_obs_check_gives_no_warning_for_cases_that_are_not_a_missed_close(
    tmp_path: Path,
) -> None:
    """[OCL-EC-03] obs-check names only the lowercase-done epic among five that are not a missed close."""
    ws = _workspace(tmp_path)
    for obs_id in (2600, 2601, 2603):
        ws.add_entry(obs_id)
    ws.add_archived_entry(2602)
    ws.add_epic("nosection", "Done", None)
    ws.add_epic("inflight", "In Progress", _table(("2600", "resolved", "")))
    ws.add_epic("partialonly", "Done", _table(("2601", "partial", "Rest is open.")))
    ws.add_epic("archived", "Done", _table(("2602", "resolved", "")))
    ws.add_epic("lowercase", "done", _table(("2603", "resolved", "")))

    proc = ws.run("obs-check", "--log-dir", LOG_DIR)

    assert proc.returncode == 0, proc.stderr
    landed = [line for line in proc.stdout.splitlines() if "landed epic" in line]
    assert landed == [_landed_line("lowercase", 2603)]


def test_ocl_ec_03_landed_epic_warnings_read_the_legacy_name_and_skip_what_has_no_hld(
    tmp_path: Path, tools: ModuleType
) -> None:
    """[OCL-EC-03] the legacy .en.md name is read, a folder without an HLD is skipped, and no repository gives no warning."""
    ws = _workspace(tmp_path)
    ws.add_entry(2600)
    ws.add_entry(2601)
    ws.add_epic(
        "legacy",
        "Done (landed)",
        _table(("#2600", "resolved", "")),
        file="legacy.en.md",
    )
    ws.add_epic("both", "Done", _table(("2601", "resolved", "")))
    (ws.repo / ".devtool" / "epic" / "empty").mkdir()

    warnings = tools.landed_epic_warnings(ws.repo, ws.log_dir)

    assert warnings == [_landed_line("both", 2601), _landed_line("legacy", 2600)]
    assert tools.landed_epic_warnings(None, ws.log_dir) == []
    assert tools.landed_epic_warnings(tmp_path, ws.log_dir) == []


def test_ocl_st_03_obs_check_reports_batch_age_and_names_only_the_skill_changed_later(
    tmp_path: Path,
) -> None:
    """[OCL-ST-03] obs-check reports the age of a staged batch and names only the staged skill whose live directory changed on a later day."""
    ws = _workspace(tmp_path)
    ws.add_entry(2600)
    ws.commit_skill("alpha", "alpha v1\n", "2026-11-10T12:00:00")
    ws.commit_skill("beta", "beta v1\n", "2026-11-10T12:00:00")
    ws.commit_skill("alpha", "alpha v2\n", "2026-11-20T12:00:00")
    ws.stage_batch(BATCH, "alpha", "beta", "gamma")

    proc = ws.run("obs-check", "--log-dir", LOG_DIR)

    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    assert _batch_age_line() in lines
    assert (
        f"  WARN staged batch {BATCH}: live skills/alpha changed after staging" in lines
    )
    assert not [
        line for line in lines if "skills/beta" in line or "skills/gamma" in line
    ]
    assert OK_LINE.format(count=1) in lines


def test_ocl_st_03_staged_batch_warnings_count_days_from_the_given_day_in_sorted_order(
    tmp_path: Path, tools: ModuleType
) -> None:
    """[OCL-ST-03] the age of each batch is counted from `today`, and batches come in sorted order."""
    log_dir = tmp_path / "obs" / "observation-log"
    log_dir.mkdir(parents=True)
    for batch in ("2026-12-01", BATCH):
        (tmp_path / "obs" / "skill-updates" / batch / "alpha").mkdir(parents=True)

    warnings = tools.staged_batch_warnings(log_dir, today=date(2026, 12, 23))

    assert warnings == [
        "  WARN staged batch 2026-11-18 is 35 days old",
        "  WARN staged batch 2026-12-01 is 22 days old",
    ]
    assert (
        tools.staged_batch_warnings(
            tmp_path / "none" / "observation-log", today=date(2026, 12, 23)
        )
        == []
    )


def test_ocl_ar_03_new_warnings_belong_to_obs_check_only_and_never_change_an_exit_code(
    tmp_path: Path,
) -> None:
    """[OCL-AR-03] check --warn-only prints neither new line and exits 0; obs-check prints both and exits 1 for the invalid status only."""
    ws = _workspace(tmp_path)
    ws.add_entry(2600)
    ws.add_entry(2601, status="bogus")
    ws.add_epic("demo", "Done", _table(("2600", "resolved", "")))
    ws.stage_batch(BATCH, "alpha")

    warn_only = ws.run("check", "--warn-only", "--log-dir", LOG_DIR)
    strict = ws.run("obs-check", "--log-dir", LOG_DIR)

    assert warn_only.returncode == 0, warn_only.stderr
    assert "landed epic" not in warn_only.stdout
    assert "staged batch" not in warn_only.stdout
    assert strict.returncode == 1, strict.stderr
    lines = strict.stdout.splitlines()
    assert [line for line in lines if "landed epic" in line] == [
        _landed_line("demo", 2600)
    ]
    assert [line for line in lines if "staged batch" in line] == [_batch_age_line()]
    failures = [line for line in lines if line.startswith("  FAIL")]
    assert (
        len(failures) == 1
        and "2601-entry-2601.md: invalid status 'bogus'" in failures[0]
    )


def test_ocl_fr_03_obs_check_survives_malformed_table_log_outside_git_and_non_batch_folders(
    tmp_path: Path,
) -> None:
    """[OCL-FR-03] a malformed table, a log outside git and folders that are not batches give warnings only and exit 0."""
    ws = _workspace(tmp_path)
    ws.add_epic("broken", "Done", _table(("2600", "fixed", "")))
    ws.commit_skill("alpha", "alpha v1\n", "2026-11-18T23:00:00")
    ws.stage_batch(BATCH, "alpha")
    staging = ws.repo / "skill-observations" / "skill-updates"
    (staging / "PENDING.md").write_text("pending\n", encoding="utf-8")
    (staging / "notes").mkdir()
    outside = tmp_path / "outside"
    (outside / "observation-log").mkdir(parents=True)
    (outside / "skill-updates" / BATCH / "alpha").mkdir(parents=True)

    first = ws.run("obs-check", "--log-dir", LOG_DIR)
    second = _run(
        outside,
        "obs-check",
        "--log-dir",
        str(outside / "observation-log"),
        env={"GIT_CEILING_DIRECTORIES": str(tmp_path)},
    )

    assert first.returncode == 0, first.stderr
    first_lines = first.stdout.splitlines()
    assert (
        "  WARN landed epic broken: malformed Observations Addressed table"
        in first_lines
    )
    assert _batch_age_line() in first_lines
    for text in ("changed after staging", "notes", "PENDING"):
        assert text not in first.stdout
    assert second.returncode == 0, second.stderr
    assert [line for line in second.stdout.splitlines() if "WARN" in line] == [
        _batch_age_line()
    ]


def test_ocl_fr_03_staged_folder_with_an_impossible_date_is_not_a_batch(
    tmp_path: Path,
) -> None:
    """[OCL-FR-03] a folder named like a date that is not on the calendar is ignored."""
    ws = _workspace(tmp_path)
    ws.stage_batch("2026-13-45", "alpha")
    ws.stage_batch(BATCH, "alpha")

    proc = ws.run("obs-check", "--log-dir", LOG_DIR)

    assert proc.returncode == 0, proc.stderr
    assert [line for line in proc.stdout.splitlines() if "WARN" in line] == [
        _batch_age_line()
    ]
