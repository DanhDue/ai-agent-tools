#!/usr/bin/env python3
"""End-to-end subcutaneous acceptance suite for Full Auto Mode multi-epic stacked queues.

Covers BDD Scenario:
- FAM-HP-04: Single lifecycle_runner --epics invocation coordinates multi-parent stacked queue to Gate 4, auto-disarms once, and emits Unified Gate 5 report
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
from types import ModuleType
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
BIN_D3NEXUS = REPO_ROOT / "bin" / "d3nexus"
RESUME_SCRIPT = SCRIPTS_DIR / "resume_context.py"
VERIFY_SH = REPO_ROOT / "scripts" / "verify.sh"
LIFECYCLE_SCRIPTS = REPO_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
QUALITY_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"

for _p in (
    str(LIFECYCLE_SCRIPTS),
    str(SCRIPTS_DIR),
    str(DEV_IMPL_SCRIPTS),
    str(QUALITY_SCRIPTS),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _load_module(name: str, path: Path) -> Any:
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(str(existing.__file__)).resolve() == path.resolve():
            return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None, f"Cannot load {path}"
    mod: ModuleType = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception:
        sys.modules.pop(name, None)
        raise
    return mod


full_auto_mode = _load_module("full_auto_mode", SCRIPTS_DIR / "full_auto_mode.py")
lifecycle_runner = _load_module(
    "lifecycle_runner", LIFECYCLE_SCRIPTS / "lifecycle_runner.py"
)
sync_task_status = _load_module(
    "sync_task_status", DEV_IMPL_SCRIPTS / "sync_task_status.py"
)
verify_polyglot_registry = _load_module(
    "verify_polyglot_registry", QUALITY_SCRIPTS / "verify_polyglot_registry.py"
)

FAM_TEST_SUITES: tuple[tuple[str, bool], ...] = (
    ("tests/test_fam_state_and_ledger.py", False),
    ("tests/test_fam_skill_contracts.py", True),
    ("tests/test_fam_lifecycle_hooks.py", False),
    ("tests/test_fam_runner_arbiter.py", False),
    ("tests/test_fam_end_to_end_acceptance.py", True),
)


@pytest.fixture(autouse=True)
def _isolate_host_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolate HOME, REAL_HOME, and profile env vars from live host stores."""
    fake_home = tmp_path / "_isolated_home"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("REAL_HOME", str(fake_home))
    for var in (
        "AGY_PROFILE",
        "ANTIGRAVITY_PROFILE",
        "AGY_PROGRAMMER_MODEL",
        "AGY_PROGRAMMER_EFFORT",
        "AGY_ASSISTANT_MODEL",
    ):
        monkeypatch.delenv(var, raising=False)
    return fake_home


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise AssertionError(
            f"git {' '.join(args)} failed in {cwd}: {res.stderr.strip() or res.stdout.strip()}"
        )
    return res.stdout.strip()


