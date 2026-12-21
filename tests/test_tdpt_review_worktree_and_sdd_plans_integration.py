"""Integration tests for TDPT Task 2: side-worktree review discovery and default verdicted round.

BDD scenarios covered:
- TDPT-HP-03: Side-worktree review files are discovered and parse_review_results defaults to the latest verdicted round
- TDPT-EC-01: Unverdicted Round 1 is skipped, stale worktree copies do not shadow higher rounds, and side-worktree writes invalidate the parse cache
- TDPT-HP-04: 100%-complete standalone SDD plans, including legacy .en progress directories, are classified as done
- TDPT-EC-02: Checkbox-only standalone plans are done only when 100% checked with no active worktree
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest  # type: ignore[import-not-found]

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "check-tasks" / "resources" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import check_tasks  # noqa: E402
import tasks_server  # noqa: E402

_GIT_ENV = {
    **os.environ,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "tdpt",
    "GIT_AUTHOR_EMAIL": "tdpt@example.com",
    "GIT_COMMITTER_NAME": "tdpt",
    "GIT_COMMITTER_EMAIL": "tdpt@example.com",
}
_REVISE = "- **Overall Verdict**: 🔴 REVISE"
_LGTM = "- **Overall Verdict**: 🟢 LGTM"


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
        env=_GIT_ENV,
        timeout=30,
    )
    return proc.stdout


def _commit_all(repo: Path, message: str) -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)


def _init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _write_text(repo / ".gitignore", ".worktrees/\n")
    _write_text(repo / "README.md", "seed\n")
    _commit_all(repo, "seed")
    return repo


def _add_worktree(repo: Path, name: str) -> Path:
    path = repo / ".worktrees" / name
    _git(repo, "worktree", "add", "-q", "--detach", str(path), "HEAD")
    return path


def _review(root: Path, epic: str, name: str = "principal_review.md") -> Path:
    return root / ".devtool" / "epic" / epic / name


def _telemetry_review_paths(
    monkeypatch: Any, repo: Path, epic: str
) -> dict[str, Path | None]:
    """Run build_epic_pipeline_telemetry and record the review file it parsed per kind."""
    seen: dict[str, Path | None] = {}
    original = check_tasks._parse_review_rounds_summary

    def spy(
        review_path: Path | None,
        head_sha: str,
        heartbeat: dict[str, Any] | None,
        quality_active: dict[str, Any] | None,
        kind: str,
    ) -> dict[str, Any]:
        seen[kind] = review_path
        return original(review_path, head_sha, heartbeat, quality_active, kind)  # type: ignore[no-any-return]

    monkeypatch.setattr(check_tasks, "_parse_review_rounds_summary", spy)
    check_tasks.build_epic_pipeline_telemetry(repo, epic)
    return seen


def test_tdpt_hp_03_side_worktree_review_discovery_and_latest_verdict(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """[TDPT-HP-03] A detached side worktree's review is found and the latest verdicted round is the default."""
    repo = _init_repo(tmp_path)
    side = _add_worktree(repo, "beta_epic_review_side")
    side_review = _review(side, "beta_epic")
    _write_text(
        side_review,
        f"# Principal Review\n\n## Round 1\n{_REVISE}\n\n## Round 2\n{_LGTM}\n",
    )
    assert not _review(repo, "beta_epic").exists()

    result = tasks_server.parse_review_results(
        repo, active_epic="beta_epic", kind="principal"
    )

    assert result["present"] is True
    assert result["round"] == 2
    assert result["available_rounds"] == [1, 2]
    assert "LGTM" in result["verdict"]

    seen = _telemetry_review_paths(monkeypatch, repo, "beta_epic")
    principal = seen["principal"]
    assert principal is not None
    assert principal.resolve() == side_review.resolve()


