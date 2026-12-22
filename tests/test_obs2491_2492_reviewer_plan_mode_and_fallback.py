"""Integration tests for observations #2491 (agy plan-mode task-reviewer guard) and #2492 (warn-only cross-family fallback)."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parents[1]
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
DEV_LIFECYCLE_SCRIPTS = REPO_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"
for _p in (
    str(DEV_IMPL_SCRIPTS),
    str(DEV_LIFECYCLE_SCRIPTS),
    str(REPO_ROOT / "tests"),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import lifecycle_runner as lr  # noqa: E402
import test_mrtr_cross_family_routing_integration as mrtr  # noqa: E402


def test_obs2491_agy_plan_mode_prohibition_and_jetski_diagnostic(
    tmp_path: Path,
) -> None:
    """#2491: agy task-reviewer prompts forbid shell commands in Pass 1 & 2, and jetski empty output is classified."""
    cfg = lr.RunnerConfig(base_branch="main")
    runner = lr.LifecycleRunner(tmp_path, "demo", cfg)
    runner.config.resolve_binding = lambda persona, root=None: SimpleNamespace(  # type: ignore[method-assign]
        cli="agy",
        model_id="gemini-4-carbon-high",
        effort="high",
    )

    p1 = runner._build_task_reviewer_prompt(
        "task_01_demo", None, tmp_path, "abc1234", review_pass=1
    )
    p2 = runner._build_task_reviewer_prompt(
        "task_01_demo",
        None,
        tmp_path,
        "abc1234",
        review_pass=2,
        pass1_tree_sha="def5678",
        pass1_blockers=[],
    )
    assert "NEVER invoke shell/command tools" in p1
    assert "NEVER invoke shell/command tools" in p2

    eval_res = runner._evaluate_task_reviewer_output(
        "task_01_demo",
        "abc1234",
        0,
        'jetski: no output produced — a tool required the "command" permission',
        "",
    )
    assert eval_res["mechanical_ok"] is False
    assert eval_res["permission_denied_plan_mode"] is True
    assert "permission_denied_plan_mode" in eval_res["retry_note"]

    import persona_config as pc

    ro_binding = pc.PersonaBinding(
        persona="ai_architect_reviewer",
        alias="neon",
        cli="agy",
        model_id="gemini-4-neon-xhigh",
        effort="xhigh",
        quota_pool="gemini5h",
        fallback_alias="claude-opus",
        sources={},
    )
    ro_argv = pc.build_dispatch_argv(ro_binding, mode="read-only")
    assert "--settings" in ro_argv
    assert pc.AGY_READ_ONLY_PLAN_SETTINGS_JSON in ro_argv
    wr_argv = pc.build_dispatch_argv(ro_binding, mode="write")
    assert "--settings" not in wr_argv
    assert "--dangerously-skip-permissions" in wr_argv


def test_obs2492_load_bearing_epic_warns_and_falls_back_to_same_family_by_default(
    tmp_path: Path,
) -> None:
    """#2492: Default --auto-quota warns and falls back to same-family agy on load-bearing epics when cross-family quota is spent."""
    home = tmp_path / "home"
    mrtr._write_personas(home, priority=["claude", "codex", "agy"])
    charter = {
        "schema_version": 1,
        "tier": "oss",
        "load_bearing_paths": ["scripts/verify.sh"],
        "behaviour_doc_paths": ["skills/**/SKILL.md"],
        "max_epics_awaiting_finish": 3,
    }
    repo = mrtr._init_epic_repo(
        tmp_path,
        name="repo_lb_warn",
        design_model="gemini-4-carbon-high",
        allowed_files=("scripts/verify.sh",),
        charter=charter,
        extra_base_files={"scripts/verify.sh": "#!/usr/bin/env bash\nexit 0\n"},
    )
    calls = mrtr._install_stubs(
        quota_by_cli={
            "claude": mrtr.LOW_QUOTA,
            "codex": mrtr.LOW_QUOTA,
            "agy": mrtr.FULL_QUOTA,
        }
    )

    rc, _out, err = mrtr._run_rer(
        repo,
        home,
        [
            "run",
            "--kind",
            "principal",
            "--epic-dir",
            mrtr.EPIC,
            "--base",
            "main",
            "--auto-quota",
        ],
    )
    assert rc == 0, err
    assert any(prov == "agy" for prov, _ in calls), (
        f"expected agy fallback, got {calls}"
    )
    assert "falling back to same-family provider" in err
    pr_doc = (repo / ".devtool" / "epic" / mrtr.EPIC / "principal_review.md").read_text(
        encoding="utf-8"
    )
    assert "(same-family fallback)" in pr_doc
