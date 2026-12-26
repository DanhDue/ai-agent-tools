"""Tier C tests of the documentation contract of the critic: size caps, links, commands and tokens of the lifecycle prose."""

from __future__ import annotations

import re

import pytest

import dtrp_support as ds

DEV_IMPLEMENTATION = "skills/dev-implementation/SKILL.md"
CRITIC_REVIEW = "skills/dev-implementation/references/critic-review.md"
GATE4_INTEGRITY = "skills/dev-implementation/references/gate4-semantic-integrity.md"
DESIGN_RISK_SECTIONS = "skills/dev-designer/references/design-risk-sections.md"
FULL_AUTO_ON = "skills/full-auto-on/SKILL.md"
CRITICAL_RULES = "rules/CRITICAL_RULES.md"

ELIGIBILITY_COMMAND = "python3 scripts/dev_config.py review --epic <epic_dir>"
DESIGN_PASS_COMMAND = (
    "run_external_review.py run --kind principal "
    "--epic-dir <epic_dir> --base <base_ref> --auto-quota"
)
REPORT_COMMAND = (
    "run_external_review.py review-report --epic-dir <epic_dir> --base <base_ref>"
)


def _read(relative: str) -> str:
    return (ds.KIT_ROOT / relative).read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    """The text after `heading` up to the next heading of the same or a higher level."""
    level = len(heading) - len(heading.lstrip("#"))
    body = text.split(heading, 1)[1]
    return re.split(rf"^#{{1,{level}}} ", body, maxsplit=1, flags=re.MULTILINE)[0]


def _slug(heading: str) -> str:
    return re.sub(r"[^a-z0-9 -]", "", heading.lower()).replace(" ", "-")


@pytest.mark.parametrize(
    ("relative", "cap"),
    [
        pytest.param("skills/dev-lifecycle/SKILL.md", 2500, id="dev-lifecycle"),
        pytest.param(DEV_IMPLEMENTATION, 4500, id="dev-implementation"),
        pytest.param(FULL_AUTO_ON, 450, id="full-auto-on"),
    ],
)
def test_dtrp_ar_07_a_each_skill_stays_within_its_word_cap(
    relative: str, cap: int
) -> None:
    """[DTRP-AR-07] [Tier C - Integration] No SKILL.md goes past the cap of `tests/test_fam_skill_contracts.py`."""
    words = len(_read(relative).split())

    assert 0 < words <= cap, f"{relative} holds {words} words, cap {cap}"


def test_dtrp_ar_07_b_the_critical_rules_stay_within_caps_and_match_adr_0002() -> None:
    """[DTRP-AR-07] [Tier C - Integration] `rules/CRITICAL_RULES.md` obeys byte/word caps and documents the ADR 0002 2-Round contract."""
    raw = (ds.KIT_ROOT / CRITICAL_RULES).read_bytes()
    text = raw.decode("utf-8")
    rule_6 = _section(text, "## 6. ")

    assert len(raw) <= 8192, f"{CRITICAL_RULES} is {len(raw)} bytes (> 8192)"
    assert len(text.split()) <= 1000
    assert "2-Round Funnel" in rule_6
    assert "(default 2)" in rule_6
    assert "MAX_ROUNDS_BLOCKERS_REMAINING" in rule_6
    assert "REVIEW_OPPOSE_CRITICAL" in rule_6
    assert "APPROVED" not in rule_6


@pytest.mark.parametrize(
    ("skill", "reference"),
    [
        pytest.param("dev-implementation", "critic-review.md", id="critic-review"),
        pytest.param(
            "dev-designer", "design-risk-sections.md", id="design-risk-sections"
        ),
        pytest.param(
            "dev-brainstorming", "spec-risk-sections.md", id="spec-risk-sections"
        ),
        pytest.param("dev-config", "critic-settings.md", id="critic-settings"),
    ],
)
def test_dtrp_ar_07_c_each_new_reference_is_linked_from_the_skill_of_its_skill(
    skill: str, reference: str
) -> None:
    """[DTRP-AR-07] [Tier C - Integration] Each new reference exists and its SKILL.md links it."""
    skill_md = _read(f"skills/{skill}/SKILL.md")
    links = re.findall(
        rf"\]\(references/{re.escape(reference)}(?:#[^)\s]*)?\)", skill_md
    )

    assert links, f"skills/{skill}/SKILL.md has no link to references/{reference}"
    assert (ds.KIT_ROOT / "skills" / skill / "references" / reference).is_file()


