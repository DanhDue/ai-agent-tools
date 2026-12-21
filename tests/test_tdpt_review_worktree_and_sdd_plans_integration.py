"""Integration tests for TDPT Task 2: side-worktree review discovery and default verdicted round.

BDD scenarios covered:
- TDPT-HP-03: Side-worktree review files are discovered and parse_review_results defaults to the latest verdicted round
- TDPT-EC-01: Unverdicted Round 1 is skipped, stale worktree copies do not shadow higher rounds, and side-worktree writes invalidate the parse cache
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
