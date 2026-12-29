"""Shared CHANGELOG.md lookup helpers resilient to release heading renames (#2586)."""

from __future__ import annotations

from collections.abc import Sequence
import re

_ENTRY_HEADING_RE = re.compile(
    r"^## (?:Unreleased|\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?)(?:\b[^\n]*)?$",
    re.MULTILINE,
)
_ANY_H2_RE = re.compile(r"^## ", re.MULTILINE)


def _iter_entry_sections(changelog_text: str) -> list[tuple[str, str]]:
    """Return (heading, body) pairs for each Unreleased or semver '## ...' section."""
    sections: list[tuple[str, str]] = []
    for match in _ENTRY_HEADING_RE.finditer(changelog_text):
        heading = match.group(0).strip()
        body_start = match.end()
        if body_start < len(changelog_text) and changelog_text[body_start] == "\n":
            body_start += 1
        next_h2 = _ANY_H2_RE.search(changelog_text, body_start)
        raw_body = (
            changelog_text[body_start : next_h2.start()]
            if next_h2 is not None
            else changelog_text[body_start:]
        )
        body = re.sub(r"\n---\s*\Z", "\n", raw_body)
        sections.append((heading, body))
    return sections


def changelog_section_containing(changelog_text: str, marker: str) -> str:
    """Return the '## ...' section body containing marker (Unreleased or semver)."""
    for _heading, body in _iter_entry_sections(changelog_text):
        if marker in body:
            return body
    raise LookupError(f"No CHANGELOG section contains {marker!r}")


def changelog_entry_for_tokens(changelog_text: str, tokens: Sequence[str]) -> str:
    """Return the '## ...' section body containing every token (Unreleased or semver)."""
    if not tokens:
        raise ValueError("tokens must not be empty")
    best_heading: str | None = None
    best_missing: list[str] = list(tokens)
    for heading, body in _iter_entry_sections(changelog_text):
        missing = [token for token in tokens if token not in body]
        if not missing:
            return body
        if len(missing) < len(best_missing):
            best_heading = heading
            best_missing = missing
    if best_heading is not None:
        raise LookupError(
            f"No CHANGELOG section contains all tokens; closest is {best_heading!r} "
            f"missing {best_missing!r}"
        )
    raise LookupError(f"No CHANGELOG section contains any of {list(tokens)!r}")