@pytest.mark.parametrize(
    ("relative", "token"),
    [
        pytest.param(FULL_AUTO_ON, "REVIEW_OPPOSE_CRITICAL", id="full-auto-on-oppose"),
        pytest.param(
            DEV_IMPLEMENTATION, "review-report", id="dev-implementation-report"
        ),
        pytest.param(
            DEV_IMPLEMENTATION, "critic-report", id="dev-implementation-report-alias"
        ),
        pytest.param(
            DEV_IMPLEMENTATION, "--review-not-due", id="dev-implementation-not-due"
        ),
        pytest.param(
            DEV_IMPLEMENTATION,
            "--critic-not-due",
            id="dev-implementation-not-due-alias",
        ),
        pytest.param(GATE4_INTEGRITY, "review-concerns", id="gate4-concerns"),
        pytest.param(GATE4_INTEGRITY, "same-family-review", id="gate4-same-family"),
        pytest.param(GATE4_INTEGRITY, "review-missing", id="gate4-missing"),
        pytest.param(
            "skills/dev-lifecycle/SKILL.md", "max 2 rounds", id="lifecycle-2rounds"
        ),
        pytest.param(
            "skills/dev-lifecycle/SKILL.md", "review-report", id="lifecycle-report"
        ),
        pytest.param(
            "skills/dev-lifecycle/references/orchestration-roles.md",
            "review-report",
            id="roles-report",
        ),
        pytest.param(
            "skills/dev-lifecycle/references/orchestration-roles.md",
            "review-concerns",
            id="roles-concerns",
        ),
        pytest.param(
            "skills/dev-lifecycle/references/principal-review.md",
            "`DESIGN_RISKS` block",
            id="principal-review-block",
        ),
        pytest.param(
            "skills/dev-lifecycle/references/principal-review.md",
            "`Cross-family review eligible:` line",
            id="principal-review-line",
        ),
        pytest.param(
            "skills/cross-model-review/SKILL.md", "review-concerns", id="cmr-concerns"
        ),
        pytest.param(
            "skills/cross-model-review/SKILL.md",
            "same-family-review",
            id="cmr-same-family",
        ),
    ],
)
def test_dtrp_ar_07_d_each_file_names_its_part_of_the_critic_contract(
    relative: str, token: str
) -> None:
    """[DTRP-AR-07] [Tier C - Integration] Each edited file carries the token of its part of the ADR 0002 Red-Team contract."""
    assert token in _read(relative)


def test_dtrp_ar_07_e_dev_implementation_places_the_critic_commands_in_the_sequence() -> (
    None
):
    """[DTRP-AR-07] [Tier C - Integration] Red-Team review runs inside Cross-Model Review (no post-convergence critic pass); Phase 4.1 prints review-report under the flag line."""
    text = _read(DEV_IMPLEMENTATION)
    pre_review = _section(
        text, "### Phase 4 — End of Epic Verification (Fresh `gate4-verifier` Subagent)"
    )
    transition = _section(
        text,
        "### Automated Transition to Cross-Model Review (Zero Intermediate Confirmation)",
    )
    phase_41 = _section(
        text,
        "### Phase 4.1 — Unified Gate 5 Sign-Off & Stage 4 Finish Choice (🛑 SINGLE FINAL STOP & WAIT)",
    )

    assert "--review-not-due" in pre_review
    assert "--critic-not-due" in pre_review
    assert "references/critic-review.md" in text
    assert "run_external_review.py run --kind critic" not in transition
    assert "no post-convergence critic pass" in transition
    assert transition.index("triage --epic-dir") < transition.index(
        "no post-convergence critic pass"
    )
    assert REPORT_COMMAND in phase_41
    assert phase_41.index("HUMAN_READ_REQUIRED:") < phase_41.index(REPORT_COMMAND)


def test_dtrp_ar_07_f_critic_review_has_a_linked_table_of_contents() -> None:
    """[DTRP-AR-07] [Tier C - Integration] The critic reference lists each of its sections and every anchor resolves."""
    text = _read(CRITIC_REVIEW)
    headings = re.findall(r"^## (.+)$", text, re.MULTILINE)
    contents = _section(text, "## Table of Contents")
    listed = re.findall(r"^- \[([^\]]+)\]\(#([^)]+)\)$", contents, re.MULTILINE)
    slugs = {_slug(heading) for heading in re.findall(r"^#+ (.+)$", text, re.MULTILINE)}
    sections = [heading for heading in headings if heading != "Table of Contents"]

    assert sections, "critic-review.md holds no section"
    assert [title for title, _ in listed] == sections
    assert {anchor for _, anchor in listed} <= slugs
    assert set(re.findall(r"\]\(#([^)]+)\)", text)) <= slugs


