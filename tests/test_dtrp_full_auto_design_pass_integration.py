#!/usr/bin/env python3
"""Tier C tests of the Full Auto design pass: rule ledger entries, the oppose halt and the Gate 2 precondition.

Covers BDD scenarios:
- DTRP-ST-05: A concerns outcome writes one rule entry and is not repeated
- DTRP-ST-07: Gate 2 cannot be stamped by full-auto without a design pass outcome
- DTRP-ST-10: A design changed after its pass cannot be stamped until the pass is repeated
- DTRP-FR-08: A missing design pass is recorded and does not halt
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

KIT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = KIT_ROOT / "scripts"
RESUME_SCRIPT = SCRIPTS_DIR / "resume_context.py"
CRITIC_SCRIPT = (
    KIT_ROOT
    / "skills"
    / "dev-implementation"
    / "resources"
    / "scripts"
    / "critic_review.py"
)

EPIC = "demo"
EPIC_PATH = f".devtool/epic/{EPIC}"
RECORD_PATH = f"{EPIC_PATH}/critic_design.json"
STAMP_TEXT = "[FULL-AUTO] tasks locked"
DESIGN_SHA = "abc123abc123abc1"
OBJECTION = "the retry budget is unbounded"
COMMAND = "--kind critic --target design"
STALE = "design changed since the design pass"
OPPOSE = "DESIGN_CRITIC_OPPOSE"
MISSING = "DESIGN_CRITIC_MISSING"
HLD_HEAD = (
    "# demo High-Level Design\n\n## Architecture\n\nThe queue keeps its order.\n\n"
)
KANBAN_OPEN = "## Kanban Tasks Breakdown\n\n1. Task 01 is not yet written\n"
KANBAN_DONE = (
    "## Kanban Tasks Breakdown\n\n"
    "1. [Task 01](task_01_alpha.md)\n2. [Task 02](task_02_beta.md)\n"
)
BDD = "# demo BDD Scenarios\n\n### DEMO-HP-01: First scenario\n"


def _load_module(name: str, path: Path) -> Any:
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(str(existing.__file__)).resolve() == path.resolve():
            return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None, f"Cannot load {path}"
    module: ModuleType = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


full_auto_mode = _load_module("full_auto_mode", SCRIPTS_DIR / "full_auto_mode.py")


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep every home, profile and git-configuration read inside `tmp_path`."""
    home = tmp_path / "_home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    for name in ("AGY_PROFILE", "ANTIGRAVITY_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    yield


def critic() -> Any:
    """`critic_review.py`, loaded by path in the test body."""
    return _load_module("critic_review", CRITIC_SCRIPT)


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        [
            "git",
            "-c",
            "user.name=Dtrp Test",
            "-c",
            "user.email=dtrp@example.com",
            *args,
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
    return done.stdout.strip()


def run_resume(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(RESUME_SCRIPT), *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )


def make_repo(tmp_path: Path, name: str, *, armed: bool = True) -> Path:
    """A repository with the demo HLD and BDD suite, Gate 1 recorded and Full Auto Mode armed."""
    repo = tmp_path / name
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / ".gitignore").write_text(".devtool/state/\n", encoding="utf-8")
    epic = repo / EPIC_PATH
    epic.mkdir(parents=True)
    (epic / f"{EPIC}.md").write_text(HLD_HEAD + KANBAN_OPEN, encoding="utf-8")
    (epic / "bdd_scenarios.md").write_text(BDD, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "[DEMO] Seed the design")
    gate1 = run_resume(
        repo,
        "--gate",
        "1",
        "--epic",
        EPIC,
        "--by",
        "developer",
        "--approved",
        "Spec ok",
    )
    assert gate1.returncode == 0, gate1.stderr
    if armed:
        full_auto_mode.arm_full_auto(repo, epics=[EPIC], base_branch="main")
    return repo


def stamp_gate2(
    repo: Path, approved: str = STAMP_TEXT, by: str = "full-auto"
) -> subprocess.CompletedProcess[str]:
    return run_resume(
        repo, "--gate", "2", "--epic", EPIC, "--by", by, "--approved", approved
    )


