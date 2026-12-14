"""Tier C integration tests for Task 02: the check_document.py --require-spec-sections flag.

Covers BDD Scenarios:
- DTRP-HP-01: A spec with both sections passes the spec flag
- DTRP-EC-01: A spec without Non-Goals fails the spec flag
- DTRP-EC-02: An announcement with a code span or an empty section fails the spec flag
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECK_DOCUMENT = (
    REPO_ROOT
    / "skills"
    / "doc_quality_check"
    / "resources"
    / "scripts"
    / "check_document.py"
)

NON_GOALS = "## Non-Goals"
ANNOUNCEMENT = "## Shipped Announcement"
MISSING_NON_GOALS = 'missing section "## Non-Goals"'
MISSING_ANNOUNCEMENT = 'missing section "## Shipped Announcement"'
EMPTY_NON_GOALS = 'section "## Non-Goals" is empty'
EMPTY_ANNOUNCEMENT = 'section "## Shipped Announcement" is empty'
CODE_IN_ANNOUNCEMENT = (
    '"## Shipped Announcement" must not contain code spans or fenced blocks'
)

GOOD_NON_GOALS = "- No billing changes\n"
GOOD_ANNOUNCEMENT = "Refunds now arrive the same day.\n"


def _spec(*sections: tuple[str, str]) -> str:
    """Build a spec whose table of contents links every section it holds."""
    titles = [heading.strip().lstrip("#").strip() for heading, _ in sections]
    toc = "".join(
        f"- [{title}](#{title.lower().replace(' ', '-')})\n" for title in titles
    )
    body = "".join(f"\n{heading}\n\n{text}" for heading, text in sections)
    return f"# Refund Speed\n\n## Table of Contents\n\n{toc}{body}"


def _run_check(tmp_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run check_document.py inside tmp_path with HOME and REAL_HOME pointing into it."""
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env = {**os.environ, "HOME": str(home), "REAL_HOME": str(home)}
    return subprocess.run(
        [sys.executable, str(CHECK_DOCUMENT), *args],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _messages(proc: subprocess.CompletedProcess[str], name: str) -> list[str]:
    """Return the finding messages printed for one file, in print order."""
    found = []
    for line in proc.stdout.splitlines():
        where, sep, message = line.strip().removeprefix("FAIL ").partition(" — ")
        if sep and where.split(":")[0] == name:
            found.append(message)
    return found


def test_dtrp_hp_01_a_spec_with_both_sections_passes_the_spec_flag(
    tmp_path: Path,
) -> None:
    """[DTRP-HP-01] [Tier C - Integration] A spec with both sections passes the spec flag."""
    (tmp_path / "spec.md").write_text(
        _spec((NON_GOALS, GOOD_NON_GOALS), (ANNOUNCEMENT, GOOD_ANNOUNCEMENT))
    )

    proc = _run_check(tmp_path, "--require-toc", "--require-spec-sections", "spec.md")

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "missing section" not in proc.stdout
    assert "0 findings" in proc.stdout


@pytest.mark.parametrize(
    "sections",
    [
        pytest.param(
            [
                (NON_GOALS + "  \t", GOOD_NON_GOALS),
                (ANNOUNCEMENT + " ", GOOD_ANNOUNCEMENT),
            ],
            id="trailing-whitespace-on-headings",
        ),
        pytest.param(
            [(NON_GOALS, "### Deferred\n"), (ANNOUNCEMENT, GOOD_ANNOUNCEMENT)],
            id="level-three-heading-belongs-to-the-body",
        ),
        pytest.param(
            [
                (NON_GOALS, "- Skip `billing` entirely\n"),
                (ANNOUNCEMENT, GOOD_ANNOUNCEMENT),
            ],
            id="code-span-allowed-in-non-goals",
        ),
        pytest.param(
            [(ANNOUNCEMENT, GOOD_ANNOUNCEMENT), (NON_GOALS, GOOD_NON_GOALS)],
            id="announcement-before-non-goals",
        ),
        pytest.param(
            [
                (NON_GOALS, "```x``` is inline.\n\n```y``` is inline too.\n"),
                (ANNOUNCEMENT, GOOD_ANNOUNCEMENT),
            ],
            id="inline-triple-backtick-spans-open-no-fence",
        ),
        pytest.param(
            [
                (NON_GOALS, GOOD_NON_GOALS + "\n    ```text\n"),
                (ANNOUNCEMENT, GOOD_ANNOUNCEMENT),
                ("## Notes", "    ```\n"),
            ],
            id="a-fence-marker-indented-four-spaces-opens-no-fence",
        ),
    ],
)
def test_dtrp_hp_01_the_matching_rules_accept_these_specs(
    tmp_path: Path, sections: list[tuple[str, str]]
) -> None:
    """[DTRP-HP-01] [Tier C - Integration] Heading matching and section bodies follow the stated rules."""
    (tmp_path / "spec.md").write_text(_spec(*sections))

    proc = _run_check(tmp_path, "--require-spec-sections", "spec.md")

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _messages(proc, "spec.md") == []


def test_dtrp_hp_01_without_the_flag_the_sections_are_not_checked(
    tmp_path: Path,
) -> None:
    """[DTRP-HP-01] [Tier C - Integration] Without the flag a file lacking both sections passes unchanged."""
    (tmp_path / "plain.md").write_text("# Plain\n\n## Only section\n\nContent.\n")

    proc = _run_check(tmp_path, "plain.md")

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.strip() == "checked 1 documents, 0 findings"


def test_dtrp_ec_01_a_spec_without_non_goals_fails_the_spec_flag(
    tmp_path: Path,
) -> None:
    """[DTRP-EC-01] [Tier C - Integration] A spec without Non-Goals fails the spec flag."""
    (tmp_path / "spec.md").write_text(_spec((ANNOUNCEMENT, GOOD_ANNOUNCEMENT)))

    proc = _run_check(tmp_path, "--require-spec-sections", "spec.md")

    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert any(line.endswith(MISSING_NON_GOALS) for line in proc.stdout.splitlines())
    assert _messages(proc, "spec.md") == [MISSING_NON_GOALS]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(
            _spec((NON_GOALS, GOOD_NON_GOALS)),
            [MISSING_ANNOUNCEMENT],
            id="announcement-missing",
        ),
        pytest.param(
            "# Refund Speed\n\n## Background\n\nWhy.\n",
            [MISSING_NON_GOALS, MISSING_ANNOUNCEMENT],
            id="both-missing-non-goals-first",
        ),
        pytest.param(
            _spec(
                (NON_GOALS + " and Limits", GOOD_NON_GOALS),
                (ANNOUNCEMENT, GOOD_ANNOUNCEMENT),
            ),
            [MISSING_NON_GOALS],
            id="heading-must-equal-the-name",
        ),
        pytest.param(
            _spec(("### Non-Goals", GOOD_NON_GOALS), (ANNOUNCEMENT, GOOD_ANNOUNCEMENT)),
            [MISSING_NON_GOALS],
            id="level-three-heading-does-not-match",
        ),
        pytest.param(
            _spec(
                (ANNOUNCEMENT, GOOD_ANNOUNCEMENT),
                ("## Example", "```md\n## Non-Goals\n- x\n```\n"),
            ),
            [MISSING_NON_GOALS],
            id="heading-inside-a-fenced-block-is-ignored",
        ),
    ],
)
def test_dtrp_ec_01_a_missing_section_produces_only_its_missing_finding(
    tmp_path: Path, text: str, expected: list[str]
) -> None:
    """[DTRP-EC-01] [Tier C - Integration] A missing section yields only its missing-section finding."""
    (tmp_path / "spec.md").write_text(text)

    proc = _run_check(tmp_path, "--require-spec-sections", "spec.md")

    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert _messages(proc, "spec.md") == expected


