"""Which checkout supplies an epic's numbers, which card shows a quality run, and which entries stay in Doing."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from test_tdpt_stage1_timing_and_dashboard_ui_integration import (
    _build_vm_script,
    _run_node_script,
)

KIT = Path(__file__).resolve().parent.parent
SCRIPT = KIT / "skills" / "check-tasks" / "resources" / "scripts" / "check_tasks.py"

needs_node = pytest.mark.skipif(
    not shutil.which("node"), reason="node is not installed"
)


@pytest.fixture(scope="module")
def ct():
    spec = importlib.util.spec_from_file_location("check_tasks_epic_source", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["check_tasks_epic_source"] = mod
    spec.loader.exec_module(mod)
    return mod


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "develop")
    (repo / ".gitignore").write_text(".worktrees/\n.devtool/state/\n", "utf-8")
    _git(repo, "add", ".gitignore")
    _git(repo, "commit", "-m", "base")
    return repo


def _worktree(repo: Path, name: str, branch: str | None) -> Path:
    path = repo / ".worktrees" / name
    args = ["-b", branch] if branch else ["--detach"]
    _git(repo, "worktree", "add", *args, str(path))
    return path


def _tasks(checkout: Path, slug: str, total: int, done: int) -> None:
    epic = checkout / ".devtool" / "epic" / slug
    epic.mkdir(parents=True)
    (epic / f"{slug}.md").write_text(
        f"# Epic: {slug}\n\n- **Status**: In Progress\n", "utf-8"
    )
    for i in range(total):
        status = "done" if i < done else "todo"
        card = f"---\nid: {1000 + i}\nstatus: {status}\nepic: {slug}\n---\n# Task {1000 + i}\n"
        sub = "features/done" if status == "done" else "features"
        for directory in (epic, checkout / ".devtool" / sub):
            directory.mkdir(parents=True, exist_ok=True)
            (directory / f"task_{1000 + i}_x.md").write_text(card, "utf-8")


def _entry(meta, slug: str) -> dict:
    return next(e for e in meta.epics_summary.epics if e["slug"] == slug)


def _counts(ct, repo: Path, slug: str) -> tuple[int, int]:
    pt = _entry(ct.scan_repo(repo), slug)["pipeline_telemetry"]
    return pt["done_tasks"], pt["total_tasks"]


# --- one authoritative checkout per epic ---


@pytest.mark.parametrize(
    "checkouts",
    [
        pytest.param(
            [
                ("aaa-other", "epic/aaa-other", "aaa-other", 2, 2),
                ("boost", "epic/boost", "boost", 4, 3),
                ("boost-slot-2", "epic/boost-slot-2", "boost", 4, 1),
                ("boost-dry", None, "boost", 4, 0),
            ],
            id="another-epic-is-active",
        ),
        pytest.param(
            [
                ("wip-boost", "epic/boost", "boost", 4, 3),
                ("boost-slot-2", "epic/boost-slot-2", "boost", 4, 1),
            ],
            id="stale-slot-sorts-first",
        ),
        pytest.param(
            [
                ("boost", "epic/boost", "boost", 4, 3),
                ("boost-dry", None, "boost", 4, 0),
            ],
            id="detached-draft",
        ),
    ],
)
def test_counts_come_from_the_epic_branch_checkout(ct, tmp_path, checkouts):
    repo = _repo(tmp_path)
    for name, branch, slug, total, done in checkouts:
        _tasks(_worktree(repo, name, branch), slug, total, done)

    meta = ct.scan_repo(repo)
    entry = _entry(meta, "boost")
    assert (
        entry["pipeline_telemetry"]["done_tasks"],
        entry["pipeline_telemetry"]["total_tasks"],
    ) == (3, 4)
    assert entry["task_count"] == 4
    assert (
        Path(entry["worktree_path"]).resolve()
        == Path(
            next(
                n
                for n in (repo / ".worktrees").iterdir()
                if n.name in ("boost", "wip-boost")
            )
        ).resolve()
    )
    assert (
        sum(
            t["epic"] == "boost" and t["status"] == "done"
            for t in meta.task_progress.tasks
        )
        == 3
    )

    history = ct.harvest_epic_history(repo, "boost")
    assert sum(t["status"] == "done" for t in history["tasks"]) == 3
    assert history["epic"]["worktree_path"] == entry["worktree_path"]


@pytest.mark.parametrize(
    ("directory", "expected"),
    [(None, "primary"), ("boost", "boost")],
    ids=["only-a-slot-is-left", "directory-named-after-the-epic"],
)
def test_fallbacks_when_no_checkout_holds_the_epic_branch(
    ct, tmp_path, directory, expected
):
    repo = _repo(tmp_path)
    _worktree(repo, "boost-slot-1", "epic/boost-slot-1")
    if directory:
        _worktree(repo, directory, "fix/something-else")
    found = ct.authoritative_checkout(repo, "boost")
    assert (
        found.resolve()
        == (repo if expected == "primary" else repo / ".worktrees" / expected).resolve()
    )


def test_an_unscoped_quality_run_stays_in_the_checkout_it_ran_in(ct, tmp_path):
    repo = _repo(tmp_path)
    boost = _worktree(repo, "boost", "epic/boost")
    other = _worktree(repo, "other", "epic/other")
    state = repo / ".devtool" / "state"
    state.mkdir(parents=True)
    run = {
        "run_id": "r1",
        "epic_slug": "",
        "status": "passed",
        "worktree": str(other),
        "updated_at": "2026-12-01T00:00:00+00:00",
    }
    (state / "quality_active.json").write_text(
        json.dumps({"generation": 1, "runs": {"r1": run}}), "utf-8"
    )

    assert ct._read_quality_state(repo, "other")[0]["run_id"] == "r1"
    assert ct._read_quality_state(repo, "boost")[0] is None
    assert boost.is_dir()


def _stale_primary(repo: Path, slug: str, total: int, status: str) -> None:
    """The primary checkout's older copy of an epic: another title and cards since renamed."""
    epic = repo / ".devtool" / "epic" / slug
    epic.mkdir(parents=True)
    (epic / f"{slug}.md").write_text(
        f"# Epic: old title\n\n- **Status**: {status}\n", "utf-8"
    )
    for i in range(total):
        card = (
            f"---\nid: {2000 + i}\nstatus: todo\nepic: {slug}\n---\n# Old {2000 + i}\n"
        )
        for directory in (epic, repo / ".devtool" / "features"):
            directory.mkdir(parents=True, exist_ok=True)
            (directory / f"task_{2000 + i}_old.md").write_text(card, "utf-8")