@pytest.mark.parametrize(
    "token",
    [
        "ADR 0002",
        "critic_review.json",
        "critic_design.json",
        "critic-eligibility",
        "critic-decision",
        "review-report",
        "critic-report",
        "--review-not-due",
        "--critic-not-due",
        "REVIEW_OPPOSE_CRITICAL",
        "REVIEW_OPPOSE_NON_CRITICAL",
        "REVIEW_CONCERNS_RECORDED",
        "review-concerns",
        "same-family-review",
        "review-missing",
        "never fails Gate 4",
    ],
)
def test_dtrp_ar_07_g_critic_review_states_its_contract(token: str) -> None:
    """[DTRP-AR-07] [Tier C - Integration] The consolidated review reference names the records, commands, codes and legacy fallback rules it owns."""
    assert token in _read(CRITIC_REVIEW)


def test_dtrp_ar_07_h_critic_review_states_the_four_exit_codes_and_the_runner_rule() -> (
    None
):
    """[DTRP-AR-07] [Tier C - Integration] Exit codes 0, 1, 2 and 3 and the single-record plus legacy fallback rules are stated."""
    text = _read(CRITIC_REVIEW)
    exits = _section(text, "## Commands and Exit Codes")
    records = _section(text, "## Single SHA-Bound Record and Historical Fallback")

    for code in ("0", "1", "2", "3"):
        assert re.search(rf"^- `{code}`", exits, re.MULTILINE), f"exit code {code}"
    assert "Post-Sweep-SHA" in records and "critic_review.json" in records


def test_dtrp_ar_07_i_design_risk_sections_holds_both_commands_in_sequence() -> None:
    """[DTRP-AR-07] [Tier C - Integration] Rule 2 names `dev_config.py review`; post-Gate-2 Principal Review Round 1 follows the checkpoint commit."""
    text = _read(DESIGN_RISK_SECTIONS)
    rules = _section(text, "## Gate 2 Quoting Rules")
    pass_section = _section(text, "## Design Pass Under Full Auto Mode")
    steps = re.split(r"^\d+\. ", pass_section, flags=re.MULTILINE)[1:]
    rule_two = re.split(r"^\d+\. ", rules, flags=re.MULTILINE)[2]

    assert ELIGIBILITY_COMMAND in rule_two
    assert "Cross-family review eligible:" in rule_two
    assert len(steps) == 4
    assert "Commit the spec, the HLD, the BDD suite" in steps[0]
    assert DESIGN_PASS_COMMAND in steps[1]
    assert DESIGN_PASS_COMMAND not in steps[0]
    assert pass_section.index("Commit the spec") < pass_section.index(
        DESIGN_PASS_COMMAND
    )


def test_dtrp_ar_07_j_gate4_integrity_ties_the_flag_to_the_receipt_in_one_paragraph() -> (
    None
):
    """[DTRP-AR-07] [Tier C - Integration] One paragraph names `--review-not-due` / `--critic-not-due` and `epic_audit.json` and states both rules."""
    paragraphs = [
        paragraph
        for paragraph in _read(GATE4_INTEGRITY).split("\n\n")
        if "--critic-not-due" in paragraph and "epic_audit.json" in paragraph
    ]

    assert len(paragraphs) == 1
    paragraph = paragraphs[0]
    assert "--review-not-due" in paragraph
    assert "never quotes" in paragraph
    assert "`HUMAN_READ_REQUIRED:`" in paragraph
    assert "record at `HEAD`" in paragraph
    assert "review-concerns" in paragraph and "same-family-review" in paragraph


def test_dtrp_ar_07_k_the_changelog_entry_states_the_behaviour_change() -> None:
    """[DTRP-AR-07] [Tier C - Integration] The 1.45.0 section covers the epic and the change for existing users."""
    unreleased = _section(_read("CHANGELOG.md"), "## 1.45.0")
    entries = [
        entry
        for entry in re.split(r"^- \*\*", unreleased, flags=re.MULTILINE)
        if "design_time_risk_prompts" in entry
    ]

    assert len(entries) == 1
    entry = entries[0]
    for token in (
        "--require-spec-sections",
        "R9",
        "RED row",
        "critic_priority",
        "critic-concerns",
        "critic-missing",
        "DESIGN_CRITIC_OPPOSE",
        "Change kind",
        "fails readiness",
    ):
        assert token in entry, token
