#!/usr/bin/env python3
from __future__ import annotations
"""
Unit and integration tests for scripts/resume_context.py.
Covers BDD scenarios:
- CMM-HP-01: Two-Tier Context Harvesting, Multi-Epic Isolation, and Feature Compaction
- CMM-EC-01: Enforcing the 20-Line Ceiling on Per-Epic State Snapshots
- CMM-EC-02: Worktree-Aware Routing From Nested .worktrees/<epic_dir> Checkout
- CMM-EC-03: Kanban Task Progress Calculation Across Active and Done Directories
- CMM-ST-01: Four-Persona Governance Banners and Handoff Prompt Emission
- CMM-AR-01: Exclusive File Locking Prevents Interleaved Writes Across Parallel Agents
- CMM-FR-01: Automatic Migration of Legacy Flat assistant_state.md and activity_stream.log
"""

import concurrent.futures
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Target script under test
REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = REPO_ROOT / "scripts" / "resume_context.py"
sys.path.insert(0, str(REPO_ROOT / "scripts"))
from resume_context import sync_window_title


class TestResumeContext(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp_dir.name)
        self.home_dir = self.workspace / "home"
        self.home_dir.mkdir(parents=True, exist_ok=True)
        env_patcher = mock.patch.dict(
            os.environ,
            {
                "HOME": str(self.home_dir),
                "REAL_HOME": str(self.home_dir),
                "WORKSPACE_ROOT": str(self.workspace),
                "USER": "testuser",
            },
        )
        env_patcher.start()
        self.addCleanup(env_patcher.stop)
        os.environ.pop("AGY_PROFILE", None)
        os.environ.pop("ANTIGRAVITY_PROFILE", None)
        # Create a sample primary repo inside workspace
        self.repo_dir = self.workspace / "ai-agent-tools"
        self.repo_dir.mkdir(parents=True, exist_ok=True)
        # Initial git init in repo
        subprocess.run(["git", "init", "-b", "main"], cwd=self.repo_dir, capture_output=True, check=True)
        subprocess.run(["git", "config", "user.name", "Test User"], cwd=self.repo_dir, capture_output=True, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=self.repo_dir, capture_output=True, check=True)
        (self.repo_dir / "README.md").write_text("# Test Repo\n", encoding="utf-8")
        subprocess.run(["git", "add", "README.md"], cwd=self.repo_dir, capture_output=True, check=True)
        subprocess.run(["git", "commit", "-m", "Initial commit"], cwd=self.repo_dir, capture_output=True, check=True)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def run_cli(self, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        target_cwd = cwd or self.repo_dir
        cmd = [sys.executable, str(SCRIPT_PATH)] + args
        env = os.environ.copy()
        env.pop("AGY_PROFILE", None)
        env.pop("ANTIGRAVITY_PROFILE", None)
        env["HOME"] = str(self.home_dir)
        env["REAL_HOME"] = str(self.home_dir)
        env["WORKSPACE_ROOT"] = str(self.workspace)
        return subprocess.run(cmd, cwd=target_cwd, capture_output=True, text=True, env=env, check=False)

    def test_cmm_hp_01_multi_epic_state_log_and_complete_isolation(self) -> None:
        """[CMM-HP-01] Two-Tier Context Harvesting, Multi-Epic Isolation, and Feature Compaction."""
        # 1. Record state and logs for epic-alpha and epic-beta
        res = self.run_cli([
            "--state", "--epic", "epic-alpha",
            "--decisions", "Alpha decision 1",
            "--status", "in-progress",
            "--next", "Next alpha step",
        ])
        self.assertEqual(res.returncode, 0, f"stdout: {res.stdout}, stderr: {res.stderr}")

        res = self.run_cli([
            "--log", "--epic", "epic-alpha",
            "--task", "task_01",
            "--request", "Implement alpha engine",
            "--action", "Created alpha.py",
            "--note", "None",
        ])
        self.assertEqual(res.returncode, 0, f"stderr: {res.stderr}")

        res = self.run_cli([
            "--state", "--epic", "epic-beta",
            "--decisions", "Beta decision 1",
            "--status", "todo",
            "--next", "Next beta step",
        ])
        self.assertEqual(res.returncode, 0, f"stderr: {res.stderr}")

        res = self.run_cli([
            "--log", "--epic", "epic-beta",
            "--task", "task_02",
            "--request", "Implement beta feature",
            "--action", "Created beta.py",
            "--note", "None",
        ])
        self.assertEqual(res.returncode, 0, f"stderr: {res.stderr}")

        # 2. Harvest context - should print 6 canonical sections and include both epics
        harvest = self.run_cli(["--full"])
        self.assertEqual(harvest.returncode, 0)
        out = harvest.stdout
        self.assertIn("0. PROJECT ARCHITECTURAL LEDGER", out)
        self.assertIn("1. ACTIVE EPIC STATE", out)
        self.assertIn("2. RECENT PROGRAMMER ACTIVITY", out)
        self.assertIn("3. GIT WORKING TREE", out)
        self.assertIn("4. OPEN CONTRACT GAPS & RFCS", out)
        self.assertIn("5. ACTIVE TASKS", out)
        self.assertIn("epic-alpha", out)
        self.assertIn("epic-beta", out)

        # 3. Complete epic-alpha
        complete_res = self.run_cli(["--complete", "epic-alpha", "Delivered alpha engine"])
        self.assertEqual(complete_res.returncode, 0, f"stderr: {complete_res.stderr}")

        # Verify PROJECT_LEDGER.md has milestone
        ledger_file = self.repo_dir / ".devtool" / "PROJECT_LEDGER.md"
        self.assertTrue(ledger_file.exists())
        ledger_text = ledger_file.read_text(encoding="utf-8")
        self.assertIn("`epic-alpha`**: Delivered alpha engine", ledger_text)

        # Verify epic-alpha state and log are archived
        archive_dir = self.repo_dir / ".devtool" / "archive"
        self.assertTrue(archive_dir.exists())
        archived_states = list(archive_dir.glob("*epic-alpha*"))
        self.assertGreater(len(archived_states), 0)

        # epic-alpha should no longer be active in state/ or logs/
        self.assertFalse((self.repo_dir / ".devtool" / "state" / "epic-alpha.md").exists())
        self.assertFalse((self.repo_dir / ".devtool" / "logs" / "activity_epic-alpha.log").exists())

        # epic-beta state and log MUST remain active
        self.assertTrue((self.repo_dir / ".devtool" / "state" / "epic-beta.md").exists())
        self.assertTrue((self.repo_dir / ".devtool" / "logs" / "activity_epic-beta.log").exists())

        # Rollup files should still contain epic-beta but not active epic-alpha
        assistant_state = (self.repo_dir / ".devtool" / "assistant_state.md").read_text(encoding="utf-8")
        self.assertIn("epic-beta", assistant_state)
        self.assertNotIn("Active Epic: epic-alpha", assistant_state)

    def test_cmm_ec_01_snapshot_20_line_cap(self) -> None:
        """[CMM-EC-01] Enforcing the 20-Line Ceiling on Per-Epic State Snapshots."""
        long_decisions = "\n".join([f"- Decision {i}: Detailed architectural rationale and boundary constraint" for i in range(20)])
        long_prompt = "Custom developer instruction note line 1\nCustom line 2\nCustom line 3\nCustom line 4\nCustom line 5"
        res = self.run_cli([
            "--state", "--epic", "context_memory_management",
            "--decisions", long_decisions,
            "--status", "Stage 3 dev-implementation (in-progress)",
            "--next", "Execute task_01 with strict TDD",
            "--prompt", long_prompt,
        ])
        self.assertEqual(res.returncode, 0, f"stderr: {res.stderr}")

        state_file = self.repo_dir / ".devtool" / "state" / "context_memory_management.md"
        self.assertTrue(state_file.exists())
        lines = state_file.read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(len(lines), 20, f"State file exceeded 20 lines (has {len(lines)} lines):\n" + "\n".join(lines))

        content = state_file.read_text(encoding="utf-8")
        self.assertIn("Active Epic:", content)
        self.assertIn("Recent Decisions Locked:", content)
        self.assertIn("Repo/Task Status:", content)
        self.assertIn("Next Immediate Step:", content)

    def test_cmm_ec_02_worktree_routing(self) -> None:
        """[CMM-EC-02] Worktree-Aware Routing From Nested .worktrees/<epic_dir> Checkout."""
        wt_dir = self.repo_dir / ".worktrees" / "context_memory_management"
        subprocess.run(
            ["git", "worktree", "add", str(wt_dir), "-b", "epic/context_memory_management", "main"],
            cwd=self.repo_dir,
            capture_output=True,
            check=True,
        )

        # Run --state and --log from inside worktree without --repo and without --epic
        res_state = self.run_cli(
            ["--state", "--decisions", "Worktree decision", "--next", "Implement task"],
            cwd=wt_dir,
        )
        self.assertEqual(res_state.returncode, 0, f"stderr: {res_state.stderr}")

        res_log = self.run_cli(
            ["--log", "--task", "task_01", "--request", "Worktree task", "--action", "Code in WT", "--note", "None"],
            cwd=wt_dir,
        )
        self.assertEqual(res_log.returncode, 0, f"stderr: {res_log.stderr}")

        # The files must be written in primary repo's .devtool/, NOT in the ephemeral worktree .devtool/
        primary_state = self.repo_dir / ".devtool" / "state" / "context_memory_management.md"
        primary_log = self.repo_dir / ".devtool" / "logs" / "activity_context_memory_management.log"
        self.assertTrue(primary_state.exists(), "State file was not routed to primary repo root")
        self.assertTrue(primary_log.exists(), "Log file was not routed to primary repo root")
        self.assertFalse((wt_dir / ".devtool" / "state").exists(), "State directory was incorrectly created in worktree")

    def test_cmm_ec_03_kanban_task_progress(self) -> None:
        """[CMM-EC-03] Kanban Task Progress Calculation Across Active and Done Directories."""
        features_dir = self.repo_dir / ".devtool" / "features"
        done_dir = features_dir / "done"
        features_dir.mkdir(parents=True, exist_ok=True)
        done_dir.mkdir(parents=True, exist_ok=True)

        # Create 2 active tasks
        (features_dir / "task_01_todo.md").write_text(
            "---\nid: task_01\nstatus: todo\nepic: context_memory_management\n---\n# Task 1\n",
            encoding="utf-8",
        )
        (features_dir / "task_02_inp.md").write_text(
            "---\nid: task_02\nstatus: in-progress\nepic: context_memory_management\n---\n# Task 2\n",
            encoding="utf-8",
        )

        # Create 3 done tasks
        for i in (3, 4, 5):
            (done_dir / f"task_{i:02d}_done.md").write_text(
                f"---\nid: task_{i:02d}\nstatus: done\nepic: context_memory_management\n---\n# Task {i}\n",
                encoding="utf-8",
            )

        harvest = self.run_cli(["--epic", "context_memory_management"])
        self.assertEqual(harvest.returncode, 0)
        out = harvest.stdout
        self.assertIn("3/5 done", out)

    def test_cmm_st_01_tri_role_banners_and_emit_prompts(self) -> None:
        """[CMM-ST-01] Four-Persona Governance Banners and Handoff Prompt Emission."""
        # 1. --role architect and legacy --role assistant banners
        res_arch = self.run_cli(["--role", "architect"])
        self.assertEqual(res_arch.returncode, 0)
        self.assertIn("[PERSONA: Role 2.1 AI Architect & Reviewer]", res_arch.stdout)

        res_asst = self.run_cli(["--role", "assistant"])
        self.assertEqual(res_asst.returncode, 0)
        self.assertIn("[PERSONA: Role 2.1 AI Architect & Reviewer]", res_asst.stdout)

        # 2. --role orchestrator banner
        res_orch = self.run_cli(["--role", "orchestrator"])
        self.assertEqual(res_orch.returncode, 0)
        self.assertIn("[PERSONA: Role 2.2 Orchestrator]", res_orch.stdout)
        self.assertIn("NO IMPLEMENTATION", res_orch.stdout)

        # 3. --role programmer banner
        res_prog = self.run_cli(["--role", "programmer"])
        self.assertEqual(res_prog.returncode, 0)
        self.assertIn("[PERSONA: Role 2.3 Programmer", res_prog.stdout)
        self.assertIn("TDD", res_prog.stdout)

        # 4. Removed legacy role aliases fail argparse choice validation
        for legacy_role in ("implementer", "worker", "reviewer"):
            res_bad = self.run_cli(["--role", legacy_role])
            self.assertNotEqual(res_bad.returncode, 0)
            self.assertIn("invalid choice", res_bad.stderr.lower())

        # 5. --emit-prompt modes
        modes = ["principal-review", "implement", "cross-review", "finish", "assistant"]
        for mode in modes:
            res_mode = self.run_cli(["--emit-prompt", mode, "--epic", "context_memory_management"])
            self.assertEqual(res_mode.returncode, 0, f"Mode {mode} failed with: {res_mode.stderr}")
            self.assertIn("context_memory_management", res_mode.stdout)
            self.assertTrue(
                "Role 2.2 Orchestrator" in res_mode.stdout
                or "Role 2.1 AI Architect & Reviewer" in res_mode.stdout,
                f"Mode {mode} output missing persona label: {res_mode.stdout}",
            )

    def test_cmm_ar_01_concurrent_flock(self) -> None:
        """[CMM-AR-01] Exclusive File Locking Prevents Interleaved Writes Across Parallel Agents."""
        iterations = 10

        def worker_log(idx: int, epic: str) -> int:
            proc = self.run_cli([
                "--log", "--epic", epic,
                "--task", f"task_{idx}",
                "--request", f"Concurrent request {idx}",
                "--action", f"Concurrent action {idx}",
                "--note", f"Note {idx}",
            ])
            return proc.returncode

        def worker_state(idx: int, epic: str) -> int:
            proc = self.run_cli([
                "--state", "--epic", epic,
                "--decisions", f"Concurrent decision {idx}",
                "--status", "in-progress",
                "--next", f"Next {idx}",
            ])
            return proc.returncode

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
            futures = []
            for i in range(iterations):
                epic = "epic-alpha" if i % 2 == 0 else "epic-beta"
                futures.append(executor.submit(worker_log, i, epic))
                futures.append(executor.submit(worker_state, i, epic))

            results = [f.result() for f in concurrent.futures.as_completed(futures)]

        self.assertTrue(all(r == 0 for r in results), f"Some concurrent workers failed: {results}")

        # Check log lines count
        alpha_log = self.repo_dir / ".devtool" / "logs" / "activity_epic-alpha.log"
        beta_log = self.repo_dir / ".devtool" / "logs" / "activity_epic-beta.log"
        self.assertTrue(alpha_log.exists())
        self.assertTrue(beta_log.exists())

        alpha_lines = [l for l in alpha_log.read_text(encoding="utf-8").splitlines() if l.strip()]
        beta_lines = [l for l in beta_log.read_text(encoding="utf-8").splitlines() if l.strip()]
        self.assertEqual(len(alpha_lines), iterations // 2)
        self.assertEqual(len(beta_lines), iterations // 2)

        # Check rollup assistant_state.md contains valid snapshots for both epics
        rollup = self.repo_dir / ".devtool" / "assistant_state.md"
        self.assertTrue(rollup.exists())
        rollup_text = rollup.read_text(encoding="utf-8")
        self.assertIn("Active Epic: epic-alpha", rollup_text)
        self.assertIn("Active Epic: epic-beta", rollup_text)

    def test_cmm_fr_01_legacy_migration(self) -> None:
        """[CMM-FR-01] Automatic Migration of Legacy Flat assistant_state.md and activity_stream.log."""
        devtool_dir = self.repo_dir / ".devtool"
        devtool_dir.mkdir(parents=True, exist_ok=True)
        legacy_state = devtool_dir / "assistant_state.md"
        legacy_log = devtool_dir / "activity_stream.log"
        legacy_state.write_text("Legacy state info before partitioning\n", encoding="utf-8")
        legacy_log.write_text("[2026-10-29 10:00] [ai-agent-tools/legacy] Legacy log line 1\n", encoding="utf-8")

        # Running harvest should trigger migration to state/general.md and logs/activity_general.log
        harvest = self.run_cli([])
        self.assertEqual(harvest.returncode, 0, f"stderr: {harvest.stderr}")

        migrated_state = devtool_dir / "state" / "general.md"
        migrated_log = devtool_dir / "logs" / "activity_general.log"
        self.assertTrue(migrated_state.exists())
        self.assertTrue(migrated_log.exists())
        self.assertIn("Legacy state info", migrated_state.read_text(encoding="utf-8"))
        self.assertIn("Legacy log line 1", migrated_log.read_text(encoding="utf-8"))

    def test_cmm_hp_02_zshrc_symlinks_history_and_aliases(self) -> None:
        """[CMM-HP-02] Multi-Profile Zshrc Environment, Shared Terminal History, and Alias Synchronization."""
        simulated_home = self.workspace / "fake_home"
        simulated_home.mkdir(parents=True, exist_ok=True)
        zshrc_file = simulated_home / ".zshrc"
        initial_zshrc = """# Sample .zshrc
export ZSH="$HOME/.oh-my-zsh"
source $ZSH/oh-my-zsh.sh

ag_run() {
    local sync_items=(
      # Sessions & AI
      Documents Desktop
      # Web / Node
      .npm
    )
    echo "Running ag"
}
"""
        zshrc_file.write_text(initial_zshrc, encoding="utf-8")
        sim_ws_root = simulated_home / "AllProjects"
        sim_ws_root.mkdir(parents=True, exist_ok=True)
        (simulated_home / ".zsh_history").write_bytes(b": 1700000000:0;echo \x83\xa0\n")

        # Create two profile directories
        profiles_dir = simulated_home / "antigravity_homes"
        p1 = profiles_dir / "profile_one"
        p2 = profiles_dir / "profile_two"
        p1.mkdir(parents=True, exist_ok=True)
        p2.mkdir(parents=True, exist_ok=True)
        (p1 / ".zsh_history").write_bytes(b"cmd_p1_1\ncmd_p1_2\n")

        # Run CLI --sync-zshrc
        res = self.run_cli([
            "--sync-zshrc",
            "--real-home", str(simulated_home),
            "--workspace-root", str(sim_ws_root),
        ])
        self.assertEqual(res.returncode, 0, f"stderr: {res.stderr}")

        zshrc_content = zshrc_file.read_text(encoding="utf-8")
        self.assertIn("REAL_HOME", zshrc_content)
        self.assertIn("WORKSPACE_ROOT", zshrc_content)
        self.assertIn('HISTFILE="$REAL_HOME/.zsh_history"', zshrc_content)
        self.assertIn("SHARE_HISTORY", zshrc_content)
        self.assertIn("INC_APPEND_HISTORY", zshrc_content)
        self.assertIn("alias resume=", zshrc_content)
        self.assertIn("alias save-context=", zshrc_content)
        self.assertIn("AllProjects", zshrc_content)
        self.assertIn("Projects", zshrc_content)
        self.assertIn(".zsh_history", zshrc_content)

        # Check symlinks
        projects_link = simulated_home / "Projects"
        self.assertTrue(projects_link.is_symlink())
        self.assertEqual(projects_link.resolve(), sim_ws_root.resolve())

        self.assertTrue((p1 / "Projects").is_symlink())
        self.assertTrue((p1 / "AllProjects").is_symlink())
        self.assertTrue((p1 / ".zsh_history").is_symlink())
        self.assertEqual((p1 / ".zsh_history").resolve(), (simulated_home / ".zsh_history").resolve())

        # Check history merged
        shared_history = (simulated_home / ".zsh_history").read_text(encoding="utf-8", errors="replace")
        self.assertIn("cmd_p1_1", shared_history)
        self.assertIn("cmd_p1_2", shared_history)
        self.assertIn("# Sessions & AI", zshrc_content)

    def test_cmm_ar_02_idempotent_zsh_history_merge(self) -> None:
        """[CMM-AR-02] Idempotent Zsh History Merge Preserves Chronological Commands Without Duplicating Symlinks."""
        simulated_home = self.workspace / "fake_home_idempotent"
        simulated_home.mkdir(parents=True, exist_ok=True)
        zshrc_file = simulated_home / ".zshrc"
        zshrc_file.write_text("# basic zshrc\n", encoding="utf-8")
        sim_ws_root = simulated_home / "AllProjects"
        sim_ws_root.mkdir(parents=True, exist_ok=True)

        profiles_dir = simulated_home / "antigravity_homes"
        p1 = profiles_dir / "p1"
        p2 = profiles_dir / "p2"
        p1.mkdir(parents=True, exist_ok=True)
        p2.mkdir(parents=True, exist_ok=True)

        # Setup real history and profile history with 3 unique commands
        (simulated_home / ".zsh_history").write_text("cmd_existing_1\ncmd_existing_2\n", encoding="utf-8")
        (p1 / ".zsh_history").symlink_to(simulated_home / ".zsh_history")
        (p2 / ".zsh_history").write_text("cmd_p2_1\ncmd_p2_2\ncmd_p2_3\n", encoding="utf-8")

        # Run sync_shell_env twice
        for _ in range(2):
            res = self.run_cli([
                "--sync-zshrc",
                "--real-home", str(simulated_home),
                "--workspace-root", str(sim_ws_root),
            ])
            self.assertEqual(res.returncode, 0, f"stderr: {res.stderr}")

        # The 3 unique commands must appear exactly once
        shared_hist = (simulated_home / ".zsh_history").read_text(encoding="utf-8")
        self.assertEqual(shared_hist.count("cmd_p2_1"), 1)
        self.assertEqual(shared_hist.count("cmd_p2_2"), 1)
        self.assertEqual(shared_hist.count("cmd_p2_3"), 1)
        self.assertTrue((p1 / ".zsh_history").is_symlink())
        self.assertTrue((p2 / ".zsh_history").is_symlink())

    def test_cmm_fr_02_missing_contracts_and_git_fallback(self) -> None:
        """[CMM-FR-02] Graceful Fallback When D3Nexus Shared Contracts or Repo Git Directory Is Absent."""
        # Non-git directory in workspace
        non_git_repo = self.workspace / "lyrics-sync"
        non_git_repo.mkdir(parents=True, exist_ok=True)

        harvest = self.run_cli(["--workspace-root", str(self.workspace), "--full"], cwd=self.workspace)
        self.assertEqual(harvest.returncode, 0, f"stderr: {harvest.stderr}")
        out = harvest.stdout
        self.assertIn("(D3Nexus/shared-contracts not initialized yet.)", out)
        self.assertIn("🔹 ai-agent-tools:", out)
        self.assertNotIn("🔹 lyrics-sync:", out)
        # Verify all 6 sections printed
        self.assertIn("0. PROJECT ARCHITECTURAL LEDGER", out)
        self.assertIn("1. ACTIVE EPIC STATE", out)
        self.assertIn("2. RECENT PROGRAMMER ACTIVITY", out)
        self.assertIn("3. GIT WORKING TREE", out)
        self.assertIn("4. OPEN CONTRACT GAPS & RFCS", out)
        self.assertIn("5. ACTIVE TASKS", out)

    def test_cmm_st_02_checkpoint_non_destructive_save(self) -> None:
        """[CMM-ST-02] Non-Destructive Checkpoint Save via --complete --checkpoint With Custom Prompt."""
        # 1. Existing entry in activity log
        res_log = self.run_cli([
            "--log", "--epic", "context_memory_management",
            "--task", "task_01",
            "--request", "Initial task",
            "--action", "Initial code",
            "--note", "Initial note",
        ])
        self.assertEqual(res_log.returncode, 0, f"stderr: {res_log.stderr}")

        # 2. Run --complete --checkpoint with both alias order and flag-at-end order
        custom_prompt = "Locked multi-epic storage model; next write task_01"
        res_alias = self.run_cli([
            "--complete", "--checkpoint", "context_memory_management", custom_prompt,
        ])
        self.assertEqual(res_alias.returncode, 0, f"stderr: {res_alias.stderr}")

        res_cp = self.run_cli([
            "--complete", "context_memory_management", custom_prompt,
            "--checkpoint",
        ])
        self.assertEqual(res_cp.returncode, 0, f"stderr: {res_cp.stderr}")

        # 3. State and log must be updated with custom prompt
        state_file = self.repo_dir / ".devtool" / "state" / "context_memory_management.md"
        log_file = self.repo_dir / ".devtool" / "logs" / "activity_context_memory_management.log"
        self.assertTrue(state_file.exists())
        self.assertTrue(log_file.exists())

        state_content = state_file.read_text(encoding="utf-8")
        log_content = log_file.read_text(encoding="utf-8")
        self.assertIn(custom_prompt, state_content)
        self.assertIn(custom_prompt, log_content)

        # 4. PROJECT_LEDGER.md must NOT have milestone appended
        ledger_file = self.repo_dir / ".devtool" / "PROJECT_LEDGER.md"
        if ledger_file.exists():
            self.assertNotIn("`context_memory_management`**: Locked", ledger_file.read_text(encoding="utf-8"))

        # 5. Archive must NOT contain context_memory_management
        archive_dir = self.repo_dir / ".devtool" / "archive"
        if archive_dir.exists():
            self.assertEqual(len(list(archive_dir.glob("*context_memory_management*"))), 0)

        # 6. Validate skill and rule files
        resume_skill = REPO_ROOT / "skills" / "resume-context" / "SKILL.md"
        save_skill = REPO_ROOT / "skills" / "save-context" / "SKILL.md"
        critical_rules = REPO_ROOT / "rules" / "CRITICAL_RULES.md"

        self.assertTrue(resume_skill.exists(), "skills/resume-context/SKILL.md does not exist")
        self.assertTrue(save_skill.exists(), "skills/save-context/SKILL.md does not exist")
        self.assertTrue(critical_rules.exists(), "rules/CRITICAL_RULES.md does not exist")

        self.assertIn("name: resume-context", resume_skill.read_text(encoding="utf-8"))
        self.assertIn("name: save-context", save_skill.read_text(encoding="utf-8"))
        self.assertIn("## 8. Mandatory Two-Tier Project Memory & Four-Persona Discipline", critical_rules.read_text(encoding="utf-8"))

    def test_cmm_hp_03_skills_lifecycle_hooks_and_verify_harness(self) -> None:
        """[CMM-HP-03] End-to-End Skill Definitions, Dev-Lifecycle Hooks, and Release Verification Harness."""
        # 1. Frontmatter check on new skills
        for skill_name in ["resume-context", "save-context"]:
            skill_file = REPO_ROOT / "skills" / skill_name / "SKILL.md"
            self.assertTrue(skill_file.exists())
            content = skill_file.read_text(encoding="utf-8")
            self.assertTrue(content.startswith("---\nname: " + skill_name + "\ndescription: "))

        # 2. Check resume_context.py hooks in lifecycle skills
        hooks_to_check = [
            REPO_ROOT / "skills" / "dev-brainstorming" / "SKILL.md",
            REPO_ROOT / "skills" / "dev-designer" / "SKILL.md",
            REPO_ROOT / "skills" / "dev-lifecycle" / "SKILL.md",
            REPO_ROOT / "skills" / "dev-lifecycle" / "references" / "handoff-template.md",
            REPO_ROOT / "skills" / "dev-lifecycle" / "references" / "principal-review.md",
            REPO_ROOT / "skills" / "principal-review" / "SKILL.md",
            REPO_ROOT / "skills" / "dev-implementation" / "SKILL.md",
            REPO_ROOT / "skills" / "cross-model-review" / "SKILL.md",
            REPO_ROOT / "skills" / "finishing-a-development-branch" / "SKILL.md",
        ]
        for h_file in hooks_to_check:
            self.assertTrue(h_file.exists(), f"File {h_file} does not exist")
            self.assertIn("resume_context.py", h_file.read_text(encoding="utf-8"), f"Hook missing in {h_file.name}")

        # 3. Check persona in handoff-template.md
        handoff_tmpl = REPO_ROOT / "skills" / "dev-lifecycle" / "references" / "handoff-template.md"
        tmpl_text = handoff_tmpl.read_text(encoding="utf-8")
        self.assertIn("[PERSONA: Role 2.2 Orchestrator]", tmpl_text)
        self.assertNotIn("[PERSONA: AI ASSISTANT — ORCHESTRATOR]", tmpl_text)

        # 4. Check Section 15 in verify.sh
        verify_sh = REPO_ROOT / "scripts" / "verify.sh"
        self.assertTrue(verify_sh.exists())
        verify_content = verify_sh.read_text(encoding="utf-8")
        self.assertIn("15. Context memory management", verify_content)
        self.assertIn("test_resume_context.py", verify_content)

    def test_harvest_json_output(self) -> None:
        """Harvest Mode JSON Serialization via --json."""
        # 1. Setup state and task
        self.run_cli([
            "--state", "--epic", "context_memory_management",
            "--decisions", "JSON decision locked",
            "--status", "in-progress",
            "--next", "Next JSON step",
        ])

        # 2. Execute harvest with --json
        res = self.run_cli(["--json"])
        self.assertEqual(res.returncode, 0, f"stderr: {res.stderr}")

        import json
        payload = json.loads(res.stdout)
        self.assertIn("ledger", payload)
        self.assertIn("state", payload)
        self.assertIn("activity", payload)
        self.assertIn("git_status", payload)
        self.assertIn("rfcs", payload)
        self.assertIn("active_tasks", payload)
        self.assertIn("context_memory_management", payload["state"])
        self.assertIn("JSON decision locked", payload["state"]["context_memory_management"])

    def test_cmm_ec_04_explicit_same_repo_flag_does_not_nest_devtool(self) -> None:
        """[CMM-EC-04] Passing --repo <current_repo> from inside that repo or its worktree never creates <repo>/<repo>/.devtool."""
        res_state = self.run_cli([
            "--state", "--repo", "ai-agent-tools", "--epic", "nested_bug_check",
            "--decisions", "No nested repo folder",
            "--status", "in-progress",
            "--next", "Verify path",
        ])
        self.assertEqual(res_state.returncode, 0, f"stderr: {res_state.stderr}")

        res_log = self.run_cli([
            "--log", "--repo", "ai-agent-tools", "--epic", "nested_bug_check",
            "--task", "task_01",
            "--request", "Test log with explicit repo flag",
            "--action", "Logged cleanly",
        ])
        self.assertEqual(res_log.returncode, 0, f"stderr: {res_log.stderr}")

        self.assertFalse(
            (self.repo_dir / "ai-agent-tools").exists(),
            "Nested <repo>/<repo>/.devtool directory was erroneously created!",
        )
        self.assertTrue((self.repo_dir / ".devtool" / "state" / "nested_bug_check.md").exists())
        self.assertTrue((self.repo_dir / ".devtool" / "logs" / "activity_nested_bug_check.log").exists())

    def test_sync_window_title_with_vietnamese_epic_and_colors(self) -> None:
        """[CMM-TITLE-01] Verify sync_window_title formats English title, skips .vi.md, and enforces bar color parity."""
        import json

        vscode_dir = self.repo_dir / ".vscode"
        vscode_dir.mkdir(parents=True, exist_ok=True)
        settings_file = vscode_dir / "settings.json"
        initial_settings = {
            "window.title": "old title",
            "workbench.colorCustomizations": {
                "titleBar.activeBackground": "#b45309",
                "titleBar.inactiveBackground": "#222222",
                "statusBar.background": "#b45309",
            },
        }
        settings_file.write_text(json.dumps(initial_settings, indent=2), encoding="utf-8")

        # Create mock epic with English canonical doc and ignored Vietnamese decoy
        epic_dir = self.repo_dir / ".devtool" / "epic" / "ui_sync"
        epic_dir.mkdir(parents=True, exist_ok=True)
        (epic_dir / "ui_sync.vi.md").write_text("# Epic: Thiết Lập Đồng Bộ Giao Diện\n\nNội dung chi tiết", encoding="utf-8")
        (epic_dir / "ui_sync.md").write_text("# Epic: UI Sync Configuration\n\nDetails", encoding="utf-8")

        # Call sync_window_title
        sync_window_title(self.repo_dir, epic_slug="ui_sync", stage_override="Stage 2: Design Approved")

        updated = json.loads(settings_file.read_text(encoding="utf-8"))
        self.assertIn("🟠 [AGENT-TOOLS]", updated["window.title"])
        self.assertIn("UI Sync Configuration - Stage 2: Design Approved", updated["window.title"])
        self.assertNotIn("Thiết Lập Đồng Bộ Giao Diện", updated["window.title"])
        colors = updated["workbench.colorCustomizations"]
        self.assertEqual(colors["titleBar.inactiveBackground"], "#b45309")
        self.assertEqual(colors["statusBar.inactiveBackground"], "#b45309")

    def test_sync_window_title_inside_worktree_preserves_primary_repo_signature(self) -> None:
        """[CMM-TITLE-03] Running sync_window_title on a linked git worktree (.worktrees/<epic>) preserves the primary repo icon, tag, and bar color."""
        import json

        epic_dir = self.repo_dir / ".devtool" / "epic" / "wt_color_check"
        epic_dir.mkdir(parents=True, exist_ok=True)
        (epic_dir / "wt_color_check.vi.md").write_text("# Epic: Kiểm Tra Màu Worktree\n", encoding="utf-8")
        (epic_dir / "wt_color_check.md").write_text("# Epic: Worktree Color Check\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.repo_dir), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(self.repo_dir), "commit", "-q", "-m", "init epic"], check=True)

        wt_dir = self.repo_dir / ".worktrees" / "wt_color_check"
        subprocess.run(
            ["git", "-C", str(self.repo_dir), "worktree", "add", "-q", str(wt_dir), "-b", "epic/wt-color-check"],
            check=True,
        )

        sync_window_title(wt_dir, epic_slug="wt_color_check", stage_override="Stage 3: Implementation")
        wt_settings = json.loads((wt_dir / ".vscode" / "settings.json").read_text(encoding="utf-8"))
        self.assertIn("🟠 [AGENT-TOOLS]", wt_settings["window.title"])
        self.assertIn("Worktree Color Check - Stage 3: Implementation", wt_settings["window.title"])
        self.assertNotIn("Kiểm Tra Màu Worktree", wt_settings["window.title"])
        self.assertEqual(
            wt_settings["workbench.colorCustomizations"]["titleBar.activeBackground"],
            "#b45309",
        )
        self.assertEqual(
            wt_settings["workbench.colorCustomizations"]["statusBar.inactiveBackground"],
            "#b45309",
        )

    def test_sync_window_title_antigravity_home_profile(self) -> None:
        """[CMM-TITLE-02] Verify profile tag extraction from antigravity_homes path."""
        import json

        vscode_dir = self.repo_dir / ".vscode"
        vscode_dir.mkdir(parents=True, exist_ok=True)
        settings_file = vscode_dir / "settings.json"
        settings_file.write_text(json.dumps({"window.title": "old"}, indent=2), encoding="utf-8")

        old_home = os.environ.get("HOME", "")
        old_agy = os.environ.get("AGY_PROFILE")
        old_antigravity = os.environ.get("ANTIGRAVITY_PROFILE")
        try:
            os.environ.pop("AGY_PROFILE", None)
            os.environ.pop("ANTIGRAVITY_PROFILE", None)
            os.environ["HOME"] = "/Users/test/antigravity_homes/tess"
            sync_window_title(self.repo_dir, epic_slug=None)
            updated = json.loads(settings_file.read_text(encoding="utf-8"))
            self.assertIn("[@tess]", updated["window.title"])
            self.assertIn("${activeEditorMedium}${separator}${rootName}", updated["window.title"])
        finally:
            os.environ["HOME"] = old_home
            if old_agy is not None:
                os.environ["AGY_PROFILE"] = old_agy
            else:
                os.environ.pop("AGY_PROFILE", None)
            if old_antigravity is not None:
                os.environ["ANTIGRAVITY_PROFILE"] = old_antigravity
            else:
                os.environ.pop("ANTIGRAVITY_PROFILE", None)

    def test_sync_window_title_cli_flags(self) -> None:
        """[CMM-TITLE-03] Verify CLI invocation with --sync-title and --stage."""
        import json

        vscode_dir = self.repo_dir / ".vscode"
        vscode_dir.mkdir(parents=True, exist_ok=True)
        settings_file = vscode_dir / "settings.json"
        settings_file.write_text(json.dumps({"window.title": "initial"}, indent=2), encoding="utf-8")

        res = self.run_cli(["--sync-title", "--stage", "Task 1/3: Test Suite Verification"])
        self.assertEqual(res.returncode, 0, f"stderr: {res.stderr}")
        updated = json.loads(settings_file.read_text(encoding="utf-8"))
        self.assertIn("Task 1/3: Test Suite Verification", updated["window.title"])

    def test_sync_window_title_profile_override(self) -> None:
        """[CMM-TITLE-04] Verify explicit --profile flag overrides active environment profile."""
        import json

        vscode_dir = self.repo_dir / ".vscode"
        vscode_dir.mkdir(parents=True, exist_ok=True)
        settings_file = vscode_dir / "settings.json"
        settings_file.write_text(json.dumps({"window.title": "initial"}, indent=2), encoding="utf-8")

        res = self.run_cli(["--sync-title", "--profile", "duvthinh403"])
        self.assertEqual(res.returncode, 0, f"stderr: {res.stderr}")
        updated = json.loads(settings_file.read_text(encoding="utf-8"))
        self.assertIn("[@duvthinh403]", updated["window.title"])

    def test_sync_window_title_workspace_root_targeting(self) -> None:
        """[CMM-TITLE-05] Verify --workspace-root explicitly targets another repo and injects colors."""
        import json

        other_repo = self.workspace / "D3Nexus"
        other_repo.mkdir(parents=True, exist_ok=True)
        (other_repo / ".git").mkdir(parents=True, exist_ok=True)

        res = self.run_cli(["--workspace-root", str(other_repo), "--sync-title", "--profile", "phungthuy8901"])
        self.assertEqual(res.returncode, 0, f"stderr: {res.stderr}")

        settings_file = other_repo / ".vscode" / "settings.json"
        self.assertTrue(settings_file.exists())
        data = json.loads(settings_file.read_text(encoding="utf-8"))
        self.assertIn("🟢 [D3NEXUS]", data["window.title"])
        self.assertIn("[@phungthuy8901]", data["window.title"])
        colors = data["workbench.colorCustomizations"]
        self.assertEqual(colors["titleBar.activeBackground"], "#065f46")
        self.assertEqual(colors["titleBar.inactiveBackground"], "#065f46")
        self.assertEqual(colors["statusBar.background"], "#065f46")
        self.assertEqual(colors["statusBar.inactiveBackground"], "#065f46")

    def test_sync_window_title_all_repos_iteration(self) -> None:
        """[CMM-TITLE-06] Verify --all-repos synchronizes all repos under workspace root."""
        import json

        ws_dir = self.workspace / "AllReposTest"
        ws_dir.mkdir(parents=True, exist_ok=True)
        repo_names = ["lyrics-sync", "D3Nexus", "nexus", "ai-agent-tools"]
        for rname in repo_names:
            rdir = ws_dir / rname
            rdir.mkdir(parents=True, exist_ok=True)
            (rdir / ".git").mkdir(parents=True, exist_ok=True)

        res = self.run_cli([
            "--workspace-root", str(ws_dir / "ai-agent-tools"),
            "--sync-title",
            "--all-repos",
            "--profile", "peter",
        ])
        self.assertEqual(res.returncode, 0, f"stderr: {res.stderr}")

        expected_colors = {
            "lyrics-sync": "#7f1d1d",
            "D3Nexus": "#065f46",
            "nexus": "#0d47a1",
            "ai-agent-tools": "#b45309",
        }
        for rname, color in expected_colors.items():
            s_file = ws_dir / rname / ".vscode" / "settings.json"
            self.assertTrue(s_file.exists(), f"Settings missing for {rname}")
            data = json.loads(s_file.read_text(encoding="utf-8"))
            self.assertIn("[@peter]", data["window.title"])
            colors = data["workbench.colorCustomizations"]
            self.assertEqual(colors["titleBar.activeBackground"], color)
            self.assertEqual(colors["titleBar.inactiveBackground"], color)


    def test_extract_email_id_from_profile(self) -> None:
        """[CMM-TITLE-07] Verify dynamic email ID extraction from profile's state.vscdb."""
        import sqlite3
        import json
        from resume_context import extract_email_id_from_profile

        mock_profile = self.workspace / "mock_profile"
        storage_dir = mock_profile / "data" / "User" / "globalStorage"
        storage_dir.mkdir(parents=True, exist_ok=True)
        db_file = storage_dir / "state.vscdb"

        conn = sqlite3.connect(str(db_file))
        cursor = conn.cursor()
        cursor.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value TEXT)")
        payload = json.dumps({
            "antigravity-storage": {
                "agy.onboarding.lastLoginUsername": "phungthuy8901@gmail.com"
            }
        })
        cursor.execute("INSERT INTO ItemTable VALUES (?, ?)", ("google.google-antigravity", payload))
        conn.commit()
        conn.close()

        email_id = extract_email_id_from_profile(mock_profile)
        self.assertEqual(email_id, "phungthuy8901")

    def test_sync_window_title_worktree_isolation(self) -> None:
        """[CMM-TITLE-08] Verify sync_window_title inside worktree updates worktree settings without overwriting primary repo."""
        import json

        primary_vscode = self.repo_dir / ".vscode"
        primary_vscode.mkdir(parents=True, exist_ok=True)
        primary_settings = primary_vscode / "settings.json"
        primary_settings.write_text(json.dumps({
            "window.title": "🟠 [AGENT-TOOLS] [@danhdue] Primary Title",
        }), encoding="utf-8")

        # Create epic definition in primary .devtool (English doc + ignored Vietnamese decoy)
        epic_dir = self.repo_dir / ".devtool" / "epic" / "isolated_epic"
        epic_dir.mkdir(parents=True, exist_ok=True)
        (epic_dir / "isolated_epic.vi.md").write_text("# Epic: Kiểm Thử Worktree Độc Lập\n", encoding="utf-8")
        (epic_dir / "isolated_epic.md").write_text("# Epic: Isolated Worktree Test\n", encoding="utf-8")

        # Create git worktree
        wt_dir = self.repo_dir / ".worktrees" / "isolated_epic"
        subprocess.run(
            ["git", "worktree", "add", str(wt_dir), "-b", "epic/isolated_epic", "main"],
            cwd=self.repo_dir,
            capture_output=True,
            check=True,
        )

        # Run --sync-title from inside worktree
        res = self.run_cli(["--sync-title", "--profile", "peter"], cwd=wt_dir)
        self.assertEqual(res.returncode, 0, f"stderr: {res.stderr}")

        # Assert worktree settings were created and contain isolated title
        wt_settings = wt_dir / ".vscode" / "settings.json"
        self.assertTrue(wt_settings.exists(), "Worktree .vscode/settings.json was not created")
        wt_data = json.loads(wt_settings.read_text(encoding="utf-8"))
        self.assertIn("[@peter]", wt_data["window.title"])
        self.assertIn("Isolated Worktree Test", wt_data["window.title"])
        self.assertNotIn("Kiểm Thử Worktree Độc Lập", wt_data["window.title"])

        # Assert primary repo settings were NOT overwritten
        primary_data = json.loads(primary_settings.read_text(encoding="utf-8"))
        self.assertEqual(primary_data["window.title"], "🟠 [AGENT-TOOLS] [@danhdue] Primary Title")

    def test_tto_hp_06_compact_mode_scoped_and_capped(self) -> None:
        """[TTO-HP-06] --compact scopes to active epic, omits unrelated ledger dumps, and stays <= 4096 UTF-8 bytes."""
        devtool = self.repo_dir / ".devtool"
        (devtool / "epic" / "demo_epic").mkdir(parents=True, exist_ok=True)
        (devtool / "epic" / "demo_epic" / "demo_epic.en.md").write_text(
            "# Demo Epic\n\n- **Epic name**: demo_epic\n- **Status**: Stage 3\n",
            encoding="utf-8",
        )
        (devtool / "state").mkdir(parents=True, exist_ok=True)
        (devtool / "state" / "demo_epic.md").write_text(
            "# Active Epic: demo_epic\n- Role: programmer\n\n## Recent Decisions Locked:\n- Keep output <= 4KB\n\n## Repo/Task Status:\n- Stage 3 active\n\n## Next Immediate Step:\n- Run task_01\n",
            encoding="utf-8",
        )
        (devtool / "state" / "unrelated_epic.md").write_text(
            "# Active Epic: unrelated_epic\n- Should never appear\n",
            encoding="utf-8",
        )
        features = devtool / "features"
        features.mkdir(parents=True, exist_ok=True)
        for i in range(1, 35):
            ep = "demo_epic" if i <= 2 else f"other_epic_{i}"
            (features / f"task_{i:02d}_item.md").write_text(
                f'---\nid: "task_{i:02d}_item"\nstatus: "todo"\nepic: "{ep}"\n---\n\n# Task {i}\n',
                encoding="utf-8",
            )
        (devtool / "PROJECT_LEDGER.md").write_text(
            "# Project Ledger\n\n" + "".join(f"- [2026-11-12] milestone_{k}: {'x' * 120}\n" for k in range(90)),
            encoding="utf-8",
        )
        contracts = self.repo_dir / "shared-contracts" / "core"
        contracts.mkdir(parents=True, exist_ok=True)
        (contracts / "gaps_and_rfcs.md").write_text(
            "# Gaps\n\n## GAP-01 — Open demo_epic rate guard\n- Status: OPEN\n- Epic: demo_epic\n"
            + ("Filler noise line.\n" * 120),
            encoding="utf-8",
        )
        subprocess.run(["git", "-C", str(self.repo_dir), "add", "-A"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.repo_dir), "commit", "-q", "-m", "Add epic fixtures"], check=True, capture_output=True)

        res = self.run_cli([
            "--workspace-root", str(self.workspace),
            "--repo", "ai-agent-tools",
            "--epic", "demo_epic",
            "--compact",
        ])
        self.assertEqual(res.returncode, 0, res.stderr)
        payload = res.stdout
        self.assertLessEqual(len(payload.encode("utf-8")), 4096)
        self.assertIn("demo_epic", payload)
        self.assertIn("task_01_item.md", payload)
        self.assertIn("GAP-01", payload)
        self.assertNotIn("other_epic_15", payload)
        self.assertNotIn("unrelated_epic", payload)
        self.assertNotIn("milestone_10", payload)
        self.assertNotIn("Filler noise line", payload)

        # Extreme task volume still respects hard 4096-byte UTF-8 ceiling
        for i in range(1, 120):
            (features / f"task_bulk_{i:03d}.md").write_text(
                f'---\nid: "task_bulk_{i:03d}"\nstatus: "todo"\nepic: "demo_epic"\n---\n\n# Tác vụ {i} — kiểm thử giới hạn byte dài {"đ" * 40}\n',
                encoding="utf-8",
            )
        res_bulk = self.run_cli([
            "--workspace-root", str(self.workspace),
            "--repo", "ai-agent-tools",
            "--epic", "demo_epic",
            "--compact",
        ])
        self.assertEqual(res_bulk.returncode, 0, res_bulk.stderr)
        self.assertLessEqual(len(res_bulk.stdout.encode("utf-8")), 4096)
        self.assertIn("demo_epic", res_bulk.stdout)

        # Ensure .vscode/settings.json was not mutated by --compact
        self.assertFalse((self.repo_dir / ".vscode" / "settings.json").exists())

    def test_tto_hp_06_emit_handoff_prompt_config_and_legacy_upgrade(self) -> None:
        """[TTO-HP-06] emit_handoff_prompt resolves persona_config bindings and ignores legacy review_config.json."""
        import json
        from resume_context import resolve_programmer_model_config

        devtool = self.repo_dir / ".devtool"
        devtool.mkdir(parents=True, exist_ok=True)
        cfg_file = devtool / "review_config.json"

        # 1. Missing config -> default gemini-4-hydrogen-xhigh / xhigh
        res_default = self.run_cli(["--emit-prompt", "implement", "--epic", "demo_epic"])
        self.assertEqual(res_default.returncode, 0, res_default.stderr)
        self.assertIn("gemini-4-hydrogen-xhigh", res_default.stdout)
        self.assertIn("xhigh", res_default.stdout)
        self.assertNotIn("Gemini Flash 3.8", res_default.stdout)

        # 2. resolve_programmer_model_config normalizes extra effort and upgrades legacy models
        cfg_file.write_text(
            json.dumps({"providers": {"programmer": {"model": "gemini-4-hydrogen-xhigh", "thinking_level": "extra"}}}),
            encoding="utf-8",
        )
        self.assertEqual(resolve_programmer_model_config(self.repo_dir), ("gemini-4-hydrogen-xhigh", "xhigh"))

        cfg_file.write_text(
            json.dumps({"providers": {"programmer": {"model": "gemini-3.8-flash-high", "thinking_level": "high"}}}),
            encoding="utf-8",
        )
        self.assertEqual(resolve_programmer_model_config(self.repo_dir), ("gemini-4-hydrogen-xhigh", "xhigh"))

        # 3. Legacy review_config.json is ignored by emit_handoff_prompt; .agents/config/personas.json wins
        cfg_file.write_text(
            json.dumps({"providers": {"programmer": {"model": "claude-sonnet-4-6", "thinking_level": "medium"}}}),
            encoding="utf-8",
        )
        res_ignored = self.run_cli(["--emit-prompt", "implement", "--epic", "demo_epic"])
        self.assertEqual(res_ignored.returncode, 0, res_ignored.stderr)
        self.assertNotIn("claude-sonnet-4-6", res_ignored.stdout)

        personas_dir = self.repo_dir / ".agents" / "config"
        personas_dir.mkdir(parents=True, exist_ok=True)
        (personas_dir / "personas.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "active_preset": "default",
                    "overrides": {
                        "programmer": {"model": "claude-sonnet", "effort": "medium"},
                    },
                }
            ),
            encoding="utf-8",
        )
        res_custom = self.run_cli([
            "--workspace-root", str(self.workspace),
            "--repo", "ai-agent-tools",
            "--emit-prompt", "implement",
            "--epic", "demo_epic",
        ])
        self.assertEqual(res_custom.returncode, 0, res_custom.stderr)
        self.assertIn("dev_config.py dispatch --persona programmer --mode write", res_custom.stdout)
        self.assertIn("resolved: claude, model: sonnet, effort: medium", res_custom.stdout)
        self.assertNotIn("claude -p", res_custom.stdout)

    def test_compact_context_emits_single_hld_line_across_roots(self) -> None:
        """build_compact_context stops scanning roots once the active epic HLD line is emitted."""
        from resume_context import build_compact_context

        main_root = self.workspace / "main_repo_copy"
        wt_root = self.workspace / "wt_repo_copy"
        for copy_root, status_label in ((main_root, "In Progress"), (wt_root, "Packaged (2026-11-12)")):
            ep_dir = copy_root / ".devtool" / "epic" / "demo_epic"
            ep_dir.mkdir(parents=True, exist_ok=True)
            (ep_dir / "demo_epic.en.md").write_text(
                f"# Epic: Demo Epic\n- **Epic**: demo-epic\n- **Status**: {status_label}\n",
                encoding="utf-8",
            )
        compact = build_compact_context(main_root, worktree_root=wt_root, epic_slug="demo-epic")
        hld_lines = [ln for ln in compact.splitlines() if ln.startswith("HLD (")]
        self.assertEqual(len(hld_lines), 1)
        self.assertIn("Packaged (2026-11-12)", hld_lines[0])

    def test_run_cli_isolates_home_and_profile_env(self) -> None:
        """run_cli isolates HOME/REAL_HOME to workspace and strips AGY_PROFILE/ANTIGRAVITY_PROFILE."""
        import json

        polluted_host = self.workspace / "polluted_host_home"
        host_d3 = polluted_host / ".d3nexus"
        host_d3.mkdir(parents=True, exist_ok=True)
        (host_d3 / "personas.json").write_text(
            json.dumps({"schema_version": 1, "active_preset": "all-claude"}),
            encoding="utf-8",
        )
        with mock.patch.dict(
            os.environ,
            {
                "HOME": str(polluted_host),
                "REAL_HOME": str(polluted_host),
                "AGY_PROFILE": "host_profile",
                "ANTIGRAVITY_PROFILE": "host_antigravity",
            },
        ):
            res_isolated = self.run_cli(["--emit-prompt", "implement", "--epic", "demo_epic"])
            self.assertEqual(res_isolated.returncode, 0, res_isolated.stderr)
            self.assertIn("gemini-4-hydrogen-xhigh", res_isolated.stdout)
            self.assertNotIn("sonnet", res_isolated.stdout)
            self.assertNotIn("claude -p", res_isolated.stdout)

            prof_res = self.run_cli(["--detect-profile"])
            self.assertEqual(prof_res.returncode, 0, prof_res.stderr)
            self.assertNotIn("host_profile", prof_res.stdout)
            self.assertNotIn("host_antigravity", prof_res.stdout)

            temp_d3 = self.home_dir / ".d3nexus"
            temp_d3.mkdir(parents=True, exist_ok=True)
            (temp_d3 / "personas.json").write_text(
                json.dumps({"schema_version": 1, "active_preset": "all-claude"}),
                encoding="utf-8",
            )
            res_temp_global = self.run_cli(["--emit-prompt", "implement", "--epic", "demo_epic"])
            self.assertEqual(res_temp_global.returncode, 0, res_temp_global.stderr)
            self.assertIn("dev_config.py dispatch --persona programmer --mode write", res_temp_global.stdout)
            self.assertIn("resolved: claude, model: sonnet, effort: high", res_temp_global.stdout)
            self.assertNotIn("claude -p", res_temp_global.stdout)


if __name__ == "__main__":
    unittest.main()
