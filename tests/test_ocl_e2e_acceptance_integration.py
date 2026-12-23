"""End-to-end acceptance tests for the observation closure loop, from the design skills to the close.

Covers: OCL-HP-06, OCL-EC-06, OCL-ST-06, OCL-AR-06, OCL-FR-06.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
import importlib.util
import os
from pathlib import Path
import re
import subprocess
import sys
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
OBS_TOOLS_SCRIPT = REPO_ROOT / "scripts" / "observation_log_tools.py"
RESUME_SCRIPT = REPO_ROOT / "scripts" / "resume_context.py"
VERIFY_SH = REPO_ROOT / "scripts" / "verify.sh"
FINISHING_SKILL = REPO_ROOT / "skills" / "finishing-a-development-branch" / "SKILL.md"
DESIGN_FILES = (
    REPO_ROOT / "skills" / "dev-brainstorming" / "SKILL.md",
    REPO_ROOT / "skills" / "dev-designer" / "SKILL.md",
    REPO_ROOT / "skills" / "dev-designer" / "references" / "task-template-examples.md",
)
THIS_EPIC_HLD = (
    REPO_ROOT
    / ".devtool"
    / "epic"
    / "observation_closure_loop"
    / "observation_closure_loop.md"
)

SECTION_61_ENTRY = re.compile(
    r'\(\s*"61",\s*"pytest",\s*"([^"]+)",\s*\d+,\s*(True|False)\s*\)'
)
DOC_ONLY_SUITES = frozenset(
    {
        "tests/test_ocl_references_integration.py",
        "tests/test_ocl_e2e_acceptance_integration.py",
    }
)
HEADER = "| Observation | Outcome | Still open |\n| :--- | :--- | :--- |"
SECTION = "## Observations Addressed"
LANDED_WARNING = re.compile(
    r"^  WARN landed epic (?P<epic>\S+) lists #2600 as resolved but it is open: "
    r"run d3nexus obs-close-epic (?P=epic)$"
)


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
        "---\n\n"
        "**Issue:** Keep body verbatim.\n"
    )


def _hld(status: str, *ids: int) -> str:
    """Return an HLD whose table lists each id as resolved."""
    rows = "\n".join(f"| {obs_id} | resolved |  |" for obs_id in ids)
    return (
        "# Demo High-Level Design\n\n"
        "## Meta Data\n\n"
        "- **Epic name**: `demo`\n"
        f"- **Status**: {status}\n\n"
        f"{SECTION}\n\n{HEADER}\n{rows}\n\n"
        "## Rollout\n\nHow it ships.\n"
    )


def _env(home: Path, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return the environment of a command: no git or profile variables, no pinned log."""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("GIT_")
        and key not in {"D3NEXUS_OBS_LOG", "D3NEXUS_OBS_DIR"}
        and key not in {"AGY_PROFILE", "ANTIGRAVITY_PROFILE"}
    }
    env.update({"HOME": str(home), "REAL_HOME": str(home)})
    env.update(extra or {})
    return env


