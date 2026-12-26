"""Suites of two checkouts run at once on one machine, so no test may open a port with a fixed number."""

from __future__ import annotations

from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parents[1]

FIXED_PORT = re.compile(
    r"""find_available_port\(\s*[1-9]
    |TasksServer\([^()]*\bport\s*=\s*[1-9]
    |(?:HTTPServer|TCPServer|\.bind)\(\s*\(\s*["'][^"']*["']\s*,\s*[1-9]
    |["']http\.server["'],\s*["'][1-9]""",
    re.VERBOSE,
)


def test_no_test_opens_a_fixed_port() -> None:
    found = [
        f"{path.relative_to(REPO_ROOT)}:{text.count(chr(10), 0, hit.start()) + 1}"
        for folder in ("tests", "skills", "scripts")
        for path in sorted((REPO_ROOT / folder).rglob("test_*.py"))
        for text in [path.read_text(encoding="utf-8")]
        for hit in FIXED_PORT.finditer(text)
    ]
    assert found == [], "let the system choose: open port 0 and read the number back"