def test_tdpt_ec_01_unverdicted_skip_stale_copy_and_side_worktree_cache(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """[TDPT-EC-01] Unverdicted rounds are skipped, stale copies never shadow newer rounds, in-place side writes invalidate the cache."""
    repo = _init_repo(tmp_path)
    round_one = "# Principal Review\n\n## Round 1\n- **Reviewer**: codex\n"
    root_review = _review(repo, "ec_rev")
    _write_text(root_review, round_one)
    _commit_all(repo, "round 1")
    unrelated = _add_worktree(repo, "unrelated_detached")
    slot = _add_worktree(repo, "ec_rev-slot-1")
    _write_text(root_review, f"{round_one}\n## Round 2\n{_LGTM}\n")
    _commit_all(repo, "round 2")
    _write_text(
        _review(repo, "ec_empty"),
        "# Principal Review\n\n## Round 1\n- **Reviewer**: a\n\n## Round 2\n- **Reviewer**: b\n",
    )

    future = time.time() + 120
    stale_copies = [_review(unrelated, "ec_rev"), _review(slot, "ec_rev")]
    for stale in stale_copies:
        assert "Round 2" not in stale.read_text(encoding="utf-8")
        os.utime(stale, (future, future))

    primed = tasks_server.parse_review_results(
        repo, active_epic="ec_rev", kind="principal"
    )
    empty = tasks_server.parse_review_results(
        repo, active_epic="ec_empty", kind="principal"
    )
    pinned = tasks_server.parse_review_results(
        repo, active_epic="ec_rev", target_round=1, kind="principal"
    )

    assert primed["round"] == 2
    assert "LGTM" in primed["verdict"]
    assert empty["round"] == 2
    assert empty["verdict"] == "UNKNOWN"
    assert pinned["round"] == 1

    seen = _telemetry_review_paths(monkeypatch, repo, "ec_rev")
    principal = seen["principal"]
    assert principal is not None
    assert principal.resolve() == root_review.resolve()

    with stale_copies[0].open("a", encoding="utf-8") as handle:
        handle.write(f"\n## Round 3\n{_LGTM}\n")
    after_write = tasks_server.parse_review_results(
        repo, active_epic="ec_rev", kind="principal"
    )

    assert after_write["round"] == 3
    assert "LGTM" in after_write["verdict"]


def test_tdpt_review_roots_include_matching_and_changed_worktrees_only(
    tmp_path: Path,
) -> None:
    """[TDPT-HP-03] Roots are slug-matching worktrees plus worktrees whose epic review file is untracked or modified."""
    repo = _init_repo(tmp_path)
    _write_text(_review(repo, "roots_epic"), f"## Round 1\n{_LGTM}\n")
    _commit_all(repo, "review")
    matching = _add_worktree(repo, "roots_epic-slot-2")
    clean = _add_worktree(repo, "unrelated_clean")
    modified = _add_worktree(repo, "unrelated_modified")
    other_dirty = _add_worktree(repo, "unrelated_other_dirty")
    with _review(modified, "roots_epic").open("a", encoding="utf-8") as handle:
        handle.write(f"\n## Round 2\n{_LGTM}\n")
    _write_text(other_dirty / "README.md", "dirty elsewhere\n")

    roots = {
        p.resolve() for p in tasks_server._build_epic_review_roots(repo, "roots_epic")
    }

    assert {repo.resolve(), matching.resolve(), modified.resolve()} <= roots
    assert clean.resolve() not in roots
    assert other_dirty.resolve() not in roots


def test_tdpt_new_side_worktree_invalidates_parse_cache(tmp_path: Path) -> None:
    """[TDPT-EC-01] A side worktree created after the cache was primed is picked up on the next call."""
    repo = _init_repo(tmp_path)
    _write_text(_review(repo, "late_epic"), f"## Round 1\n{_LGTM}\n")
    _commit_all(repo, "review")
    primed = tasks_server.parse_review_results(
        repo, active_epic="late_epic", kind="principal"
    )
    assert primed["round"] == 1

    side = _add_worktree(repo, "late_epic_side")
    with _review(side, "late_epic").open("a", encoding="utf-8") as handle:
        handle.write(f"\n## Round 2\n{_LGTM}\n")

    assert (
        tasks_server.parse_review_results(
            repo, active_epic="late_epic", kind="principal"
        )["round"]
        == 2
    )


def test_tdpt_target_round_loads_content_from_sibling_round_file(
    tmp_path: Path,
) -> None:
    """[TDPT-HP-03] A pinned round living only in a sibling *_round_N.md file is read from that sibling."""
    repo = tmp_path / "plain_repo"
    _write_text(
        _review(repo, "sib_epic"),
        f"# Principal Review\n\n## Round 2\n{_LGTM}\n",
    )
    _write_text(
        _review(repo, "sib_epic", "principal_review_round_1.md"),
        f"# Principal Review Round 1\n\n{_REVISE}\n",
    )

    pinned = tasks_server.parse_review_results(
        repo, active_epic="sib_epic", target_round=1, kind="principal"
    )
    default = tasks_server.parse_review_results(
        repo, active_epic="sib_epic", kind="principal"
    )

    assert pinned["round"] == 1
    assert pinned["available_rounds"] == [1, 2]
    assert "REVISE" in pinned["verdict"]
    assert default["round"] == 2
    assert "LGTM" in default["verdict"]


@pytest.mark.parametrize(
    ("kind", "unnumbered", "sibling"),
    [
        ("principal", "principal_review.md", "principal_review_round_2.md"),
        ("cross-model", "review_results.md", "review_results_round_2.md"),
    ],
)
def test_tdpt_headingless_unnumbered_review_is_round_one_beside_pending_sibling(
    tmp_path: Path, kind: str, unnumbered: str, sibling: str
) -> None:
    """[TDPT-HP-03] A headingless unnumbered review counts as Round 1, so a pending sibling Round 2 never hides its verdict."""
    repo = tmp_path / "plain_repo"
    _write_text(_review(repo, "hl_epic", unnumbered), f"# Review\n\n{_LGTM}\n")
    _write_text(
        _review(repo, "hl_epic", sibling),
        "## Round 2\n- **Overall Verdict**: PENDING\n",
    )

    default = tasks_server.parse_review_results(repo, active_epic="hl_epic", kind=kind)
    pinned = tasks_server.parse_review_results(
        repo, active_epic="hl_epic", target_round=1, kind=kind
    )

    for result in (default, pinned):
        assert result["round"] == 1
        assert result["available_rounds"] == [1, 2]
        assert "LGTM" in result["verdict"]


@pytest.mark.parametrize(
    ("kind", "seen_key", "unnumbered", "numbered"),
    [
        (
            "principal",
            "principal",
            "principal_review.md",
            "principal_review_round_3.md",
        ),
        ("cross-model", "code", "review_results.md", "review_results_round_3.md"),
    ],
)
def test_tdpt_pipeline_telemetry_ranks_numbered_review_files_like_the_review_api(
    tmp_path: Path,
    monkeypatch: Any,
    kind: str,
    seen_key: str,
    unnumbered: str,
    numbered: str,
) -> None:
    """[TDPT-HP-03] Pipeline telemetry and the review API both pick a side worktree's numbered Round 3 file over a root Round 2 review."""
    repo = _init_repo(tmp_path)
    _write_text(
        _review(repo, "np_epic", unnumbered),
        f"# Review\n\n## Round 1\n{_REVISE}\n\n## Round 2\n{_LGTM}\n",
    )
    _commit_all(repo, "round 2")
    side = _add_worktree(repo, "np_side")
    side_round = _review(side, "np_epic", numbered)
    _write_text(side_round, f"# Review\n\n## Round 3\n{_LGTM}\n")

    api = tasks_server.parse_review_results(repo, active_epic="np_epic", kind=kind)
    seen = _telemetry_review_paths(monkeypatch, repo, "np_epic")

    assert api["round"] == 3
    chosen = seen[seen_key]
    assert chosen is not None
    assert chosen.resolve() == side_round.resolve()


def test_tdpt_review_rounds_summary_reads_headingless_numbered_file_as_its_round(
    tmp_path: Path,
) -> None:
    """[TDPT-HP-03] A numbered review file without `## Round N` headings is summarized as its filename round."""
    path = _review(tmp_path, "hn_epic", "principal_review_round_3.md")
    _write_text(path, "# Principal Review\n\n- **Verdict**: PASS\n- **SHA**: abc1234\n")

    summary = check_tasks._parse_review_rounds_summary(
        path, "abc1234", None, None, "principal"
    )

    assert summary["active"] is True
    assert summary["round"] == 3
    assert summary["verdict"] == "PASS"


def _pipeline_after_numbered_review(
    tmp_path: Path, verdict_lines: str
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """Run the full pipeline for a finished epic whose only review is a headingless Round 2 file."""
    repo = _init_repo(tmp_path)
    _write_text(
        _review(repo, "gate_epic", "review_results_round_2.md"),
        f"# Cross-Model Review\n\n{verdict_lines}",
    )
    head = _git(repo, "rev-parse", "--short", "HEAD").strip()
    telemetry = check_tasks.build_epic_pipeline_telemetry(
        repo,
        "gate_epic",
        done_tasks=2,
        total_tasks=2,
        heartbeat={},
        quality_active={"status": "passed", "head_sha": head},
    )
    return telemetry, {stage["id"]: stage for stage in telemetry["stages"]}


def test_tdpt_headingless_numbered_review_with_completed_pass_requests_gate_5(
    tmp_path: Path,
) -> None:
    """[TDPT-HP-03] Control: a completed PASS in a headingless numbered file converges and requests Gate 5."""
    telemetry, stages = _pipeline_after_numbered_review(
        tmp_path, "- **Verdict**: PASS\n- **SHA**: abc1234\n"
    )

    assert stages["cross_review"]["status"] == "done"
    assert stages["cross_review"]["summary"] == "Converged (R2 PASS)"
    assert stages["finish"]["status"] == "action_required"
    assert telemetry["current_stage_index"] == 6


@pytest.mark.parametrize(
    "verdict_lines",
    [
        "- **Verdict**: PENDING\n",
        "- **Verdict**: UNKNOWN\n",
        "- **Verdict**: **TBD**\n",
        "- **Overall Verdict**: PENDING\n",
        "- **Verdict**: 🔴 REVISE\n",
        "- **SHA**: abc1234\n",
    ],
)
def test_tdpt_headingless_numbered_review_without_completed_verdict_never_requests_gate_5(
    tmp_path: Path, verdict_lines: str
) -> None:
    """[TDPT-HP-03] A headingless numbered review whose verdict is pending, unknown, absent or non-passing is not converged and never requests Gate 5."""
    path = _review(tmp_path / "plain", "gate_epic", "review_results_round_2.md")
    _write_text(path, f"# Cross-Model Review\n\n{verdict_lines}")
    summary = check_tasks._parse_review_rounds_summary(
        path, "abc1234", None, None, "code"
    )
    assert summary["active"] is True
    assert summary["round"] == 2
    assert summary["converged"] is False
    assert summary["phase"] != "converged"

    telemetry, stages = _pipeline_after_numbered_review(tmp_path, verdict_lines)

    assert stages["cross_review"]["status"] != "done"
    assert not str(stages["cross_review"]["summary"]).startswith("Converged")
    assert stages["finish"]["status"] != "action_required"
    assert telemetry["current_stage_index"] != 6
    assert telemetry["lifecycle_progress_pct"] < 98.0


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("- **Overall Verdict**: 🟢 LGTM\n", True),
        ("- **Verdict**: CONVERGED (PASS)\n", True),
        ("**Overall Verdict**: 🔴 REVISE\n", True),
        ("- **Overall Verdict**: UNKNOWN\n", False),
        ("- **Overall Verdict**: Pending\n", False),
        ("- **Overall Verdict**: **TBD**\n", False),
        ("- **Overall Verdict**: n/a\n", False),
        ("- **Overall Verdict**: none\n", False),
        ("- **Overall Verdict**: -\n", False),
        ("- **Overall Verdict**: —\n", False),
        ("- **Overall Verdict**:\n| # | Severity |\n", False),
        ("## Round 1\nno verdict line here\n", False),
    ],
)
def test_tdpt_has_completed_verdict_rejects_empty_and_placeholders(
    text: str, expected: bool
) -> None:
    """[TDPT-EC-01] Only a real verdict value counts as a completed verdict."""
    assert tasks_server._has_completed_verdict(text) is expected


