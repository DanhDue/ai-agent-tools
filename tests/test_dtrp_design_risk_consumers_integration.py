"""Tier C tests of the consumers of the DESIGN_RISKS block: the Principal Review prompt, the handoff and dev-designer."""

from __future__ import annotations

import re
from pathlib import Path
from string import Template

import pytest

import dtrp_support as ds

PROMPT = "skills/principal-review/references/principal-review-prompt.md"
POINTER = "skills/dev-implementation/references/principal-review-prompt.md"
POINTER_TARGET = "../../principal-review/references/principal-review-prompt.md"
REFERENCE = "skills/dev-designer/references/design-risk-sections.md"
BLOCK_FEATURE = "DESIGN_RISKS: kind=feature design_model=claude-opus-5-5 lcd=3 oracle=n/a unpinned=n/a"
PROMPT_VARIABLES = (
    "sha",
    "base",
    "base_sha",
    "epic_dir",
    "artefacts",
    "readiness_output",
    "round_context",
    "rules",
)


def _read(relative: str) -> str:
    return (ds.KIT_ROOT / relative).read_text(encoding="utf-8")


def test_dtrp_hp_04_a_the_principal_review_prompt_carries_the_block_the_lcd_paragraph_and_p9(
    tmp_path: Path,
) -> None:
    """[DTRP-HP-04] [Tier C - Integration] The Principal Review prompt carries the block, the LCD paragraph and P9."""
    done = ds.readiness(ds.make_design_repo(tmp_path))
    assert done.returncode == 0, done.stdout
    template = _read(PROMPT)
    rendered = Template(template).safe_substitute(readiness_output=done.stdout)
    lines = rendered.splitlines()

    assert BLOCK_FEATURE in lines
    sentence = "Attack the least-confident decisions first"
    paragraph = next(line for line in lines if sentence in line)
    assert paragraph.startswith(f"**{sentence}.**")
    assert rendered.index(sentence) < rendered.index("- **P1 ")
    for token in ("DESIGN_RISKS", "LCD-1", "LCD-3", "## Least-Confident Decisions"):
        assert token in paragraph
    for token in ("Verification row", "`If wrong`", "Stop condition", "rollback"):
        assert token in paragraph
    assert lines[lines.index("## Checklist") - 2] == paragraph

    items = re.findall(r"^- \*\*(P\d+) \(([^)]+)\)\*\*: (.+)$", rendered, re.MULTILINE)
    assert [number for number, _, _ in items][-2:] == ["P8", "P9"]
    _, title, text = items[-1]
    assert title == "Change kind and oracle"
    for token in ("migration", "refactor", "unpinned", "oracle task"):
        assert token in text

    placeholders = "|".join(PROMPT_VARIABLES)
    assert "$" not in re.sub(rf"\$(?:{placeholders})\b", "", template)

    pointer = _read(POINTER)
    assert POINTER_TARGET in pointer
    assert not [line for line in pointer.splitlines() if line.startswith("- **P")]


@pytest.mark.parametrize(
    ("relative", "tokens"),
    [
        pytest.param(
            "skills/principal-review/references/principal-review-rules.md",
            ["`R1`–`R9` in `check_epic_readiness.py`"],
            id="rules-range",
        ),
        pytest.param(
            "skills/dev-lifecycle/references/handoff-template.md",
            ["5. The HLD's `## Least-Confident Decisions` section"],
            id="handoff-read-first",
        ),
        pytest.param(
            "skills/dev-designer/references/task-template-examples.md",
            [
                "- **Change kind**: feature|migration|refactor",
                "- **Design model**: <model id>",
                "## Least-Confident Decisions",
                "## Behaviour Oracle",
                "(design-risk-sections.md)",
            ],
            id="hld-skeleton",
        ),
        pytest.param(
            "skills/dev-designer/SKILL.md",
            [
                "references/design-risk-sections.md",
                "- **Change kind**: feature|migration|refactor",
                "- **Design model**: <model id>",
                "## Least-Confident Decisions",
                "(exactly three entries)",
                "## Behaviour Oracle",
                "runs the critic's design pass",
                "`DESIGN_RISKS`",
                "`CRITIC_ELIGIBLE:`",
                "Gate 2 quoting rules",
            ],
            id="dev-designer",
        ),
        pytest.param(
            REFERENCE,
            [
                "- **Change kind**:",
                "- **Design model**:",
                "### LCD-<n>: <title>",
                "- **Assumption**:",
                "- **If wrong**:",
                "- **Tasks**:",
                "- **Oracle**:",
                "- **Oracle tasks**:",
                "- **Pinned by**:",
                'review_tier: "full"',
                "the token `LCD-<n>`",
                "the label `oracle`",
                'Meta Data line "- **Change kind**:" is missing',
                "Least-Confident Decisions must hold exactly LCD-1, LCD-2, LCD-3",
                "## Gate 2 Quoting Rules",
                "current or not, its `CRITIC_REVIEW:` line, its `candidate_sha`",
                "## Code Spans Stay Code Spans",
                "design fingerprint",
            ],
            id="reference-grammar",
        ),
    ],
)
def test_dtrp_hp_04_b_the_edited_documents_carry_the_design_risk_contract(
    relative: str, tokens: list[str]
) -> None:
    """[DTRP-HP-04] [Tier C - Integration] Each edited document names its part of the design-risk contract."""
    text = _read(relative)

    assert [token for token in tokens if token not in text] == []


def test_dtrp_hp_04_c_dev_designer_links_the_reference_and_the_design_pass_commits_first() -> (
    None
):
    """[DTRP-HP-04] [Tier C - Integration] dev-designer links the reference, whose design pass commits the checkpoint first."""
    skill = _read("skills/dev-designer/SKILL.md")
    link = re.search(r"\]\((references/design-risk-sections\.md)[^)]*\)", skill)
    assert link is not None
    assert (ds.KIT_ROOT / "skills/dev-designer" / link.group(1)).is_file()

    reference = _read(REFERENCE)
    slugs = {
        re.sub(r"[^a-z0-9 -]", "", heading.lower()).replace(" ", "-")
        for heading in re.findall(r"^#+ (.+)$", reference, re.MULTILINE)
    }
    anchors = re.findall(r"design-risk-sections\.md#([\w-]+)", skill)
    assert set(anchors) == {"design-pass-under-full-auto-mode", "gate-2-quoting-rules"}
    assert set(anchors) <= slugs

    section = reference.split("## Design Pass Under Full Auto Mode", 1)[1]
    steps = re.split(r"^\d+\. ", section, flags=re.MULTILINE)[1:]

    assert len(steps) == 4
    commit, _, record, repeat = steps
    assert "Commit the spec, the HLD and the BDD suite" in commit
    assert "staging only `.devtool/epic/<epic_dir>/`" in commit
    assert "critic_design.json" in record
    assert "Kanban Tasks Breakdown" in repeat and "first Gate 2 stamp" in repeat
