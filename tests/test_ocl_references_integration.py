"""Integration tests for the task-observer references: one close path, staged is not delivered.

Covers: OCL-HP-05, OCL-EC-05, OCL-ST-05, OCL-AR-05, OCL-FR-05.
"""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO_ROOT / "skills" / "task-observer"
REFERENCES = SKILL_DIR / "references"
CHECK_DOCUMENT = (
    REPO_ROOT
    / "skills"
    / "doc_quality_check"
    / "resources"
    / "scripts"
    / "check_document.py"
)

OBSERVATION_LOG = REFERENCES / "observation-log.md"
HOW_TO_LOG = REFERENCES / "how-to-log.md"
WEEKLY_REVIEW = REFERENCES / "weekly-review.md"
SURFACING = REFERENCES / "surfacing-and-acting.md"
SESSION_START = REFERENCES / "session-start.md"
SKILL_AUTHORING = REFERENCES / "skill-authoring.md"
SIX_FILES = (
    OBSERVATION_LOG,
    HOW_TO_LOG,
    WEEKLY_REVIEW,
    SURFACING,
    SESSION_START,
    SKILL_AUTHORING,
)

CLOSE_COMMAND = "d3nexus obs-close --status"
ARCHIVE_SENTENCE = "The entry is in `archive/` when the command returns."
NEVER_STAYS_SENTENCE = "A resolved entry never stays in `observation-log/`."
FALLBACK_SENTENCE = (
    "Without the kit CLI, write the fields and move the file in the same step."
)
REPAIR_SENTENCE = (
    "On every write, first move any already-resolved file that a hand edit left in "
    "`observation-log/` to `archive/`."
)
PREFIX_SENTENCE = (
    "`staged batch skill-updates/<date>` is the mandatory, exact prefix of "
    "`parked_until` for a staged fix."
)
PARKED_EXAMPLE = 'parked_until: "staged batch skill-updates/<date> is installed"'
QUEUE_SENTENCE = "An entry whose `parked_until` starts with that prefix never goes back into the queue."
FORBIDDEN_PHRASES = (
    "stay until the next",
    "stays until tomorrow",
    "grace period",
    "Do NOT archive same-session",
    "[workspace folder]/skill-updates",
)


def _flat(text: str) -> str:
    """Collapse every run of whitespace so a sentence wrapped over lines still matches."""
    return " ".join(text.split())


def _read(path: Path) -> str:
    return _flat(path.read_text(encoding="utf-8"))


def _section(path: Path, heading: str) -> str:
    """Return the flattened body of the `## <heading>` section, ending at the next `## ` heading outside a fence."""
    body: list[str] = []
    in_fence = False
    capturing = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("```"):
            in_fence = not in_fence
        elif not in_fence and line.startswith("## "):
            if capturing:
                break
            capturing = line == f"## {heading}"
            continue
        if capturing:
            body.append(line)
    assert body, f"no section '## {heading}' in {path.name}"
    return _flat("\n".join(body))


def _archival_sections() -> dict[str, str]:
    return {
        "observation-log.md": _section(OBSERVATION_LOG, "Archival"),
        "how-to-log.md": _section(HOW_TO_LOG, "Archival on Write"),
    }


def test_ocl_hp_05_archival_sections_state_that_obs_close_archives_at_once() -> None:
    """[OCL-HP-05] both Archival sections name `d3nexus obs-close --status` and carry three pinned sentences once each."""
    for name, section in _archival_sections().items():
        assert CLOSE_COMMAND in section, f"{name}: command not named"
        for sentence in (ARCHIVE_SENTENCE, NEVER_STAYS_SENTENCE, REPAIR_SENTENCE):
            assert section.count(sentence) == 1, f"{name}: {sentence!r}"


def test_ocl_ec_05_no_grace_period_or_old_staging_path_phrase() -> None:
    """[OCL-EC-05] no task-observer Markdown file keeps a phrase of the grace period or the old staging path."""
    found: list[str] = []
    for path in sorted(SKILL_DIR.rglob("*.md")):
        if path.name.endswith(".vi.md"):
            continue
        text = _read(path)
        found += [
            f"{path.relative_to(SKILL_DIR)}: {phrase!r}"
            for phrase in FORBIDDEN_PHRASES
            if phrase in text
        ]
    assert not found, "forbidden phrases remain:\n" + "\n".join(found)


def test_ocl_st_05_review_references_fix_the_parked_until_prefix_of_a_staged_fix() -> (
    None
):
    """[OCL-ST-05] both review references fix the parked_until prefix and neither writes `status: actioned` for a staged fix."""
    for path in (WEEKLY_REVIEW, SURFACING):
        text = _read(path)
        assert PREFIX_SENTENCE in text, f"{path.name}: prefix sentence missing"
        assert PARKED_EXAMPLE in text, f"{path.name}: parked_until example missing"
        assert "status: actioned" not in text, f"{path.name}: writes status: actioned"
    assert QUEUE_SENTENCE in _read(WEEKLY_REVIEW)


def test_ocl_ar_05_references_name_one_staging_path_and_pass_the_document_check() -> (
    None
):
    """[OCL-AR-05] check_document.py exits 0 with 0 findings on the six files, and the staging path and obs-check are named."""
    result = subprocess.run(
        [sys.executable, str(CHECK_DOCUMENT), *map(str, SIX_FILES)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "0 findings" in result.stdout, result.stdout
    for path in (WEEKLY_REVIEW, SKILL_AUTHORING):
        assert "skill-observations/skill-updates/" in _read(path), path.name
    step = re.search(
        r"^6\. \*\*Targets and staged work\.\*\*.*?(?=^7\. )",
        SESSION_START.read_text(encoding="utf-8"),
        flags=re.DOTALL | re.MULTILINE,
    )
    assert step is not None, "session-start.md: step 6 not found"
    assert "d3nexus obs-check" in _flat(step.group(0))


def test_ocl_fr_05_field_tables_allow_a_resolved_date_for_all_three_resolved_statuses() -> (
    None
):
    """[OCL-FR-05] the resolved row and the resolution comment name all three resolved statuses, and each Archival section keeps one fallback sentence."""
    row = next(
        line
        for line in OBSERVATION_LOG.read_text(encoding="utf-8").splitlines()
        if line.startswith("| `resolved` |")
    )
    for status in ("actioned", "declined", "superseded"):
        assert status in row, f"field table row of resolved omits {status}"
    comment = next(
        line
        for line in HOW_TO_LOG.read_text(encoding="utf-8").splitlines()
        if line.startswith("resolution:")
    )
    assert "actioned/declined/superseded" in comment, comment
    for name, section in _archival_sections().items():
        assert section.count(FALLBACK_SENTENCE) == 1, f"{name}: fallback sentence"