_COMPLETE_TWO = "Task 1: complete (commits abc1234..def5678)\nTask 2: complete (commits 1111111..2222222)\n"


def _plan_file(root: Path, name: str) -> Path:
    return root / "docs" / "superpowers" / "plans" / name


def _sdd_progress(root: Path, stem: str) -> Path:
    return root / ".superpowers" / "sdd" / stem / "progress.md"


def _two_task_plan(title: str, first_box: str = "x", second_box: str = "x") -> str:
    return (
        f"# {title} Implementation Plan\n\n"
        f"### Task 1: First step\n\n- [{first_box}] **Step 1: Do it**\n\n"
        f"### Task 2: Second step\n\n- [{second_box}] **Step 1: Do it too**\n"
    )


def _plain_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "plain_repo"
    repo.mkdir()
    return repo


def _epics_by_slug(repo: Path) -> dict[str, dict[str, Any]]:
    summary = check_tasks.harvest_epics_overview(repo)
    return {str(ep["slug"]): ep for ep in summary.epics}


def test_tdpt_hp_04_all_complete_sdd_and_legacy_en_plans_marked_done(
    tmp_path: Path,
) -> None:
    """[TDPT-HP-04] 100%-complete SDD plans, including legacy .en progress directories, are done and not active."""
    repo = _plain_repo(tmp_path)
    _write_text(
        _plan_file(repo, "2026-10-02-voca-catalog.md"),
        _two_task_plan("Voca Catalog", " ", " "),
    )
    _write_text(_sdd_progress(repo, "2026-10-02-voca-catalog"), _COMPLETE_TWO)
    _write_text(
        _plan_file(repo, "2026-10-05-legacy-flow.en.md"),
        _two_task_plan("Legacy Flow", " ", " "),
    )
    _write_text(_sdd_progress(repo, "2026-10-05-legacy-flow.en"), _COMPLETE_TWO)

    by_slug = _epics_by_slug(repo)
    progress = check_tasks.extract_task_progress(repo, None)

    for slug in ("voca-catalog", "legacy-flow"):
        assert by_slug[slug]["status"] == "done"
        assert by_slug[slug]["source_kind"] == "plan"
        assert not [t for t in progress.tasks if t["epic"] == slug]
        completed = [t for t in progress.completed_tasks if t["epic"] == slug]
        assert len(completed) == 2
        assert all(t["status"] == "done" for t in completed)
    assert progress.total_tasks == 0


