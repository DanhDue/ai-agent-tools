#!/usr/bin/env python3
"""Shared Node --test process-group runner delegating to scripts/safe_command_runner.py.

Supports both TypeScript (`--experimental-strip-types`) and pure Vanilla JS
(`.js` / `.mjs` / `.cjs` auto-detected) test suites while sharing the host-wide
8-slot `fcntl.flock` pool and keeping `stdout` byte-clean for LCOV streams.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parents[4]
SCRIPTS_DIR = KIT_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import safe_command_runner  # noqa: E402


def main(argv: Sequence[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    head = raw[: raw.index("--")] if "--" in raw else []
    if "--raw-cmd" in head or "--profile" in head:
        return safe_command_runner.main(raw)
    return safe_command_runner.main(["--profile", "node", *raw])


if __name__ == "__main__":
    sys.exit(main())
