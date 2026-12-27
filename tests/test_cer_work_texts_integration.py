"""Integration tests for Task 08: the texts for tests, reports, briefs and phones.

Covers BDD Scenarios:
- CER-HP-12: the texts for tests, reports, briefs and phones hold the new rules

The tests read seven English texts under `skills/`, each named here. No `.vi.md` file is opened.
"""

from __future__ import annotations

from pathlib import Path
import re
from typing import NamedTuple

import pytest

KIT = Path(__file__).resolve().parents[1]

WRITING = "skills/test-driven-development/writing-good-tests.md"
TDD = "skills/test-driven-development/SKILL.md"
SECURITY = "skills/security-audit/SKILL.md"
FLUTTER = "skills/flutter-ui-audit/SKILL.md"
VERIFICATION = "skills/verification-before-completion/SKILL.md"
DISPATCHING = "skills/dispatching-parallel-agents/SKILL.md"
DEBUGGING = "skills/systematic-debugging/SKILL.md"

HEADING = re.compile(r"#{1,6}\s+(?P<title>.*)")
WRAP_LIMIT = 80


class Place(NamedTuple):
    """One rule: the words, the section that holds them and what stands next to them."""

    rule: str
    path: str
    heading: str
    text: str
    after: str = ""
    before: str = ""
    ends: bool = False  # the section ends with the text
    exact: bool = (
        False  # each line of the text is a whole line of the file, indentation included
    )