def test_tdpt_partial_sdd_progress_stays_in_progress_and_active(
    tmp_path: Path,
) -> None:
    """[TDPT-HP-04] A plan with only some SDD tasks complete is not classified as done."""
    repo = _plain_repo(tmp_path)
    _write_text(
        _plan_file(repo, "2026-10-06-half-done.en.md"),
        _two_task_plan("Half Done", " ", " "),
    )
    _write_text(
        _sdd_progress(repo, "2026-10-06-half-done.en"),
        "Task 1: complete (commits abc1234..def5678)\n",
    )

    by_slug = _epics_by_slug(repo)
    progress = check_tasks.extract_task_progress(repo, None)

    assert by_slug["half-done"]["status"] == "in_progress"
    assert [t["status"] for t in progress.tasks if t["epic"] == "half-done"] == [
        "done",
        "todo",
    ]
    assert not [t for t in progress.completed_tasks if t["epic"] == "half-done"]


def test_tdpt_ec_02_checkbox_only_plan_done_only_when_fully_checked(
    tmp_path: Path,
) -> None:
    """[TDPT-EC-02] A fully checked plan with no SDD progress and no worktree is done; a partly checked one is not."""
    repo = _plain_repo(tmp_path)
    _write_text(
        _plan_file(repo, "2026-11-28-checked-plan.md"), _two_task_plan("Checked Plan")
    )
    _write_text(
        _plan_file(repo, "2026-11-28-partial-plan.md"),
        _two_task_plan("Partial Plan", "x", " "),
    )
    _write_text(
        _plan_file(repo, "2026-11-28-unchecklisted-plan.md"),
        "# Unchecklisted Implementation Plan\n\n### Task 1: Only\n\nNo boxes here.\n",
    )

    by_slug = _epics_by_slug(repo)
    progress = check_tasks.extract_task_progress(repo, None)

    assert by_slug["checked-plan"]["status"] == "done"
    assert by_slug["partial-plan"]["status"] == "unstarted"
    assert by_slug["unchecklisted-plan"]["status"] == "unstarted"
    assert not [t for t in progress.tasks if t["epic"] == "checked-plan"]
    assert (
        len([t for t in progress.completed_tasks if t["epic"] == "checked-plan"]) == 2
    )
    assert len([t for t in progress.tasks if t["epic"] == "partial-plan"]) == 2


