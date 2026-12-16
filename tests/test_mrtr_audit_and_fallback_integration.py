"""Tier C integration tests for single-record Red-Team audit flags, legacy fallback, and Gate 5 rendering.

Covers BDD scenarios:
- MRTR-HP-05: audit_epic.py derives review-concerns and same-family-review directly from review_results.md
- MRTR-EC-05: Doc-only changes, --critic-not-due / --review-not-due, stale rounds, and Post-Sweep-SHA handling
- MRTR-ST-03: Historical archived epics with legacy critic_review.json and pre-Position review_results.md
- MRTR-FR-02: Corrupt charter.json fails closed to review-missing in audit_red_team_review

Every repository, home directory, and receipt lives inside `tmp_path` with `HOME`, `REAL_HOME`,
and `GIT_CONFIG_GLOBAL=/dev/null` isolated from the host environment and zero live LLM calls.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import dtrp_support as ds
import pcb_support
import pytest
import vint_support

AUDIT_RECEIPT_REL = Path("build/quality/epic_audit.json")
EPIC = "demo"
EPIC_PATH = f".devtool/epic/{EPIC}"
REVIEW_RESULTS_PATH = f"{EPIC_PATH}/review_results.md"
PRINCIPAL_REVIEW_PATH = f"{EPIC_PATH}/principal_review.md"
HLD_PATH = f"{EPIC_PATH}/{EPIC}.md"


@pytest.fixture(autouse=True)
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every persona-config and git read strictly inside `tmp_path`."""
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    for name in vint_support.AMBIENT_GIT:
        monkeypatch.delenv(name, raising=False)


def _subdir(root: Path, name: str) -> Path:
    path = root / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def _audit(
    epic: vint_support.FixtureEpic, *extra: str
) -> subprocess.CompletedProcess[str]:
    home = epic.repo.parent / "subproc-home"
    home.mkdir(exist_ok=True)
    return vint_support.run_script(
        "audit_epic.py",
        "--epic-dir",
        epic.epic_dir,
        "--base",
        epic.base,
        *extra,
        cwd=epic.worktree,
        env={
            "HOME": str(home),
            "REAL_HOME": str(home),
            "GIT_CONFIG_GLOBAL": "/dev/null",
        },
    )


def _section_items(report: str, name: str) -> list[str]:
    header = f"### {name}\n"
    assert header in report, report
    block = report.split(header, 1)[1].split("\n\n", 1)[0]
    return (
        []
        if block == "None"
        else [line.removeprefix("- ") for line in block.splitlines()]
    )


def _printed_line(report: str, prefix: str) -> str:
    return next(line for line in report.splitlines() if line.startswith(prefix))


def _audit_receipt(epic: vint_support.FixtureEpic) -> dict[str, Any]:
    path = epic.worktree / AUDIT_RECEIPT_REL
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def _set_hld_design_model(
    worktree: Path, design_model: str, *, include_lcds: bool = False
) -> None:
    hld_file = worktree / HLD_PATH
    text = hld_file.read_text(encoding="utf-8")
    if "- **Design model**:" in text:
        lines = [
            f"- **Design model**: {design_model}"
            if line.startswith("- **Design model**:")
            else line
            for line in text.splitlines()
        ]
        updated = "\n".join(lines) + "\n"
    else:
        updated = f"{text.rstrip()}\n\n- **Design model**: {design_model}\n"
    if include_lcds and "## Least-Confident Decisions" not in updated:
        updated += (
            "\n## Least-Confident Decisions\n\n"
            "### LCD-1: Single-record review state\n\n"
            "- **Assumption**: One review log suffices.\n"
            "- **If wrong**: Fallback catches legacy records.\n"
        )
    if updated != text:
        vint_support.commit(
            worktree, "[DEMO] Set design model in HLD", {HLD_PATH: updated}
        )