def test_a_stale_primary_copy_adds_no_title_card_or_count(ct, tmp_path):
    repo = _repo(tmp_path)
    _stale_primary(repo, "boost", 6, "In Progress")
    _tasks(_worktree(repo, "boost", "epic/boost"), "boost", 4, 4)
    _state_file(repo, "gate_ledger.jsonl", {"epic": "boost", "gate": 3})

    meta = ct.scan_repo(repo)
    entry = _entry(meta, "boost")
    assert (entry["title"], entry["task_count"]) == ("boost", 4)
    assert _counts(ct, repo, "boost") == (4, 4)
    assert [t["id"] for t in meta.task_progress.tasks if t["epic"] == "boost"] == [
        f"task_{1000 + i}_x" for i in range(4)
    ]
    assert len(ct.harvest_epic_history(repo, "boost")["tasks"]) == 4
    assert "Gate 4" in ct.derive_lifecycle_state(repo, "boost").gate_status


def test_cards_are_found_in_an_epic_directory_spelled_with_underscores(ct, tmp_path):
    repo = _repo(tmp_path)
    features = repo / ".devtool" / "features"
    features.mkdir(parents=True)
    card = "---\nstatus: {}\nepic: foo-bar\n---\n# Card\n"
    (features / "task_2000_old.md").write_text(card.format("todo"), "utf-8")
    epic = _worktree(repo, "foo-bar", "epic/foo-bar") / ".devtool" / "epic" / "foo_bar"
    epic.mkdir(parents=True)
    (epic / "task_1000_x.md").write_text(card.format("done"), "utf-8")

    tasks = ct.extract_task_progress(repo, "foo-bar").tasks
    assert [(t["id"], t["status"]) for t in tasks] == [("task_1000_x", "done")]
    history = ct.harvest_epic_history(repo, "foo-bar")
    assert [t["id"] for t in history["tasks"]] == ["task_1000_x"]


