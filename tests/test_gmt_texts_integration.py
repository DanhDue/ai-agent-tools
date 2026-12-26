"""The skill texts say what the tools do (epic gate_message_truthfulness).

Covers BDD Scenarios:
- GMT-HP-11: the texts name the new commands and rules
- GMT-AR-07: no text says that a load-bearing epic stops by default

The tests read the English texts under `skills/` and `rules/`. A file whose name ends in `.vi.md` is
left out before it is opened.
"""

from __future__ import annotations

import importlib
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parents[1]

# Each text with the commands and rules that an agent reads there.
EXPECTED_TEXTS: dict[str, tuple[str, ...]] = {
    "skills/dev-designer/SKILL.md": (
        "dev_config.py review --epic <epic_name>",
        "`Excluded families:`",
        "sync_task_status.py check-conflicts <epic_name>",
    ),
    "skills/dev-designer/references/design-risk-sections.md": (
        "dev_config.py review --epic <epic_dir>",
        "`Excluded families:`",
        "the sentence that the command prints below `Warnings:`",
    ),
    "skills/dev-lifecycle/references/principal-review.md": (
        "dev_config.py review --epic <epic_dir>",
        "`Excluded families:`",
        "in place of the `Cross-family review eligible:` line",
    ),
    "skills/dev-brainstorming/SKILL.md": (
        "sync_task_status.py check-conflicts --files <paths>",
    ),
    "skills/cross-model-review/SKILL.md": (
        "`## Post-Merge Review <date>`",
        "level-two heading",
        "level-three heading",
    ),
    "skills/dev-config/SKILL.md": (
        "quota-check --review",
        "exits `0` when at least one provider can run and `2` when none can",
        "review --epic <epic_dir>",
    ),
    "skills/dev-designer/references/verification-rows.md": (
        "new symbol of a compiled language",
        "stub that compiles and returns a wrong value",
        "when its `Expect` also fits a failed build",
        '`red_kind: "load-failure"`',
    ),
    "skills/dev-implementation/references/worker-execution-rules.md": (
        "stub that compiles and returns a wrong value",
        "because of a task that was not amended",
        "run `--revise` when that task is done",
    ),
    "skills/dev-implementation/references/entry-point-and-resume.md": (
        "check-conflicts <epic_dir>",
        "do not stop the work",
        "Run `check-conflicts <epic_dir>` as in row 2 too",
    ),
    "skills/dev-implementation/references/gate4-semantic-integrity.md": (
        "`Negative proof`, `RED by load failure`",
        '`red_kind: "load-failure"`',
    ),
    "skills/dev-implementation/SKILL.md": ("`RED by load failure`",),
}
ROW_GRAMMAR = "skills/dev-designer/references/verification-row-grammar.md"
# The order in which a browser test is recognised.
BROWSER_TEST_ORDER = (
    "`playwright test` command",
    "another test runner",
    "imports",
    "more than half",
)
SKILL_LIMITS: dict[str, tuple[str, int]] = {
    "skills/dev-designer/SKILL.md": ("bytes", 22528),
    "skills/dev-implementation/SKILL.md": ("words", 4470),
}

LOAD_BEARING = re.compile(r"load[-_ ]?bearing", re.IGNORECASE)
STOPS = re.compile(
    r"\bexit(?:s|ed|ing)?(?:\s+with)?(?:[-\s]+code)?\s*`?3\b"
    r"|EXIT_CANDIDATES_EXHAUSTED"
    r"|\bfail(?:s|ed|ing)?[-\s]closed",
    re.IGNORECASE,
)
# A list item, a heading or a table row starts a text of its own.
BLOCK_START = re.compile(r"(?:[-*+]|\d+\.)\s|#|\|")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z`*(\[\"'])")
FENCE = re.compile(r"`{3,}|~{3,}")


@pytest.fixture(autouse=True)
def _own_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    for name in ("HOME", "REAL_HOME"):
        monkeypatch.setenv(name, str(home))


def _read(relative: str) -> str:
    return (KIT / relative).read_text(encoding="utf-8")


def _paragraphs(text: str) -> Iterator[str]:
    """Each paragraph, list item, heading and table row outside code fences, as one line."""
    block: list[str] = []
    fence = ""
    for line in [*text.splitlines(), ""]:
        stripped = line.lstrip(" >").rstrip()
        marker = FENCE.match(stripped)
        if fence:
            if marker and marker[0].startswith(fence) and marker[0] == stripped:
                fence = ""
            continue
        if marker or not stripped or BLOCK_START.match(stripped):
            if block:
                yield " ".join(block)
            block = []
        if marker:
            fence = marker[0]
        elif stripped:
            block.append(stripped)


def _stopping_sentences(text: str) -> list[str]:
    """The sentences that speak about a load-bearing epic together with exit code 3 or "fail closed"."""
    return [
        sentence
        for paragraph in _paragraphs(text)
        for sentence in SENTENCE_END.split(paragraph)
        if LOAD_BEARING.search(sentence) and STOPS.search(sentence)
    ]


def test_gmt_hp_11_the_texts_name_the_new_commands_and_rules() -> None:
    """[GMT-HP-11] [Tier C - Integration] the texts name the new commands and rules"""
    missing = [
        f"{relative}: {expected}"
        for relative, texts in EXPECTED_TEXTS.items()
        for expected in texts
        if expected not in _read(relative)
    ]
    in_order = [
        paragraph
        for paragraph in _paragraphs(_read(ROW_GRAMMAR))
        if re.search(".*".join(map(re.escape, BROWSER_TEST_ORDER)), paragraph)
    ]
    if not in_order:
        missing.append(f"{ROW_GRAMMAR}: {' then '.join(BROWSER_TEST_ORDER)}")

    assert missing == []
    for relative, (unit, limit) in SKILL_LIMITS.items():
        text = _read(relative)
        size = len(text.encode("utf-8")) if unit == "bytes" else len(text.split())
        assert size <= limit, f"{relative} holds {size} {unit}, limit {limit}"


def test_gmt_ar_07_no_text_says_that_a_load_bearing_epic_stops_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[GMT-AR-07] [Tier C - Integration] no text says that a load-bearing epic stops by default"""
    monkeypatch.syspath_prepend(str(KIT / "scripts"))
    dev_config = importlib.import_module("dev_config")
    texts = {
        path.relative_to(KIT).as_posix(): path.read_text(encoding="utf-8")
        for root in ("skills", "rules")
        for path in sorted((KIT / root).rglob("*.md"))
        if not path.name.endswith(".vi.md")
    }
    printed = {
        f"dev_config.py warning ({family}, known family in priority: {known})": warning
        for family in ("anthropic", "unknown")
        for known in (True, False)
        for warning in dev_config._cross_family_review_warnings(
            {"eligible": [], "design_family": family},
            priority_has_known_family=known,
        )
    }

    for source in (texts, printed):
        found = [
            (name, sentence)
            for name, text in source.items()
            for sentence in _stopping_sentences(text)
        ]
        assert found
        # A sentence says both: the fallback with a warning, and the option that stops it.
        offenders = [
            f"{name}: {sentence}"
            for name, sentence in found
            if "--strict-cross-family" not in sentence or "warning" not in sentence
        ]
        assert offenders == []