def gate2_by(repo: Path) -> str | None:
    """Who recorded Gate 2, or None while it is not recorded."""
    done = run_resume(repo, "--check-gate", "2", "--epic", EPIC)
    return str(json.loads(done.stdout)["by"]) if done.returncode == 0 else None


def fingerprint(repo: Path) -> str:
    return str(critic().design_fingerprint(repo, EPIC))


def edit_hld(repo: Path, old: str, new: str) -> None:
    path = repo / EPIC_PATH / f"{EPIC}.md"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def rewrite_kanban(repo: Path) -> None:
    edit_hld(repo, KANBAN_OPEN, KANBAN_DONE)


def add_architecture_sentence(repo: Path) -> None:
    edit_hld(repo, "keeps its order.", "keeps its order. It never drops an item.")


def write_record(
    repo: Path,
    position: str,
    *,
    design_sha: str | None = None,
    overrule: dict[str, str] | None = None,
) -> None:
    """`critic_design.json` for the design as it stands, or for `design_sha`."""
    reply = {
        "candidate_sha": "0" * 40,
        "position": position,
        "strongest_objection": OBJECTION,
        "assumptions_introduced": [],
        "maintainability_cost": "A second retry site.",
        "simpler_alternative": "One shared budget.",
        "would_a_stranger_understand": "yes",
        "stranger_missing": "",
    }
    candidate = SimpleNamespace(provider="codex", model_id="gpt-5-5", family="openai")
    record = critic().build_record(
        reply,
        target="design",
        bound_sha=design_sha or fingerprint(repo),
        head_sha=git(repo, "rev-parse", "HEAD"),
        candidate=candidate,
        profile="default",
        design_models=["claude-opus-5-5"],
        design_family=["anthropic"],
        design_model_source="hld",
    )
    if overrule is not None:
        record["overrule"] = overrule
    (repo / RECORD_PATH).write_text(json.dumps(record) + "\n", encoding="utf-8")


def overrule_for(repo: Path, **overrides: str) -> dict[str, str]:
    return {
        "words": "Proceed: the retry budget is bounded in task 03",
        "design_sha": fingerprint(repo),
        "recorded_at": "2026-12-14T00:00:00Z",
        **overrides,
    }


def write_missing_entry(repo: Path, design_sha: str | None = None) -> None:
    """The `DESIGN_CRITIC_MISSING` entry for the design as it stands, or for `design_sha`."""
    sha = design_sha or fingerprint(repo)
    full_auto_mode.log_rule_entry(
        repo,
        EPIC,
        trigger=MISSING,
        rationale="No provider was eligible for the design pass.",
        reported_location=f"design@{sha[:12]}",
    )


def ledger(repo: Path) -> list[dict[str, Any]]:
    path = repo / ".devtool" / "state" / f"full_auto_decisions.{EPIC}.jsonl"
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line]


def state_of(repo: Path) -> dict[str, Any]:
    path = repo / ".devtool" / "state" / "full_auto_mode.json"
    return dict(json.loads(path.read_text(encoding="utf-8")))


def pending_for(repo: Path) -> dict[str, Any] | None:
    path = repo / ".devtool" / "state" / "pending_decision.json"
    if not path.is_file():
        return None
    entry = json.loads(path.read_text(encoding="utf-8"))["decisions"].get(EPIC)
    return dict(entry) if entry is not None else None


def apply_outcome(repo: Path, **kwargs: Any) -> dict[str, Any]:
    return dict(
        full_auto_mode.apply_design_critic_outcome(
            repo, EPIC, design_sha=DESIGN_SHA, **kwargs
        )
    )