@dataclass(frozen=True)
class _Workspace:
    """A git repository, a workspace for `resume_context.py` and an observation log, all under tmp_path."""

    repo: Path
    workspace: Path
    home: Path
    log_dir: Path

    @property
    def archive(self) -> Path:
        return self.log_dir / "archive"

    def git(self, *args: str) -> str:
        proc = subprocess.run(
            ["git", *args],
            cwd=self.repo,
            env=_env(self.home),
            capture_output=True,
            text=True,
            check=True,
        )
        return proc.stdout.strip()

    def commit_hld(self, text: str, message: str) -> None:
        path = self.repo / ".devtool" / "epic" / "demo" / "demo.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def start_epic_branch(self) -> None:
        """Commit the In Progress HLD on `main`, then the Done HLD on `epic/demo` and return to `main`."""
        self.commit_hld(_hld("In Progress", 2600), "Open the epic")
        self.git("checkout", "-q", "-b", "epic/demo")
        self.commit_hld(_hld("Done", 2600), "Complete the epic")
        self.git("checkout", "-q", "main")

    def merge_epic(self) -> None:
        self.git("merge", "--no-ff", "-q", "-m", "Merge epic/demo", "epic/demo")

    def obs(self, *args: str) -> subprocess.CompletedProcess[str]:
        """Run `observation_log_tools.py` in the repository against the temporary log."""
        return subprocess.run(
            [
                sys.executable,
                str(OBS_TOOLS_SCRIPT),
                *args,
                "--log-dir",
                str(self.log_dir),
            ],
            cwd=self.repo,
            env=_env(self.home),
            capture_output=True,
            text=True,
            check=False,
        )

    def resume(self, *args: str) -> subprocess.CompletedProcess[str]:
        """Run `resume_context.py` in the workspace; the log is pinned by `D3NEXUS_OBS_DIR`."""
        env = _env(
            self.home,
            {
                "WORKSPACE_ROOT": str(self.workspace),
                "D3NEXUS_OBS_DIR": str(self.log_dir.parent),
            },
        )
        return subprocess.run(
            [sys.executable, str(RESUME_SCRIPT), *args],
            cwd=self.workspace,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def record_epic(self) -> None:
        proc = self.resume(
            *(
                "--state",
                "--epic",
                "demo",
                "--decisions",
                "d",
                "--status",
                "in-progress",
            ),
            *("--next", "n"),
        )
        assert proc.returncode == 0, proc.stderr


def _workspace(root: Path, obs_ids: Sequence[int]) -> _Workspace:
    ws = _Workspace(
        repo=root / "repo",
        workspace=root / "workspace",
        home=root / "home",
        log_dir=root / "obs" / "observation-log",
    )
    for folder in (ws.repo, ws.workspace, ws.home, ws.archive):
        folder.mkdir(parents=True)
    ws.git("init", "-q", "-b", "main")
    ws.git("config", "user.name", "Test Author")
    ws.git("config", "user.email", "author@example.invalid")
    ws.git("config", "commit.gpgsign", "false")
    for obs_id in obs_ids:
        (ws.log_dir / f"{obs_id}-entry-{obs_id}.md").write_text(
            _entry(obs_id), encoding="utf-8"
        )
    return ws


@pytest.fixture
def tools(monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleType]:
    """Load `observation_log_tools.py` by path, as the readiness and audit scripts do."""
    name = "obs_tools_ocl_task_06"
    spec = importlib.util.spec_from_file_location(name, OBS_TOOLS_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    yield module


def _landed_lines(stdout: str) -> list[str]:
    return [line for line in stdout.splitlines() if "landed epic" in line]


def test_ocl_hp_06_section_61_registers_suites_and_epic_closes_end_to_end(
    tmp_path: Path,
) -> None:
    """[OCL-HP-06] Section 61 registers the six suites and an epic is closed end to end after its merge."""
    entries = SECTION_61_ENTRY.findall(VERIFY_SH.read_text(encoding="utf-8"))
    on_disk = sorted(
        p.relative_to(REPO_ROOT).as_posix()
        for p in (REPO_ROOT / "tests").glob("test_ocl_*_integration.py")
    )
    ws = _workspace(tmp_path, [2600])
    ws.start_epic_branch()
    ws.merge_epic()

    closed = ws.obs("close-epic", "demo", "--base", "main")
    check = ws.obs("obs-check")

    assert len(on_disk) == 6
    assert sorted(path for path, _flag in entries) == on_disk
    assert {path for path, flag in entries if flag == "True"} == DOC_ONLY_SUITES
    assert closed.returncode == 0, closed.stderr
    archived = next(ws.archive.glob("2600-*.md")).read_text(encoding="utf-8")
    assert "status: actioned\n" in archived
    assert check.returncode == 0, check.stderr
    assert _landed_lines(check.stdout) == []


def test_ocl_ec_06_finish_instructions_name_obs_close_epic_with_its_base(
    tmp_path: Path,
) -> None:
    """[OCL-EC-06] the finish instructions name obs-close-epic with its base and drop the close-obs comment."""
    ws = _workspace(tmp_path, [])
    ws.record_epic()

    finish = ws.resume("--emit-prompt", "finish", "--epic", "demo")
    brief = ws.resume(
        *("--emit-prompt", "brief", "--brief-role", "stage4-integrator"),
        *("--epic", "demo"),
    )

    skill = FINISHING_SKILL.read_text(encoding="utf-8")
    assert "obs-close-epic <epic_dir> --base <base>" in skill
    assert "Append --close-obs" not in skill
    assert finish.returncode == 0, finish.stderr
    assert "obs-close-epic" in finish.stdout
    assert brief.returncode == 0, brief.stderr
    assert "obs-close-epic" in brief.stdout


def test_ocl_st_06_skipped_close_is_reported_until_the_printed_command_runs(
    tmp_path: Path,
) -> None:
    """[OCL-ST-06] a skipped close is reported by obs-check until the printed command is run."""
    ws = _workspace(tmp_path, [2600])
    ws.start_epic_branch()
    ws.merge_epic()

    first = ws.obs("obs-check")
    warnings = _landed_lines(first.stdout)
    match = LANDED_WARNING.fullmatch(warnings[0]) if warnings else None
    assert match is not None, first.stdout
    closed = ws.obs("close-epic", match["epic"], "--base", "main")
    second = ws.obs("obs-check")

    assert first.returncode == 0, first.stderr
    assert len(warnings) == 1
    assert closed.returncode == 0, closed.stderr
    assert second.returncode == 0, second.stderr
    assert _landed_lines(second.stdout) == []


def test_ocl_ar_06_design_skills_require_the_table_and_this_epic_parses(
    tools: ModuleType,
) -> None:
    """[OCL-AR-06] the design skills require the table and this epic's own HLD parses with the shared parser."""
    texts = {path: path.read_text(encoding="utf-8") for path in DESIGN_FILES}

    addressed = tools.parse_observations_addressed(
        THIS_EPIC_HLD.read_text(encoding="utf-8")
    )

    for path, text in texts.items():
        assert SECTION in text, path
    assert addressed.declared is True
    assert addressed.resolved == (2505, 2506, 2509)
    assert addressed.partial == ()
    assert addressed.errors == ()


def test_ocl_fr_06_close_obs_still_works_and_close_epic_refuses_an_unlanded_epic(
    tmp_path: Path,
) -> None:
    """[OCL-FR-06] the explicit close-obs option still works and obs-close-epic refuses an epic that has not landed."""
    ws = _workspace(tmp_path, [2600, 2601])
    ws.record_epic()
    ws.commit_hld(_hld("In Progress", 2601), "Open the epic")
    ws.git("checkout", "-q", "-b", "epic/demo")
    ws.commit_hld(_hld("Done", 2601), "Complete the epic")
    ws.git("checkout", "-q", "main")

    explicit = ws.resume(
        *("--complete", "demo", "Milestone text", "--close-obs", "2600")
    )
    refused = ws.obs("close-epic", "demo", "--base", "main")

    assert explicit.returncode == 0, explicit.stderr
    archived = next(ws.archive.glob("2600-*.md")).read_text(encoding="utf-8")
    assert 'resolution: "Milestone text"\n' in archived
    assert refused.returncode == 2
    assert "Status" in refused.stderr
    assert list(ws.log_dir.glob("2601-*.md"))
    assert not list(ws.archive.glob("2601-*.md"))