def test_an_epic_closed_on_the_primary_stays_closed(ct, tmp_path):
    repo = _repo(tmp_path)
    _stale_primary(repo, "boost", 2, "Done")
    _tasks(_worktree(repo, "boost", "epic/boost"), "boost", 4, 1)

    assert _entry(ct.scan_repo(repo), "boost")["status"] == "done"
    history = ct.harvest_epic_history(repo, "boost")
    assert history["epic"]["status"] == "done"
    assert [t["id"] for t in history["tasks"]] == ["task_2000_old", "task_2001_old"]


@pytest.mark.parametrize(
    ("directory", "branch"),
    [
        ("boost", None),
        ("boost-slot-1", "epic/boost"),
        ("boost", "epic/boost-slot-1"),
    ],
    ids=["detached", "slot-directory", "slot-branch"],
)
def test_a_slot_or_detached_checkout_never_supplies_an_epic(
    ct, tmp_path, directory, branch
):
    repo = _repo(tmp_path)
    _worktree(repo, directory, branch)
    assert ct.authoritative_checkout(repo, "boost") == repo
    assert ct.find_epic_worktree_path(repo, "boost") == repo


def test_a_checkout_that_is_rebasing_the_epic_branch_still_holds_it(ct, tmp_path):
    repo = _repo(tmp_path)
    boost = _worktree(repo, "wip-boost", "epic/boost")
    for checkout, text in ((boost, "epic\n"), (repo, "base\n")):
        (checkout / "clash.txt").write_text(text, "utf-8")
        _git(checkout, "add", "clash.txt")
        _git(checkout, "commit", "-m", text.strip())
    with pytest.raises(subprocess.CalledProcessError):
        _git(boost, "rebase", "develop")

    assert ct.authoritative_checkout(repo, "boost").resolve() == boost.resolve()


def test_an_unscoped_run_on_the_primary_reaches_the_active_epic_only(ct, tmp_path):
    repo = _repo(tmp_path)
    (repo / ".devtool" / "epic" / "solo").mkdir(parents=True)
    (repo / ".devtool" / "epic" / "idle").mkdir(parents=True)
    (repo / ".devtool" / "assistant_state.md").write_text(
        "# Active Epic: solo\n", "utf-8"
    )
    now_iso = datetime.now(timezone.utc).isoformat()
    run = {"run_id": "r1", "epic_slug": "", "status": "running", "updated_at": now_iso}
    _state_file(repo, "quality_active.json", {"generation": 1, "runs": {"r1": run}})
    _state_file(repo, "gate_ledger.jsonl", {"epic": "solo", "gate": 2})

    assert ct.resolve_active_epic(repo) == "solo"
    assert (
        ct.derive_lifecycle_state(repo, "solo").gate_status == "Quality Check Running"
    )
    assert ct._read_quality_state(repo, "idle")[0] is None


# --- Doing / Pending / merged ---


def test_only_a_whole_branch_name_counts_as_merged(ct, tmp_path):
    repo = _repo(tmp_path)
    subjects = [
        "[A] Merge fix/nested/api",
        "[B] Merge feat/dotted.v2",
        "Merge branch 'fix/quoted' into develop",
        "[C] Merge fix/plain",
        "[D] Merge feature/colon: with a note",
        "[E] Merge fix/plus+extra",
        "[F] Merge fix/at@extra",
        "[G] Merge fix/equals=extra",
        "[H] Merge fix/sentence.",
    ]
    for number, subject in enumerate(subjects):
        _git(repo, "checkout", "-b", f"tmp-{number}")
        _git(repo, "commit", "--allow-empty", "-m", "work")
        _git(repo, "checkout", "develop")
        _git(repo, "merge", "--no-ff", f"tmp-{number}", "-m", subject)

    assert ct._branches_merged_into_base(repo) == {
        "quoted",
        "plain",
        "colon",
        "sentence",
    }