def test_dtrp_st_05_a_concerns_outcome_writes_one_rule_entry_and_is_not_repeated(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-05] [Tier C - Integration] A concerns outcome writes one rule entry and is not repeated."""
    repo = make_repo(tmp_path, "repo")
    arguments = {
        "position": "concerns",
        "provider": "codex",
        "strongest_objection": OBJECTION,
    }

    first = apply_outcome(repo, **arguments)

    assert first == {"action": "continue", "decision_id": "FAD-01"}
    entry = ledger(repo)[0]
    assert len(ledger(repo)) == 1
    assert entry["decision_id"] == "FAD-01"
    assert entry["trigger"] == "DESIGN_CRITIC_CONCERNS"
    assert entry["decided_by_persona"] == "rule"
    assert entry["selected_option"] == "continue"
    assert entry["reported_location"] == "design@abc123abc123"
    assert "codex" in entry["rationale"] and OBJECTION in entry["rationale"]
    assert full_auto_mode.is_full_auto_armed(repo, EPIC) is True

    second = apply_outcome(repo, **arguments)

    assert second == first
    assert len(ledger(repo)) == 1


def test_dtrp_st_05_b_a_rule_entry_has_the_keys_of_a_logged_decision_and_renders_in_the_report(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-05] [Tier C - Integration] A rule entry has the keys of a logged decision and renders in the report."""
    repo = make_repo(tmp_path, "repo")
    full_auto_mode.log_decision(
        repo,
        EPIC,
        {
            "decided_by_persona": "ai_architect_reviewer",
            "options": [
                {"id": "A", "summary": "Keep the order"},
                {"id": "B", "summary": "Sort the queue"},
            ],
            "selected_option": "A",
            "rationale": "Keeps the invariant.",
        },
    )
    rule = full_auto_mode.log_rule_entry(
        repo,
        EPIC,
        trigger="DESIGN_CRITIC_CONCERNS",
        rationale="codex: the retry budget is unbounded",
        reported_location="design@abc123abc123",
    )

    assert set(rule) == set(ledger(repo)[0])
    assert rule["decision_id"] == "FAD-02"
    assert rule["decided_by_model"] is None
    assert [option["id"] for option in rule["options"]] == ["continue", "halt"]
    report = full_auto_mode.render_decisions_report(repo, epics=[EPIC])
    assert "**FAD-02**" in report and "`rule`" in report
    assert full_auto_mode.has_rule_entry(
        repo,
        EPIC,
        trigger="DESIGN_CRITIC_CONCERNS",
        reported_location="design@abc123abc123",
    )
    assert not full_auto_mode.has_rule_entry(
        repo,
        EPIC,
        trigger="DESIGN_CRITIC_CONCERNS",
        reported_location="design@ffffffffffff",
    )
    assert not full_auto_mode.has_rule_entry(
        repo, EPIC, trigger=MISSING, reported_location="design@abc123abc123"
    )


@pytest.mark.parametrize(
    ("position", "overruled"),
    [("no-objection", False), ("oppose", True)],
    ids=["no-objection", "overruled-oppose"],
)
def test_dtrp_st_05_c_a_no_objection_or_an_overruled_oppose_continues_without_an_entry(
    tmp_path: Path, position: str, overruled: bool
) -> None:
    """[DTRP-ST-05] [Tier C - Integration] A no-objection or an overruled oppose continues without an entry."""
    repo = make_repo(tmp_path, "repo")

    result = apply_outcome(
        repo,
        position=position,
        provider="codex",
        strongest_objection=OBJECTION,
        overruled=overruled,
    )

    assert result == {"action": "continue", "decision_id": None}
    assert ledger(repo) == []
    assert full_auto_mode.is_full_auto_armed(repo, EPIC) is True
    assert pending_for(repo) is None


def test_dtrp_fr_08_a_missing_design_pass_is_recorded_and_does_not_halt(
    tmp_path: Path,
) -> None:
    """[DTRP-FR-08] [Tier C - Integration] A missing design pass is recorded and does not halt."""
    repo = make_repo(tmp_path, "repo")

    result = apply_outcome(repo, position=None, provider=None)

    assert result == {"action": "continue", "decision_id": "FAD-01"}
    assert full_auto_mode.is_full_auto_armed(repo, EPIC) is True
    entries = ledger(repo)
    assert [entry["trigger"] for entry in entries] == [MISSING]
    assert entries[0]["decided_by_persona"] == "rule"
    assert entries[0]["reported_location"] == "design@abc123abc123"
    assert pending_for(repo) is None


