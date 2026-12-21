"""Integration tests for TDPT Task 4: Stage 1 epic start-time anchoring.

BDD scenarios covered:
- TDPT-HP-05: Stage 1 spec-only epics are harvested and a relocated spec retains its original git-add author timestamp after a rebase
- TDPT-EC-03: Stage 0 handoff placeholder events and heartbeats are excluded from compute_epic_timing start candidates
- TDPT-AR-01: Done-epic timing preserves the TEET-AR-01 archive skip, excludes .vi.md mirrors, and memoizes git-add lookups across scans
"""

from __future__ import annotations

from datetime import UTC, datetime
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest  # type: ignore[import-not-found]

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "check-tasks" / "resources" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import check_tasks  # noqa: E402

_GIT_ENV = {
    **os.environ,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "tdpt",
    "GIT_AUTHOR_EMAIL": "tdpt@example.com",
    "GIT_COMMITTER_NAME": "tdpt",
    "GIT_COMMITTER_EMAIL": "tdpt@example.com",
}
_STAGE0_MSG = "Stage 0: Ready for Stage 1"
_STAGE1_MSG = "Stage 1: Brainstorming design spec"


@pytest.fixture(autouse=True)
def _isolate_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep host Antigravity profile directories out of repository scans."""
    fake_home = tmp_path / "fake_home"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("REAL_HOME", str(fake_home))
    monkeypatch.delenv("AGY_PROFILE", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_PROFILE", raising=False)


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    _write_text(path, "".join(json.dumps(rec) + "\n" for rec in records))


def _git(repo: Path, *args: str, env: dict[str, str] | None = None) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
        env={**_GIT_ENV, **(env or {})},
        timeout=30,
    )
    return proc.stdout


def _commit_all(
    repo: Path, message: str, *, author: str, committer: str | None = None
) -> None:
    _git(repo, "add", "-A")
    _git(
        repo,
        "commit",
        "-q",
        "-m",
        message,
        env={
            "GIT_AUTHOR_DATE": author,
            "GIT_COMMITTER_DATE": committer or author,
        },
    )


def _init_repo(tmp_path: Path) -> Path:
    check_tasks._GIT_FIRST_ADDED_CACHE.clear()
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _write_text(repo / "README.md", "seed\n")
    _commit_all(repo, "seed", author="2026-08-01T00:00:00+00:00")
    return repo


def _spec_text(title: str) -> str:
    """Spec body unique per title, so `git log --follow` copy detection never links two specs."""
    return f"# {title}\n\n" + "".join(f"- {title} requirement {n}\n" for n in range(12))


def _state_text(slug: str, status: str) -> str:
    return (
        f"# Active Epic: {slug}\n- Role: architect | Updated: 2026-12-10 08:00\n\n"
        f"## Recent Decisions Locked:\n- Initialized state snapshot\n\n"
        f"## Repo/Task Status:\n- {status}\n\n"
        f"## Next Immediate Step:\n- Continue task execution\n"
    )


def _entry(summary: Any, slug: str) -> dict[str, Any]:
    for ep in summary.epics:
        if ep.get("slug") == slug:
            return dict(ep)
    raise AssertionError(
        f"epic {slug!r} missing from {[e['slug'] for e in summary.epics]}"
    )


def _build_stage1_repo(tmp_path: Path) -> Path:
    repo = _init_repo(tmp_path)
    specs = repo / "docs" / "superpowers" / "specs"

    _write_text(specs / "2026-12-10-gamma-epic-design.md", _spec_text("Gamma Epic"))
    _write_text(
        repo / ".devtool" / "state" / "gamma_epic.md",
        _state_text("gamma_epic", _STAGE1_MSG),
    )
    _commit_all(repo, "gamma spec", author="2026-12-10T08:00:00+00:00")

    _write_text(specs / "2026-09-16-orphan-spec-design.md", _spec_text("Orphan Spec"))
    _commit_all(repo, "orphan spec", author="2026-09-16T08:00:00+00:00")

    delta_spec = specs / "2026-12-01-delta-epic-design.md"
    _write_text(delta_spec, _spec_text("Delta Epic"))
    _commit_all(
        repo,
        "delta spec",
        author="2026-12-01T09:30:00+00:00",
        committer="2026-12-15T14:00:00+00:00",
    )
    relocated = repo / ".devtool" / "epic" / "delta_epic"
    relocated.mkdir(parents=True)
    _git(
        repo,
        "mv",
        str(delta_spec.relative_to(repo)),
        str((relocated / delta_spec.name).relative_to(repo)),
    )
    _write_text(
        relocated / "delta_epic.md",
        "# Epic: delta_epic\n\n- **Status**: In Progress\n",
    )
    _commit_all(repo, "relocate delta spec", author="2026-12-16T10:00:00+00:00")
    return repo


def test_tdpt_hp_05_stage1_spec_harvest_and_git_add_inception(tmp_path: Path) -> None:
    """[TDPT-HP-05] Stage 1 spec-only epics are harvested; relocated specs keep their original git-add author date."""
    repo = _build_stage1_repo(tmp_path)

    summary = check_tasks.harvest_epics_overview(repo)
    gamma = _entry(summary, "gamma_epic")
    assert gamma["source_kind"] == "spec"
    assert gamma["status"] == "in_progress"
    assert gamma["started_at"] == "2026-12-10T08:00:00+00:00"

    orphan = _entry(summary, "orphan-spec")
    assert orphan["source_kind"] == "spec"
    assert orphan["status"] == "unstarted"

    delta_timing = check_tasks.compute_epic_timing(
        repo, "delta_epic", status="in_progress"
    )
    assert delta_timing["started_at"] == "2026-12-01T09:30:00+00:00"

    meta = check_tasks.scan_repo(
        repo, now_utc=datetime(2026, 12, 21, 12, 0, 0, tzinfo=UTC)
    )
    assert meta.epics_summary is not None
    scanned_gamma = _entry(meta.epics_summary, "gamma_epic")
    assert scanned_gamma["source_kind"] == "spec"
    assert scanned_gamma["status"] == "in_progress"
    assert scanned_gamma["started_at"] == "2026-12-10T08:00:00+00:00"
    assert _entry(meta.epics_summary, "delta_epic")["started_at"] == (
        "2026-12-01T09:30:00+00:00"
    )


def test_tdpt_hp_05_gate_ledger_timestamp_skips_git_add_lookup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[TDPT-HP-05] An earlier Gate Ledger timestamp makes the git-add lookup unnecessary."""
    repo = _build_stage1_repo(tmp_path)
    git_log_calls: list[list[str]] = []
    real_run = subprocess.run

    def _spy_run(cmd: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(cmd, list) and "log" in cmd:
            git_log_calls.append([str(part) for part in cmd])
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(check_tasks.subprocess, "run", _spy_run)
    gate = {"gate": 1, "epic": "delta_epic", "timestamp": "2000-01-01T00:00:00+00:00"}
    timing = check_tasks.compute_epic_timing(
        repo, "delta_epic", status="in_progress", gate_entries=[gate]
    )

    assert timing["started_at"] == "2000-01-01T00:00:00+00:00"
    assert git_log_calls == []


def test_tdpt_ec_03_stage0_placeholders_are_excluded_from_start_candidates(
    tmp_path: Path,
) -> None:
    """[TDPT-EC-03] Stage 0 handoff placeholder events and heartbeats never become started_at."""
    repo = _init_repo(tmp_path)
    logs = repo / ".devtool" / "logs"
    _write_jsonl(
        logs / "events_staged_epic.jsonl",
        [
            {
                "ts": "2026-12-01T06:00:00Z",
                "epic": "staged_epic",
                "message": _STAGE0_MSG,
            },
            {
                "ts": "2026-12-02T10:00:00Z",
                "epic": "staged_epic",
                "message": _STAGE1_MSG,
            },
        ],
    )
    _write_jsonl(
        logs / "events_stage0_only.jsonl",
        [{"ts": "2026-12-03T06:00:00Z", "epic": "stage0_only", "message": _STAGE0_MSG}],
    )
    _write_text(
        repo / ".devtool" / "state" / "stage0_only.heartbeat.json",
        json.dumps(
            {
                "epic_slug": "stage0_only",
                "generation": 1,
                "stage": _STAGE0_MSG,
                "last_event": _STAGE0_MSG,
                "updated_at": "2026-12-03T06:00:05+00:00",
                "events": [
                    {
                        "ts": "2026-12-03T06:00:00Z",
                        "stage": "Stage 0",
                        "message": _STAGE0_MSG,
                    }
                ],
            }
        ),
    )

    staged = check_tasks.compute_epic_timing(repo, "staged_epic", status="in_progress")
    only = check_tasks.compute_epic_timing(repo, "stage0_only", status="in_progress")
    staged_done = check_tasks.compute_epic_timing(repo, "staged_epic", status="done")

    assert staged["started_at"] == "2026-12-02T10:00:00+00:00"
    assert only["started_at"] is None
    assert staged_done["started_at"] == "2026-12-02T10:00:00+00:00"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Stage 0: Ready for Stage 1", True),
        ("  stage0 handoff", True),
        ("Ready for Stage 1", True),
        ("Stage 2: revised after Stage 0 handoff", False),
        ("Stage 01: not a placeholder", False),
        ("Stage 1: Brainstorming design spec", False),
        (None, False),
    ],
)
def test_tdpt_ec_03_stage0_placeholder_match_is_start_anchored(
    text: Any, expected: bool
) -> None:
    """[TDPT-EC-03] Only start-anchored Stage 0 text is a placeholder; mid-sentence mentions are kept."""
    assert check_tasks._is_stage0_placeholder_text(text) is expected