def _render_review_round(
    *,
    number: int = 1,
    sha: str,
    status: str = "completed",
    cli: str = "codex",
    model: str = "gpt-5-5",
    family: str | None = "openai",
    position: str | None = "approve",
    strongest_objection: str | None = "none",
    post_sweep_sha: str | None = None,
    top_risks: Sequence[str] = (),
    findings: Sequence[tuple[str, str, str, str]] = (),
    raw_output: str | None = None,
) -> str:
    lines = [
        f"## Round {number}",
        "",
        f"- **Status**: {status}",
        f"- **CLI**: {cli}",
        f"- **Model**: {model}",
    ]
    if family is not None:
        lines.append(f"- **Family**: {family}")
    lines.append(f"- **SHA**: {sha}")
    if post_sweep_sha is not None:
        lines.append(f"- **Post-Sweep-SHA**: {post_sweep_sha}")
    if position is not None:
        lines.append(f"- **Position**: {position}")
    if strongest_objection is not None:
        lines.append(f"- **Strongest-Objection**: {strongest_objection}")
    lines.append("- **Verdict**: PASS")
    if top_risks:
        lines += ["", "### Red-Team Top-3 Risks", ""]
        lines += [f"{idx}. {risk}" for idx, risk in enumerate(top_risks, start=1)]
    if findings:
        lines += [
            "",
            "| # | Severity | Location | Finding | Decision |",
            "|---|----------|----------|---------|----------|",
        ]
        lines += [
            f"| {idx} | {sev} | `{loc}` | {desc} | {decision} |"
            for idx, (sev, loc, desc, decision) in enumerate(findings, start=1)
        ]
    if raw_output is not None:
        lines += ["", "Raw output:", raw_output]
    return "\n".join(lines) + "\n"


def test_mrtr_hp_05_audit_derives_review_concerns_and_same_family_from_review_results(
    tmp_path: Path,
) -> None:
    """[MRTR-HP-05] [Tier C - Integration] audit_epic.py derives review-concerns and same-family-review directly from review_results.md without critic_review.json."""
    epic = pcb_support.audit_epic(
        tmp_path,
        main_charter=None,
        files={"src/service.py": "def serve() -> int:\n    return 200\n"},
    )
    _set_hld_design_model(epic.worktree, "gemini-4-carbon-high")
    assert not (epic.worktree / f"{EPIC_PATH}/critic_review.json").exists()

    head_sha = vint_support.git(epic.worktree, "rev-parse", "HEAD")
    review_md = _render_review_round(
        number=1,
        sha=head_sha,
        cli="agy",
        model="gemini-4-carbon-high",
        family="google (same-family fallback)",
        position="concerns",
        strongest_objection="Shared cache eviction is coarse-grained.",
        top_risks=("Coarse cache lock may stall readers.",),
    )
    vint_support.commit(
        epic.worktree, "[DEMO] Record Round 1 review", {REVIEW_RESULTS_PATH: review_md}
    )

    done = _audit(epic)

    assert done.returncode == 0, done.stdout + done.stderr
    items = _section_items(done.stdout, "Red-Team Review")
    assert any("position=concerns" in item for item in items), items
    assert any(
        item == "strongest objection: Shared cache eviction is coarse-grained."
        for item in items
    ), items
    assert _printed_line(done.stdout, "HUMAN_READ_REQUIRED:") == (
        "HUMAN_READ_REQUIRED: yes reasons=review-concerns,same-family-review"
    )
    receipt = _audit_receipt(epic)
    assert receipt["reasons"] == ["review-concerns", "same-family-review"]
    assert receipt["human_read"] is True