def test_dtrp_st_07_a_an_unresolved_oppose_disarms_records_the_checkpoint_and_a_blocker_and_halts(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-07] [Tier C - Integration] An unresolved oppose disarms, records the checkpoint and a blocker, and halts."""
    repo = make_repo(tmp_path, "repo")

    result = apply_outcome(
        repo, position="oppose", provider="codex", strongest_objection=OBJECTION
    )

    assert result == {"action": "halt", "decision_id": None}
    state = state_of(repo)
    assert state["armed"] is False and state["disarmed_reason"] == OPPOSE
    assert state["target_epics"] == [EPIC]
    assert ledger(repo) == []
    heartbeat = json.loads(
        (repo / ".devtool" / "state" / f"{EPIC}.heartbeat.json").read_text("utf-8")
    )
    assert heartbeat["checkpoint"]["event"] == "full_auto_design_critic_oppose"
    pending = pending_for(repo)
    assert pending is not None and pending["kind"] == "blocker"
    assert OBJECTION in pending["reason"]
    assert "critic-decision --decision" in pending["reason"]


def test_an_oppose_halt_appends_partial_recovery_for_completed_epics(
    tmp_path: Path,
) -> None:
    """[Tier C - Integration] An oppose halt in a queue appends the partial recovery report of the completed epics."""
    repo = make_repo(tmp_path, "repo", armed=False)
    full_auto_mode.arm_full_auto(repo, epics=["core", EPIC], base_branch="main")
    full_auto_mode.complete_epic(repo, "core")
    assert state_of(repo)["armed"] is True

    result = apply_outcome(
        repo, position="oppose", provider="codex", strongest_objection=OBJECTION
    )

    assert result == {"action": "halt", "decision_id": None}
    pending = pending_for(repo)
    assert pending is not None
    assert OBJECTION in pending["reason"]
    assert (
        "## Ready-to-Land Completed Epics (Partial Queue Recovery)" in pending["reason"]
    )
    assert "core" in pending["reason"]


def test_dtrp_st_07_b_gate_2_cannot_be_stamped_by_full_auto_without_a_design_pass_outcome(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-07] [Tier C - Integration] Gate 2 cannot be stamped by full-auto without a design pass outcome."""
    repo = make_repo(tmp_path, "first")

    refused = stamp_gate2(repo)

    assert refused.returncode != 0
    assert COMMAND in refused.stderr
    assert gate2_by(repo) is None

    write_missing_entry(repo)
    accepted = stamp_gate2(repo)

    assert accepted.returncode == 0, accepted.stderr
    assert gate2_by(repo) == "full-auto"

    opposed = make_repo(tmp_path, "second")
    write_record(opposed, "oppose")
    refused_oppose = stamp_gate2(opposed)

    assert refused_oppose.returncode != 0
    assert OPPOSE in refused_oppose.stderr
    assert gate2_by(opposed) is None

    unarmed = make_repo(tmp_path, "third", armed=False)

    assert stamp_gate2(unarmed, "tasks confirmed", by="developer").returncode == 0


