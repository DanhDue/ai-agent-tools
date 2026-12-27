"""The texts for specs and plans hold the new rules (epic claim_evidence_rules).

Covers BDD Scenarios:
- CER-HP-11: the texts for specs and plans hold the new rules

The test proves that the sentences ship in the sections that the design names. Whether an agent
follows them is measured elsewhere. A file whose name ends in `.vi.md` is never opened.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parents[1]

GROUNDING = "skills/dev-brainstorming/references/grounding-and-self-review.md"
BRAINSTORMING = "skills/dev-brainstorming/SKILL.md"
PLANS = "skills/writing-plans/SKILL.md"
PLAN_REVIEWER = "skills/writing-plans/plan-document-reviewer-prompt.md"
TASK_TEMPLATES = "skills/dev-designer/references/task-template-examples.md"
CHECKLISTS = "skills/dev-designer/references/design-grounding-checklists.md"
SIX_FILES = (GROUNDING, BRAINSTORMING, PLANS, PLAN_REVIEWER, TASK_TEMPLATES, CHECKLISTS)

GROUNDING_PROBES = "## 2. Empirical, Parser & Runtime Grounding Probes"
GROUNDING_CROSS_REPO = "## 3. Cross-Repo Grounding & Prior-Epic Continuity"
GROUNDING_REVIEW = "## 4. Hardened Spec Self-Review Checklist"
BRAINSTORMING_PROCESS = "## The Process"
BRAINSTORMING_AFTER = "## After the Design"
PLANS_FILES = "## File Structure"
PLANS_TASK = "## Task Structure"
PLAN_REVIEWER_TITLE = "# Plan Document Reviewer Prompt Template"
TASK_TEMPLATES_HLD = "## 5. HLD Document Structure & Diagram Lint Standards"
CHECKLISTS_STEP_1 = "## 1. Step 1 Grounding & Pre-Checkpoint Probes"

# For each rule: the file, the heading of its section and a sentence of the text that stands there.
RULE_TEXTS: tuple[tuple[str, str, str, str], ...] = (
    (
        "R1",
        GROUNDING,
        GROUNDING_PROBES,
        "3. **Composition-Root & Queued-Task Grounding**: Before you present options, open the DI /"
        " composition-root registration that constructs the object in the running application, for"
        " every premise about how it is built or run, and cite the line. A `MUST` in a rule file is"
        " a requirement, not evidence of what the code does. In a checkout that other sessions"
        " share, read code at the committed revision (`git show HEAD:<path>` or a clean worktree),"
        " and ask the same of every subagent. For every defect or lifecycle premise cited from code"
        " or an earlier erratum, also grep queued"
        " `.devtool/features/*.md` and `.devtool/epic/*/task_*.md` (English SSOT only — never"
        " Vietnamese mirrors per `CRITICAL_RULES.md` §11) for that class/symbol name.",
    ),
    (
        "R2 cause",
        GROUNDING,
        GROUNDING_PROBES,
        "**Cause**: Give the cause one of three labels: `reproduced by replay`, `not reproduced` or"
        ' `not replayable`. "Likely" is not one of them. List every deterministic stage after the'
        " suspected one that can change the same field, and replay those stages on the stored"
        " input. Do not place a fix before the cause has a label.",
    ),
    (
        "R2 claims about a test",
        GROUNDING,
        GROUNDING_PROBES,
        '**Claims about a test**: "Test X cannot fail when Y breaks" is also a claim about a run:'
        " break Y and run X, or mark it `[unrun]`.",
    ),
    (
        "R3 extent",
        GROUNDING,
        GROUNDING_PROBES,
        "**Extent**: Count the places from the sink, not only from the pattern: every function that"
        " reaches the transport, including helpers that take the varying part as an argument, and"
        " the screen that calls each one. When the goal is one shared implementation, list every"
        " place that exists before you present options, including the correct copies, the senders"
        " and the scripts that configure them. Search by symbol, configuration key, wire name and"
        " default value.",
    ),
    (
        "R4",
        GROUNDING,
        GROUNDING_CROSS_REPO,
        "When a design reads a field of a stored document in a new place, find the accessor that"
        " other code already uses for that fact, and copy its order of names and its default."
        " Count every name of the field in the stored data, not only the one that the design uses.",
    ),
    (
        "R5 grounding",
        GROUNDING,
        GROUNDING_PROBES,
        "A path that production has never called is unverified until one run with the real"
        ' dependencies; a dry run with stand-ins does not count. A risk of the form "not used in'
        ' production today" names the step that retires it.',
    ),
    (
        "R5 plan reviewer",
        PLAN_REVIEWER,
        PLAN_REVIEWER_TITLE,
        "| First use | A step runs each path that production has never called with its real"
        " dependencies; the plan names what its tests replace with stand-ins |",
    ),
    (
        "R6",
        GROUNDING,
        GROUNDING_PROBES,
        "For a batch or queue mode of a provider, read the price page for the exact model id, list"
        " every billing mode, and compare each with that chain and with any price table in the"
        " repository.",
    ),
    (
        "R7 grounding",
        GROUNDING,
        GROUNDING_PROBES,
        "9. **Provider Settings & Manual Checks**: A decision or a manual check that depends on a"
        " provider setting quotes the provider's documentation. A setting that you cannot find"
        " there is an open risk, not a checkbox. For a check in an app, name the feature flags of"
        " that build. For each case that a person will try, cite the server code that gives the"
        " expected answer for that role, and show with one read-only call that the route is"
        " mounted. A case without both is marked `not reachable yet`.",
    ),
    (
        "R7 task templates",
        TASK_TEMPLATES,
        TASK_TEMPLATES_HLD,
        "(preconditions with the [source of each one]"
        "(../../dev-brainstorming/references/grounding-and-self-review.md"
        "#2-empirical-parser--runtime-grounding-probes), exact launch command, observable pass"
        " signal, cleanup/rollback)",
    ),
    (
        "R8",
        GROUNDING,
        GROUNDING_PROBES,
        "verify and record (a) an active navigation path from the application shell reaching it,"
        " (b) the real data source populating it (not hardcoded placeholder constants), and (c) for"
        " each dialog, toast or other shared part that the feature relies on, the line where the"
        " target page mounts the component that renders it.",
    ),
    (
        "R9",
        BRAINSTORMING,
        BRAINSTORMING_AFTER,
        "4. **Ambiguity check:** Could any requirement be interpreted two different ways? If the"
        " choice changes what the user gets, pays for or has counted, ask. Otherwise pick one and"
        " make it explicit. Mark every default and every `## Non-Goals` line that you chose"
        " yourself, so that Gate 1 shows them.",
    ),
    (
        "R10 brainstorming",
        BRAINSTORMING,
        BRAINSTORMING_PROCESS,
        "When `.agents/contract_map.json` exists, compare the files that the design will change"
        " with its `paths` globs as soon as you know them. Each hit is a contract warning, even"
        " when `check` reports no drift.",
    ),
    (
        "R10 writing plans",
        PLANS,
        PLANS_FILES,
        "When `.agents/contract_map.json` exists, mark each planned file that one of its `paths`"
        " globs matches.",
    ),
    (
        "R11 markers",
        GROUNDING,
        GROUNDING_REVIEW,
        '5. **Markers on Mutable Records**: For each rule of the form "a marker, key or flag'
        ' travels with record X through stage Y", list every statement in Y that creates, splits,'
        " merges, removes or replaces X (`file:line`), and say what happens to the marker at each"
        " one.",
    ),
    (
        "R12 commands",
        GROUNDING,
        GROUNDING_REVIEW,
        "6. **Commands in the Document**: Run every shell block that a person will run, copied from"
        " the file, in the shell of that person and in bash, and compare the output with what the"
        ' document says. In zsh, write `${var}` before a colon, because `"$b:src"` is a'
        " substitution, and loop with `while read`, because an unquoted list is not split. When a"
        " check passes by printing nothing, run it once on an input where it must print.",
    ),
    (
        "R11 R12 count in grounding",
        GROUNDING,
        GROUNDING_REVIEW,
        "Run these checks alongside the six standard self-review items",
    ),
    (
        "R11 R12 count in brainstorming",
        BRAINSTORMING,
        BRAINSTORMING_AFTER,
        "Run the mandatory checks in [Section 4 of",
    ),
    (
        "R11 R12 list in brainstorming",
        BRAINSTORMING,
        BRAINSTORMING_AFTER,
        '`file:line` function-body verification for every `"already"`/`"existing"` code claim,'
        " markers on mutable records, and the commands in the document)",
    ),
    (
        "R12 checklists",
        CHECKLISTS,
        CHECKLISTS_STEP_1,
        "10. **Commands in HLD and Task Files**: Run each command that a person or a worker will"
        " copy from these files, as [Commands in the Document]"
        "(../../dev-brainstorming/references/grounding-and-self-review.md"
        "#4-hardened-spec-self-review-checklist) says.",
    ),
    (
        "R13 grounding",
        GROUNDING,
        GROUNDING_REVIEW,
        "Search by effect as well as by name. `grep -rl <file name> <test roots>` finds the tests"
        " that read a changed file. For a changed size, spacing, colour or default, run the owning"
        " suite once with the new value in a scratch copy, and list every failing assertion with"
        " its new expected value. For a changed shared default, also list the call sites that"
        " override only a part of it.",
    ),
    (
        "R13 writing plans",
        PLANS,
        PLANS_TASK,
        "- Test: `tests/exact/path/to/test.py`, plus every test file that reads a changed file"
        " (`grep -rl <file name> <test roots>`)",
    ),
    (
        "R14 writing plans",
        PLANS,
        PLANS_TASK,
        "A step that runs the whole regression suite names the limits it needs"
        " (`--wall-timeout-secs`, `--max-pgid-rss-mb`), measured once. A task that hardens a test"
        " names three outcomes: the changed test fails when Y is broken (the gap is closed); it"
        " cannot be made to fail (stop and report); the old test already fails (close the gap as"
        " not reproducible).",
    ),
)
# A text that still counts the checks of section 4 is out of date.
COUNTED_CHECKS = ("four mandatory checks", "these four checks")

HEADING = re.compile(r"#{1,6}\s")
FENCE = re.compile(r"`{3,}|~{3,}")


@pytest.fixture(autouse=True)
def _own_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    for name in ("HOME", "REAL_HOME"):
        monkeypatch.setenv(name, str(home))


def _read(relative: str) -> str:
    assert not relative.endswith(".vi.md"), f"{relative} is a Vietnamese mirror"
    return (KIT / relative).read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str | None:
    """The text from `heading` to the next heading of the same or a higher level, on one line.

    A line inside a code fence is never a heading. Runs of white space count as one space.
    """
    level = len(heading) - len(heading.lstrip("#"))
    lines: list[str] = []
    found = False
    fence = ""
    for line in text.splitlines():
        stripped = line.strip()
        marker = FENCE.match(stripped)
        if fence:
            if set(stripped) == {fence[0]} and len(stripped) >= len(fence):
                fence = ""
        elif marker:
            fence = marker[0]
        elif HEADING.match(line):
            if found and len(line) - len(line.lstrip("#")) <= level:
                break
            if not found and stripped == heading:
                found = True
                continue
        if found:
            lines.append(line)
    return " ".join(" ".join(lines).split()) if found else None


def test_cer_hp_11_the_texts_for_specs_and_plans_hold_the_new_rules() -> None:
    """[CER-HP-11] [Tier C - Integration] the texts for specs and plans hold the new rules"""
    missing: list[str] = []
    for rule, relative, heading, sentence in RULE_TEXTS:
        section = _section(_read(relative), heading)
        if section is None:
            missing.append(f"{rule}: no section '{heading}' in {relative}")
        elif " ".join(sentence.split()) not in section:
            missing.append(f"{rule}: not in '{heading}' of {relative}: {sentence[:70]}")
    assert missing == [], (
        "a rule sentence is not in the section that the design names:\n"
        + ("\n".join(missing))
    )

    counted = [
        f"{relative}: {phrase}"
        for relative in SIX_FILES
        for phrase in COUNTED_CHECKS
        if phrase in _read(relative)
    ]
    assert counted == [], "a text still speaks of a number of checks:\n" + "\n".join(
        counted
    )