def test_mrtr_ec_05_doc_only_not_due_stale_and_post_sweep_sha_handling(
    tmp_path: Path,
) -> None:
    """[MRTR-EC-05] [Tier C - Integration] Doc-only changes, --critic-not-due/--review-not-due, and minor-sweep Post-Sweep-SHA emit no review-missing while stale review_results.md emits review-missing."""
    # (a) Non-behaviour doc only
    doc_epic = pcb_support.audit_epic(
        _subdir(tmp_path, "branch_a"),
        main_charter=pcb_support.OSS_CHARTER_TEXT,
        files={"docs/notes.md": "# Notes\nUpdated prose only.\n"},
    )
    doc_done = _audit(doc_epic)
    assert doc_done.returncode == 0, doc_done.stdout + doc_done.stderr
    doc_items = _section_items(doc_done.stdout, "Red-Team Review")
    assert len(doc_items) == 1
    assert doc_items[0].startswith("not required — no production change")
    assert (
        _printed_line(doc_done.stdout, "HUMAN_READ_REQUIRED:")
        == "HUMAN_READ_REQUIRED: no reasons=none"
    )

    # (b) --critic-not-due and --review-not-due on production change
    not_due_epic = pcb_support.audit_epic(
        _subdir(tmp_path, "branch_b"),
        main_charter=None,
        files={"src/app.py": "VALUE = 1\n"},
    )
    for flag in ("--critic-not-due", "--review-not-due"):
        nd_done = _audit(not_due_epic, flag)
        assert nd_done.returncode == 0, (flag, nd_done.stdout, nd_done.stderr)
        assert _section_items(nd_done.stdout, "Red-Team Review") == [
            "not due (pre-review)"
        ]
        assert (
            _printed_line(nd_done.stdout, "HUMAN_READ_REQUIRED:")
            == "HUMAN_READ_REQUIRED: no reasons=none"
        )

    # (c) Stale review_results.md after unreviewed code commit
    stale_epic = pcb_support.audit_epic(
        _subdir(tmp_path, "branch_c"),
        main_charter=None,
        files={"src/app.py": "VALUE = 1\n"},
    )
    _set_hld_design_model(stale_epic.worktree, "gemini-4-carbon-high")
    reviewed_sha = vint_support.git(stale_epic.worktree, "rev-parse", "HEAD")
    vint_support.commit(
        stale_epic.worktree,
        "[DEMO] Record reviewed round",
        {
            REVIEW_RESULTS_PATH: _render_review_round(
                sha=reviewed_sha,
                cli="codex",
                model="gpt-5-5",
                family="openai",
                position="approve",
            )
        },
    )
    vint_support.commit(
        stale_epic.worktree, "[DEMO] Unreviewed tweak", {"src/app.py": "VALUE = 2\n"}
    )
    stale_done = _audit(stale_epic)
    assert stale_done.returncode == 0, stale_done.stdout + stale_done.stderr
    stale_items = _section_items(stale_done.stdout, "Red-Team Review")
    assert stale_items == [f"stale — recorded for SHA {reviewed_sha[:12]}"]
    assert (
        _printed_line(stale_done.stdout, "HUMAN_READ_REQUIRED:")
        == "HUMAN_READ_REQUIRED: yes reasons=review-missing"
    )

    # (d) AUTO_PASS_FINAL_MINOR_SWEEP with Post-Sweep-SHA
    sweep_epic = pcb_support.audit_epic(
        _subdir(tmp_path, "branch_d"),
        main_charter=None,
        files={"src/app.py": "VALUE = 1\n"},
    )
    _set_hld_design_model(sweep_epic.worktree, "gemini-4-carbon-high")
    round1_sha = vint_support.git(sweep_epic.worktree, "rev-parse", "HEAD")
    vint_support.commit(
        sweep_epic.worktree,
        "[DEMO] Minor sweep fix",
        {"src/app.py": "VALUE = 1  # clarified\n"},
    )
    post_sweep_sha = vint_support.git(sweep_epic.worktree, "rev-parse", "HEAD")
    sweep_md = _render_review_round(
        sha=round1_sha,
        post_sweep_sha=post_sweep_sha,
        cli="codex",
        model="gpt-5-5",
        family="openai",
        position="approve",
        findings=(
            (
                "Minor",
                "src/app.py:1",
                "Add clarifying comment",
                f"fixed in {post_sweep_sha[:7]}",
            ),
        ),
    )
    vint_support.commit(
        sweep_epic.worktree,
        "[DEMO] Record Post-Sweep-SHA",
        {REVIEW_RESULTS_PATH: sweep_md},
    )
    sweep_done = _audit(sweep_epic)
    assert sweep_done.returncode == 0, sweep_done.stdout + sweep_done.stderr
    sweep_items = _section_items(sweep_done.stdout, "Red-Team Review")
    assert len(sweep_items) == 1
    assert sweep_items[0].endswith("(current)"), sweep_items
    assert (
        _printed_line(sweep_done.stdout, "HUMAN_READ_REQUIRED:")
        == "HUMAN_READ_REQUIRED: no reasons=none"
    )