def test_dtrp_st_07_c_a_developer_stamp_in_an_armed_repository_needs_no_outcome(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-07] [Tier C - Integration] A developer stamp in an armed repository needs no outcome."""
    repo = make_repo(tmp_path, "repo")

    assert stamp_gate2(repo, "tasks confirmed", by="developer").returncode == 0
    assert gate2_by(repo) == "developer"


def oppose_beside_a_missing_entry(repo: Path) -> None:
    write_record(repo, "oppose")
    write_missing_entry(repo)


def record_of_another_design_beside_a_missing_entry(repo: Path) -> None:
    write_record(repo, "concerns", design_sha="e" * 64)
    write_missing_entry(repo)


GATE_2_ROWS: list[tuple[str, Callable[[Path], object], str | None]] = [
    ("no-objection", lambda repo: write_record(repo, "no-objection"), None),
    ("concerns", lambda repo: write_record(repo, "concerns"), None),
    (
        "overruled-oppose",
        lambda repo: write_record(repo, "oppose", overrule=overrule_for(repo)),
        None,
    ),
    ("oppose", lambda repo: write_record(repo, "oppose"), OPPOSE),
    (
        "oppose-empty-words",
        lambda repo: write_record(
            repo, "oppose", overrule=overrule_for(repo, words="")
        ),
        OPPOSE,
    ),
    (
        "oppose-blank-words",
        lambda repo: write_record(
            repo, "oppose", overrule=overrule_for(repo, words="   ")
        ),
        OPPOSE,
    ),
    (
        "oppose-overrule-of-another-design",
        lambda repo: write_record(
            repo, "oppose", overrule=overrule_for(repo, design_sha="f" * 64)
        ),
        OPPOSE,
    ),
    (
        "oppose-beside-a-missing-entry",
        oppose_beside_a_missing_entry,
        OPPOSE,
    ),
    (
        "record-of-another-design",
        lambda repo: write_record(repo, "no-objection", design_sha="e" * 64),
        STALE,
    ),
    ("no-record", lambda repo: None, COMMAND),
    (
        "schema-invalid-record",
        lambda repo: write_record(repo, "maybe"),
        COMMAND,
    ),
    (
        "unreadable-record",
        lambda repo: (repo / RECORD_PATH).write_text("{not json", encoding="utf-8"),
        COMMAND,
    ),
    ("missing-entry", write_missing_entry, None),
    (
        "missing-entry-beside-a-record-of-another-design",
        record_of_another_design_beside_a_missing_entry,
        None,
    ),
]


@pytest.mark.parametrize(
    ("arrange", "refusal"),
    [(row[1], row[2]) for row in GATE_2_ROWS],
    ids=[row[0] for row in GATE_2_ROWS],
)
def test_dtrp_st_07_d_each_row_of_the_gate_2_precondition_table_decides_as_specified(
    tmp_path: Path, arrange: Callable[[Path], object], refusal: str | None
) -> None:
    """[DTRP-ST-07] [Tier C - Integration] Each row of the Gate 2 precondition table decides as specified."""
    repo = make_repo(tmp_path, "repo")
    arrange(repo)

    done = stamp_gate2(repo)

    if refusal is None:
        assert done.returncode == 0, done.stderr
        assert gate2_by(repo) == "full-auto"
        return
    assert done.returncode != 0
    assert refusal in done.stderr
    assert gate2_by(repo) is None
    if refusal == OPPOSE:
        assert "critic-decision" in done.stderr
    else:
        assert COMMAND in done.stderr
        assert (STALE in done.stderr) == (refusal == STALE)


def test_dtrp_st_07_e_an_outcome_that_cannot_be_read_refuses_the_stamp(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-07] [Tier C - Integration] An outcome that cannot be read refuses the stamp and names the command."""
    repo = make_repo(tmp_path, "repo")
    ledger_path = repo / ".devtool" / "state" / f"full_auto_decisions.{EPIC}.jsonl"
    ledger_path.write_text("{not json\n", encoding="utf-8")

    done = stamp_gate2(repo)

    assert done.returncode != 0
    assert "Traceback" not in done.stderr
    assert COMMAND in done.stderr
    assert gate2_by(repo) is None


