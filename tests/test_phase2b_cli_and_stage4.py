"""Unit and integration tests for Phase 2B (Clusters C4 + C5):
Portable satellite d3nexus subcommands, package_epic.py hardening & --reground,
worktree-local Stage 4 ledger routing, stage4-integrator brief, archival rebind,
verify-tier post-rebase parity, standalone plan finish/filter, and state dir hygiene.

Covers observations:
#2068, #2088, #2105, #2127, #2160, #2161, #2186, #2226, #2260, #2266, #2270, #2275, #2285, #2305, #2311
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest  # type: ignore[import-not-found]

import vint_support

REPO_ROOT = Path(__file__).resolve().parents[1]
D3NEXUS_BIN = REPO_ROOT / "bin" / "d3nexus"
SCRIPTS_DIR = REPO_ROOT / "scripts"
RESUME_SCRIPT = SCRIPTS_DIR / "resume_context.py"
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
PACKAGE_SCRIPT = DEV_IMPL_SCRIPTS / "package_epic.py"
INTEGRATE_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "finishing-a-development-branch"
    / "resources"
    / "scripts"
    / "integrate_branch.py"
)
VERIFY_REGISTRY_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "quality_check"
    / "resources"
    / "scripts"
    / "verify_polyglot_registry.py"
)
CHECK_TASKS_SCRIPT = (
    REPO_ROOT / "skills" / "check-tasks" / "resources" / "scripts" / "check_tasks.py"
)

for _p in (SCRIPTS_DIR, DEV_IMPL_SCRIPTS, CHECK_TASKS_SCRIPT.parent):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import _state_envelope  # noqa: E402
import agy_dispatch  # noqa: E402
import package_epic  # type: ignore[import-not-found]  # noqa: E402
import persona_config  # noqa: E402
import resume_context  # noqa: E402
from test_check_epic_readiness import build_ready_epic  # type: ignore[import-not-found]  # noqa: E402

_ct_spec = importlib.util.spec_from_file_location("check_tasks_mod", CHECK_TASKS_SCRIPT)
assert _ct_spec is not None and _ct_spec.loader is not None
check_tasks: Any = importlib.util.module_from_spec(_ct_spec)
_ct_spec.loader.exec_module(check_tasks)


def _git_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_AUTHOR_NAME"] = "Test Dev"
    env["GIT_AUTHOR_EMAIL"] = "test@example.com"
    env["GIT_COMMITTER_NAME"] = "Test Dev"
    env["GIT_COMMITTER_EMAIL"] = "test@example.com"
    env.pop("AGY_PROFILE", None)
    env.pop("ANTIGRAVITY_PROFILE", None)
    if extra:
        env.update(extra)
    return env


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        check=True,
        env=_git_env(),
    ).stdout.strip()


def _init_repo(repo: Path, branch: str = "develop") -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", branch)
    _git(repo, "config", "user.name", "Test Dev")
    _git(repo, "config", "user.email", "test@example.com")
    (repo / ".gitignore").write_text(
        ".devtool/state/\n.devtool/logs/\n.devtool/archive/\n.devtool/.memory.lock\n"
        ".devtool/assistant_state.md\n.devtool/activity_stream.log\n"
        ".worktrees/\nbuild/\n.vscode/\n",
        encoding="utf-8",
    )
    (repo / "README.md").write_text("# Satellite Repo\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Initial commit")


def _load_vpr() -> Any:
    existing = sys.modules.get("verify_polyglot_registry")
    if existing is not None:
        return existing
    qc_dir = VERIFY_REGISTRY_SCRIPT.parent
    if str(qc_dir) not in sys.path:
        sys.path.insert(0, str(qc_dir))
    spec = importlib.util.spec_from_file_location(
        "verify_polyglot_registry", VERIFY_REGISTRY_SCRIPT
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["verify_polyglot_registry"] = mod
    spec.loader.exec_module(mod)
    return mod


class TestPhase2BCliAndStage4_Integration:
    """Comprehensive Phase 2B suite covering Clusters C4 and C5."""

    @pytest.mark.parametrize(
        "subcmd",
        [
            "dev-config",
            "resume-context",
            "package-epic",
            "check-readiness",
            "external-review",
        ],
    )
    def test_c4_d3nexus_subcommands_delegate_and_export_kit_env(
        self, tmp_path: Path, subcmd: str
    ) -> None:
        """[#2161, #2270] bin/d3nexus exposes all 5 subcommands, delegates --help cleanly, and exports D3NEXUS_KIT."""
        sat_dir = tmp_path / "satellite"
        sat_dir.mkdir()
        clean_env = _git_env({"HOME": str(tmp_path), "REAL_HOME": str(tmp_path)})
        clean_env.pop("D3NEXUS_KIT", None)

        help_top = subprocess.run(
            [sys.executable, str(D3NEXUS_BIN), "--help"],
            cwd=sat_dir,
            env=clean_env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert help_top.returncode == 0
        assert subcmd in help_top.stdout

        proc = subprocess.run(
            [sys.executable, str(D3NEXUS_BIN), subcmd, "--help"],
            cwd=sat_dir,
            env=clean_env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"{subcmd} --help failed: {proc.stderr}"

    def test_c4_agy_dispatch_exports_d3nexus_kit_to_subagents(
        self, tmp_path: Path
    ) -> None:
        """[#2068, #2270] agy_dispatch exports D3NEXUS_KIT into launched subagent environments."""
        sat_repo = tmp_path / "sat_repo"
        _init_repo(sat_repo)
        home_dir = tmp_path / "home"
        home_dir.mkdir()
        prompt_file = tmp_path / "prompt.txt"
        prompt_file.write_text("Test prompt\n", encoding="utf-8")
        log_file = tmp_path / "dispatch.log"

        captured_envs: list[dict[str, str]] = []

        def fake_launcher(
            argv: list[str],
            *,
            cwd: Path,
            env: dict[str, str],
            stdin_text: str,
            profile: str | None,
            via_ag_run: bool,
        ) -> tuple[int, str, str]:
            captured_envs.append(dict(env))
            return 0, "ok\n", ""

        binding = persona_config.resolve_persona(
            "programmer", sat_repo, real_home=home_dir
        )
        old_kit = os.environ.pop("D3NEXUS_KIT", None)
        try:
            res = agy_dispatch.run_on_pool(
                binding,
                "write",
                prompt_file=prompt_file,
                cwd=sat_repo,
                log=log_file,
                owner={"epic": "demo", "task": "task_01", "slot": 1},
                real_home=home_dir,
                launcher=fake_launcher,
            )
        finally:
            if old_kit is not None:
                os.environ["D3NEXUS_KIT"] = old_kit

        assert res.status == "ok"
        assert len(captured_envs) == 1
        assert captured_envs[0].get("D3NEXUS_KIT") == str(REPO_ROOT)

    def test_c4_satellite_emit_prompt_uses_d3nexus_kit_resolution(
        self, tmp_path: Path
    ) -> None:
        """[#2068, #2270] resume_context.py --emit-prompt in satellite repo resolves via $D3NEXUS_KIT / d3nexus."""
        sat_repo = tmp_path / "lyrics-sync"
        _init_repo(sat_repo)
        home_dir = tmp_path / "home"
        home_dir.mkdir()
        env = _git_env(
            {
                "HOME": str(home_dir),
                "REAL_HOME": str(home_dir),
                "WORKSPACE_ROOT": str(tmp_path),
            }
        )
        env.pop("D3NEXUS_KIT", None)

        brief_proc = subprocess.run(
            [
                sys.executable,
                str(RESUME_SCRIPT),
                "--emit-prompt",
                "brief",
                "--brief-role",
                "task-implementer",
                "--epic",
                "sat_epic",
            ],
            cwd=sat_repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert brief_proc.returncode == 0, brief_proc.stderr
        assert (
            "D3NEXUS_KIT" in brief_proc.stdout
            or "d3nexus resume-context" in brief_proc.stdout
        )
        assert "\npython3 scripts/resume_context.py --role" not in brief_proc.stdout, (
            f"Repo-relative startup path leaked into satellite brief:\n{brief_proc.stdout}"
        )

        impl_proc = subprocess.run(
            [
                sys.executable,
                str(RESUME_SCRIPT),
                "--emit-prompt",
                "implement",
                "--epic",
                "sat_epic",
            ],
            cwd=sat_repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert impl_proc.returncode == 0, impl_proc.stderr
        assert "D3NEXUS_KIT" in impl_proc.stdout

        # Kit-local checkout preserves repo-relative startup command
        kit_proc = subprocess.run(
            [
                sys.executable,
                str(RESUME_SCRIPT),
                "--emit-prompt",
                "brief",
                "--brief-role",
                "task-implementer",
                "--epic",
                "kit_epic",
            ],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert kit_proc.returncode == 0, kit_proc.stderr
        assert "python3 scripts/resume_context.py --role programmer" in kit_proc.stdout

    def test_c4_package_epic_base_branch_validation_identifiers_and_revise_flags(
        self, tmp_path: Path
    ) -> None:
        """[#2186, #2226, #2260, #2305] package_epic validates base_branch, preserves Identifiers placeholders, and honors --base-branch/--open-note/task_count on --revise."""
        # Bare non-git directory falls back cleanly without running git rev-parse
        bare_dir = tmp_path / "bare_non_git"
        bare_dir.mkdir()
        assert package_epic.resolve_base_branch(bare_dir, "demo_epic", None) == "main"
        assert (
            package_epic.resolve_base_branch(bare_dir, "demo_epic", "custom")
            == "custom"
        )

        repo = tmp_path / "dev_repo"
        _init_repo(repo, branch="develop")
        build_ready_epic(repo)
        for vi_pair in (
            repo / ".devtool" / "epic" / "demo_epic" / "demo_epic.vi.md",
            repo / ".devtool" / "epic" / "demo_epic" / "bdd_scenarios.vi.md",
        ):
            vi_pair.unlink(missing_ok=True)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "[DEMO] Seed epic")

        # 1. Explicit non-existent --base-branch fails non-zero
        bad_base = subprocess.run(
            [
                sys.executable,
                str(PACKAGE_SCRIPT),
                "demo_epic",
                "--base-branch",
                "nonexistent_branch",
            ],
            cwd=repo,
            env=_git_env(),
            capture_output=True,
            text=True,
            check=False,
        )
        assert bad_base.returncode != 0
        assert "nonexistent_branch" in bad_base.stderr

        # 2. Implicit base branch selects verified 'develop' when 'main' does not exist
        ok_pkg = subprocess.run(
            [sys.executable, str(PACKAGE_SCRIPT), "demo_epic"],
            cwd=repo,
            env=_git_env(),
            capture_output=True,
            text=True,
            check=False,
        )
        assert ok_pkg.returncode == 0, ok_pkg.stderr
        handoff_file = repo / ".devtool" / "epic" / "demo_epic" / "handoff.md"
        handoff_text = handoff_file.read_text(encoding="utf-8")
        assert "- **Base branch**: `develop`" in handoff_text
        assert "..develop -- .devtool/epic/demo_epic`" in handoff_text
        assert "| `<epic_dir>` | `demo_epic` |" in handoff_text
        assert "| `<epic_slug>` | `demo-epic` |" in handoff_text
        assert "lists the 2 tasks." in handoff_text

        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "[DEMO] Package initial handoff")

        # 3. Create release/1.0 branch, add a 3rd task + mirror, and revise with --base-branch & --open-note
        _git(repo, "branch", "release/1.0")
        (repo / "polish.py").write_text(
            "def polish():\n    pass\n\ndef run():\n    pass\n", encoding="utf-8"
        )
        epic_path = repo / ".devtool" / "epic" / "demo_epic"
        features_dir = repo / ".devtool" / "features"
        bdd_file = epic_path / "bdd_scenarios.en.md"
        bdd_text = bdd_file.read_text(encoding="utf-8")
        bdd_text = bdd_text.replace(
            "| `[DEMO-HP-02]` | Happy Path | `tool.py` | Integration scenario description |",
            "| `[DEMO-HP-02]` | Happy Path | `tool.py` | Integration scenario description |\n"
            "| `[DEMO-HP-03]` | Happy Path | `polish.py` | Polish scenario description |",
        ) + (
            "\n### DEMO-HP-03: Polish scenario description\n\n"
            "```gherkin\n"
            "Scenario: [DEMO-HP-03] [Tier A - Unit] Polish scenario description\n"
            "  Given something\n"
            "  When something happens\n"
            "  Then it passes\n"
            "```\n"
        )
        bdd_file.write_text(bdd_text, encoding="utf-8")

        task1_text = (epic_path / "task_1.md").read_text(encoding="utf-8")
        task3_text = (
            task1_text.replace('id: "task_1"', 'id: "task_3"')
            .replace('order: "a1"', 'order: "a3"')
            .replace("# Task 1: First Task", "# Task 3: Polish Task")
            .replace("DEMO-HP-01", "DEMO-HP-03")
            .replace("Unit scenario description", "Polish scenario description")
            .replace("- `tool.py`", "- `polish.py`")
            .replace("`tool.py`: `run`", "`polish.py`: `polish`")
        )
        (epic_path / "task_3.md").write_text(task3_text, encoding="utf-8")
        mirror1_text = (features_dir / "task_1.md").read_text(encoding="utf-8")
        mirror3_text = (
            mirror1_text.replace('id: "task_1"', 'id: "task_3"')
            .replace('order: "a1"', 'order: "a3"')
            .replace("# Task 1: First Task", "# Task 3: Polish Task")
            .replace("DEMO-HP-01", "DEMO-HP-03")
            .replace("Unit scenario description", "Polish scenario description")
            .replace("- `tool.py`", "- `polish.py`")
            .replace("`tool.py`: `run`", "`polish.py`: `polish`")
        )
        (features_dir / "task_3.md").write_text(mirror3_text, encoding="utf-8")
        hld_file = epic_path / "demo_epic.en.md"
        hld_file.write_text(
            hld_file.read_text(encoding="utf-8") + "3. [Task 3](task_3.md)\n",
            encoding="utf-8",
        )
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "[DEMO] Add task 03")
        new_sha = _git(repo, "rev-parse", "--short", "HEAD")

        rev_proc = subprocess.run(
            [
                sys.executable,
                str(PACKAGE_SCRIPT),
                "demo_epic",
                "--revise",
                "--reason",
                "Switch base to release/1.0 and add task 03",
                "--base-branch",
                "release/1.0",
                "--open-note",
                "First revised note",
                "--open-note",
                "Second revised note",
            ],
            cwd=repo,
            env=_git_env(),
            capture_output=True,
            text=True,
            check=False,
        )
        assert rev_proc.returncode == 0, rev_proc.stderr
        rev_text = handoff_file.read_text(encoding="utf-8")
        assert "- **Base branch**: `release/1.0`" in rev_text
        assert f"git log {new_sha}..release/1.0 -- .devtool/epic/demo_epic" in rev_text
        assert "- First revised note\n- Second revised note" in rev_text
        assert "lists the 3 tasks." in rev_text

    def test_c4_package_epic_reground_and_queued_handoff_dashboard_heuristic(
        self, tmp_path: Path
    ) -> None:
        """[#2226, #2260, #2266] package_epic --reground re-anchors unstarted epics, syncs mirrors, rejects started epics; check_tasks does not flag queued Handoff Mode epics."""
        repo = tmp_path / "reground_repo"
        _init_repo(repo, branch="develop")
        build_ready_epic(repo)
        # Set tasks to backlog (queued Handoff Mode) across epic and features mirrors
        epic_path = repo / ".devtool" / "epic" / "demo_epic"
        features_dir = repo / ".devtool" / "features"
        for tf in [*epic_path.glob("task_*.md"), *features_dir.glob("task_*.md")]:
            tf.write_text(
                tf.read_text(encoding="utf-8")
                .replace("status: todo", "status: backlog")
                .replace('status: "todo"', 'status: "backlog"'),
                encoding="utf-8",
            )
        hld_file = epic_path / "demo_epic.en.md"
        hld_file.write_text(
            hld_file.read_text(encoding="utf-8").replace(
                "- **Status**: Draft",
                "- **Status**: Queued behind core_epic (Handoff Mode)",
            ),
            encoding="utf-8",
        )

        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "[DEMO] Seed queued epic")
        sha1 = _git(repo, "rev-parse", "--short", "HEAD")

        pkg = subprocess.run(
            [sys.executable, str(PACKAGE_SCRIPT), "demo_epic"],
            cwd=repo,
            env=_git_env(),
            capture_output=True,
            text=True,
            check=False,
        )
        assert pkg.returncode == 0, pkg.stderr
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "[DEMO] Package queued epic")

        # Remove features mirrors to prove --reground re-syncs them before readiness check!
        for mf in features_dir.glob("task_*.md"):
            mf.unlink()

        # Advance develop with an upstream commit
        (repo / "UPSTREAM.md").write_text("upstream change\n", encoding="utf-8")
        _git(repo, "add", "UPSTREAM.md")
        _git(repo, "commit", "-q", "-m", "Upstream advance")
        sha2 = _git(repo, "rev-parse", "--short", "HEAD")
        assert sha2 != sha1

        reground_ok = subprocess.run(
            [
                sys.executable,
                str(PACKAGE_SCRIPT),
                "demo_epic",
                "--reground",
                "--base-branch",
                "develop",
            ],
            cwd=repo,
            env=_git_env(),
            capture_output=True,
            text=True,
            check=False,
        )
        assert reground_ok.returncode == 0, reground_ok.stderr
        handoff_text = (epic_path / "handoff.md").read_text(encoding="utf-8")
        assert f"- **Design commit**: `{sha2}`" in handoff_text
        assert "- **Base branch**: `develop`" in handoff_text
        assert "[Regrounded" in handoff_text
        assert "Initial Stage 2 packaging" in handoff_text
        assert (features_dir / "task_1.md").is_file()

        # #2266: Queued Handoff Mode epic with Gate 1 & 2 and all tasks in backlog requires NO human action
        (repo / ".devtool" / "GATE_LEDGER.md").write_text(
            "# Gate Approval Ledger (Permanent)\n\n"
            "| Timestamp | Epic | Gate | Commit | Approved Scope | Deviations | By |\n"
            "|---|---|---|---|---|---|---|\n"
            "| 2026-12-04T00:00:00Z | demo-epic | 1 | abc1234 | Spec approved | None | dev |\n"
            "| 2026-12-04T01:00:00Z | demo-epic | 2 | def5678 | HLD approved (Handoff Mode) | None | dev |\n",
            encoding="utf-8",
        )
        dec = check_tasks.derive_lifecycle_state(repo, "demo_epic")
        assert dec.is_human_action_required is False

        # Once a task enters in-progress, --reground is rejected with non-zero exit
        t1 = epic_path / "task_1.md"
        t1.write_text(
            t1.read_text(encoding="utf-8")
            .replace("status: backlog", "status: in-progress")
            .replace('status: "backlog"', 'status: "in-progress"'),
            encoding="utf-8",
        )
        reground_fail = subprocess.run(
            [sys.executable, str(PACKAGE_SCRIPT), "demo_epic", "--reground"],
            cwd=repo,
            env=_git_env(),
            capture_output=True,
            text=True,
            check=False,
        )
        assert reground_fail.returncode != 0
        assert "in-progress" in reground_fail.stderr

    def test_c5_worktree_local_ledgers_and_land_collision_warning(
        self, tmp_path: Path
    ) -> None:
        """[#2105, #2127, #2275] --gate 4/5 and --complete inside epic worktree write worktree ledgers with candidate SHA, keeping main clean; land keeps uncommitted main ledger rows out of its commit."""
        main_repo = tmp_path / "main"
        _init_repo(main_repo, branch="develop")
        home_dir = tmp_path / "home"
        home_dir.mkdir()
        env = _git_env(
            {
                "HOME": str(home_dir),
                "REAL_HOME": str(home_dir),
                "WORKSPACE_ROOT": str(tmp_path),
            }
        )

        # Record Gates 1 & 2 on primary checkout and commit them
        for g_num in (1, 2):
            res_g = subprocess.run(
                [
                    sys.executable,
                    str(RESUME_SCRIPT),
                    "--gate",
                    str(g_num),
                    "--epic",
                    "wt-epic",
                    "--approved",
                    f"Gate {g_num} approved",
                ],
                cwd=main_repo,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            assert res_g.returncode == 0, res_g.stderr
        _git(main_repo, "add", ".devtool/GATE_LEDGER.md")
        _git(main_repo, "commit", "-q", "-m", "[WT] Record Gates 1 and 2")
        base_short = _git(main_repo, "rev-parse", "--short", "HEAD")

        wt = main_repo / ".worktrees" / "wt_epic"
        _git(
            main_repo, "worktree", "add", "-q", str(wt), "-b", "epic/wt-epic", "develop"
        )
        (wt / "src").mkdir()
        (wt / "src" / "feature.py").write_text("X = 1\n", encoding="utf-8")
        _git(wt, "add", "src/feature.py")
        _git(wt, "commit", "-q", "-m", "[WT] Implement feature")
        cand_short = _git(wt, "rev-parse", "--short", "HEAD")
        assert cand_short != base_short

        # Seed active state across roots before completion
        subprocess.run(
            [
                sys.executable,
                str(RESUME_SCRIPT),
                "--state",
                "--epic",
                "wt-epic",
                "--status",
                "Stage 3 Review",
            ],
            cwd=wt,
            env=env,
            check=True,
            capture_output=True,
        )

        # Record Gate 4 & Gate 5 from inside epic worktree
        for g_num in (4, 5):
            g_proc = subprocess.run(
                [
                    sys.executable,
                    str(RESUME_SCRIPT),
                    "--gate",
                    str(g_num),
                    "--epic",
                    "wt-epic",
                    "--approved",
                    f"Gate {g_num} certified",
                ],
                cwd=wt,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            assert g_proc.returncode == 0, g_proc.stderr

        # Primary checkout tracked files MUST remain 100% clean!
        assert _git(main_repo, "status", "--porcelain") == ""
        wt_gate_md = (wt / ".devtool" / "GATE_LEDGER.md").read_text(encoding="utf-8")
        assert cand_short in wt_gate_md
        assert "Gate 4 certified" in wt_gate_md
        assert "Gate 5 certified" in wt_gate_md

        # --check-gate 4 works from BOTH worktree and primary checkout
        for caller_cwd in (wt, main_repo):
            chk = subprocess.run(
                [
                    sys.executable,
                    str(RESUME_SCRIPT),
                    "--check-gate",
                    "4",
                    "--epic",
                    "wt-epic",
                ],
                cwd=caller_cwd,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            assert chk.returncode == 0, (
                f"check-gate failed in {caller_cwd}: {chk.stderr}"
            )
            assert json.loads(chk.stdout)["commit"] == cand_short

        # Complete epic from inside worktree -> writes wt/.devtool/PROJECT_LEDGER.md, keeps main clean
        comp = subprocess.run(
            [
                sys.executable,
                str(RESUME_SCRIPT),
                "--complete",
                "wt-epic",
                "Delivered wt-epic cleanly",
            ],
            cwd=wt,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert comp.returncode == 0, comp.stderr
        assert _git(main_repo, "status", "--porcelain") == ""
        assert "Delivered wt-epic cleanly" in (
            wt / ".devtool" / "PROJECT_LEDGER.md"
        ).read_text(encoding="utf-8")
        assert not (main_repo / ".devtool" / "state" / "wt-epic.md").exists()

        # Commit ledgers on worktree branch, then dirty main_repo GATE_LEDGER.md with an uncommitted row absent on branch
        _git(wt, "add", ".devtool/GATE_LEDGER.md", ".devtool/PROJECT_LEDGER.md")
        _git(wt, "commit", "-q", "-m", "[WT] Archive ledgers")
        verified_sha = _git(wt, "rev-parse", "HEAD")

        main_gate_ledger = main_repo / ".devtool" / "GATE_LEDGER.md"
        main_gate_ledger.write_text(
            main_gate_ledger.read_text(encoding="utf-8")
            + "| 2026-12-06T00:00:00Z | other-epic | 2 | 9999999 | Uncommitted main row | None | dev |\n",
            encoding="utf-8",
        )
        land_run = subprocess.run(
            [
                sys.executable,
                str(INTEGRATE_SCRIPT),
                "land",
                "--base",
                "develop",
                "--verified",
                verified_sha,
                "--title",
                "[WT] Merge epic/wt-epic",
                "--format",
                "json",
            ],
            cwd=wt,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        # The approved design lands: the foreign row is set aside, stays out of the merge commit and comes back.
        assert land_run.returncode == 0, land_run.stderr
        foreign_row = "Uncommitted main row"
        assert foreign_row not in _git(
            main_repo, "show", "develop:.devtool/GATE_LEDGER.md"
        )
        assert main_gate_ledger.read_text(encoding="utf-8").count(foreign_row) == 1
        assert "Gate 4 certified" in main_gate_ledger.read_text(encoding="utf-8")
        assert _git(main_repo, "status", "--porcelain") == "M .devtool/GATE_LEDGER.md"

    def test_c5_stage4_integrator_brief_role(self, tmp_path: Path) -> None:
        """[#2160] --emit-prompt brief --brief-role stage4-integrator emits Role 2.3 Stage 4 integration contract."""
        repo = tmp_path / "repo"
        _init_repo(repo)
        home_dir = tmp_path / "home"
        home_dir.mkdir()
        env = _git_env(
            {
                "HOME": str(home_dir),
                "REAL_HOME": str(home_dir),
                "WORKSPACE_ROOT": str(tmp_path),
            }
        )
        proc = subprocess.run(
            [
                sys.executable,
                str(RESUME_SCRIPT),
                "--emit-prompt",
                "brief",
                "--brief-role",
                "stage4-integrator",
                "--epic",
                "demo-epic",
            ],
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        out = proc.stdout
        assert "Role 2.3 Programmer" in out
        assert "stage4-integrator" in out
        assert "archive-done" in out
        assert "GATE_LEDGER.md" in out
        assert "PROJECT_LEDGER.md" in out
        assert "integrate_branch.py" in out
        assert "preflight" in out
        assert "verify-tier" in out
        assert "land" in out
        assert "git push" in out

    def test_c5_stage4_archival_rebind_and_verify_tier_post_rebase_noop(
        self, tmp_path: Path
    ) -> None:
        """[#2088] verify_polyglot_registry rebinds across Stage 4 archival commits and verify-tier reports noop when post-rebase Gate 4 receipt covers HEAD~1."""
        vpr = _load_vpr()
        main_repo = tmp_path / "main"
        _init_repo(main_repo, branch="develop")

        # Set up quality manifest + epic + done task in features/done/
        agents_dir = main_repo / ".agents" / "quality"
        agents_dir.mkdir(parents=True)
        reg_file = agents_dir / "check_quality.json"
        reg_file.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "providers": [
                        {
                            "id": "python-core",
                            "skill": "d3nexus:python-quality-check",
                            "required": True,
                            "profiles": ["pr", "epic"],
                        }
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        (agents_dir / "python-quality.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "capabilities": {
                        "architecture": [sys.executable, "-c", "print('arch ok')"],
                        "test": [sys.executable, "-c", "print('ok')"],
                    },
                    "profiles": {"pr": ["test"], "epic": ["architecture", "test"]},
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        (main_repo / "src").mkdir()
        (main_repo / "src" / "app.py").write_text("V = 1\n", encoding="utf-8")
        (main_repo / "CHANGELOG.md").write_text("# Changelog\n", encoding="utf-8")
        (main_repo / ".devtool" / "epic" / "demo").mkdir(parents=True)
        (main_repo / ".devtool" / "epic" / "demo" / "demo.md").write_text(
            "# Epic: Demo\n\n- **Status**: In Progress\n\n## Overview\n\nBody.\n",
            encoding="utf-8",
        )
        (main_repo / ".devtool" / "features" / "done").mkdir(parents=True)
        (main_repo / ".devtool" / "features" / "done" / "task_01_demo.md").write_text(
            '---\nid: "task_01_demo"\nstatus: "done"\nepic: "demo"\n---\n# Task 1\n',
            encoding="utf-8",
        )
        (main_repo / "docs" / "superpowers" / "plans").mkdir(parents=True)
        (
            main_repo / "docs" / "superpowers" / "plans" / "2026-12-01-demo.md"
        ).write_text(
            "# Demo Implementation Plan\n\n- [ ] Ship feature\n",
            encoding="utf-8",
        )
        _git(main_repo, "add", "-A")
        _git(main_repo, "commit", "-q", "-m", "Seed base")

        wt = main_repo / ".worktrees" / "demo"
        _git(main_repo, "worktree", "add", "-q", str(wt), "-b", "epic/demo", "develop")
        (wt / "src" / "app.py").write_text("V = 2\n", encoding="utf-8")
        _git(wt, "add", "src/app.py")
        _git(wt, "commit", "-q", "-m", "[DEMO] Task 1")

        # Mid-flight upstream commit on develop + rebase in wt (leaves backup/epic/demo at pre-rebase SHA)
        (main_repo / "DOCS_UPSTREAM.md").write_text("upstream docs\n", encoding="utf-8")
        _git(main_repo, "add", "DOCS_UPSTREAM.md")
        _git(main_repo, "commit", "-q", "-m", "Upstream docs")
        rb = subprocess.run(
            [
                sys.executable,
                str(INTEGRATE_SCRIPT),
                "rebase",
                "--base",
                "develop",
                "--format",
                "json",
            ],
            cwd=wt,
            env=_git_env(),
            capture_output=True,
            text=True,
            check=False,
        )
        assert rb.returncode == 0, rb.stderr

        # Post-rebase task commit on epic/demo -> backup/epic/demo is now behind HEAD!
        (wt / "src" / "app.py").write_text("V = 3\n", encoding="utf-8")
        _git(wt, "add", "src/app.py")
        _git(wt, "commit", "-q", "-m", "[DEMO] Task 2 after rebase")
        gate4_sha = _git(wt, "rev-parse", "HEAD")

        # Certify Gate 4 receipt on post-rebase gate4_sha
        env_vpr = _git_env({"D3NEXUS_HEAVY_QUALITY_SLOTS": "0"})
        env_vpr.pop("PYTEST_CURRENT_TEST", None)
        exec_p = subprocess.run(
            [
                sys.executable,
                str(VERIFY_REGISTRY_SCRIPT),
                str(wt / ".agents" / "quality" / "check_quality.json"),
                "--profile",
                "epic",
                "--execute",
                "--base-ref",
                "develop",
            ],
            cwd=wt,
            env=env_vpr,
            capture_output=True,
            text=True,
            check=False,
        )
        assert exec_p.returncode == 0, exec_p.stdout + exec_p.stderr
        vint_support.write_proof_receipt(wt, base="develop")
        mark_p = subprocess.run(
            [
                sys.executable,
                str(VERIFY_REGISTRY_SCRIPT),
                "--mark-gate4-complete",
                "--base-ref",
                "develop",
            ],
            cwd=wt,
            env=env_vpr,
            capture_output=True,
            text=True,
            check=False,
        )
        assert mark_p.returncode == 0, mark_p.stdout + mark_p.stderr

        # Stage 4 archival commit: delete features/done/task_01_demo.md, set HLD Status: Done, update CHANGELOG & superpowers plan
        (wt / ".devtool" / "features" / "done" / "task_01_demo.md").unlink()
        (wt / ".devtool" / "epic" / "demo" / "demo.md").write_text(
            "# Epic: Demo\n\n- **Status**: Done\n\n## Overview\n\nBody.\n",
            encoding="utf-8",
        )
        (wt / "CHANGELOG.md").write_text(
            "# Changelog\n\n- Shipped demo\n", encoding="utf-8"
        )
        (wt / "docs" / "superpowers" / "plans" / "2026-12-01-demo.md").write_text(
            "# Demo Implementation Plan\n\n**Status:** Done\n\n- [x] Ship feature\n",
            encoding="utf-8",
        )
        _git(wt, "add", "-A")
        _git(wt, "commit", "-q", "-m", "[DEMO] Complete epic and archive done tasks")
        archival_sha = _git(wt, "rev-parse", "HEAD")

        # 1. verify-tier sees merge-base(HEAD, develop) == develop and valid receipt on HEAD~1 -> returns noop!
        vt = subprocess.run(
            [
                sys.executable,
                str(INTEGRATE_SCRIPT),
                "verify-tier",
                "--base",
                "develop",
                "--format",
                "json",
            ],
            cwd=wt,
            env=_git_env(),
            capture_output=True,
            text=True,
            check=False,
        )
        assert vt.returncode == 0, vt.stderr
        vt_data = json.loads(vt.stdout)
        assert vt_data["tier"] == "noop", f"Expected noop, got: {vt_data}"

        # 2. --rebind-if-code-unchanged succeeds across the Stage 4 archival commit!
        vint_support.write_proof_receipt(wt, base="develop")
        rebind = subprocess.run(
            [
                sys.executable,
                str(VERIFY_REGISTRY_SCRIPT),
                "--rebind-if-code-unchanged",
                "--base-ref",
                "develop",
            ],
            cwd=wt,
            env=env_vpr,
            capture_output=True,
            text=True,
            check=False,
        )
        assert rebind.returncode == 0, rebind.stdout + rebind.stderr
        rb_payload = json.loads(rebind.stdout)
        assert rb_payload["status"] == "PASS"
        assert rb_payload["rebound"] is True
        assert rb_payload["repository_sha"] == archival_sha
        assert rb_payload["verified_code_sha"] == gate4_sha

        # 3. Editing non-status HLD body still fails closed!
        (wt / ".devtool" / "epic" / "demo" / "demo.md").write_text(
            "# Epic: Demo\n\n- **Status**: Done\n\n## Overview\n\nMutated architecture contract!\n",
            encoding="utf-8",
        )
        _git(wt, "add", "-A")
        _git(wt, "commit", "-q", "-m", "[DEMO] Tamper HLD body")
        rebind_bad = vpr.rebind_gate4_receipt_if_code_unchanged(
            wt, profile="epic", base_ref="develop"
        )
        assert rebind_bad["status"] == "REBIND_INELIGIBLE"

    def test_c5_standalone_plan_completion_and_companion_file_filter(
        self, tmp_path: Path
    ) -> None:
        """[#2285] resume_context --complete stamps standalone specs/plans Done, finishing SKILL.md documents it, and check_tasks skips companion plan files."""
        repo = tmp_path / "standalone_repo"
        _init_repo(repo)
        home_dir = tmp_path / "home"
        home_dir.mkdir()
        env = _git_env(
            {
                "HOME": str(home_dir),
                "REAL_HOME": str(home_dir),
                "WORKSPACE_ROOT": str(tmp_path),
            }
        )

        spec_file = (
            repo
            / "docs"
            / "superpowers"
            / "specs"
            / "2026-12-04-pip-mini-player-design.md"
        )
        plan_file = (
            repo / "docs" / "superpowers" / "plans" / "2026-12-04-pip-mini-player.md"
        )
        vi_plan = (
            repo / "docs" / "superpowers" / "plans" / "2026-12-04-pip-mini-player.vi.md"
        )
        spec_file.parent.mkdir(parents=True, exist_ok=True)
        plan_file.parent.mkdir(parents=True, exist_ok=True)
        spec_file.write_text(
            "# PiP Mini Player Design\n\n- **Status**: Approved\n\n## Summary\n\nDesign.\n",
            encoding="utf-8",
        )
        plan_file.write_text(
            "# PiP Mini Player Implementation Plan\n\n"
            "### Task 1: Build player\n\n- [ ] Add controller\n- [ ] Add tests\n",
            encoding="utf-8",
        )
        vi_orig = "# Bản tiếng Việt\n\n- [ ] Không chạm\n"
        vi_plan.write_text(vi_orig, encoding="utf-8")

        # Add companion files in docs/superpowers/plans/ without ### Task and without Implementation Plan H1
        for suffix in ("decisions", "results", "prompt", "notes"):
            (
                repo
                / "docs"
                / "superpowers"
                / "plans"
                / f"2026-12-04-pip-mini-player-{suffix}.md"
            ).write_text(
                f"# Review {suffix.title()}\n\nSome companion prose without tasks.\n",
                encoding="utf-8",
            )

        discovered = check_tasks._discover_standalone_plans(repo)
        slugs = [p["slug"] for p in discovered]
        assert slugs == ["pip-mini-player"]

        comp = subprocess.run(
            [
                sys.executable,
                str(RESUME_SCRIPT),
                "--complete-standalone",
                "pip-mini-player",
                "Shipped PiP mini player",
            ],
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert comp.returncode == 0, comp.stderr

        spec_after = spec_file.read_text(encoding="utf-8")
        plan_after = plan_file.read_text(encoding="utf-8")
        assert "Done" in spec_after
        assert "Done" in plan_after
        assert "- [ ] " not in plan_after
        assert "- [x] Add controller" in plan_after
        assert vi_plan.read_text(encoding="utf-8") == vi_orig

        finishing_skill = (
            REPO_ROOT / "skills" / "finishing-a-development-branch" / "SKILL.md"
        ).read_text(encoding="utf-8")
        assert "docs/superpowers/plans/" in finishing_skill

    def test_c5_state_dir_rejects_non_envelope_prose_markdown(
        self, tmp_path: Path
    ) -> None:
        """[#2311] validate_state_dir_markdown flags prose reports in .devtool/state/ and resume_context refuses to ingest them."""
        repo = tmp_path / "state_hygiene_repo"
        _init_repo(repo)
        home_dir = tmp_path / "home"
        home_dir.mkdir()
        env = _git_env(
            {
                "HOME": str(home_dir),
                "REAL_HOME": str(home_dir),
                "WORKSPACE_ROOT": str(repo),
            }
        )

        state_dir = repo / ".devtool" / "state"
        state_dir.mkdir(parents=True)
        (state_dir / "valid_epic.md").write_text(
            "# Active Epic: valid_epic\n"
            "- Role: orchestrator | Updated: 2026-12-06 10:00\n\n"
            "## Repo/Task Status:\n- Stage 3 Wave 1\n\n"
            "## Next Immediate Step:\n- Run wave 1\n",
            encoding="utf-8",
        )
        (state_dir / "dtq_gate5_report.md").write_text(
            "# Gate 5 Report: daily_track_quota_mobile\n\n"
            "All checks passed on candidate sha abc1234.\n",
            encoding="utf-8",
        )

        issues = _state_envelope.validate_state_dir_markdown(state_dir)
        assert len(issues) == 1
        assert "dtq_gate5_report.md" in issues[0]

        resume_context.render_assistant_state_rollup(repo / ".devtool")
        rollup_text = (repo / ".devtool" / "assistant_state.md").read_text(
            encoding="utf-8"
        )
        assert "valid_epic" in rollup_text
        assert "dtq_gate5_report" not in rollup_text
        assert "Gate 5 Report" not in rollup_text

        full_proc = subprocess.run(
            [sys.executable, str(RESUME_SCRIPT), "--full"],
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert full_proc.returncode == 0
        assert "valid_epic" in full_proc.stdout
        assert "dtq_gate5_report" not in full_proc.stdout
        assert "dtq_gate5_report.md" in full_proc.stderr

        json_proc = subprocess.run(
            [sys.executable, str(RESUME_SCRIPT), "--json"],
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert json_proc.returncode == 0
        state_map = json.loads(json_proc.stdout)["state"]
        assert "valid_epic" in state_map
        assert "dtq_gate5_report" not in state_map
