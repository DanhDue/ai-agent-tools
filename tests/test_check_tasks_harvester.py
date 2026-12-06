"""Unit tests for check-tasks harvester engine and data models.

Covers BDD Scenarios:
- CTD-HP-01: Multi-repo harvesting discovers all projects, worktrees, and styling metadata
- CTD-EC-01: Graceful fallback when .vscode/settings.json is absent
- CTD-EC-02: Graceful handling of repositories without active epics
- CTD-EC-03: Parsing dirty worktrees and detached HEAD commits
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

# Ensure skills/check-tasks/resources/scripts is on sys.path
SCRIPT_DIR = (
    Path(__file__).resolve().parent.parent
    / "skills"
    / "check-tasks"
    / "resources"
    / "scripts"
)
sys.path.insert(0, str(SCRIPT_DIR))

try:
    from check_tasks import (
        CANONICAL_SIGNATURES,
        DashboardGraph,
        RepoMetadata,
        TaskProgress,
        TwoTierMemory,
        WorktreeMetadata,
        extract_task_progress,
        extract_two_tier_memory,
        extract_vscode_styling,
        get_completed_epic_slugs,
        harvest_dashboard_graph,
        harvest_epics_overview,
        normalize_task_status,
        resolve_active_epic,
        scan_repo,
        scan_worktrees,
        discover_antigravity_profiles,
    )
except ImportError:
    # During RED phase, check_tasks may not exist yet
    pass


class TestCheckTasksHarvester_Integration(unittest.TestCase):
    """Test suite for data models and harvester functions."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.workspace_root = Path(self.temp_dir.name)
        home_dir = tempfile.TemporaryDirectory()
        self.addCleanup(home_dir.cleanup)
        env_patch = mock.patch.dict(
            os.environ, {"HOME": home_dir.name, "REAL_HOME": home_dir.name}
        )
        env_patch.start()
        self.addCleanup(env_patch.stop)
        for profile_var in ("AGY_PROFILE", "ANTIGRAVITY_PROFILE"):
            os.environ.pop(profile_var, None)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_ctd_hp_01(self) -> None:
        """[CTD-HP-01] Multi-repo harvesting discovers all projects, worktrees, and styling metadata."""
        # Create 4 mock repos
        repo_names = ["ai-agent-tools", "lyrics-sync", "nexus", "D3Nexus"]
        for name in repo_names:
            repo_path = self.workspace_root / name
            repo_path.mkdir(parents=True)
            # Init git
            subprocess.run(
                ["git", "init", "-b", "main"],
                cwd=str(repo_path),
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "config", "user.email", "test@test.local"],
                cwd=str(repo_path),
                check=True,
            )
            subprocess.run(
                ["git", "config", "user.name", "Test User"],
                cwd=str(repo_path),
                check=True,
            )
            # Create a commit
            (repo_path / "README.md").write_text(f"# {name}\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=str(repo_path), check=True)
            subprocess.run(
                ["git", "commit", "-m", "Initial commit"],
                cwd=str(repo_path),
                check=True,
            )

            # Setup .vscode/settings.json
            vscode_dir = repo_path / ".vscode"
            vscode_dir.mkdir(parents=True)
            color = CANONICAL_SIGNATURES.get(name, "#333333")
            settings = {
                "workbench.colorCustomizations": {
                    "titleBar.activeBackground": color,
                    "statusBar.background": color,
                },
                "window.title": f"[{name.upper()}] [@testuser] Epic: Test Epic - Stage 3",
            }
            (vscode_dir / "settings.json").write_text(
                json.dumps(settings), encoding="utf-8"
            )

            # Setup .devtool/features with tasks
            features_dir = repo_path / ".devtool" / "features"
            features_dir.mkdir(parents=True)
            (features_dir / "task_01.md").write_text(
                '---\nid: "task_01"\nstatus: "done"\nepic: "test-epic"\n---\n# Task 1\n',
                encoding="utf-8",
            )
            (features_dir / "task_02.md").write_text(
                '---\nid: "task_02"\nstatus: "in-progress"\nepic: "test-epic"\n---\n# Task 2\n',
                encoding="utf-8",
            )
            (features_dir / "task_03.md").write_text(
                '---\nid: "task_03"\nstatus: "todo"\nepic: "test-epic"\n---\n# Task 3\n',
                encoding="utf-8",
            )

        graph = harvest_dashboard_graph(self.workspace_root, max_workers=2)
        self.assertIsInstance(graph, DashboardGraph)
        self.assertEqual(len(graph.repos), 4)
        repo_map = {r.name: r for r in graph.repos}
        for name in repo_names:
            self.assertIn(name, repo_map)
            r = repo_map[name]
            self.assertEqual(r.theme_color, CANONICAL_SIGNATURES[name])
            self.assertIn("@testuser", r.window_title)
            self.assertEqual(r.task_progress.total_tasks, 3)
            self.assertEqual(r.task_progress.done_tasks, 1)
            self.assertEqual(r.task_progress.in_progress_tasks, 1)
            self.assertEqual(r.task_progress.todo_tasks, 1)
            self.assertAlmostEqual(r.task_progress.percentage, 33.3, places=1)

    def test_ctd_ec_01(self) -> None:
        """[CTD-EC-01] Graceful fallback when .vscode/settings.json is absent."""
        repo_path = self.workspace_root / "lyrics-sync"
        repo_path.mkdir(parents=True)
        subprocess.run(
            ["git", "init", "-b", "main"],
            cwd=str(repo_path),
            check=True,
            capture_output=True,
        )

        color, title = extract_vscode_styling(repo_path)
        self.assertEqual(color, CANONICAL_SIGNATURES["lyrics-sync"])
        self.assertEqual(title, "lyrics-sync")

        # Unknown repo fallback
        unknown_path = self.workspace_root / "unknown_project"
        unknown_path.mkdir(parents=True)
        color_u, title_u = extract_vscode_styling(unknown_path)
        self.assertTrue(color_u.startswith("#"))
        self.assertEqual(title_u, "unknown_project")

    def test_ctd_ec_02(self) -> None:
        """[CTD-EC-02] Graceful handling of repositories without active epics."""
        repo_path = self.workspace_root / "empty-repo"
        repo_path.mkdir(parents=True)
        subprocess.run(
            ["git", "init", "-b", "main"],
            cwd=str(repo_path),
            check=True,
            capture_output=True,
        )

        active_epic = resolve_active_epic(repo_path)
        self.assertIsNone(active_epic)

        progress = extract_task_progress(repo_path, active_epic)
        self.assertEqual(progress.total_tasks, 0)
        self.assertEqual(progress.done_tasks, 0)
        self.assertEqual(progress.in_progress_tasks, 0)
        self.assertEqual(progress.todo_tasks, 0)
        self.assertEqual(progress.percentage, 0.0)
        self.assertIsNone(progress.active_task_name)

    def test_ctd_ec_03(self) -> None:
        """[CTD-EC-03] Parsing dirty worktrees and detached HEAD commits."""
        repo_path = self.workspace_root / "dirty-repo"
        repo_path.mkdir(parents=True)
        subprocess.run(
            ["git", "init", "-b", "main"],
            cwd=str(repo_path),
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "config", "user.email", "test@test.local"],
            cwd=str(repo_path),
            check=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "Test User"], cwd=str(repo_path), check=True
        )

        (repo_path / "file1.txt").write_text("commit 1", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=str(repo_path), check=True)
        subprocess.run(
            ["git", "commit", "-m", "First commit"], cwd=str(repo_path), check=True
        )

        # Checkout detached HEAD
        head_rev = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(repo_path),
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        subprocess.run(
            ["git", "checkout", head_rev],
            cwd=str(repo_path),
            check=True,
            capture_output=True,
        )

        # Modify a file to make it dirty
        (repo_path / "file2.txt").write_text("unstaged change", encoding="utf-8")

        worktrees = scan_worktrees(repo_path)
        self.assertEqual(len(worktrees), 1)
        wt = worktrees[0]
        self.assertTrue(wt.is_detached)
        self.assertTrue(wt.is_dirty)
        self.assertGreaterEqual(wt.dirty_file_count, 1)
        self.assertEqual(wt.head_sha, head_rev)

    def test_normalize_task_status(self) -> None:
        """Test normalization of status strings from underscore to hyphen."""
        self.assertEqual(normalize_task_status("in_progress"), "in-progress")
        self.assertEqual(normalize_task_status("in-progress"), "in-progress")
        self.assertEqual(normalize_task_status("done"), "done")
        self.assertEqual(normalize_task_status("todo"), "todo")
        self.assertEqual(normalize_task_status("backlog"), "backlog")
        self.assertEqual(normalize_task_status("review"), "review")
        self.assertEqual(normalize_task_status("UNKNOWN_VAL"), "backlog")

    def test_two_tier_memory_extraction(self) -> None:
        """Test extraction of Two-Tier Memory."""
        repo_path = self.workspace_root / "mem-repo"
        repo_path.mkdir(parents=True)
        devtool_dir = repo_path / ".devtool"
        devtool_dir.mkdir(parents=True)

        ledger_content = (
            "# Project Architectural Ledger\n\n"
            "## 2. Completed Epics & Architectural Milestones\n"
            "- **[2026-10-31] `context_memory_management`**: Delivered Two-Tier Project Memory\n"
            "- **[2026-11-11] `autonomous_lifecycle_runner`**: Complete Autonomous Lifecycle Runner\n"
        )
        (devtool_dir / "PROJECT_LEDGER.md").write_text(ledger_content, encoding="utf-8")

        assistant_state = (
            "# Active Epic: test_epic\n"
            "- Role: programmer | Updated: 2026-11-11 08:41\n\n"
            "## Repo/Task Status:\n"
            "- In Progress\n"
        )
        (devtool_dir / "assistant_state.md").write_text(
            assistant_state, encoding="utf-8"
        )

        memory = extract_two_tier_memory(repo_path)
        self.assertIsInstance(memory, TwoTierMemory)
        self.assertEqual(memory.total_milestones, 2)
        self.assertIsNotNone(memory.last_milestone)
        assert memory.last_milestone is not None
        self.assertIn("autonomous_lifecycle_runner", memory.last_milestone)
        self.assertEqual(memory.assistant_state_role, "programmer")
        self.assertEqual(memory.assistant_state_status, "In Progress")

    def test_discover_antigravity_profiles(self) -> None:
        """Verify discover_antigravity_profiles discovers all valid profiles under antigravity_homes."""
        homes_dir = self.workspace_root / "antigravity_homes"
        homes_dir.mkdir()
        (homes_dir / "profile_a" / ".gemini").mkdir(parents=True)
        (homes_dir / "profile_b" / ".antigravity").mkdir(parents=True)
        (homes_dir / "not_a_profile").mkdir()  # no markers

        profiles = discover_antigravity_profiles(real_home=self.workspace_root)
        self.assertIn("profile_a", profiles)
        self.assertIn("profile_b", profiles)
        self.assertNotIn("not_a_profile", profiles)

    def test_epic_done_in_hld_is_recognized_as_completed(self) -> None:
        """Verify an epic with Status: Done in its design document is recognized as completed."""
        repo_path = self.workspace_root / "repo_hld_done"
        repo_path.mkdir()
        devtool_dir = repo_path / ".devtool"
        epic_dir = devtool_dir / "epic" / "my_done_epic"
        epic_dir.mkdir(parents=True)

        hld_content = (
            "# Epic: My Done Epic\n\n"
            "## 1. Meta Data\n\n"
            "- **Epic name**: `my_done_epic`\n"
            "- **Status**: Done\n"
            "- **Target Release**: 1.0.0\n"
        )
        (epic_dir / "my_done_epic.en.md").write_text(hld_content, encoding="utf-8")

        completed = get_completed_epic_slugs(repo_path)
        self.assertIn("my_done_epic", completed)

        summary = harvest_epics_overview(repo_path)
        self.assertEqual(len(summary.epics), 1)
        self.assertEqual(summary.epics[0]["status"], "done")

        # resolve_active_epic should not pick my_done_epic
        active = resolve_active_epic(repo_path)
        self.assertNotEqual(active, "my_done_epic")

    def test_extract_epic_hld_status_legacy_and_multiformat_variants(self) -> None:
        """Verify extract_epic_hld_status parses legacy markdown variants without false-done matches."""
        from check_tasks import extract_epic_hld_status

        cases = [
            ("colon_inside_bold", "- **Status:** Done\n", "done"),
            (
                "blockquote_done",
                "> **Status:** Done (All 43 Tasks Completed)\n",
                "done",
            ),
            ("bold_value_done", "- **Status**: **Done** (2026-09-04)\n", "done"),
            # Vietnamese labels only occurred in .vi.md mirrors, which are no longer read
            (
                "vi_label_unbulleted_ignored",
                "**Trạng thái**: Hoàn tất — đã merge\n",
                None,
            ),
            (
                "table_complete",
                "| **Status** | Complete — all 15 tasks verified |\n",
                "done",
            ),
            (
                "vi_label_table_ignored",
                "| Trạng thái | Đã hoàn thành (Completed) |\n",
                None,
            ),
            ("yaml_done", "```yaml\nKind: document\nStatus: Done\n```\n", "done"),
            (
                "heading_done",
                "```yaml\nKind: document\n```\n\n## Status\n\nDone\n",
                "done",
            ),
            ("vi_label_capitalized_ignored", "- **Trạng Thái**: `todo`\n", None),
            (
                "table_ready",
                "| Status | Ready for implementation — Gate 2 confirmed |\n",
                "unstarted",
            ),
            (
                "yaml_queued",
                "```yaml\nKind: document\nStatus: Queued (backlog)\n```\n",
                "unstarted",
            ),
            ("blockquote_in_progress", "> **Status:** In Progress\n", "in_progress"),
            (
                "supersedes_other_not_abandon",
                "## Status\nApproved — ready for writing-plans / supersedes the current scope.\n",
                "unstarted",
            ),
            (
                "proposed_gate_2",
                "- **Status**: Proposed (Gate 2 Review)\n",
                "unstarted",
            ),
            ("negated_incomplete", "- **Status**: Incomplete — not done yet\n", None),
        ]
        for slug, body, expected in cases:
            with self.subTest(slug=slug):
                epic_dir = self.workspace_root / "variants" / ".devtool" / "epic" / slug
                epic_dir.mkdir(parents=True, exist_ok=True)
                (epic_dir / f"{slug}.en.md").write_text(
                    f"# {slug}\n\n{body}", encoding="utf-8"
                )
                self.assertEqual(extract_epic_hld_status(epic_dir, slug), expected)

    def test_extract_epic_hld_status_ignores_review_and_bdd_sidecars(self) -> None:
        """Review logs and BDD scenario files never mark an unstarted epic as done."""
        from check_tasks import extract_epic_hld_status

        slug = "sidecar_review_epic"
        epic_dir = self.workspace_root / "variants" / ".devtool" / "epic" / slug
        epic_dir.mkdir(parents=True, exist_ok=True)
        (epic_dir / f"{slug}.md").write_text(
            f"# {slug}\n\n- **Status**: Custom Unrecognized Label\n", encoding="utf-8"
        )
        (epic_dir / "principal_review.md").write_text(
            "## Round 1\n\n- **Status**: completed\n", encoding="utf-8"
        )
        (epic_dir / "cross_model_review.md").write_text(
            "## Round 1\n\n- **Status**: completed\n", encoding="utf-8"
        )
        (epic_dir / "bdd_scenarios.md").write_text(
            "- **Status**: Done\n", encoding="utf-8"
        )
        self.assertIsNone(extract_epic_hld_status(epic_dir, slug))

    def test_heartbeat_slots_overlay_todo_to_in_progress_and_review_without_dirtying_worktree(
        self,
    ) -> None:
        """Heartbeat slot statuses ('working'/'review') map clean 'todo' tasks to 'in-progress'/'review'."""
        repo_path = self.workspace_root / "hb-overlay-repo"
        repo_path.mkdir(parents=True)
        subprocess.run(
            ["git", "init", "-b", "main"],
            cwd=str(repo_path),
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "config", "user.email", "test@test.local"],
            cwd=str(repo_path),
            check=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "Test User"],
            cwd=str(repo_path),
            check=True,
        )
        epic_slug = "demo-epic"
        epic_dir = "demo_epic"
        epic_docs = repo_path / ".devtool" / "epic" / epic_dir
        epic_docs.mkdir(parents=True)
        (epic_docs / f"{epic_dir}.en.md").write_text(
            "# Demo Epic\n\n- **Status**: In Progress\n", encoding="utf-8"
        )
        (repo_path / "README.md").write_text("# Overlay Test\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=str(repo_path), check=True)
        subprocess.run(
            ["git", "commit", "-m", "Initial commit"],
            cwd=str(repo_path),
            check=True,
            capture_output=True,
        )

        # Create clean main_wt under .worktrees/epic/<epic_dir> with todo/done tasks on disk
        main_wt = repo_path / ".worktrees" / "epic" / epic_dir
        main_wt.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["git", "worktree", "add", "-q", str(main_wt), "-b", f"epic/{epic_slug}"],
            cwd=str(repo_path),
            check=True,
            capture_output=True,
        )
        wt_done = main_wt / ".devtool" / "features" / "done"
        wt_feat = main_wt / ".devtool" / "features"
        wt_done.mkdir(parents=True, exist_ok=True)
        (wt_done / "task_01_done_base.md").write_text(
            '---\nid: "task_01_done_base"\nstatus: "done"\nepic: "demo_epic"\n---\n# Task 1 Done\n',
            encoding="utf-8",
        )
        (wt_feat / "task_02_worker_work.md").write_text(
            '---\nid: "task_02_worker_work"\nstatus: "todo"\nepic: "demo_epic"\n---\n# Task 2 Worker\n',
            encoding="utf-8",
        )
        (wt_feat / "task_03_in_review.md").write_text(
            '---\nid: "task_03_in_review"\nstatus: "todo"\nepic: "demo_epic"\n---\n# Task 3 Review\n',
            encoding="utf-8",
        )
        (wt_feat / "task_20_future.md").write_text(
            '---\nid: "task_20_future"\nstatus: "todo"\nepic: "demo_epic"\n---\n# Task 20 Future\n',
            encoding="utf-8",
        )
        subprocess.run(["git", "add", "."], cwd=str(main_wt), check=True)
        subprocess.run(
            ["git", "commit", "-m", "Seed tasks"],
            cwd=str(main_wt),
            check=True,
            capture_output=True,
        )

        state_dir = repo_path / ".devtool" / "state"
        state_dir.mkdir(parents=True, exist_ok=True)
        hb_file = state_dir / f"{epic_slug}.heartbeat.json"
        hb_file.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "generation": 5,
                    "epic_slug": epic_slug,
                    "active_wave": 1,
                    "active_tasks": ["task_02_worker_work", "task_03_in_review"],
                    "slots": {
                        "slot-1": {
                            "status": "working",
                            "task_id": "task_2",
                        },
                        "slot-2": {
                            "status": "review",
                            "task_id": "task_03_in_review",
                        },
                        "slot-3": {
                            "status": "working",
                            "task_id": "task_01_done_base",
                        },
                        "slot-4": {
                            "status": "idle",
                            "task_id": "task_20_future",
                        },
                    },
                }
            ),
            encoding="utf-8",
        )

        progress = extract_task_progress(repo_path, epic_dir)
        by_id = {t["id"]: t for t in progress.tasks}
        # 'done' must never be downgraded by stale working slot
        self.assertEqual(by_id["task_01_done_base"]["status"], "done")
        # Shorthand 'task_2' maps cleanly to 'task_02_worker_work' (not 'task_20_future')
        self.assertEqual(by_id["task_02_worker_work"]["status"], "in-progress")
        self.assertEqual(by_id["task_02_worker_work"].get("slot"), "slot-1")
        # 'review' slot maps 'todo' -> 'review'
        self.assertEqual(by_id["task_03_in_review"]["status"], "review")
        self.assertEqual(by_id["task_03_in_review"].get("slot"), "slot-2")
        # 'idle' slot leaves task_20_future as 'todo'
        self.assertEqual(by_id["task_20_future"]["status"], "todo")

        self.assertEqual(progress.done_tasks, 1)
        self.assertEqual(progress.in_progress_tasks, 1)
        self.assertEqual(progress.review_tasks, 1)
        self.assertEqual(progress.todo_tasks, 1)
        self.assertEqual(progress.active_task_name, "Task 2 Worker")

        # Verify main_wt stays completely clean (zero dirty files)
        wt_status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(main_wt),
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        self.assertEqual(wt_status, "")

    def test_resolve_active_epic_rejects_report_md_archived_events_and_orphan_telemetry(
        self,
    ) -> None:
        """Report .md files (e.g. dtq_gate5_report.md), archived events/heartbeat epics, Gate 5 PASS epics, task_-prefixed ledger slugs, and orphan heartbeats never resurrect as active_epic."""
        repo_path = self.workspace_root / "nexus"
        repo_path.mkdir(parents=True)
        subprocess.run(
            ["git", "init", "-b", "develop"],
            cwd=str(repo_path),
            check=True,
            capture_output=True,
        )

        devtool = repo_path / ".devtool"
        state_dir = devtool / "state"
        archive_dir = devtool / "archive"
        state_dir.mkdir(parents=True)
        archive_dir.mkdir(parents=True)

        # 1. Non-state report markdown inside .devtool/state/ (Bug #4: dtq_gate5_report.md)
        (state_dir / "dtq_gate5_report.md").write_text(
            "# Gate 5 Report: daily_track_quota_mobile (2026-12-04)\n\n- Candidate: b120789c\n",
            encoding="utf-8",
        )

        # 2. Completed via PROJECT_LEDGER.md while gate_ledger.jsonl used `task_` prefix
        (devtool / "PROJECT_LEDGER.md").write_text(
            "# Project Ledger\n\n"
            "- **[2026-11-18] `review_cap_and_risk_triage`**: Completed review cap\n",
            encoding="utf-8",
        )

        # 3. Completed via events_* and heartbeat_* in .devtool/archive/
        (
            archive_dir
            / "events_source_integrity_and_lexical_gates_20261204_1447.jsonl"
        ).write_text("{}\n", encoding="utf-8")
        (
            archive_dir / "heartbeat_quality_check_v2_upgrade_20261128_1647.json"
        ).write_text("{}\n", encoding="utf-8")

        # 4. Gate ledger containing archived, task_-prefixed, Gate 5 PASS, and foreign orphan rows
        gate_rows = [
            {
                "timestamp": "2026-11-18T06:15:07+00:00",
                "epic": "task_review_cap_and_risk_triage",
                "gate": 1,
                "commit": "fce0b70",
                "approved": "Spec approved",
            },
            {
                "timestamp": "2026-12-01T06:12:29+00:00",
                "epic": "source_integrity_and_lexical_gates",
                "gate": 1,
                "commit": "b78abda",
                "approved": "Spec approved",
            },
            {
                "timestamp": "2026-12-02T01:00:00+00:00",
                "epic": "finished_via_gate5",
                "gate": 5,
                "status": "PASS",
                "commit": "999aaaa",
                "approved": "Merged",
            },
            {
                "timestamp": "2026-11-29T06:19:33+00:00",
                "epic": "apfs_worktree_storage_optimization",
                "gate": 1,
                "commit": "9358a4c",
                "approved": "Foreign repo spec row with zero local files",
            },
        ]
        (state_dir / "gate_ledger.jsonl").write_text(
            "\n".join(json.dumps(r) for r in gate_rows) + "\n",
            encoding="utf-8",
        )

        # 5. Standalone quality_check heartbeat + backlog follow-up task must NOT promote an active epic
        features_dir = devtool / "features"
        features_dir.mkdir(parents=True, exist_ok=True)
        (features_dir / "task_119_followup.md").write_text(
            "---\nid: task_119_followup\nstatus: backlog\nepic: network_security_hardening\n---\n# Follow-up\n",
            encoding="utf-8",
        )
        (state_dir / "network_security_hardening.heartbeat.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "generation": 2,
                    "epic_slug": "network_security_hardening",
                    "stage": "",
                    "sub_step": "quality_check",
                    "updated_at": "2026-12-06T09:22:49+00:00",
                }
            ),
            encoding="utf-8",
        )

        completed = get_completed_epic_slugs(repo_path)
        self.assertIn("source_integrity_and_lexical_gates", completed)
        self.assertIn("quality_check_v2_upgrade", completed)
        self.assertIn("finished_via_gate5", completed)
        self.assertIsNone(resolve_active_epic(repo_path))

        # 6. Now add a legitimate per-epic state file with `# Active Epic:` header -> resolves cleanly
        (state_dir / "legit_stage1_epic.md").write_text(
            "# Active Epic: legit_stage1_epic\n- Role: architect | Updated: 2026-12-07 01:00\n",
            encoding="utf-8",
        )
        self.assertEqual(resolve_active_epic(repo_path), "legit_stage1_epic")


if __name__ == "__main__":
    unittest.main()