ADVICE = (
    "**Follow the advice.** When a refusal or an error message tells the user "
    "what to do next, a test performs exactly those steps in every state that "
    "can raise the message, and asserts that the system works afterwards."
)
FLUTTER_ROW = (
    "| **UI-FLUTTER-04** | **Theming & Design Tokens** | Strictly bans hardcoded hex "
    "colors (`Color(0xFF...)`) and ad-hoc inline text styling. Mandates "
    "`Theme.of(context)`, `ThemeTailor`, or centralized `AppColors` / `AppTextStyles`. "
    "Flags an explicit `wght` variation in a style that callers change with "
    "`copyWith(fontWeight: ...)`, because the variation wins. | 🟡 Warning |"
)
PLACES = (
    Place(
        "R27",
        WRITING,
        "Principle 2: Exercise the Real Thing",
        "**Seed what the writer leaves behind.** When a test puts a row into a "
        "queue or a store itself, name the code that writes such a row in the "
        "product and the first state that it gives the row. At least one test "
        "for each acceptance criterion lets the real writer make the row.",
        after="the test passes while integration breaks.",
        before="**Production classes carry production methods only.**",
    ),
    Place(
        "R15",
        WRITING,
        "Principle 2: Exercise the Real Thing",
        "**Show that the witness can see.** A check that something is absent "
        "from a log, a list or a screen needs a positive control: start the "
        "logging with the app's own start-up code, and assert that an ordinary "
        "line of the same journey is present from each path that writes. A "
        "negative assertion on an empty log proves nothing.",
        after='**your human partner\'s question:** "Do we need to be using a mock here?"',
        before=ADVICE,
    ),
    Place(
        "R16",
        WRITING,
        "Principle 2: Exercise the Real Thing",
        ADVICE,
        after="A negative assertion on an empty log proves nothing.",
        ends=True,
    ),
    Place(
        "R15",
        SECURITY,
        "SEC-04: Privacy & PII Leak Prevention (OWASP M6)",
        "List every call that passes a whole object to a log, in the app's own "
        "base classes as well as in library integrations: the generated text "
        "of a data class prints all its fields. Check at each output the "
        "switch that is believed to turn logging off.",
        after="Use `FLAG_SECURE` on sensitive screens.",
        ends=True,
    ),
    Place(
        "R17",
        WRITING,
        "The Mutation Check",
        "Give a loop whose end depends on the code under test an upper limit, "
        "and assert that the end was reached. Run mutants under a time limit, "
        "so that one that never finishes fails instead of hanging.",
        after="run no mutant and say so in your result note.",
        ends=True,
    ),
    Place(
        "R13",
        TDD,
        "Verify GREEN - Watch It Pass",
        "- Other tests still pass, including every test file that reads the changed source",
        after="- Test passes",
        before="- Output pristine (no errors, warnings)",
        exact=True,
    ),
    Place(
        "R13",
        FLUTTER,
        "Inspection Matrix",
        FLUTTER_ROW,
        exact=True,
    ),
    Place(
        "R19",
        TDD,
        "2. Tiered Test Execution Protocol",
        "The safe runner stops a pytest run after 300 s (600 s with `--cov`); "
        "split a longer run by file or set `--wall-timeout-secs`.",
        after="during intermediate steps.",
        before="- **Tier 2",
    ),
    Place(
        "R22",
        DISPATCHING,
        "Agent Prompt Structure",
        "4. **Checked against the tool** - Before the brief goes out, confirm every "
        "command with a side effect with `--help` or its source, and take every count "
        "from a command you ran. The brief states the result of each check, and the "
        "claim as well where the two differ.\n"
        "5. **Aware of work in flight** - A brief for an audit or a survey of the "
        "current state asks for the worktrees and branches that are not merged "
        "into the main branch, and for design documents and recorded decisions "
        "on the topic.",
        after="3. **Specific about output** - What should the agent return?",
        exact=True,
    ),
    Place(
        "R25",
        DEBUGGING,
        "Phase 1: Root Cause Investigation",
        "6. **A Device or Account That a Person Also Uses**\n"
        "   - Take no screenshot while a sign-in, payment or other secret form can "
        "be on the screen. Ask the person what it says, or read the interface "
        "text without the input fields. If a secret was captured, delete the "
        "image, do not repeat the value, and tell the person.\n"
        "   - Before a tool runs there, read what it removes at its end and by "
        "which name. `flutter drive` uninstalls the package that it resolved "
        "before the build; `--keep-app-running` prevents that. Compare the list "
        "of installed packages before and after the run.",
        after="- Fix at source, not at symptom",
        exact=True,
    ),
    Place(
        "R26",
        DEBUGGING,
        "Phase 4: Implementation",
        "   - Does the fix rest on a claim about the platform (a clock, an order of "
        "callbacks, a limit)? Name it, and measure it on the target with the "
        "probe that found the cause, often enough to see a fault that shows in "
        "one case of three. Use the measured numbers in the test.",
        after="- Issue actually resolved?",
        before="- Use the `d3nexus:verification-before-completion` skill before claiming success",
        exact=True,
    ),
)

# The rows of the table "Common Failures" that the rules R18 to R21 write.
EFFECT_ROW = (
    "| Effect on users (outage, loss, delay) | The path that reaches the code: "
    "screen or trigger, callers, switches, and the client guidance of the contract "
    'entry; otherwise write "found in the code, reach not checked" | The defective '
    "line alone |"
)
DIAGNOSTIC_ROW = (
    "| Diagnostic metrics / counts | Recomputed totals and verified file/data "
    "provenance from the current run; label active runs `unconfirmed (in-flight)`; "
    "the same holds for every number in an approval question, with the names "
    "behind it | Stale artifacts, unverified arithmetic, in-flight totals |"
)
COMMON_FAILURES_ROWS = (
    r"| Tests pass | The run's own summary line (`N passed`) with 0 failures, on an "
    r"immutable or clean tree; inspect full log file (not `\| tail`); "
    r"assertion-level baseline parity | Previous run, "
    r'"should pass", matching total count only, or exit 0 of a pipeline, which is '
    r"the status of its last command |",
    "| Bug fixed | Test original symptom (and real model/canary output for ML/LLM): "
    "passes; when the fix aims at some of many cases, three counts: cases with the "
    "problem, cases changed, cases changed without the problem | Code changed, "
    "assumed fixed, synthetic toy score, the target count alone |",
    "| Requirements met | Line-by-line checklist; for each approved rule its exact "
    "wording and the name of the test that fails when it is broken | Tests passing, "
    "or a test of a narrower or wider rule |",
    DIAGNOSTIC_ROW,
    EFFECT_ROW,
)


