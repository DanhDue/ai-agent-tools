"""Tier C tests of the audit's `Critic` section, its two reason codes and the `--critic-not-due` flag.

Covers BDD scenarios:
- DTRP-HP-08: A current no-objection record adds no reason code
- DTRP-HP-09: A current concerns record raises critic-concerns with the objection
- DTRP-EC-13: The audit needs no critic for a documentation-only epic or before review
- DTRP-AR-06: No critic state changes the audit result
- DTRP-FR-05: An invalid record counts as missing

Every repository, home directory and receipt lives in `tmp_path`; the audit runs as a subprocess
in the worktree of the audit fixture epic, so the printed lines are the ones the Gate 4 and
Gate 5 briefs quote.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
import vint_support

import dtrp_support as ds

CODE_RECORD_PATH = f"{ds.EPIC_PATH}/critic_review.json"
OBJECTION = "src/calc.py:4 retries forever"
REPORT_REGISTRY = {"verification_integrity": "report"}
NOT_DUE = "not due (pre-review)"
CLEAN_FLAG = "HUMAN_READ_REQUIRED: no reasons=none"
MISSING_FLAG = "HUMAN_READ_REQUIRED: yes reasons=critic-missing"
REVIEW_MISSING_FLAG = "HUMAN_READ_REQUIRED: yes reasons=review-missing"
CONCERNS_FLAG = "HUMAN_READ_REQUIRED: yes reasons=critic-concerns"


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every in-process git read of the tests out of the real home directory."""
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    for name in vint_support.AMBIENT_GIT:
        monkeypatch.delenv(name, raising=False)


def current_line(position: str) -> str:
    return f"position={position} provider=codex family=openai (current)"


def audit(
    epic: vint_support.FixtureEpic, *extra: str
) -> subprocess.CompletedProcess[str]:
    """`audit_epic.py` in the epic worktree with both home directories inside `tmp_path`."""
    home = epic.repo.parent / "home"
    home.mkdir(exist_ok=True)
    return vint_support.run_script(
        "audit_epic.py",
        "--epic-dir",
        epic.epic_dir,
        "--base",
        epic.base,
        *extra,
        cwd=epic.worktree,
        env={"HOME": str(home), "REAL_HOME": str(home)},
    )


def section_items(report: str, name: str) -> list[str]:
    """The items of `### <name>`, without their `- ` marker; empty for `None`."""
    header = f"### {name}\n"
    assert header in report, report
    block = report.split(header, 1)[1].split("\n\n", 1)[0]
    return (
        []
        if block == "None"
        else [line.removeprefix("- ") for line in block.splitlines()]
    )


def printed_line(report: str, prefix: str) -> str:
    return next(line for line in report.splitlines() if line.startswith(prefix))


def audit_receipt(epic: vint_support.FixtureEpic) -> dict[str, Any]:
    path = epic.worktree / "build" / "quality" / "epic_audit.json"
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def test_dtrp_hp_08_a_current_no_objection_record_adds_no_reason_code(
    tmp_path: Path,
) -> None:
    """[DTRP-HP-08] [Tier C - Integration] A current no-objection record adds no reason code."""
    epic = ds.audit_fixture_epic(tmp_path)
    ds.commit_critic_record(epic.worktree)

    done = audit(epic)

    assert done.returncode == 0, done.stdout
    assert section_items(done.stdout, "Red-Team Review") == [
        current_line("no-objection")
    ]
    assert printed_line(done.stdout, "HUMAN_READ_REQUIRED:") == CLEAN_FLAG


@pytest.mark.parametrize("position", ["concerns", "oppose"])
def test_dtrp_hp_09_a_current_concerns_record_raises_critic_concerns_with_the_objection(
    tmp_path: Path, position: str
) -> None:
    """[DTRP-HP-09] [Tier C - Integration] A current concerns record raises critic-concerns with the objection."""
    epic = ds.audit_fixture_epic(tmp_path)
    ds.commit_critic_record(
        epic.worktree, position=position, strongest_objection=OBJECTION
    )

    done = audit(epic)

    assert done.returncode == 0, done.stdout
    assert section_items(done.stdout, "Red-Team Review") == [
        current_line(position),
        f"strongest objection: {OBJECTION}",
    ]
    assert printed_line(done.stdout, "HUMAN_READ_REQUIRED:") == CONCERNS_FLAG
    assert audit_receipt(epic)["reasons"] == ["critic-concerns"]
    assert audit_receipt(epic)["human_read"] is True


@pytest.mark.parametrize(
    ("production", "docs_only"),
    [(False, True), (False, False)],
    ids=["docs-only", "no-change"],
)
def test_dtrp_ec_13_a_documentation_only_epic_needs_no_critic(
    tmp_path: Path, production: bool, docs_only: bool
) -> None:
    """[DTRP-EC-13] [Tier C - Integration] The audit needs no critic for a documentation-only epic."""
    epic = ds.audit_fixture_epic(tmp_path, production=production, docs_only=docs_only)

    done = audit(epic)

    assert done.returncode == 0, done.stdout
    items = section_items(done.stdout, "Red-Team Review")
    assert len(items) == 1, items
    assert items[0].startswith("not required — no production change in")
    assert printed_line(done.stdout, "HUMAN_READ_REQUIRED:") == CLEAN_FLAG