def _spec(repo: Path, slug: str, *, age_hours: float) -> Path:
    spec = repo / "docs" / "superpowers" / "specs" / f"2026-12-01-{slug}-design.md"
    spec.parent.mkdir(parents=True, exist_ok=True)
    spec.write_text(f"# {slug}\n", "utf-8")
    stamp = time.time() - age_hours * 3600
    os.utime(spec, (stamp, stamp))
    return spec


def _state_file(repo: Path, name: str, payload: dict) -> None:
    state = repo / ".devtool" / "state"
    state.mkdir(parents=True, exist_ok=True)
    (state / name).write_text(json.dumps(payload), "utf-8")


def _gate1_heartbeat(repo: Path, slug: str, *, age_hours: float) -> None:
    """What a signed-off spec leaves behind, and what keeps it listed as in progress."""
    at = (datetime.now(timezone.utc) - timedelta(hours=age_hours)).isoformat()
    _state_file(
        repo,
        f"{slug}.heartbeat.json",
        {"generation": 1, "epic_slug": slug, "sub_step": "gate_1", "updated_at": at},
    )


@pytest.mark.parametrize(
    ("spec_age", "signal", "expected"),
    [
        (100, None, "pending"),
        (1, None, "doing"),
        (100, "resumed", "doing"),
        (100, "decision", "doing"),
        (100, "recent-heartbeat", "doing"),
    ],
    ids=[
        "quiet",
        "just-written",
        "resumed-by-the-user",
        "waiting-for-a-decision",
        "recent-heartbeat",
    ],
)
def test_a_spec_only_entry_leaves_doing_once_it_is_quiet(
    ct, tmp_path, spec_age, signal, expected
):
    repo = _repo(tmp_path)
    _spec(repo, "idea", age_hours=spec_age)
    _gate1_heartbeat(repo, "idea", age_hours=1 if signal == "recent-heartbeat" else 100)
    if signal == "resumed":
        now_iso = datetime.now(timezone.utc).isoformat()
        _state_file(
            repo,
            "epic_execution_state.json",
            {"generation": 1, "states": {}, "resumed": {"idea": now_iso}},
        )
    elif signal == "decision":
        _state_file(
            repo,
            "pending_decision.json",
            {
                "generation": 1,
                "decisions": {
                    "idea": {"active": True, "epic": "idea", "reason": "Gate 1"}
                },
            },
        )

    entry = _entry(ct.scan_repo(repo), "idea")
    assert entry["status"] == "in_progress"
    assert entry["execution_state"] == expected
    assert bool(entry["execution_state_reason"]) is (expected == "pending")


def test_a_quiet_session_note_leaves_doing(ct, tmp_path):
    repo = _repo(tmp_path)
    state = repo / ".devtool" / "state"
    state.mkdir(parents=True)
    note = state / "handover.md"
    note.write_text("# Active Epic: handover\n- Role: programmer\n", "utf-8")
    stamp = time.time() - 100 * 3600
    os.utime(note, (stamp, stamp))

    assert _entry(ct.scan_repo(repo), "handover")["execution_state"] == "pending"


def test_resume_is_remembered_and_cleared_by_pause(tmp_path):
    sys.path.insert(0, str(KIT / "scripts"))
    try:
        import _state_envelope
    finally:
        sys.path.pop(0)
    repo = _repo(tmp_path)
    path = repo / ".devtool" / "state" / "epic_execution_state.json"

    _state_envelope.set_epic_execution_state(repo, "idea", "doing")
    stored = json.loads(path.read_text("utf-8"))
    assert list(stored["resumed"]) == ["idea"] and stored["states"] == {}

    _state_envelope.set_epic_execution_state(repo, "idea", "pending", reason="later")
    assert json.loads(path.read_text("utf-8"))["resumed"] == {}


