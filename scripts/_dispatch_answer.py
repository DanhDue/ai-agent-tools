#!/usr/bin/env python3
"""What a worker answered: the one place that knows agy's refusal text, judges an answer as blank or without JSON, and reads a verdict."""

from __future__ import annotations

import json
import re
from typing import Any

REFUSAL_MARKER = "jetski: no output produced"

AGY_READ_ONLY_RULE = (
    "Headless agy plan-mode rule (HARD PROHIBITION): NEVER invoke shell/command tools "
    "(run_command, bash, git, python3, etc.) under `agy --sandbox --mode plan`; each of "
    "them is refused, and one refused call ends the run with an empty answer. "
    "The tools that work are read_file and grep."
)

# A closing fence counts only at the start of its own line (indentation allowed), so a string value
# may hold three backticks. `(?<=[\r\n])` covers `\n` and `\r\n` line ends.
_FENCED_JSON_RE = re.compile(
    r"```json\s*(.*?)(?<=[\r\n])[ \t]*```", re.DOTALL | re.IGNORECASE
)
_REPORT_TAIL_LINES = 10


def refusal_line(*streams: str) -> str:
    """The first line of `streams` that holds the refusal marker, stripped, else `""`."""
    for stream in streams:
        for line in stream.splitlines():
            if REFUSAL_MARKER in line:
                return line.strip()
    return ""


def _is_json_object(text: str) -> bool:
    try:
        return isinstance(json.loads(text), dict)
    except (ValueError, RecursionError):  # deeply nested text is not a JSON object
        return False


def has_json_object(text: str) -> bool:
    """True when a fenced `json` block, or the whole stripped text, parses to a JSON object."""
    if _is_json_object(text.strip()):
        return True
    return any(
        _is_json_object(block.strip()) for block in _FENCED_JSON_RE.findall(text)
    )


def review_summary(text: str) -> dict[str, Any] | None:
    """The verdict and the finding counts of the last JSON object that names a `verdict`, else None."""
    for block in (text, *reversed(_FENCED_JSON_RE.findall(text))):
        try:
            data = json.loads(block.strip())
        except (ValueError, RecursionError):
            continue
        if not isinstance(data, dict) or not isinstance(data.get("verdict"), str):
            continue
        summary: dict[str, Any] = {"verdict": data["verdict"]}
        for key in ("pass", "done_gate", "head_sha"):
            if isinstance(data.get(key), (str, int)):
                summary[key] = data[key]
        for key in ("blockers", "observations", "failures"):
            if isinstance(data.get(key), list):
                summary[key] = len(data[key])
        return summary
    return None


def _is_blank(out: str) -> bool:
    """A stdout with no line, or only refusal lines, holds no answer."""
    return all(REFUSAL_MARKER in line for line in out.splitlines() if line.strip())


def classify_answer(
    out: str, err: str, *, require_json: bool = False
) -> tuple[str, str | None]:
    """`(status, reason)` of a run that exited 0: `ok`, `no_output` or, when JSON was asked for, `no_summary`."""
    if _is_blank(out):
        return "no_output", (
            "permission_denied" if refusal_line(out, err) else "empty_reply"
        )
    if require_json and not has_json_object(out):
        return "no_summary", "no_json_object"
    return "ok", None


def failure_report(status: str, reason: str, err: str) -> list[str]:
    """`["<status>: <reason>", ...]` and the last ten non-blank lines of `err`, with the refusal line kept for `permission_denied`."""
    tail = [line.rstrip() for line in err.splitlines() if line.strip()]
    tail = tail[-_REPORT_TAIL_LINES:]
    if reason == "permission_denied":
        refusal = refusal_line(err)
        if refusal and refusal not in (line.strip() for line in tail):
            tail.insert(0, refusal)
    return [f"{status}: {reason}", *tail]