def test_dtrp_st_10_a_a_kanban_rewrite_alone_is_accepted_and_a_restamp_of_an_approved_gate_is_not_checked(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-10] [Tier C - Integration] A rewrite of the Kanban section alone is accepted and a re-stamp of an approved Gate 2 is not checked."""
    repo = make_repo(tmp_path, "repo")
    write_record(repo, "no-objection")
    rewrite_kanban(repo)

    first = stamp_gate2(repo)

    assert first.returncode == 0, first.stderr
    assert gate2_by(repo) == "full-auto"

    add_architecture_sentence(repo)
    restamp = stamp_gate2(repo, "[FULL-AUTO] passed Principal Review")

    assert restamp.returncode == 0, restamp.stderr


STALE_OUTCOMES: list[tuple[str, Callable[[Path], object], str | None]] = [
    ("no-objection", lambda repo: write_record(repo, "no-objection"), STALE),
    (
        "overruled-oppose",
        lambda repo: write_record(repo, "oppose", overrule=overrule_for(repo)),
        STALE,
    ),
    ("missing-entry-of-another-design", write_missing_entry, None),
]


@pytest.mark.parametrize(
    ("arrange", "message"),
    [(row[1], row[2]) for row in STALE_OUTCOMES],
    ids=[row[0] for row in STALE_OUTCOMES],
)
def test_dtrp_st_10_b_a_design_changed_after_its_pass_is_refused_for_every_kind_of_stale_outcome(
    tmp_path: Path, arrange: Callable[[Path], object], message: str | None
) -> None:
    """[DTRP-ST-10] [Tier C - Integration] A design changed after its pass is refused for every kind of stale outcome."""
    repo = make_repo(tmp_path, "repo")
    arrange(repo)
    add_architecture_sentence(repo)

    done = stamp_gate2(repo)

    assert done.returncode != 0
    assert COMMAND in done.stderr
    if message is not None:
        assert message in done.stderr
    assert gate2_by(repo) is None


def test_dtrp_st_10_c_a_missing_entry_for_the_current_design_satisfies_the_stamp_beside_a_stale_record(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-10] [Tier C - Integration] A missing entry for the current design satisfies the stamp beside a stale record."""
    repo = make_repo(tmp_path, "repo")
    write_record(repo, "no-objection")
    add_architecture_sentence(repo)
    assert stamp_gate2(repo).returncode != 0

    write_missing_entry(repo)
    done = stamp_gate2(repo)

    assert (repo / RECORD_PATH).is_file()
    assert done.returncode == 0, done.stderr
    assert gate2_by(repo) == "full-auto"


def oppose_in_the_worktree_beside_a_primary_no_objection(
    repo: Path, worktree: Path
) -> None:
    write_record(repo, "no-objection")
    write_record(worktree, "oppose")


LINKED_WORKTREE_OUTCOMES: list[
    tuple[str, Callable[[Path, Path], object], str | None]
] = [
    (
        "no-objection-in-the-worktree",
        lambda repo, worktree: write_record(worktree, "no-objection"),
        None,
    ),
    (
        "missing-entry-for-the-worktree-design",
        lambda repo, worktree: write_missing_entry(worktree),
        None,
    ),
    (
        "oppose-in-the-worktree-beside-a-primary-no-objection",
        oppose_in_the_worktree_beside_a_primary_no_objection,
        OPPOSE,
    ),
]


@pytest.mark.parametrize(
    ("arrange", "refusal"),
    [(row[1], row[2]) for row in LINKED_WORKTREE_OUTCOMES],
    ids=[row[0] for row in LINKED_WORKTREE_OUTCOMES],
)
def test_a_stamp_from_a_linked_worktree_decides_on_the_design_pass_of_that_worktree(
    tmp_path: Path, arrange: Callable[[Path, Path], object], refusal: str | None
) -> None:
    """[Tier C - Integration] A Gate 2 stamp from a linked worktree reads that worktree's design and record, not the primary checkout's copy."""
    repo = make_repo(tmp_path, "repo")
    worktree = repo / ".worktrees" / EPIC
    git(repo, "worktree", "add", "-q", "-b", f"epic/{EPIC}", str(worktree))
    add_architecture_sentence(worktree)
    arrange(repo, worktree)

    done = stamp_gate2(worktree)

    if refusal is None:
        assert done.returncode == 0, done.stderr
        assert gate2_by(worktree) == "full-auto"
        return
    assert done.returncode != 0
    assert refusal in done.stderr
    assert gate2_by(worktree) is None
