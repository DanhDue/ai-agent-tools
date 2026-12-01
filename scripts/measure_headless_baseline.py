#!/usr/bin/env python3
"""Measure the first-call context of a headless Claude session for each candidate flag set.

Each candidate runs once with a fixed prompt on stdin (`--tools` is variadic and would swallow a
positional prompt). The cheapest eligible candidate is the one `headless_flags.claude` should
ship. Flag sets that disable skills (`--disable-slash-commands`, `--bare`) are measured for
reference but never selected.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

PROMPT = "Reply with the single word OK."
TIMEOUT_SECONDS = 120
DEFAULT_MODEL = "claude-sonnet-5-5"
_TOOLS = "Bash,Read,Edit,Write,Glob,Grep,Skill"
_USAGE_KEYS = (
    "input_tokens",
    "cache_read_input_tokens",
    "cache_creation_input_tokens",
)

# (name, flags, eligible): the order is fixed and breaks ties towards the later candidate.
CANDIDATES: tuple[tuple[str, tuple[str, ...], bool], ...] = (
    ("baseline", (), True),
    ("mcp_off", ("--strict-mcp-config",), True),
    ("tools", ("--tools", _TOOLS), True),
    ("mcp_off_tools", ("--strict-mcp-config", "--tools", _TOOLS), True),
    ("no_slash_commands", ("--disable-slash-commands",), False),
    ("bare", ("--bare",), False),
)


def _context_of(stdout: str) -> tuple[int | None, str | None]:
    """Return (first-call context, None) from a JSON result, or (None, reason)."""
    try:
        data = json.loads(stdout)
    except ValueError:
        return None, "unparseable output"
    if not isinstance(data, dict):
        return None, "unparseable output"
    if data.get("is_error"):
        return None, f"is_error: {str(data.get('result', ''))[:200]}"
    usage = data.get("usage")
    if not isinstance(usage, dict):
        return None, "no usage in output"
    total = 0
    for key in _USAGE_KEYS:
        value = usage.get(key, 0)
        if type(value) is not int:
            return None, f"usage.{key} is not an integer"
        total += value
    return total, None


def _measure(
    cli: str, model: str, flags: Sequence[str], cwd: str | None
) -> tuple[int | None, str | None]:
    argv = [
        cli,
        "-p",
        "--model",
        model,
        "--permission-mode",
        "plan",
        "--output-format",
        "json",
        *flags,
    ]
    try:
        proc = subprocess.run(
            argv,
            input=PROMPT,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            cwd=cwd,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None, f"timed out after {TIMEOUT_SECONDS}s"
    except OSError as exc:
        return None, f"cannot run {cli}: {exc}"
    if proc.returncode != 0:
        detail = (proc.stderr.strip() or proc.stdout.strip())[:200]
        return None, f"exit {proc.returncode}: {detail}"
    return _context_of(proc.stdout)


def _select(candidates: Sequence[dict[str, Any]]) -> str | None:
    selected: dict[str, Any] | None = None
    for candidate in candidates:
        if not candidate["eligible"]:
            continue
        if (
            selected is None
            or candidate["first_call_context"] <= selected["first_call_context"]
        ):
            selected = candidate
    return None if selected is None else str(selected["name"])


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--cli", default="claude", help="Claude CLI to run")
    parser.add_argument("--cwd", default=None, help="Working directory of each run")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--out", required=True, help="Path of the JSON report")
    args = parser.parse_args(argv)

    candidates: list[dict[str, Any]] = []
    for name, flags, allowed in CANDIDATES:
        context, error = _measure(args.cli, args.model, flags, args.cwd)
        candidates.append(
            {
                "name": name,
                "flags": list(flags),
                "first_call_context": context,
                "eligible": allowed and error is None,
                "error": error,
            }
        )
    selected = _select(candidates)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({"candidates": candidates, "selected": selected}, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"selected: {selected}")
    return 0 if selected is not None else 1


if __name__ == "__main__":
    sys.exit(main())