@pytest.mark.parametrize("record", [None, "oppose"], ids=["no-record", "oppose-record"])
def test_dtrp_ec_13_before_review_the_critic_is_not_due(
    tmp_path: Path, record: str | None
) -> None:
    """[DTRP-EC-13] [Tier C - Integration] The audit reports nothing about the critic before review."""
    epic = ds.audit_fixture_epic(tmp_path)
    if record is not None:
        ds.commit_critic_record(
            epic.worktree, position=record, strongest_objection=OBJECTION
        )

    done = audit(epic, "--critic-not-due")

    assert done.returncode == 0, done.stdout
    assert section_items(done.stdout, "Red-Team Review") == [NOT_DUE]
    assert printed_line(done.stdout, "HUMAN_READ_REQUIRED:") == CLEAN_FLAG
    assert audit_receipt(epic)["reasons"] == []


@pytest.mark.parametrize("registry", [None, REPORT_REGISTRY], ids=["enforce", "report"])
def test_dtrp_ar_06_no_critic_state_changes_the_audit_result(
    tmp_path: Path, registry: dict[str, str] | None
) -> None:
    """[DTRP-AR-06] [Tier C - Integration] No critic state changes the audit result."""
    epic = ds.audit_fixture_epic(tmp_path, registry=registry)
    runs = {"no record": audit(epic)}
    for state, overrides in (
        ("no-objection", {}),
        ("oppose", {"position": "oppose", "strongest_objection": OBJECTION}),
        ("stale", {"code_tree_sha": "0" * 64}),
    ):
        ds.commit_critic_record(epic.worktree, **overrides)
        runs[state] = audit(epic)
    runs["not due"] = audit(epic, "--critic-not-due")

    assert {
        (done.returncode, printed_line(done.stdout, "Result:"))
        for done in runs.values()
    } == {(0, "Result: PASS")}
    assert {
        state: printed_line(done.stdout, "HUMAN_READ_REQUIRED:")
        for state, done in runs.items()
    } == {
        "no record": REVIEW_MISSING_FLAG,
        "no-objection": CLEAN_FLAG,
        "oppose": CONCERNS_FLAG,
        "stale": MISSING_FLAG,
        "not due": CLEAN_FLAG,
    }
    first_lines = {
        state: section_items(done.stdout, "Red-Team Review")[0]
        for state, done in runs.items()
    }
    assert first_lines["no record"].startswith("missing — ")
    assert first_lines["oppose"] == current_line("oppose")
    assert first_lines["stale"].startswith("stale — ")


def test_dtrp_ar_06_a_critic_code_follows_integrity_report_mode(tmp_path: Path) -> None:
    """[DTRP-AR-06] [Tier C - Integration] A critic code follows integrity-report-mode in the reasons."""
    epic = ds.audit_fixture_epic(tmp_path, registry=REPORT_REGISTRY)

    done = audit(epic, "--require-proof")

    assert done.returncode == 0, done.stdout
    assert printed_line(done.stdout, "HUMAN_READ_REQUIRED:") == (
        "HUMAN_READ_REQUIRED: yes reasons=integrity-report-mode,review-missing"
    )
    assert audit_receipt(epic)["reasons"] == [
        "integrity-report-mode",
        "review-missing",
    ]


def test_a_critic_that_cannot_be_read_counts_as_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[Tier A - Unit] A git failure while reading the critic state counts as missing and does not raise out of the audit."""
    epic = ds.audit_fixture_epic(tmp_path)
    critic = vint_support.load_script_module("critic_review")

    def fail(root: Path, merge_base: str) -> list[str]:
        raise RuntimeError("git diff --name-only failed: boom")

    monkeypatch.setattr(critic, "production_paths_changed", fail)

    items, code = vint_support.load_script_module("audit_epic").audit_critic(
        epic.worktree, epic.epic_dir, epic.base
    )

    assert code == "review-missing"
    assert items == [
        "missing — the review state could not be read: git diff --name-only failed: boom"
    ]


def test_dtrp_fr_05_an_invalid_record_counts_as_missing(tmp_path: Path) -> None:
    """[DTRP-FR-05] [Tier C - Integration] An invalid record counts as missing."""
    epic = ds.audit_fixture_epic(tmp_path)
    hld = epic.worktree / ".devtool" / "epic" / epic.epic_dir / f"{epic.epic_dir}.md"
    assert "- **Design model**: claude-opus-5-5" in hld.read_text("utf-8").splitlines()
    ds.commit_critic_record(epic.worktree, family="anthropic")
    design_family = audit(epic)
    vint_support.commit(
        epic.worktree, "[DEMO] Corrupt the record", {CODE_RECORD_PATH: "not json"}
    )
    not_json = audit(epic)

    for done, named in ((design_family, "anthropic"), (not_json, "")):
        assert done.returncode == 0, done.stdout
        items = section_items(done.stdout, "Red-Team Review")
        assert len(items) == 1, items
        assert items[0].startswith("invalid — ")
        assert items[0].removeprefix("invalid — ").strip(), items
        assert named in items[0]
        assert printed_line(done.stdout, "HUMAN_READ_REQUIRED:") == MISSING_FLAG