@pytest.fixture(autouse=True)
def _own_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    for name in ("HOME", "REAL_HOME"):
        monkeypatch.setenv(name, str(home))


def _lines(path: str) -> list[str]:
    return (KIT / path).read_text(encoding="utf-8").splitlines()


def _squash(text: str) -> str:
    return " ".join(text.split())


def _section(path: str, heading: str) -> list[str] | None:
    """The lines under the one heading that ends with `heading`, up to the next heading."""
    lines = _lines(path)
    headings: list[tuple[int, str]] = []
    fence = False
    for number, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            fence = not fence
        found = None if fence else HEADING.fullmatch(line)
        if found:
            headings.append((number, found["title"]))
    starts = [i for i, (_, title) in enumerate(headings) if title.endswith(heading)]
    if len(starts) != 1:
        return None
    start = headings[starts[0]][0]
    end = headings[starts[0] + 1][0] if starts[0] + 1 < len(headings) else len(lines)
    return lines[start + 1 : end]


def _place_problems(place: Place) -> list[str]:
    where = f"{place.rule}: {place.path} under '{place.heading}'"
    section = _section(place.path, place.heading)
    if section is None:
        return [f"{where}: not exactly one heading of that name"]
    wanted = _squash(" ".join((place.after, place.text, place.before)))
    problems = []
    if wanted not in _squash(" ".join(section)):
        problems.append(
            f"{where}: the text does not stand there as written: {place.text}"
        )
    if place.ends and not _squash(" ".join(section)).endswith(_squash(place.text)):
        problems.append(f"{where}: the section does not end with the text")
    problems.extend(
        f"{where}: line missing or indented otherwise: {line}"
        for line in place.text.splitlines()
        if place.exact and line not in section
    )
    return problems


def _wrap_problems() -> list[str]:
    """writing-good-tests.md wraps its lines, so the new paragraphs have to wrap in the same way."""
    problems: list[str] = []
    for heading in ("Principle 2: Exercise the Real Thing", "The Mutation Check"):
        problems.extend(
            f"{WRITING} under '{heading}': {len(line)} characters: {line}"
            for line in _section(WRITING, heading) or []
            if len(line) > WRAP_LIMIT
        )
    return problems


def _table_problems() -> list[str]:
    section = _section(VERIFICATION, "Common Failures")
    if section is None:
        return [f"{VERIFICATION}: not exactly one heading 'Common Failures'"]
    rows = [line for line in section if line.startswith("|")][2:]
    claims = [row.split("|")[1].strip() for row in rows]
    problems = [
        f"{VERIFICATION}: row missing or changed: {row}"
        for row in COMMON_FAILURES_ROWS
        if rows.count(row) != 1
    ]
    problems.extend(
        f"{VERIFICATION}: the claim '{claim}' stands {claims.count(claim)} times"
        for claim in sorted(set(claims))
        if claims.count(claim) != 1
    )
    if {DIAGNOSTIC_ROW, EFFECT_ROW} <= set(rows) and (
        rows.index(DIAGNOSTIC_ROW) + 1 != rows.index(EFFECT_ROW)
    ):
        problems.append(
            f"{VERIFICATION}: the new row does not stand behind 'Diagnostic metrics / counts'"
        )
    return problems


def test_cer_hp_12_the_texts_for_tests_reports_briefs_and_phones_hold_the_new_rules() -> (
    None
):
    """[CER-HP-12] [Tier C - Integration] the texts for tests, reports, briefs and phones hold the new rules"""
    misplaced = [problem for place in PLACES for problem in _place_problems(place)]
    assert misplaced == [], "a rule is missing from its section:\n" + "\n".join(
        misplaced
    )

    assert _wrap_problems() == [], "a new line is wider than the lines around it"
    assert _table_problems() == [], "the table 'Common Failures' is wrong"