def test_mrtr_st_03_historical_archived_epic_fallback_and_gate5_block(
    tmp_path: Path,
) -> None:
    """[MRTR-ST-03] [Tier C - Integration] Historical archived epics with legacy critic_review.json and pre-Position review_results.md evaluate and render cleanly via read-only fallback."""
    epic = pcb_support.audit_epic(
        tmp_path,
        main_charter=None,
        files={"src/legacy.py": "def run() -> bool:\n    return True\n"},
    )
    _set_hld_design_model(epic.worktree, "claude-opus-5-5", include_lcds=True)
    head_sha = vint_support.git(epic.worktree, "rev-parse", "HEAD")

    pre_position_md = _render_review_round(
        number=1,
        sha=head_sha,
        cli="codex",
        model="gpt-5-5",
        family=None,
        position=None,
        strongest_objection=None,
    )
    vint_support.commit(
        epic.worktree,
        "[DEMO] Pre-Position review log",
        {REVIEW_RESULTS_PATH: pre_position_md},
    )
    ds.commit_critic_record(
        epic.worktree,
        position="concerns",
        provider="codex",
        family="openai",
        strongest_objection="Legacy lock order risk.",
    )

    done = _audit(epic)

    assert done.returncode == 0, done.stdout + done.stderr
    assert (
        _printed_line(done.stdout, "HUMAN_READ_REQUIRED:")
        == "HUMAN_READ_REQUIRED: yes reasons=critic-concerns"
    )

    critic_mod = vint_support.load_script_module("critic_review")
    block = critic_mod.render_gate5_block(epic.worktree, EPIC, "main")
    rendered = "\n".join(block)
    assert "**Red-Team Review**" in block
    assert "position=concerns" in rendered
    assert "Strongest objection: Legacy lock order risk." in rendered
    assert "**Least-Confident Decisions**" in block


@pytest.mark.parametrize(
    ("case_name", "bad_charter"),
    [
        ("invalid-json", "{not valid json"),
        ("unknown-key", '{"tier": "oss", "unexpected_key": true}'),
    ],
)
def test_mrtr_fr_02_corrupt_charter_fails_closed_to_review_missing(
    tmp_path: Path, case_name: str, bad_charter: str
) -> None:
    """[MRTR-FR-02] [Tier C - Integration] Corrupt charter.json fails closed to review-missing in audit_red_team_review without silently using default charter globs."""
    epic = pcb_support.audit_epic(
        _subdir(tmp_path, case_name),
        main_charter=pcb_support.OSS_CHARTER_TEXT,
        files={"docs/guide.md": "# Guide\nUpdated docs.\n"},
    )
    vint_support.commit(
        epic.worktree,
        "[DEMO] Corrupt charter",
        {pcb_support.CHARTER_PATH: bad_charter},
    )

    audit_mod = vint_support.load_script_module("audit_epic")
    items, codes = audit_mod.audit_red_team_review(
        epic.worktree, epic.epic_dir, epic.base
    )
    compat_items, compat_code = audit_mod.audit_critic(
        epic.worktree, epic.epic_dir, epic.base
    )

    assert codes == ["review-missing"]
    assert compat_code == "review-missing"
    assert items == compat_items
    assert len(items) == 1
    assert items[0].startswith(
        "missing — the review state could not be read: charter: "
    )