def test_tdpt_checkbox_plan_with_active_worktree_is_not_done(tmp_path: Path) -> None:
    """[TDPT-EC-02] An all-checked plan that still has a matching worktree stays in progress."""
    repo = _init_repo(tmp_path)
    _write_text(
        _plan_file(repo, "2026-11-29-guarded-plan.md"), _two_task_plan("Guarded Plan")
    )
    _add_worktree(repo, "guarded-plan-slot-1")

    by_slug = _epics_by_slug(repo)
    progress = check_tasks.extract_task_progress(repo, None)

    assert by_slug["guarded-plan"]["status"] == "in_progress"
    assert len([t for t in progress.tasks if t["epic"] == "guarded-plan"]) == 2
    assert not [t for t in progress.completed_tasks if t["epic"] == "guarded-plan"]


def test_tdpt_checkbox_flag_requires_every_task_section_fully_checked(
    tmp_path: Path,
) -> None:
    """[TDPT-EC-02] all_checkboxes_done needs a checked box and no open box in every task section."""
    repo = _plain_repo(tmp_path)
    _write_text(_plan_file(repo, "2026-11-30-all-checked.md"), _two_task_plan("All"))
    _write_text(
        _plan_file(repo, "2026-11-30-one-open.md"),
        _two_task_plan("One Open", "x", " "),
    )
    _write_text(
        _plan_file(repo, "2026-11-30-no-boxes-in-one.md"),
        "# No Boxes Implementation Plan\n\n### Task 1: A\n\n- [x] done\n\n"
        "### Task 2: B\n\nprose only\n",
    )
    _write_text(
        _plan_file(repo, "2026-11-30-trailing-open.md"),
        "# Trailing Implementation Plan\n\n### Task 1: A\n\n* [X] done\n\n"
        "## Follow-ups\n\n- [ ] unrelated trailing checklist\n",
    )
    _write_text(
        _plan_file(repo, "2026-11-30-fenced-comment.md"),
        "# Fenced Implementation Plan\n\n### Task 1: A\n\n- [x] **Step 1: Write**\n\n"
        "```python\n# Arrange\nvalue = 1\n```\n\n- [ ] **Step 2: Run**\n",
    )

    flags = {
        str(p["slug"]): p["all_checkboxes_done"]
        for p in check_tasks._discover_standalone_plans(repo)
    }

    assert flags == {
        "all-checked": True,
        "one-open": False,
        "no-boxes-in-one": False,
        "trailing-open": True,
        "fenced-comment": False,
    }