def _is_git_ancestor(cwd: Path, ancestor: str, descendant: str) -> bool:
    res = subprocess.run(
        ["git", "merge-base", "--is-ancestor", ancestor, descendant],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    return res.returncode == 0


def _run_cli(cwd: Path, script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def _seed_packaged_epic(
    repo: Path,
    *,
    epic_dir_name: str,
    epic_slug: str,
    status: str,
    depends_on: str,
    allowed_file: str,
) -> None:
    epic_dir = repo / ".devtool" / "epic" / epic_dir_name
    epic_dir.mkdir(parents=True, exist_ok=True)
    features_dir = repo / ".devtool" / "features"
    features_dir.mkdir(parents=True, exist_ok=True)

    (epic_dir / f"{epic_dir_name}.md").write_text(
        f"# {epic_dir_name} High-Level Design\n\n"
        f"- **Epic name**: `{epic_dir_name}`\n"
        f"- **Status**: {status}\n"
        f"- **Depends on epic**: {depends_on}\n",
        encoding="utf-8",
    )
    (epic_dir / f"2026-12-08-{epic_slug}-design.md").write_text(
        f"# {epic_slug} Design Spec\n\nApproved specification.\n",
        encoding="utf-8",
    )

    task_id = f"task_01_{epic_dir_name}"
    task_body = (
        "---\n"
        f'id: "{task_id}"\n'
        'status: "todo"\n'
        'priority: "high"\n'
        f'epic: "{epic_dir_name}"\n'
        'review_tier: "skip"\n'
        'order: "a01"\n'
        "---\n\n"
        f"# Task 01: Implement {epic_dir_name}\n\n"
        "## Files\n\n"
        "Allowed files:\n"
        f"- `{allowed_file}` (new)\n\n"
        "## Dependencies & Blockers\n\n"
        "- None.\n"
    )
    (epic_dir / f"{task_id}.md").write_text(task_body, encoding="utf-8")
    (features_dir / f"{task_id}.md").write_text(task_body, encoding="utf-8")


def _mark_epic_task_done(wt_dir: Path, epic_dir_name: str) -> None:
    task_id = f"task_01_{epic_dir_name}"
    for rel in (
        Path(".devtool") / "epic" / epic_dir_name / f"{task_id}.md",
        Path(".devtool") / "features" / f"{task_id}.md",
    ):
        task_path = wt_dir / rel
        if task_path.is_file():
            text = task_path.read_text(encoding="utf-8").replace(
                'status: "todo"', 'status: "done"'
            )
            task_path.write_text(text, encoding="utf-8")


def _write_producer_gate4_receipt(
    wt_dir: Path,
    *,
    head_sha: str,
    base_ref: str,
) -> Path:
    """Write a producer-shaped Gate 4 receipt ready for verify_polyglot_registry certification."""
    base_sha, merge_base_sha = verify_polyglot_registry._resolve_base_and_merge_base(
        wt_dir, base_ref, head_sha
    )
    assert base_sha and merge_base_sha, (
        f"Failed resolving base={base_ref} merge-base in {wt_dir}"
    )
    code_tree_sha = verify_polyglot_registry.compute_code_tree_fingerprint(
        wt_dir, head_sha
    )
    receipt_path = wt_dir / "build" / "quality" / "gate4_receipt.json"
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": "1.0",
        "status": "PASS",
        "profile": "epic",
        "repository_sha": head_sha,
        "verified_code_sha": head_sha,
        "base_ref": base_ref,
        "base_sha": base_sha,
        "merge_base_sha": merge_base_sha,
        "code_tree_sha": code_tree_sha,
        "gate4_complete": False,
    }
    receipt_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    # Gate 4 certifies only beside a PASS proof receipt for the same code tree (SE-12).
    proof = {
        "schema": 1,
        "status": "PASS",
        "mode": "enforce",
        "head_sha": head_sha,
        "code_tree_sha": code_tree_sha,
        "merge_base_sha": merge_base_sha,
    }
    (receipt_path.parent / "negative_proof.json").write_text(
        json.dumps(proof, indent=2) + "\n", encoding="utf-8"
    )
    return receipt_path


def _extract_flag(cmd: list[str], flag: str, default: str = "") -> str:
    if flag in cmd:
        idx = cmd.index(flag)
        if idx + 1 < len(cmd):
            return str(cmd[idx + 1])
    return default


def _write_design_pass_record(repo: Path, epic_dir: str) -> None:
    """Record a no-objection design pass for the fixture as it stands, so a Gate 2 stamp --by full-auto finds an outcome."""
    critic = _load_module(
        "critic_review",
        REPO_ROOT
        / "skills"
        / "dev-implementation"
        / "resources"
        / "scripts"
        / "critic_review.py",
    )
    reply = {
        "candidate_sha": "0" * 40,
        "position": "no-objection",
        "strongest_objection": "none",
        "assumptions_introduced": [],
        "maintainability_cost": "none",
        "simpler_alternative": "none",
        "would_a_stranger_understand": "yes",
        "stranger_missing": "",
    }
    record = critic.build_record(
        reply,
        target="design",
        bound_sha=critic.design_fingerprint(repo, epic_dir),
        head_sha="0" * 40,
        candidate=SimpleNamespace(
            provider="codex", model_id="gpt-5-5", family="openai"
        ),
        profile="default",
        design_models=[],
        design_family=[],
        design_model_source="binding",
    )
    record_path = repo / ".devtool" / "epic" / epic_dir / "critic_design.json"
    record_path.write_text(json.dumps(record) + "\n", encoding="utf-8")


def test_fam_suites_registered_in_verify_sh() -> None:
    """Assert Section 44 of scripts/verify.sh registers all 5 Full Auto Mode test suites."""
    assert VERIFY_SH.is_file(), f"Missing verify script: {VERIFY_SH}"
    verify_text = VERIFY_SH.read_text(encoding="utf-8")

    for suite_path, affects_doc_only in FAM_TEST_SUITES:
        assert (REPO_ROOT / suite_path).is_file(), (
            f"Expected suite on disk: {suite_path}"
        )
        pattern = re.compile(
            r'\(\s*"44"\s*,\s*"pytest"\s*,\s*"'
            + re.escape(suite_path)
            + r'"\s*,\s*\d+\s*,\s*'
            + ("True" if affects_doc_only else "False")
            + r"\s*\)"
        )
        assert pattern.search(verify_text), (
            f"Missing Section 44 registration in scripts/verify.sh for {suite_path} "
            f"(affects_doc_only={affects_doc_only})"
        )


class TestFamEndToEndAcceptance_Integration:
    """Tier C integration acceptance suite for Full Auto Mode stacked multi-epic queues."""

    def test_fam_hp_04_single_runner_invocation_advances_two_parent_stacked_queue_to_unified_gate5(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """[FAM-HP-04] [Tier C - Integration] Single lifecycle_runner --epics invocation coordinates multi-parent stacked queue to Gate 4, auto-disarms once, and emits Unified Gate 5 report."""
        repo = tmp_path / "repo_fam_hp04"
        repo.mkdir(parents=True, exist_ok=True)
        _git(repo, "init", "-q", "-b", "main")
        _git(repo, "config", "user.name", "FAM E2E Tester")
        _git(repo, "config", "user.email", "fam-e2e@example.invalid")

        (repo / ".gitignore").write_text(
            ".devtool/state/\n.devtool/logs/\n.devtool/GATE_LEDGER.md\n.worktrees/\nbuild/\n",
            encoding="utf-8",
        )
        quality_manifest = repo / ".agents" / "quality" / "check_quality.json"
        quality_manifest.parent.mkdir(parents=True, exist_ok=True)
        quality_manifest.write_text('{"providers": []}\n', encoding="utf-8")

        _seed_packaged_epic(
            repo,
            epic_dir_name="core_auth",
            epic_slug="core-auth",
            status="In Progress",
            depends_on="none",
            allowed_file="src/core_auth.py",
        )
        _seed_packaged_epic(
            repo,
            epic_dir_name="playlist_core",
            epic_slug="playlist-core",
            status="In Progress",
            depends_on="none",
            allowed_file="src/playlist_core.py",
        )
        _seed_packaged_epic(
            repo,
            epic_dir_name="album_playback",
            epic_slug="album-playback",
            status="Packaged",
            depends_on="core_auth, playlist_core",
            allowed_file="src/album_playback.py",
        )

        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "[QUEUE] Seed three stacked epics on main")
        main_sha_before = _git(repo, "rev-parse", "main")
        assert not (repo / ".worktrees").exists()

        # Arm Full Auto Mode via real bin/d3nexus CLI
        arm_res = _run_cli(
            repo,
            BIN_D3NEXUS,
            "full-auto",
            "on",
            "--epics",
            "core-auth,playlist-core,album-playback",
            "--base",
            "main",
            "--for",
            "8",
        )
        assert arm_res.returncode == 0, arm_res.stderr

        # Verify real resume_context.py --by full-auto Gate 1 & Gate 2 seam works while armed
        g1_res = _run_cli(
            repo,
            RESUME_SCRIPT,
            "--gate",
            "1",
            "--epic",
            "core-auth",
            "--by",
            "full-auto",
            "--approved",
            "[FULL-AUTO] Spec verified for core-auth",
        )
        assert g1_res.returncode == 0, g1_res.stderr
        _write_design_pass_record(repo, "core_auth")
        g2_res = _run_cli(
            repo,
            RESUME_SCRIPT,
            "--gate",
            "2",
            "--epic",
            "core-auth",
            "--by",
            "full-auto",
            "--approved",
            "[FULL-AUTO] HLD and tasks verified for core-auth",
        )
        assert g2_res.returncode == 0, g2_res.stderr

        real_run = subprocess.run
        real_check_prereqs = sync_task_status.check_epic_prerequisites
        real_complete_epic = full_auto_mode.complete_epic

        prereq_checks: list[tuple[str, bool, list[str]]] = []
        completion_snapshots: list[tuple[str, list[str], bool, str | None]] = []
        git_commands: list[list[str]] = []
        arbiter_dispatches: list[tuple[str, str, str]] = []
        child_saw_both_parents: list[bool] = []
        review_fixer_called: list[str] = []
        code_review_rounds: dict[str, int] = {}

        def spy_check_prereqs(
            root: Path, epic_dir: str, *, allow_gate4_worktree: bool = False
        ) -> list[str]:
            blockers = real_check_prereqs(
                root, epic_dir, allow_gate4_worktree=allow_gate4_worktree
            )
            prereq_checks.append((epic_dir, allow_gate4_worktree, list(blockers)))
            return blockers

        def spy_complete_epic(
            root: Path,
            epic_slug: str,
            *,
            stacked_child: str | None = None,
            stacked_base: str | None = None,
            now_utc: Any = None,
        ) -> dict[str, Any]:
            state = real_complete_epic(
                root,
                epic_slug,
                stacked_child=stacked_child,
                stacked_base=stacked_base,
                now_utc=now_utc,
            )
            completion_snapshots.append(
                (
                    full_auto_mode.normalize_epic_slug(epic_slug),
                    list(state["completed_epics"]),
                    bool(state["armed"]),
                    state.get("disarmed_reason"),
                )
            )
            return state

        def route_subprocess_run(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and cmd:
                first = str(cmd[0])
                if first == "git":
                    str_cmd = [str(c) for c in cmd]
                    git_commands.append(str_cmd)
                    assert "push" not in str_cmd, (
                        f"Unauthorized git push attempted: {str_cmd}"
                    )
                    return real_run(cmd, **kwargs)
                if any("run_external_review.py" in str(c) for c in cmd):
                    str_cmd = [str(c) for c in cmd]
                    kind = _extract_flag(str_cmd, "--kind", "code")
                    epic_dir_arg = _extract_flag(str_cmd, "--epic-dir")
                    cwd_path = Path(kwargs.get("cwd") or repo)
                    if "run" in str_cmd:
                        if kind == "code":
                            round_no = code_review_rounds.get(epic_dir_arg, 0) + 1
                            code_review_rounds[epic_dir_arg] = round_no
                            rev_file = (
                                cwd_path
                                / ".devtool"
                                / "epic"
                                / epic_dir_arg
                                / "review_results.md"
                            )
                            rev_file.parent.mkdir(parents=True, exist_ok=True)
                            if epic_dir_arg == "playlist_core" and round_no == 1:
                                rev_file.write_text(
                                    "# Cross-Model Review\n\n## Round 1\n\n"
                                    "| ID | Severity | File / Target | Problem | Status |\n"
                                    "| --- | --- | --- | --- | --- |\n"
                                    "| 1 | Important | `src/playlist_core.py:12` | Fix loop on deterministic playlist ordering | Open |\n",
                                    encoding="utf-8",
                                )
                                return MagicMock(returncode=1, stdout="", stderr="")
                            with rev_file.open("a", encoding="utf-8") as handle:
                                handle.write(
                                    f"\n## Round {round_no}\n\n"
                                    "0 Critical, 0 Important findings.\n"
                                )
                        return MagicMock(returncode=0, stdout="", stderr="")
                    if "triage" in str_cmd:
                        if (
                            kind == "code"
                            and epic_dir_arg == "playlist_core"
                            and code_review_rounds.get(epic_dir_arg, 0) == 1
                        ):
                            triage_loop = (
                                "## Auto-Triage Gate\n\n"
                                "- **Action**: CIRCUIT_BREAKER_HALT (FIX_LOOP)\n"
                                "- **Round**: 1 / 3\n"
                                "- **Directive**: First-occurrence Fix Loop on `src/playlist_core.py:12`.\n"
                            )
                            return MagicMock(
                                returncode=0, stdout=triage_loop, stderr=""
                            )
                        triage_clean = (
                            "## Auto-Triage Gate\n\n"
                            "- **Action**: AUTO_PASS_CLEAN\n"
                            f"- **Round**: {max(1, code_review_rounds.get(epic_dir_arg, 1))} / 3\n"
                            "- **Directive**: 0 findings. Review passed cleanly.\n"
                        )
                        return MagicMock(returncode=0, stdout=triage_clean, stderr="")
                    return MagicMock(returncode=0, stdout="", stderr="")
            return real_run(cmd, **kwargs)

        def fake_dispatch(
            dispatcher_self: Any,
            cli: str,
            args: list[str],
            prompt: str,
        ) -> tuple[int, str, str]:
            wt_dir = Path(dispatcher_self.worktree_dir)
            ctx = getattr(dispatcher_self._ctx_local, "context", None) or {}
            owner = ctx.get("owner") or {}
            binding = ctx.get("binding")
            persona = getattr(binding, "persona", "programmer")
            mode = str(ctx.get("mode") or "write")
            epic_dir_name = str(owner.get("epic") or "")
            task_tag = str(owner.get("task") or "")

            if task_tag.startswith("task_"):
                src_dir = wt_dir / "src"
                src_dir.mkdir(parents=True, exist_ok=True)
                if epic_dir_name == "core_auth":
                    (src_dir / "core_auth.py").write_text(
                        'AUTH_TOKEN_VERSION = "v1"\n'
                        "def verify_session(user_id: str) -> bool:\n"
                        "    return bool(user_id)\n",
                        encoding="utf-8",
                    )
                elif epic_dir_name == "playlist_core":
                    (src_dir / "playlist_core.py").write_text(
                        "ORDERED_BY_TRACK_ID = False\n"
                        "def reorder_playlist(tracks: list[str]) -> list[str]:\n"
                        "    return list(tracks)\n",
                        encoding="utf-8",
                    )
                elif epic_dir_name == "album_playback":
                    auth_file = src_dir / "core_auth.py"
                    playlist_file = src_dir / "playlist_core.py"
                    assert auth_file.is_file(), (
                        "Stacked album_playback worktree missing core_auth parent artifact"
                    )
                    assert playlist_file.is_file(), (
                        "Stacked album_playback worktree missing playlist_core parent artifact"
                    )
                    assert "ORDERED_BY_TRACK_ID = True" in playlist_file.read_text(
                        encoding="utf-8"
                    ), (
                        "album_playback worktree missing FIX_LOOP-remediated playlist_core commit"
                    )
                    child_saw_both_parents.append(True)
                    (src_dir / "album_playback.py").write_text(
                        "from core_auth import verify_session\n"
                        "from playlist_core import ORDERED_BY_TRACK_ID, reorder_playlist\n\n"
                        "def play_album(user_id: str, tracks: list[str]) -> list[str]:\n"
                        "    if not verify_session(user_id) or not ORDERED_BY_TRACK_ID:\n"
                        "        return []\n"
                        "    return reorder_playlist(tracks)\n",
                        encoding="utf-8",
                    )

                _mark_epic_task_done(wt_dir, epic_dir_name)
                _git(wt_dir, "add", "-A")
                _git(
                    wt_dir,
                    "commit",
                    "-q",
                    "-m",
                    f"[{epic_dir_name.upper()}] Implement {task_tag}",
                )
                head_sha = _git(wt_dir, "rev-parse", "HEAD")
                summary = {
                    "task_id": task_tag,
                    "status": "DONE",
                    "verify": "PASS",
                    "head_sha": head_sha,
                }
                return 0, f"```json\n{json.dumps(summary)}\n```\n", ""

            if persona == "ai_architect_reviewer" and task_tag.startswith("fix-plan-"):
                arbiter_dispatches.append((epic_dir_name, persona, mode))
                assert epic_dir_name == "playlist_core"
                assert mode == "read-only"
                assert "autonomous_decisions" in prompt
                arbiter_summary: dict[str, Any] = {
                    "round": 1,
                    "status": "PLANNED",
                    "halt_criteria": [],
                    "autonomous_decisions": [
                        {
                            "trigger": "FIX_LOOP",
                            "reported_location": "src/playlist_core.py:12",
                            "symbol": "reorder_playlist",
                            "category": "ORDERING_INVARIANT",
                            "options": [
                                {
                                    "id": "A",
                                    "summary": "Sort tracks in place without key projection",
                                    "tradeoffs": "Minimal diff but drops stable tie ordering",
                                },
                                {
                                    "id": "B",
                                    "summary": "Use deterministic track-ID key projection",
                                    "tradeoffs": "Slightly larger diff; guarantees Tier-1 ordering invariant",
                                },
                            ],
                            "selected_option": "B",
                            "rationale": "Root-cause pivot preserves deterministic track-ID playlist ordering",
                            "contract_gap_note": None,
                        }
                    ],
                    "plan_markdown": (
                        "# Fix Plan Round 1\n\n"
                        "## Autonomous Circuit-Breaker Decisions\n"
                        "- Selected Option B: Root-cause pivot preserves deterministic track-ID playlist ordering.\n"
                    ),
                }
                return 0, f"```json\n{json.dumps(arbiter_summary)}\n```\n", ""

            if task_tag.startswith("review-round-"):
                assert epic_dir_name == "playlist_core"
                assert "apply-plan" in prompt
                (wt_dir / "src" / "playlist_core.py").write_text(
                    "ORDERED_BY_TRACK_ID = True\n"
                    "def reorder_playlist(tracks: list[str]) -> list[str]:\n"
                    "    return sorted(tracks, key=str)\n",
                    encoding="utf-8",
                )
                review_fixer_called.append(epic_dir_name)
                return 0, json.dumps({"status": "FIXED"}), ""

            if task_tag == "gate4":
                prof_match = re.search(r"--profile\s+([^\s`'\"]+)", prompt)
                base_match = re.search(r"--base-ref\s+([^\s`'\"]+)", prompt)
                profile = prof_match.group(1) if prof_match else "epic"
                base_ref = base_match.group(1) if base_match else "main"
                head_sha = _git(wt_dir, "rev-parse", "HEAD")
                if profile == "epic":
                    _write_producer_gate4_receipt(
                        wt_dir, head_sha=head_sha, base_ref=base_ref
                    )
                    report_val = "build/quality/gate4_receipt.json"
                else:
                    report_val = "ok"
                verdict = {
                    "candidate_sha": head_sha,
                    "verdict": "PASS",
                    "audit_exit": 0,
                    "quality_check_report": report_val,
                    "failures": [],
                }
                return 0, f"```json\n{json.dumps(verdict)}\n```\n", ""

            raise AssertionError(
                f"Unexpected dispatch: epic={epic_dir_name!r}, persona={persona!r}, "
                f"mode={mode!r}, task={task_tag!r}, cli={cli!r}"
            )

        with (
            patch("subprocess.run", side_effect=route_subprocess_run),
            patch.object(
                lifecycle_runner.ModelDispatcher,
                "probe_model",
                return_value=(True, "OK"),
            ),
            patch.object(
                lifecycle_runner.ModelDispatcher,
                "dispatch",
                autospec=True,
                side_effect=fake_dispatch,
            ),
            patch.object(
                lifecycle_runner._dev_config(), "cmd_quota_check", return_value=0
            ),
            patch.object(
                sync_task_status,
                "check_epic_prerequisites",
                new=spy_check_prereqs,
            ),
            patch.object(
                full_auto_mode,
                "complete_epic",
                new=spy_complete_epic,
            ),
        ):
            # Single continuous CLI invocation across the entire 3-epic two-parent stacked queue
            rc = lifecycle_runner.main(
                [
                    "--epics",
                    "core-auth,playlist-core,album-playback",
                    "--base",
                    "main",
                    "--root",
                    str(repo),
                ]
            )

        out = capsys.readouterr().out
        assert rc == 0, f"Expected exit 0 from lifecycle_runner.main, got {rc}\n{out}"

        # 1. Two-parent stacked prerequisite certification ran via real sync_task_status
        assert prereq_checks == [("album_playback", True, [])]
        assert child_saw_both_parents == [True]

        # 2. Both parent epics stayed armed through completion; final child auto-disarmed once
        assert any(
            slug == "core-auth" and armed is True and reason is None
            for slug, _done, armed, reason in completion_snapshots
        )
        assert any(
            slug == "playlist-core" and armed is True and reason is None
            for slug, _done, armed, reason in completion_snapshots
        )
        assert completion_snapshots[-1] == (
            "album-playback",
            ["core-auth", "playlist-core", "album-playback"],
            False,
            "gate5_reached",
        )

        # 3. Real producer-shaped Gate 4 epic receipts certified for all three worktrees
        expected_bases = {
            "core_auth": "main",
            "playlist_core": "main",
            "album_playback": "epic/album-playback-base",
        }
        for epic_dir_name, expected_base in expected_bases.items():
            wt_path = repo / ".worktrees" / epic_dir_name
            assert wt_path.is_dir(), f"Missing epic worktree: {wt_path}"
            receipt_file = wt_path / "build" / "quality" / "gate4_receipt.json"
            assert receipt_file.is_file(), f"Missing Gate 4 receipt in {wt_path}"
            receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
            wt_head = _git(wt_path, "rev-parse", "HEAD")
            assert receipt["status"] == "PASS"
            assert receipt["profile"] == "epic"
            assert receipt["gate4_complete"] is True
            assert receipt["repository_sha"] == wt_head
            assert receipt["base_ref"] == expected_base

        # 4. Deterministic combined base ancestry: BOTH parents are ancestors of epic/album-playback
        assert _is_git_ancestor(repo, "epic/core-auth", "epic/album-playback-base")
        assert _is_git_ancestor(repo, "epic/playlist-core", "epic/album-playback-base")
        assert _is_git_ancestor(repo, "epic/core-auth", "epic/album-playback")
        assert _is_git_ancestor(repo, "epic/playlist-core", "epic/album-playback")

        # 5. Role 2.1 Arbiter resolved first-occurrence FIX_LOOP on playlist-core and bound SHA
        assert arbiter_dispatches == [
            ("playlist_core", "ai_architect_reviewer", "read-only")
        ]
        assert review_fixer_called == ["playlist_core"]
        ledger_path = (
            repo / ".devtool" / "state" / "full_auto_decisions.playlist-core.jsonl"
        )
        assert ledger_path.is_file()
        records = [
            json.loads(line)
            for line in ledger_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert len(records) == 1
        assert records[0]["decision_id"] == "FAD-01"
        assert records[0]["decided_by_persona"] == "ai_architect_reviewer"
        assert records[0]["trigger"] == "FIX_LOOP"
        assert records[0]["pivot_key"] == "src/playlist_core.py::reorder_playlist"
        assert records[0]["selected_option"] == "B"
        assert (
            records[0]["rationale"]
            == "Root-cause pivot preserves deterministic track-ID playlist ordering"
        )
        applied_sha = str(records[0]["applied_commit_sha"] or "")
        assert re.fullmatch(r"[0-9a-f]{40}", applied_sha), (
            f"Expected full 40-char applied_commit_sha, got {applied_sha!r}"
        )
        assert _is_git_ancestor(repo, applied_sha, "epic/playlist-core")
        assert _is_git_ancestor(repo, applied_sha, "epic/album-playback")
        assert "ORDERED_BY_TRACK_ID = True" in _git(
            repo, "show", f"{applied_sha}:src/playlist_core.py"
        )
        assert (
            repo
            / ".worktrees"
            / "playlist_core"
            / ".devtool"
            / "epic"
            / "playlist_core"
            / "fix_plan_round1.md"
        ).is_file()

        # 6. Final Full Auto state auto-disarmed with gate5_reached; main unmerged; zero pushes
        fam_state = full_auto_mode.read_full_auto_state(repo)
        assert fam_state["armed"] is False
        assert fam_state["disarmed_reason"] == "gate5_reached"
        assert fam_state["completed_epics"] == [
            "core-auth",
            "playlist-core",
            "album-playback",
        ]
        assert (
            fam_state["stacked_bases"]["album-playback"] == "epic/album-playback-base"
        )
        assert fam_state["pivot_counts"]["src/playlist_core.py::reorder_playlist"] == 1
        assert _git(repo, "rev-parse", "main") == main_sha_before
        assert not any("push" in cmd for cmd in git_commands)

        # 7. Intermediate per-epic Finish banners suppressed; single Unified Gate 5 report emitted
        assert "🏁 Stage 3 completed." not in out
        assert out.count("# Unified Gate 5 Executive Report (Full Auto Queue)") == 1
        assert out.count("🏁 Unified Gate 5 Ready:") == 1
        assert "epic/core-auth -> epic/playlist-core -> epic/album-playback" in out
        assert "## Autonomous Circuit-Breaker Decisions" in out
        assert "FAD-01" in out
        assert applied_sha in out
        assert (
            "Root-cause pivot preserves deterministic track-ID playlist ordering" in out
        )

        # 8. Real CLI status check confirms disarmed audit summary
        status_res = _run_cli(repo, BIN_D3NEXUS, "full-auto", "status", "--json")
        assert status_res.returncode == 0, status_res.stderr
        status_obj = json.loads(status_res.stdout)
        assert status_obj["armed"] is False
        assert status_obj["disarmed_reason"] == "gate5_reached"
        assert status_obj["total_decisions"] == 1