def test_tdpt_ec_03_stage0_only_state_file_is_not_harvested(tmp_path: Path) -> None:
    """[TDPT-EC-03] A Stage 0-only state file with no spec does not create an epic entry."""
    repo = _init_repo(tmp_path)
    _write_text(
        repo / ".devtool" / "state" / "stage0_only.md",
        _state_text("stage0_only", _STAGE0_MSG),
    )
    _write_text(
        repo / ".devtool" / "state" / "finished_epic.md",
        _state_text("finished_epic", "Done"),
    )
    _write_text(
        repo / ".devtool" / "state" / "live_epic.md",
        _state_text("live_epic", "Stage 1: Brainstorming design spec"),
    )

    summary = check_tasks.harvest_epics_overview(repo)

    slugs = {ep["slug"] for ep in summary.epics}
    assert "stage0_only" not in slugs
    assert "finished_epic" not in slugs
    assert _entry(summary, "live_epic")["status"] == "in_progress"


def test_tdpt_ar_01_done_epic_skips_archive_excludes_vi_and_memoizes_git_add(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[TDPT-AR-01] Done-epic timing never reads archived streams, skips .vi.md mirrors, and memoizes git-add lookups."""
    repo = _init_repo(tmp_path)
    specs = repo / "docs" / "superpowers" / "specs"
    _write_text(specs / "2026-11-01-done-epic-design.md", _spec_text("Done Epic"))
    _write_text(specs / "2026-11-02-viet-only-design.vi.md", _spec_text("Viet Only"))
    _write_text(
        repo / ".devtool" / "PROJECT_LEDGER.md",
        "# Project Ledger\n\n- **[2026-11-05] `done-epic`**: Shipped\n",
    )
    archived = repo / ".devtool" / "archive" / "events_done_epic_20261101_1200.jsonl"
    _write_jsonl(
        archived,
        [{"ts": "2026-10-31T10:00:00Z", "epic": "done_epic", "message": _STAGE1_MSG}],
    )
    _commit_all(repo, "done epic", author="2026-11-01T08:00:00+00:00")

    read_calls: list[Path] = []
    real_read = check_tasks._read_stream_events

    def _spy_read(stream_path: Path, norm_target: str, source: str) -> Any:
        read_calls.append(stream_path)
        return real_read(stream_path, norm_target, source)

    git_log_calls: list[list[str]] = []
    real_run = subprocess.run

    def _spy_run(cmd: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(cmd, list) and "log" in cmd:
            git_log_calls.append([str(part) for part in cmd])
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(check_tasks, "_read_stream_events", _spy_read)
    monkeypatch.setattr(check_tasks.subprocess, "run", _spy_run)

    now = datetime(2026, 12, 21, 12, 0, 0, tzinfo=UTC)
    first = check_tasks.scan_repo(repo, now_utc=now)
    first_log_calls = len(git_log_calls)
    second = check_tasks.scan_repo(repo, now_utc=now)

    assert first.epics_summary is not None and second.epics_summary is not None
    assert all(p.name != archived.name for p in read_calls)
    slugs = {ep["slug"] for ep in first.epics_summary.epics}
    assert not any("viet" in slug for slug in slugs)
    assert _entry(first.epics_summary, "done-epic")["status"] == "done"
    assert first_log_calls == 1
    assert len(git_log_calls) == first_log_calls