def test_tdpt_iter_sdd_progress_paths_probes_both_stems_and_dedupes(
    tmp_path: Path,
) -> None:
    """[TDPT-HP-04] Both <stem> and <stem>.en are probed once per resolved path, never <stem>.en.en."""
    repo = _plain_repo(tmp_path)
    plain = _sdd_progress(repo, "2026-10-07-dual")
    legacy = _sdd_progress(repo, "2026-10-07-dual.en")
    _write_text(plain, _COMPLETE_TWO)
    _write_text(legacy, _COMPLETE_TWO)
    alias = tmp_path / "alias_repo"
    alias.symlink_to(repo, target_is_directory=True)

    found = check_tasks._iter_sdd_progress_paths([repo, alias, repo], "2026-10-07-dual")
    only_en = check_tasks._iter_sdd_progress_paths([repo], "2026-10-07-dual.en")
    missing = check_tasks._iter_sdd_progress_paths([repo], "2026-10-07-absent")

    assert [p.resolve() for p in found] == [plain.resolve(), legacy.resolve()]
    assert [p.resolve() for p in only_en] == [legacy.resolve()]
    assert missing == []


def test_tdpt_parse_sdd_progress_picks_newest_of_dual_stems(tmp_path: Path) -> None:
    """[TDPT-HP-04] The newest progress.md across <stem> and <stem>.en wins, and bumps the plan mtime."""
    repo = _plain_repo(tmp_path)
    stem = "2026-10-08-dual-newest"
    _write_text(_plan_file(repo, f"{stem}.md"), _two_task_plan("Dual Newest"))
    stale = _sdd_progress(repo, stem)
    fresh = _sdd_progress(repo, f"{stem}.en")
    _write_text(stale, "Task 1: complete (commits a..b)\n")
    _write_text(fresh, _COMPLETE_TWO)
    now = time.time()
    os.utime(stale, (now - 500, now - 500))
    os.utime(fresh, (now + 100, now + 100))

    has_progress, statuses = check_tasks._parse_sdd_progress(repo, stem, [])
    (plan,) = check_tasks._discover_standalone_plans(repo)

    assert has_progress is True
    assert statuses == {1: "done", 2: "done"}
    assert plan["mtime"] == pytest.approx(now + 100, abs=1)


@pytest.mark.parametrize(
    ("statuses", "all_checkboxes_done", "has_active_wt", "expected"),
    [
        (["done", "done"], False, True, True),
        (["done", "todo"], False, False, False),
        (["todo", "todo"], True, False, True),
        (["todo", "todo"], True, True, False),
        (["todo", "todo"], False, False, False),
        (["todo"], None, False, False),
        ([], True, False, False),
    ],
)
def test_tdpt_is_standalone_plan_all_done_truth_table(
    statuses: list[str],
    all_checkboxes_done: bool | None,
    has_active_wt: bool,
    expected: bool,
) -> None:
    """[TDPT-HP-04] SDD completion wins regardless of worktrees; checkbox completion requires no active worktree."""
    plan: dict[str, Any] = {
        "tasks": [{"status": s} for s in statuses],
        "all_checkboxes_done": all_checkboxes_done,
    }

    assert (
        check_tasks._is_standalone_plan_all_done(plan, has_active_wt=has_active_wt)
        is expected
    )
