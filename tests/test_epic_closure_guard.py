"""An epic whose tasks are all done must not reach the base branch without being closed.

Four epics were merged with a raw `git merge --no-ff` and stayed "almost done" on the tasks
dashboard for days, because nothing refused the merge and nothing named the state afterwards.
Covers the shared detector (`_epic_closure.py`), `integrate_branch.py land`, the PreToolUse
command guard and the tasks dashboard.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
CLOSURE_PATH = (
    REPO_ROOT / "skills/dev-implementation/resources/scripts/_epic_closure.py"
)
LAND_PATH = (
    REPO_ROOT
    / "skills/finishing-a-development-branch/resources/scripts/integrate_branch.py"
)
GUARD_PATH = REPO_ROOT / "hooks" / "pre_tool_command_guard.py"
CHECK_TASKS_PATH = (
    REPO_ROOT / "skills" / "check-tasks" / "resources" / "scripts" / "check_tasks.py"
)
DASHBOARD_PATH = (
    REPO_ROOT / "skills/check-tasks/resources/dashboard/tasks_dashboard.html"
)
GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Test Dev",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test Dev",
    "GIT_COMMITTER_EMAIL": "test@example.com",
}


def _load(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(autouse=True)
def _isolated_git(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.delenv(key, raising=False)
    for key in ("D3NEXUS_ALLOW_OPEN_EPIC", "D3NEXUS_BYPASS_SAFE_RUNNER"):
        monkeypatch.delenv(key, raising=False)
    for key, value in GIT_ENV.items():
        monkeypatch.setenv(key, value)


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def commit(cwd: Path, files: dict[str, str], message: str) -> str:
    for rel, content in files.items():
        target = cwd / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        git(cwd, "add", "--", rel)
    git(cwd, "commit", "-q", "-m", message)
    return git(cwd, "rev-parse", "HEAD")


def task(epic: str, status: str) -> str:
    return f'---\nid: "task"\nstatus: "{status}"\nepic: "{epic}"\n---\n\n# Task\n'


def epic_files(
    slug: str, *statuses: str, hld: str | None = "In Progress"
) -> dict[str, str]:
    root = f".devtool/epic/{slug}"
    files = {
        f"{root}/task_{n:02d}_x.md": task(slug, status)
        for n, status in enumerate(statuses, start=1)
    }
    if hld is not None:
        files[f"{root}/{slug}.md"] = f"# {slug}\n\n- **Status**: {hld}\n"
    return files


LEDGER_ROW = "- **[2026-12-25] {slug}**: Shipped.\n"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    main = (tmp_path / "main").resolve()
    main.mkdir()
    git(main, "init", "-q", "-b", "develop")
    commit(
        main,
        {"src/app.py": "x = 1\n", ".devtool/PROJECT_LEDGER.md": "# Ledger\n\n"},
        "Initial commit",
    )
    return main


def branch(main: Path, name: str, files: dict[str, str]) -> str:
    """Create `name` off `develop` with one commit, and return to `develop`."""
    git(main, "checkout", "-q", "-b", name, "develop")
    sha = commit(main, files, "Work")
    git(main, "checkout", "-q", "develop")
    return sha


class TestDetector:
    @pytest.fixture
    def closure(self) -> Any:
        return _load("_epic_closure", CLOSURE_PATH)

    def test_names_an_epic_whose_tasks_are_done_but_which_is_not_closed(
        self, closure: Any, repo: Path
    ) -> None:
        branch(repo, "feature/demo", epic_files("demo_epic", "done", "done"))
        assert closure.newly_open_epics(repo, "develop", "feature/demo") == [
            "demo_epic"
        ]

    @pytest.mark.parametrize(
        "files",
        [
            pytest.param(epic_files("demo", "done", "in-progress"), id="task-open"),
            pytest.param(epic_files("demo", "backlog", "backlog"), id="only-planned"),
            pytest.param(
                epic_files("demo", "cancelled", "cancelled"), id="nothing-done"
            ),
            pytest.param(epic_files("demo", "done", hld="Done"), id="hld-done"),
            pytest.param(
                epic_files("demo", "done", hld="Done (2026-12-25)"), id="hld-dated"
            ),
            pytest.param(epic_files("demo", "done", hld="Abandoned"), id="abandoned"),
            pytest.param(
                {
                    **epic_files("demo-epic", "done"),
                    ".devtool/PROJECT_LEDGER.md": LEDGER_ROW.format(slug="demo_epic"),
                },
                id="ledger-row-with-the-other-separator",
            ),
            pytest.param(
                {
                    **epic_files("demo", "done"),
                    ".devtool/features/task_02_y.md": task("demo", "review"),
                },
                id="open-card-on-the-board",
            ),
            pytest.param({"src/new.py": "y = 2\n"}, id="no-epic"),
        ],
    )
    def test_stays_silent(
        self, closure: Any, repo: Path, files: dict[str, str]
    ) -> None:
        branch(repo, "feature/demo", files)
        assert closure.newly_open_epics(repo, "develop", "feature/demo") == []

    def test_cancelled_tasks_do_not_hide_a_finished_epic(
        self, closure: Any, repo: Path
    ) -> None:
        branch(repo, "feature/demo", epic_files("demo", "done", "cancelled"))
        assert closure.newly_open_epics(repo, "develop", "feature/demo") == ["demo"]

    def test_an_epic_that_was_already_open_on_the_base_is_not_blamed_on_the_branch(
        self, closure: Any, repo: Path
    ) -> None:
        commit(repo, epic_files("old", "done"), "Merged earlier without closing")
        branch(repo, "feature/demo", {"src/new.py": "y = 2\n"})
        assert closure.newly_open_epics(repo, "develop", "feature/demo") == []
        assert closure.open_epics(repo, "develop") == ["old"]

    def test_a_branch_behind_the_closing_commit_is_not_blamed(
        self, closure: Any, repo: Path
    ) -> None:
        commit(repo, epic_files("demo", "in-progress"), "Plan")
        branch(repo, "feature/late", epic_files("demo", "done"))
        commit(repo, epic_files("demo", "done", hld="Done"), "Close demo")
        assert closure.newly_open_epics(repo, "develop", "feature/late") == []

    def test_names_a_new_standalone_design_that_ships_code_without_a_ledger_row(
        self, closure: Any, repo: Path
    ) -> None:
        design = "docs/superpowers/specs/2026-12-20-cool-tool-design.md"
        plan = "docs/superpowers/plans/2026-12-20-cool-tool.md"
        branch(
            repo,
            "feature/tool",
            {design: "# D\n", plan: "# P\n", "src/tool.py": "z = 3\n"},
        )
        found = closure.unrecorded_designs(repo, "develop", "feature/tool")
        assert found == ["cool-tool"]

    @pytest.mark.parametrize(
        "extra",
        [
            pytest.param({}, id="design-only"),
            pytest.param(
                {
                    "src/tool.py": "z = 3\n",
                    ".devtool/PROJECT_LEDGER.md": LEDGER_ROW.format(slug="cool_tool"),
                },
                id="recorded",
            ),
            pytest.param(
                {"src/tool.py": "z = 3\n", **epic_files("cool_tool", "backlog")},
                id="belongs-to-an-epic",
            ),
        ],
    )
    def test_does_not_nag_about_a_standalone_design(
        self, closure: Any, repo: Path, extra: dict[str, str]
    ) -> None:
        design = "docs/superpowers/specs/2026-12-20-cool-tool-design.md"
        branch(repo, "feature/tool", {design: "# D\n", **extra})
        assert closure.unrecorded_designs(repo, "develop", "feature/tool") == []


class TestLand:
    def _land(self, main: Path, name: str, *extra: str) -> tuple[int, dict, str]:
        git(main, "checkout", "-q", name)
        result = subprocess.run(
            [
                sys.executable,
                str(LAND_PATH),
                "land",
                "--no-fetch",
                "--verified",
                git(main, "rev-parse", name),
                "--title",
                "[DEMO] Merge the demo epic",
                "--format",
                "json",
                *extra,
            ],
            cwd=main,
            capture_output=True,
            text=True,
            check=False,
        )
        report = json.loads(result.stdout) if result.stdout.strip() else {}
        return result.returncode, report, result.stderr

    def test_refuses_an_epic_that_is_not_closed(self, repo: Path) -> None:
        branch(repo, "feature/demo", epic_files("demo", "done"))
        before = git(repo, "rev-parse", "develop")
        code, _, stderr = self._land(repo, "feature/demo")
        assert code == 3
        assert "demo" in stderr and "sync_task_status.py" in stderr
        assert "--allow-open-epic" in stderr
        assert git(repo, "rev-parse", "develop") == before

    def test_lands_the_epic_once_it_is_closed(self, repo: Path) -> None:
        branch(repo, "feature/demo", epic_files("demo", "done", hld="Done"))
        code, report, stderr = self._land(repo, "feature/demo")
        assert code == 0, stderr
        assert report["warnings"] == []

    def test_the_override_names_the_epic_and_leaves_a_warning(self, repo: Path) -> None:
        branch(repo, "feature/demo", epic_files("demo_epic", "done"))
        code, _, _ = self._land(repo, "feature/demo", "--allow-open-epic", "other")
        assert code == 3
        code, report, stderr = self._land(
            repo, "feature/demo", "--allow-open-epic", "demo-epic"
        )
        assert code == 0, stderr
        assert any("demo_epic" in line for line in report["warnings"])

    def test_warns_about_a_standalone_design_without_a_ledger_row(
        self, repo: Path
    ) -> None:
        design = "docs/superpowers/specs/2026-12-20-cool-tool-design.md"
        branch(repo, "feature/tool", {design: "# D\n", "src/tool.py": "z = 3\n"})
        code, report, stderr = self._land(repo, "feature/tool")
        assert code == 0, stderr
        assert any(
            "cool-tool" in line and "--complete" in line for line in report["warnings"]
        )


class TestCommandGuard:
    def _run(self, payload: dict[str, Any], env: dict[str, str]) -> dict[str, Any]:
        proc = subprocess.run(
            [sys.executable, str(GUARD_PATH)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
            env={**os.environ, **env},
        )
        assert proc.returncode == 0, proc.stderr
        return json.loads(proc.stdout)

    def claude(self, command: str, cwd: Path, **env: str) -> dict[str, Any]:
        out = self._run(
            {
                "hook_event_name": "PreToolUse",
                "cwd": str(cwd),
                "tool_name": "Bash",
                "tool_input": {"command": command},
            },
            env,
        )
        return out.get("hookSpecificOutput", {})

    @pytest.fixture
    def open_epic(self, repo: Path) -> Path:
        branch(repo, "feature/demo", epic_files("demo", "done"))
        return repo

    @pytest.mark.parametrize(
        "command",
        [
            "git merge --no-ff feature/demo",
            "git merge --no-ff --no-commit feature/demo",
            'git merge --no-ff -m "[DEMO] Merge\n\n- one\n- two" feature/demo',
            "git merge feature/demo 2>&1 | tail -5",
            "git status && git -c core.editor=true merge -X ours feature/demo",
        ],
    )
    def test_blocks_a_raw_merge_of_an_open_epic(
        self, open_epic: Path, command: str
    ) -> None:
        out = self.claude(command, open_epic)
        assert out.get("permissionDecision") == "deny", out
        reason = out["permissionDecisionReason"]
        assert "demo" in reason and "finishing-a-development-branch" in reason

    def test_follows_the_directory_that_the_command_names(
        self, open_epic: Path, tmp_path: Path
    ) -> None:
        for command in (
            f"git -C {open_epic} merge feature/demo",
            f"cd {open_epic} && git merge feature/demo",
        ):
            out = self.claude(command, tmp_path)
            assert out.get("permissionDecision") == "deny", command

    @pytest.mark.parametrize("switch", ["checkout", "checkout -q", "switch"])
    def test_sees_a_base_branch_that_the_same_command_checks_out(
        self, open_epic: Path, switch: str
    ) -> None:
        git(open_epic, "checkout", "-q", "feature/demo")
        command = f"git {switch} develop && git merge --no-ff feature/demo"
        assert self.claude(command, open_epic).get("permissionDecision") == "deny"

    @pytest.mark.parametrize(
        "switch",
        [
            "checkout -b integration/wave",
            "checkout -b integration/wave develop",
            "switch -c integration/wave develop",
            "checkout feature/other",
        ],
    )
    def test_sees_a_working_branch_that_the_same_command_checks_out(
        self, open_epic: Path, switch: str
    ) -> None:
        git(open_epic, "branch", "feature/other", "develop")
        command = f"git {switch} && git merge --no-ff feature/demo"
        assert self.claude(command, open_epic) == {}

    @pytest.mark.parametrize(
        "first",
        [
            "git checkout src/app.py",
            "git checkout -- src/app.py",
            "git -C {other} checkout side",
        ],
    )
    def test_an_unrelated_checkout_does_not_hide_the_base_branch(
        self, open_epic: Path, tmp_path: Path, first: str
    ) -> None:
        other = tmp_path / "other"
        other.mkdir()
        git(other, "init", "-q", "-b", "side")
        commit(other, {"a.txt": "a\n"}, "Initial commit")
        command = first.format(other=other) + " && git merge feature/demo"
        assert self.claude(command, open_epic).get("permissionDecision") == "deny"

    def test_antigravity_gets_the_same_answer(self, open_epic: Path) -> None:
        out = self._run(
            {
                "cwd": str(open_epic),
                "toolCall": {
                    "name": "run_command",
                    "args": {"CommandLine": "git merge feature/demo"},
                },
            },
            {},
        )
        assert set(out) == {"decision", "reason"}
        assert out["decision"] == "deny"

    @pytest.mark.parametrize(
        "command",
        [
            "git merge --abort",
            "git merge --continue",
            "git merge no-such-branch",
            "git merge-base develop feature/demo",
            "git log --merges",
            "D3NEXUS_ALLOW_OPEN_EPIC=1 git merge --no-ff feature/demo",
        ],
    )
    def test_leaves_other_commands_alone(self, open_epic: Path, command: str) -> None:
        assert self.claude(command, open_epic) == {}

    def test_a_merge_into_a_working_branch_is_allowed(self, open_epic: Path) -> None:
        git(open_epic, "checkout", "-q", "-b", "integration/wave", "develop")
        assert self.claude("git merge --no-ff feature/demo", open_epic) == {}

    def test_a_closed_epic_merges_freely(self, repo: Path) -> None:
        branch(repo, "feature/demo", epic_files("demo", "done", hld="Done"))
        assert self.claude("git merge --no-ff feature/demo", repo) == {}

    def test_a_directory_without_git_fails_open(self, tmp_path: Path) -> None:
        assert self.claude("git merge feature/demo", tmp_path) == {}

    def test_reminds_about_a_standalone_design_without_deciding(
        self, repo: Path
    ) -> None:
        design = "docs/superpowers/specs/2026-12-20-cool-tool-design.md"
        branch(repo, "feature/tool", {design: "# D\n", "src/tool.py": "z = 3\n"})
        out = self.claude("git merge --no-ff feature/tool", repo)
        assert "permissionDecision" not in out
        assert "cool-tool" in out["additionalContext"]
        assert "--complete" in out["additionalContext"]


class TestDashboard:
    @pytest.fixture
    def check_tasks(self) -> Any:
        return _load("check_tasks_closure", CHECK_TASKS_PATH)

    @staticmethod
    def _entry(check_tasks: Any, repo: Path, slug: str) -> dict[str, Any]:
        summary = check_tasks.harvest_epics_overview(repo)
        return next(e for e in summary.epics if e["slug"] == slug)

    def test_flags_an_epic_that_was_merged_but_not_closed(
        self, check_tasks: Any, repo: Path
    ) -> None:
        commit(
            repo,
            epic_files("demo", "done", hld="Approved"),
            "[DEMO] Merge feature/demo",
        )
        entry = self._entry(check_tasks, repo, "demo")
        assert entry["needs_closing"] is True
        assert entry["status"] == "in_progress"
        notices = check_tasks.epic_closure_notices(
            check_tasks.harvest_epics_overview(repo)
        )
        assert len(notices) == 1 and "demo" in notices[0]

    def test_an_epic_that_still_has_a_worktree_is_not_flagged(
        self, check_tasks: Any, repo: Path
    ) -> None:
        commit(repo, epic_files("demo", "done"), "Mirror the task states")
        git(
            repo,
            "worktree",
            "add",
            "-q",
            str(repo / ".worktrees/demo"),
            "-b",
            "epic/demo",
        )
        assert not self._entry(check_tasks, repo, "demo").get("needs_closing")

    def test_uncommitted_task_states_are_not_a_merge(
        self, check_tasks: Any, repo: Path
    ) -> None:
        commit(repo, epic_files("demo", "in-progress"), "Plan")
        for rel, content in epic_files("demo", "done").items():
            (repo / rel).write_text(content, encoding="utf-8")
        assert not self._entry(check_tasks, repo, "demo").get("needs_closing")

    def test_the_flag_goes_away_after_closing(
        self, check_tasks: Any, repo: Path
    ) -> None:
        commit(repo, epic_files("demo", "done"), "[DEMO] Merge feature/demo")
        assert self._entry(check_tasks, repo, "demo")["needs_closing"] is True
        commit(repo, epic_files("demo", "done", hld="Done"), "Close demo")
        entry = self._entry(check_tasks, repo, "demo")
        assert entry["status"] == "done" and not entry.get("needs_closing")

    def test_the_page_shows_the_state_in_both_epic_tables(self) -> None:
        page = DASHBOARD_PATH.read_text(encoding="utf-8")
        assert page.count("needs_closing") >= 2
        assert "Merged, not closed" in page