class TestMrtrAuditAndFallbackIntegration:
    """Additional branch coverage for evaluate_review_record, excluded_review_families, and render_gate5_block."""

    def test_consolidated_gate5_block_renders_code_and_principal_reviews_with_top_risks(
        self, tmp_path: Path
    ) -> None:
        """Consolidated review_results.md and principal_review.md render under **Red-Team Review** with Top-3 risks and reason sentences."""
        epic = pcb_support.audit_epic(
            tmp_path,
            main_charter=None,
            files={"src/service.py": "def run() -> int:\n    return 1\n"},
        )
        _set_hld_design_model(epic.worktree, "gemini-4-carbon-high", include_lcds=True)
        head_sha = vint_support.git(epic.worktree, "rev-parse", "HEAD")

        review_md = _render_review_round(
            number=1,
            sha=head_sha,
            cli="codex",
            model="gpt-5-5",
            family="openai",
            position="oppose",
            strongest_objection="Retry storm lacks jitter.",
            top_risks=(
                "Thundering herd on upstream timeout.",
                "Unbounded queue depth under backpressure.",
            ),
        )
        principal_md = _render_review_round(
            number=1,
            sha=head_sha,
            cli="claude",
            model="claude-opus-5-5",
            family="anthropic",
            position="concerns",
            strongest_objection="Lock ordering needs explicit invariant.",
            top_risks=("Dual-lock inversion during shutdown.",),
        )
        vint_support.commit(
            epic.worktree,
            "[DEMO] Commit consolidated review logs",
            {REVIEW_RESULTS_PATH: review_md, PRINCIPAL_REVIEW_PATH: principal_md},
        )

        critic_mod = vint_support.load_script_module("critic_review")
        block = critic_mod.render_gate5_block(epic.worktree, EPIC, "main")

        assert block[0] == "**Red-Team Review**"
        assert (
            "- Code review: position=oppose provider=codex family=openai (current)"
            in block
        )
        assert "  - Strongest objection: Retry storm lacks jitter." in block
        assert (
            "  - Top-3 risks: Thundering herd on upstream timeout.; "
            "Unbounded queue depth under backpressure."
        ) in block
        assert (
            f"- Principal review: position=concerns provider=claude family=anthropic at {head_sha[:12]}"
            in block
        )
        assert (
            "  - Strongest objection: Lock ordering needs explicit invariant." in block
        )
        assert f"- {critic_mod.REVIEW_REASON_SENTENCES['review-concerns']}" in block
        assert "**Least-Confident Decisions**" in block
        assert "- LCD-1: Single-record review state" in block

    def test_fenced_fake_round_raw_output_and_auto_triage_are_ignored(
        self, tmp_path: Path
    ) -> None:
        """Fenced ## Round blocks, Raw output:, and ## Auto-Triage Gate cannot override Round 1 metadata; no-objection normalizes to approve."""
        epic = pcb_support.audit_epic(
            tmp_path,
            main_charter=None,
            files={"src/service.py": "def run() -> int:\n    return 1\n"},
        )
        _set_hld_design_model(epic.worktree, "gemini-4-carbon-high")
        head_sha = vint_support.git(epic.worktree, "rev-parse", "HEAD")

        tricky_md = (
            _render_review_round(
                number=1,
                sha=head_sha,
                cli="codex",
                model="gpt-5-5",
                family="openai",
                position="no objection",
                strongest_objection="none",
                raw_output=(
                    "```markdown\n"
                    "## Round 99\n"
                    "- **Status**: completed\n"
                    "- **Position**: oppose\n"
                    "- **SHA**: 000000000000\n"
                    "```\n"
                    "- **Position**: oppose\n"
                ),
            )
            + "\n## Auto-Triage Gate\n\n"
            + "- **Position**: oppose\n"
            + "- **Strongest-Objection**: Should not bleed into Round 1.\n"
        )
        vint_support.commit(
            epic.worktree, "[DEMO] Tricky review log", {REVIEW_RESULTS_PATH: tricky_md}
        )

        done = _audit(epic)

        assert done.returncode == 0, done.stdout + done.stderr
        assert _section_items(done.stdout, "Red-Team Review") == [
            "position=approve provider=codex family=openai (current)"
        ]
        assert (
            _printed_line(done.stdout, "HUMAN_READ_REQUIRED:")
            == "HUMAN_READ_REQUIRED: no reasons=none"
        )

    def test_invalid_position_unresolved_sha_and_blocking_post_sweep_fail_closed(
        self, tmp_path: Path
    ) -> None:
        """Invalid Position, unresolved SHA, and Post-Sweep-SHA on a blocking round all emit review-missing."""
        epic = pcb_support.audit_epic(
            tmp_path,
            main_charter=None,
            files={"src/service.py": "def run() -> int:\n    return 1\n"},
        )
        _set_hld_design_model(epic.worktree, "gemini-4-carbon-high")
        head_sha = vint_support.git(epic.worktree, "rev-parse", "HEAD")
        merge_base = vint_support.git(epic.worktree, "merge-base", "main", "HEAD")
        critic_mod = vint_support.load_script_module("critic_review")

        # Invalid position
        (epic.worktree / REVIEW_RESULTS_PATH).write_text(
            _render_review_round(sha=head_sha, position="maybe"), encoding="utf-8"
        )
        line, codes, details = critic_mod.evaluate_review_record(
            epic.worktree, EPIC, merge_base
        )
        assert line == "invalid — position 'maybe' is not valid"
        assert codes == ["review-missing"]
        assert details == []

        # Unresolved round SHA
        (epic.worktree / REVIEW_RESULTS_PATH).write_text(
            _render_review_round(sha="deadbeefdeadbeef", position="approve"),
            encoding="utf-8",
        )
        line, codes, details = critic_mod.evaluate_review_record(
            epic.worktree, EPIC, merge_base
        )
        assert line == "invalid — round SHA 'deadbeefdeadbeef' not found"
        assert codes == ["review-missing"]

        # Blocking finding present -> Post-Sweep-SHA MUST NOT mark round current
        vint_support.commit(
            epic.worktree,
            "[DEMO] Fix after blocking round",
            {"src/service.py": "X = 2\n"},
        )
        after_sha = vint_support.git(epic.worktree, "rev-parse", "HEAD")
        (epic.worktree / REVIEW_RESULTS_PATH).write_text(
            _render_review_round(
                sha=head_sha,
                post_sweep_sha=after_sha,
                position="approve",
                findings=(
                    (
                        "Important",
                        "src/service.py:1",
                        "Missing guard",
                        f"fixed in {after_sha[:7]}",
                    ),
                ),
            ),
            encoding="utf-8",
        )
        line, codes, _ = critic_mod.evaluate_review_record(
            epic.worktree, EPIC, merge_base
        )
        assert line == f"stale — recorded for SHA {head_sha[:12]}"
        assert codes == ["review-missing"]

    def test_excluded_review_families_model_derived_family_and_git_head_fallback(
        self, tmp_path: Path
    ) -> None:
        """excluded_review_families includes programmer when a third family exists, derives family from Model, and reads HEAD when working-tree log is absent."""
        epic = pcb_support.audit_epic(
            tmp_path,
            main_charter=None,
            files={"src/service.py": "def run() -> int:\n    return 1\n"},
        )
        _set_hld_design_model(epic.worktree, "claude-opus-5-5")
        vint_support.commit(
            epic.worktree,
            "[DEMO] Configure project personas",
            {
                ".agents/config/personas.json": json.dumps(
                    {
                        "overrides": {"programmer": {"model": "codex-gpt"}},
                        "review": {"provider_priority": ["claude", "codex", "agy"]},
                    },
                    indent=2,
                )
                + "\n"
            },
        )
        project_cfg = epic.worktree / ".agents" / "config" / "personas.json"

        critic_mod = vint_support.load_script_module("critic_review")
        hld_text = (epic.worktree / HLD_PATH).read_text(encoding="utf-8")
        assert critic_mod.excluded_review_families(
            epic.worktree, hld_text, include_programmer=True
        ) == ["anthropic", "openai"]
        assert critic_mod.excluded_review_families(
            epic.worktree, hld_text, include_programmer=False
        ) == ["anthropic"]

        head_sha = vint_support.git(epic.worktree, "rev-parse", "HEAD")
        # Omit Family so it is derived from Model ("gpt-5-5" -> "openai", which is excluded programmer family)
        review_md = _render_review_round(
            sha=head_sha,
            cli="codex",
            model="gpt-5-5",
            family=None,
            position="approve",
        )
        vint_support.commit(
            epic.worktree, "[DEMO] Commit review log", {REVIEW_RESULTS_PATH: review_md}
        )
        # Remove working-tree copy to exercise git show HEAD:... fallback
        (epic.worktree / REVIEW_RESULTS_PATH).unlink()

        merge_base = vint_support.git(epic.worktree, "merge-base", "main", "HEAD")
        line, codes, _ = critic_mod.evaluate_review_record(
            epic.worktree, EPIC, merge_base
        )
        assert line == "position=approve provider=codex family=openai (current)"
        assert codes == ["same-family-review"]

        # When provider_priority has no 3rd family outside {anthropic, openai}, programmer family is NOT excluded
        project_cfg.write_text(
            json.dumps(
                {
                    "overrides": {"programmer": {"model": "codex-gpt"}},
                    "review": {"provider_priority": ["claude", "codex"]},
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        assert critic_mod.excluded_review_families(
            epic.worktree, hld_text, include_programmer=True
        ) == ["anthropic"]
        line2, codes2, _ = critic_mod.evaluate_review_record(
            epic.worktree, EPIC, merge_base
        )
        assert line2 == "position=approve provider=codex family=openai (current)"
        assert codes2 == []

    def test_pre_position_without_critic_json_and_incomplete_round_missing_branches(
        self, tmp_path: Path
    ) -> None:
        """Pre-Position completed review_results.md delegates to evaluate_code_record (critic-missing) while incomplete round without critic_review.json emits review-missing."""
        epic = pcb_support.audit_epic(
            tmp_path,
            main_charter=None,
            files={"src/service.py": "def run() -> int:\n    return 1\n"},
        )
        head_sha = vint_support.git(epic.worktree, "rev-parse", "HEAD")
        merge_base = vint_support.git(epic.worktree, "merge-base", "main", "HEAD")
        critic_mod = vint_support.load_script_module("critic_review")

        # Incomplete round with no critic_review.json -> review-missing
        (epic.worktree / REVIEW_RESULTS_PATH).write_text(
            _render_review_round(sha=head_sha, status="failed", position="approve"),
            encoding="utf-8",
        )
        line, codes, details = critic_mod.evaluate_review_record(
            epic.worktree, EPIC, merge_base
        )
        assert line == "missing — required: 1 production paths changed"
        assert codes == ["review-missing"]
        assert details == []

        # Pre-Position completed round without critic_review.json -> legacy fallback -> critic-missing
        (epic.worktree / REVIEW_RESULTS_PATH).write_text(
            _render_review_round(
                sha=head_sha,
                status="completed",
                family=None,
                position=None,
                strongest_objection=None,
            ),
            encoding="utf-8",
        )
        line2, codes2, details2 = critic_mod.evaluate_review_record(
            epic.worktree, EPIC, merge_base
        )
        assert line2 == "missing — required: 1 production paths changed"
        assert codes2 == ["critic-missing"]
        assert details2 == []

        # Same-family fallback with approve emits same-family-review sentence in render_gate5_block
        (epic.worktree / REVIEW_RESULTS_PATH).write_text(
            _render_review_round(
                sha=head_sha,
                status="completed",
                cli="claude",
                model="claude-opus-5-5",
                family="anthropic (same-family fallback)",
                position="approve",
                strongest_objection="none",
            ),
            encoding="utf-8",
        )
        block = critic_mod.render_gate5_block(epic.worktree, EPIC, "main")
        assert block[0] == "**Red-Team Review**"
        assert (
            "- Code review: position=approve provider=claude "
            "family=anthropic (same-family fallback) (current)"
        ) in block
        assert f"- {critic_mod.REVIEW_REASON_SENTENCES['same-family-review']}" in block
