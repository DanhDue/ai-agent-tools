"""Tier C documentation-contract tests for the Project Charter and Back-Pressure epic."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import pcb_support as ps

CHARTER_PAGE = "skills/dev-lifecycle/references/project-charter.md"
DESIGN_RISK_SECTIONS = "skills/dev-designer/references/design-risk-sections.md"
TASK_TEMPLATE_EXAMPLES = "skills/dev-designer/references/task-template-examples.md"
ENTRY_POINT_AND_RESUME = (
    "skills/dev-implementation/references/entry-point-and-resume.md"
)
GATE4_INTEGRITY = "skills/dev-implementation/references/gate4-semantic-integrity.md"
ARBITER_PROTOCOL = "skills/full-auto-on/arbiter-and-queue-protocol.md"
CHANGELOG = "CHANGELOG.md"

LINKING_PAGES: tuple[tuple[str, str], ...] = (
    (DESIGN_RISK_SECTIONS, "../../dev-lifecycle/references/project-charter.md"),
    (TASK_TEMPLATE_EXAMPLES, "../../dev-lifecycle/references/project-charter.md"),
    (ENTRY_POINT_AND_RESUME, "../../dev-lifecycle/references/project-charter.md"),
    (GATE4_INTEGRITY, "../../dev-lifecycle/references/project-charter.md"),
    (ARBITER_PROTOCOL, "../dev-lifecycle/references/project-charter.md"),
)

CHARTER_LITERALS: tuple[str, ...] = (
    "tier",
    "load_bearing_paths",
    "behaviour_doc_paths",
    "max_epics_awaiting_finish",
    "BACK_PRESSURE:",
    "--release",
)


def _read(relative: str) -> str:
    return (ps.KIT_ROOT / relative).read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    """Return text after `heading` up to the next heading of the same or higher level."""
    level = len(heading) - len(heading.lstrip("#"))
    body = text.split(heading, 1)[1]
    return re.split(rf"^#{{1,{level}}} ", body, maxsplit=1, flags=re.MULTILINE)[0]


def _charter_links(relative: str) -> list[str]:
    """Return Markdown link targets in `relative` that point to `project-charter.md`."""
    return re.findall(
        r"\]\(([^)\s]*project-charter\.md(?:#[^)\s]*)?)\)", _read(relative)
    )


def test_pcb_ar_07_the_lifecycle_prose_points_every_role_at_the_charter_page() -> None:
    """[PCB-AR-07] [Tier C - Integration] The lifecycle prose points every role at the charter page."""
    charter_path = ps.KIT_ROOT / CHARTER_PAGE
    assert charter_path.is_file(), f"missing {CHARTER_PAGE}"
    charter_text = charter_path.read_text(encoding="utf-8")
    for token in CHARTER_LITERALS:
        assert token in charter_text, f"{CHARTER_PAGE} missing {token!r}"

    for relative, expected_link in LINKING_PAGES:
        links = _charter_links(relative)
        assert links, f"{relative} has no link to {CHARTER_PAGE}"
        assert any(target.split("#", 1)[0] == expected_link for target in links), (
            f"{relative} links {links!r} do not use {expected_link!r}"
        )
        for target in links:
            target_path = (
                (ps.KIT_ROOT / relative).parent / target.split("#", 1)[0]
            ).resolve()
            assert target_path == charter_path.resolve(), (
                f"{relative} link {target!r} resolves to {target_path}, expected {charter_path.resolve()}"
            )

    assert "load-bearing-path" in _read(GATE4_INTEGRITY)
    assert "BACK_PRESSURE" in _read(CHANGELOG)
    assert "BACK_PRESSURE_STOP" in _read(ARBITER_PROTOCOL)


@pytest.mark.parametrize(
    ("relative", "heading", "required_tokens"),
    [
        pytest.param(
            DESIGN_RISK_SECTIONS,
            "## Gate 2 Quoting Rules",
            (
                "d3nexus back-pressure --epic <epic_slug>",
                "BACK_PRESSURE:",
                "status=stop",
                "../../dev-lifecycle/references/project-charter.md",
            ),
            id="design-risk-sections-gate2-rule3",
        ),
        pytest.param(
            TASK_TEMPLATE_EXAMPLES,
            "## 1. LachyFS Kanban Task Frontmatter & Structure",
            (
                'review_tier: "full"',
                "load-bearing",
                "R10",
                "../../dev-lifecycle/references/project-charter.md",
            ),
            id="task-template-examples-review-tier",
        ),
        pytest.param(
            ENTRY_POINT_AND_RESUME,
            "## Entry-Point Detection",
            (
                "d3nexus back-pressure --epic <epic_slug>",
                "resume_context.py --pending-decision",
                "--decision-kind blocker",
                "--release --confirm-text",
                "../../dev-lifecycle/references/project-charter.md",
            ),
            id="entry-point-fresh-stage3-queue-check",
        ),
        pytest.param(
            GATE4_INTEGRITY,
            "## Audit and the Human-Read Flag",
            (
                "load-bearing-path",
                "This epic changed load-bearing paths; read these diffs line by line:",
                "(merge) <path>",
                "../../dev-lifecycle/references/project-charter.md",
            ),
            id="gate4-integrity-load-bearing-code",
        ),
        pytest.param(
            ARBITER_PROTOCOL,
            "## 7. Merged Red-Team Stance and the Gate 2 Stamp",
            (
                "client-production",
                "--by full-auto",
                "../dev-lifecycle/references/project-charter.md",
            ),
            id="arbiter-protocol-section7-stamp-refusal",
        ),
    ],
)
def test_pcb_ar_07_each_reference_page_carries_its_charter_instructions(
    relative: str, heading: str, required_tokens: tuple[str, ...]
) -> None:
    """[PCB-AR-07] [Tier C - Integration] Each edited reference page holds the commands, codes and links for its role."""
    section_text = _section(_read(relative), heading)
    for token in required_tokens:
        assert token in section_text, f"{relative} ({heading}) missing {token!r}"


def test_pcb_ar_07_gate4_reason_code_precedes_critic_codes() -> None:
    """[PCB-AR-07] [Tier C - Integration] `load-bearing-path` is listed before `review-concerns` in the reason-code table."""
    section_text = _section(_read(GATE4_INTEGRITY), "## Audit and the Human-Read Flag")
    lb_idx = section_text.index("| `load-bearing-path` |")
    review_idx = section_text.index("| `review-concerns` |")
    integrity_idx = section_text.index("| `integrity-report-mode` |")
    assert integrity_idx < lb_idx < review_idx


def test_pcb_ar_07_full_auto_protocol_states_back_pressure_stop_recovery() -> None:
    """[PCB-AR-07] [Tier C - Integration] The Full Auto protocol forbids Role 2.1 from releasing stops and states `BACK_PRESSURE_STOP` recovery."""
    text = _read(ARBITER_PROTOCOL)
    assert "BACK_PRESSURE: status=stop" in text
    assert "--release" in text
    assert "BACK_PRESSURE_STOP" in text
    assert "--reset-stage" in text
    assert "implementation" in text
    # Verify recovery order: finish/release -> re-arm -> restart runner.
    stop_pos = text.index("BACK_PRESSURE_STOP")
    recovery_slice = text[stop_pos:]
    finish_or_release = recovery_slice.index("release")
    rearm = recovery_slice.lower().index("re-arm")
    restart = recovery_slice.lower().index("runner")
    assert finish_or_release < rearm < restart


def test_pcb_ar_07_changelog_records_charter_and_back_pressure_entry() -> None:
    """[PCB-AR-07] [Tier C - Integration] The changelog documents back-pressure and the charter features without pinning any heading."""
    changelog = _read(CHANGELOG)
    for token in (
        "BACK_PRESSURE",
        "R10",
        "load-bearing-path",
        "behaviour_doc_paths",
        "client-production",
    ):
        assert token in changelog, f"{CHANGELOG} missing {token!r}"


def test_pcb_ar_07_no_edited_page_breaks_relative_link_targets() -> None:
    """[PCB-AR-07] [Tier C - Integration] Every relative file link to `project-charter.md` resolves to an existing file."""
    target = (ps.KIT_ROOT / CHARTER_PAGE).resolve()
    for relative, expected in LINKING_PAGES:
        resolved = ((ps.KIT_ROOT / relative).parent / expected).resolve()
        assert resolved == target and Path(resolved).is_file()
