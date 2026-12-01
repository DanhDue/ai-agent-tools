"""Tier C1 integration tests for Task 05: the token tools are documented and the always-loaded files did not grow.

Covers BDD scenarios:
- LTE-HP-13: The governance checklist documents the token tools
- LTE-ST-07: The release notes say what changed and the checklist forbids polling
- LTE-AR-06: Rule and skill size caps hold after the documentation change
"""

from __future__ import annotations

from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECKLIST = (
    REPO_ROOT / "skills" / "dev-lifecycle" / "references" / "governance-checklists.md"
)
RELEASE_NOTES = REPO_ROOT / "RELEASE_NOTES.md"
CRITICAL_RULES = REPO_ROOT / "rules" / "CRITICAL_RULES.md"
LIFECYCLE_SKILL = REPO_ROOT / "skills" / "dev-lifecycle" / "SKILL.md"
IMPLEMENTATION_SKILL = REPO_ROOT / "skills" / "dev-implementation" / "SKILL.md"

SECTION_TITLE = "Token Economy Tools"
DOCUMENTED_TOOLS = (
    "d3nexus token-report",
    "resume_context.py --full",
    "headless_flags",
    "measure_headless_baseline.py",
)
RELEASE_NOTE_TERMS = (
    "lifecycle_token_economy",
    "headless_flags",
    "--full",
    "token-report",
)

CRITICAL_RULES_BYTE_CAP = 8192
CRITICAL_RULES_WORD_CAP = 1000
LIFECYCLE_SKILL_WORD_CAP = 2500
IMPLEMENTATION_SKILL_WORD_CAP = 4500

HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*$")


def _headings(text: str) -> list[tuple[int, int, str]]:
    """Return (line index, level, title) of every heading outside code fences."""
    found: list[tuple[int, int, str]] = []
    in_fence = False
    for index, line in enumerate(text.splitlines()):
        if line.startswith("```"):
            in_fence = not in_fence
        elif not in_fence and (match := HEADING.match(line)):
            found.append((index, len(match.group(1)), match.group(2)))
    return found


def _token_economy_section(text: str) -> tuple[int, str]:
    """Return the level and the body of the single section whose heading names the token tools."""
    headings = _headings(text)
    matching = [item for item in headings if SECTION_TITLE in item[2]]
    assert len(matching) == 1, (
        f"expected one heading containing {SECTION_TITLE!r}, found {len(matching)}"
    )
    start, level, _ = matching[0]
    lines = text.splitlines()
    end = next(
        (
            index
            for index, other_level, _ in headings
            if index > start and other_level <= level
        ),
        len(lines),
    )
    return level, "\n".join(lines[start + 1 : end])


def _last_rule(section: str) -> str:
    """Return the last non-empty, non-separator line of a section, without its list marker."""
    lines = [
        line.strip() for line in section.splitlines() if line.strip() not in ("", "---")
    ]
    assert lines, "the section is empty"
    return re.sub(r"^(?:[-*]\s+)?(?:\*\*)?", "", lines[-1])


class TestLteDocsAndRules_Integration:
    """Tier C1 scenarios of the documentation and acceptance task; the class name is the runner provenance."""

    def test_lte_hp_13_checklist_documents_the_token_tools(self) -> None:
        """[LTE-HP-13] The governance checklist documents the token tools."""
        text = CHECKLIST.read_text(encoding="utf-8")
        level, section = _token_economy_section(text)

        assert level == 2, (
            f"the Token Economy Tools heading is level {level}, expected a '##' section"
        )
        last_level_two = [title for _, lvl, title in _headings(text) if lvl == 2][-1]
        assert SECTION_TITLE in last_level_two, (
            "the section must be the last '##' section of the file"
        )
        missing = [tool for tool in DOCUMENTED_TOOLS if tool not in section]
        assert not missing, f"the section does not name: {missing}"

    def test_lte_st_07_release_notes_and_checklist_forbid_polling(self) -> None:
        """[LTE-ST-07] The release notes say what changed and the checklist forbids polling."""
        notes = RELEASE_NOTES.read_text(encoding="utf-8")
        missing = [term for term in RELEASE_NOTE_TERMS if term not in notes]
        assert not missing, f"RELEASE_NOTES.md does not mention: {missing}"
        assert "runner-first AUTO MODE" in notes, (
            "the notes must say the runner-first AUTO MODE is not in this release"
        )

        _, section = _token_economy_section(CHECKLIST.read_text(encoding="utf-8"))
        assert "Never poll" in section
        rule = _last_rule(section)
        assert rule.startswith("Never poll"), (
            f"the section must end with the polling rule, it ends with: {rule[:60]!r}"
        )
        assert "blocking" in rule and "completion notice" in rule, (
            "the polling rule must name the replacements: one blocking command or the completion notice"
        )

    def test_lte_ar_06_size_caps_hold_after_the_documentation_change(self) -> None:
        """[LTE-AR-06] Rule and skill size caps hold after the documentation change."""
        rules = CRITICAL_RULES.read_text(encoding="utf-8")
        rules_bytes = len(rules.encode("utf-8"))
        assert rules_bytes <= CRITICAL_RULES_BYTE_CAP, (
            f"CRITICAL_RULES.md is {rules_bytes} bytes"
        )
        assert len(rules.split()) <= CRITICAL_RULES_WORD_CAP, (
            f"CRITICAL_RULES.md is {len(rules.split())} words"
        )

        for path, cap in (
            (LIFECYCLE_SKILL, LIFECYCLE_SKILL_WORD_CAP),
            (IMPLEMENTATION_SKILL, IMPLEMENTATION_SKILL_WORD_CAP),
        ):
            words = len(path.read_text(encoding="utf-8").split())
            assert words <= cap, (
                f"{path.relative_to(REPO_ROOT)} is {words} words, cap {cap}"
            )