def test_dtrp_ec_02_an_announcement_with_a_code_span_or_an_empty_section_fails_the_spec_flag(
    tmp_path: Path,
) -> None:
    """[DTRP-EC-02] [Tier C - Integration] A code span in the announcement or an empty section fails the spec flag."""
    (tmp_path / "a.md").write_text(
        _spec(
            (NON_GOALS, GOOD_NON_GOALS), (ANNOUNCEMENT, "Run `d3nexus doctor` first.\n")
        )
    )
    (tmp_path / "b.md").write_text(
        _spec((NON_GOALS, ""), (ANNOUNCEMENT, GOOD_ANNOUNCEMENT))
    )

    proc = _run_check(tmp_path, "--require-spec-sections", "a.md", "b.md")

    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert _messages(proc, "a.md") == [CODE_IN_ANNOUNCEMENT]
    assert _messages(proc, "b.md") == [EMPTY_NON_GOALS]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(
            _spec((NON_GOALS, GOOD_NON_GOALS), (ANNOUNCEMENT, "\n  \n")),
            [EMPTY_ANNOUNCEMENT],
            id="announcement-empty",
        ),
        pytest.param(
            _spec((ANNOUNCEMENT, GOOD_ANNOUNCEMENT), (NON_GOALS, "\n\n")),
            [EMPTY_NON_GOALS],
            id="empty-section-at-the-end-of-the-file",
        ),
        pytest.param(
            _spec((NON_GOALS, ""), (ANNOUNCEMENT, "Run `d3nexus doctor` first.\n")),
            [EMPTY_NON_GOALS, CODE_IN_ANNOUNCEMENT],
            id="non-goals-findings-precede-announcement-findings",
        ),
        pytest.param(
            _spec(
                (NON_GOALS, GOOD_NON_GOALS),
                (ANNOUNCEMENT, "```text\nRefunds now arrive.\n```\n"),
            ),
            [CODE_IN_ANNOUNCEMENT],
            id="backtick-fenced-block",
        ),
        pytest.param(
            _spec(
                (NON_GOALS, GOOD_NON_GOALS),
                (ANNOUNCEMENT, "~~~text\nRefunds now arrive.\n~~~\n"),
            ),
            [CODE_IN_ANNOUNCEMENT],
            id="tilde-fenced-block",
        ),
        pytest.param(
            _spec(
                (NON_GOALS, GOOD_NON_GOALS),
                (ANNOUNCEMENT, "Refunds now arrive `today.\n"),
            ),
            [CODE_IN_ANNOUNCEMENT],
            id="lone-backtick",
        ),
        pytest.param(
            _spec(
                (NON_GOALS, GOOD_NON_GOALS),
                (ANNOUNCEMENT, "Refunds arrive today.\n\n### Details\n\nNo `fees`.\n"),
            ),
            [CODE_IN_ANNOUNCEMENT],
            id="code-span-under-a-level-three-heading",
        ),
        pytest.param(
            "# Refund Speed\n\n## Non-Goals\n## Shipped Announcement\n\n"
            "Refunds now arrive the same day.\n",
            [EMPTY_NON_GOALS],
            id="non-goals-followed-directly-by-the-next-heading",
        ),
    ],
)
def test_dtrp_ec_02_each_empty_or_code_condition_produces_its_message(
    tmp_path: Path, text: str, expected: list[str]
) -> None:
    """[DTRP-EC-02] [Tier C - Integration] Each empty-section and code-span condition yields its own message."""
    (tmp_path / "spec.md").write_text(text)

    proc = _run_check(tmp_path, "--require-spec-sections", "spec.md")

    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert _messages(proc, "spec.md") == expected