def test_a_spec_whose_fix_branch_is_on_the_base_is_flagged_not_closed(ct, tmp_path):
    repo = _repo(tmp_path)
    for slug in ("shipped", "open-idea"):
        _spec(repo, slug, age_hours=100)
        _gate1_heartbeat(repo, slug, age_hours=100)
    _git(repo, "add", "docs")
    _git(repo, "commit", "-m", "specs")
    _git(repo, "checkout", "-b", "fix/shipped")
    _git(repo, "commit", "--allow-empty", "-m", "work")
    _git(repo, "checkout", "develop")
    _git(repo, "merge", "--no-ff", "fix/shipped", "-m", "[SHIPPED] Merge fix/shipped")
    _git(repo, "branch", "-d", "fix/shipped")

    meta = ct.scan_repo(repo)
    assert _entry(meta, "shipped").get("needs_closing") is True
    assert _entry(meta, "shipped")["status"] == "in_progress"
    assert not _entry(meta, "open-idea").get("needs_closing")
    assert any("PROJECT_LEDGER" in n and "shipped" in n for n in meta.notices)


# --- cards ---


@needs_node
def test_cards_show_only_their_own_runs_and_never_an_invented_worktree(tmp_path):
    body = r"""
const { sandbox, consoleErrors } = loadDashboard();
const root = '/tmp/ws/demo';
const epic = (slug, extra = {}) => ({ slug, title: slug, status: 'in_progress', task_count: 0, ...extra });
const running = (id, extra) => ({ run_id: id, status: 'running', provider: 'p', step_index: 1, step_total: 2, ...extra });
const repo = {
  name: 'demo', path: root, active_epic: 'alpha',
  worktrees: [
    { path: root, branch: 'develop', is_dirty: false, dirty_file_count: 0 },
    { path: root + '/.worktrees/beta-slot-1', branch: 'epic/beta-slot-1', is_dirty: false, dirty_file_count: 0 },
    { path: root + '/.worktrees/alpha', branch: 'epic/alpha', is_dirty: false, dirty_file_count: 0 },
    { path: root + '/.worktrees/beta', branch: 'epic/beta', is_dirty: false, dirty_file_count: 0 },
  ],
  epics_summary: { epics: [epic('alpha'), epic('beta'), epic('idea', { worktree_path: '' })] },
  quality_runs: [
    running('scoped-beta', { epic_slug: 'beta' }),
    running('unscoped-beta', { worktree: root + '/.worktrees/beta' }),
  ],
  quality_active: null,
};
// Array.from: arrays built inside the vm context are not reference-equal to ours.
const ids = (slug) => Array.from(sandbox.collectEpicQualityRuns(repo, slug, slug === 'alpha'), (r) => r.run_id);
assert.deepEqual(ids('alpha'), []);
assert.deepEqual(ids('beta'), ['scoped-beta', 'unscoped-beta']);
assert.deepEqual(ids('idea'), []);

repo.heartbeat = { slots: {}, last_event: 'alpha is busy' };
assert.match(sandbox.renderLiveTelemetryBanner(repo, 'alpha', true), /alpha is busy/);
assert.doesNotMatch(sandbox.renderLiveTelemetryBanner(repo, 'beta', false), /alpha is busy/);

assert.equal(sandbox.findEpicWorktree(repo, 'beta').path, root + '/.worktrees/beta');
// An entry the harvester did not list: a detached or slot-branch directory is not its checkout.
repo.worktrees.push(
  { path: root + '/.worktrees/gamma', branch: null, is_detached: true },
  { path: root + '/.worktrees/delta', branch: 'epic/delta-slot-1' },
);
assert.equal(sandbox.findEpicWorktree(repo, 'gamma'), null);
assert.equal(sandbox.findEpicWorktree(repo, 'delta'), null);
const cards = sandbox.renderExecutionEpics(repo);
assert.doesNotMatch(cards, /\.worktrees\/idea/);
assert.match(cards, /No worktree/);
assert.match(cards, /\.worktrees\/beta(?!-slot)/);
assert.deepEqual(consoleErrors, []);
console.log(JSON.stringify({ status: 'ok' }));
"""
    assert _run_node_script(_build_vm_script(body), tmp_path)["status"] == "ok"
