#!/usr/bin/env python3
"""Keep host data out of the files a push would publish (`d3nexus check-exposure`).

The command reads every tracked text file (`git ls-files -z`) and applies three rules.
E1: an address-shaped token that is not on the allowlist. E2: a literal keychain password
in one of four spellings. E3: a count of the files that name a host profile folder, as a
warning only in the default scan; under `--staged` or `--base <ref>`, newly added lines
matching E1, E2, or E3 are reported as `path:line rule` and fail with exit 1. The text
that matched is never printed.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any, NamedTuple

import keychain_secret

DEFAULT_ALLOWLIST = Path(__file__).resolve().with_name("exposure_allowlist.json")
_SNIFF_BYTES = 8000
_MIN_PROFILE_NAME = 5
_VIETNAMESE_SUFFIX = ".vi.md"
_HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

_ADDRESS = re.compile(
    r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})"
)

_SUB = r"(?:unlock-keychain|create-keychain|set-keychain-password)"
_NAME = r"(?:kc_pass|keychain_pass)"
_FLAG_VALUE = r"(?:\"[^\"$<{\n]+\"|'[^'$<{\n]+'|(?!-)[A-Za-z0-9_@#%^&*+=.,:!-]+)"
_SHELL = re.compile(rf"\bsecurity\s+{_SUB}.*\s-[po]\s+{_FLAG_VALUE}\s+\S")
_LIST = re.compile(
    rf"[\"']{_SUB}[\"'][^\]]{{0,300}}?(?P<flag>[\"']-[po][\"'])\s*,\s*(?P<q>[\"'])(?!(?P=q))[^\n]"
)
_ASSIGN = re.compile(
    rf"{_NAME}[ \t]*=(?!=)[ \t]*(?P<q>[\"'])(?!(?P=q))[^$<{{\n]", re.IGNORECASE
)
_LOOKUP = re.compile(
    rf"os\.(?:environ\.get|getenv)\(\s*(?P<k>[\"'])[A-Za-z0-9_]*{_NAME}(?P=k)\s*,\s*(?P<q>[\"'])(?!(?P=q))[^$<{{\n]",
    re.IGNORECASE,
)


class Allowlist(NamedTuple):
    """Address tokens that are public by nature."""

    domains: frozenset[str]
    suffixes: tuple[str, ...]
    exact: frozenset[str]

    def allows(self, token: str, domain: str) -> bool:
        """True when the lower-cased `token` or its lower-cased `domain` is on the list."""
        return (
            token in self.exact
            or domain in self.domains
            or domain.endswith(self.suffixes)
        )


def _string_list(data: dict[str, Any], key: str) -> list[str]:
    """The list of strings under `key`; raise ValueError when it is anything else."""
    value = data.get(key)
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"{key} must be a list of strings")
    return value


def load_allowlist(path: Path) -> Allowlist:
    """Read the allowlist at `path`; raise ValueError with the reason when it is unusable."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        raise ValueError("cannot be read") from None
    except ValueError:
        raise ValueError("is not valid JSON") from None
    if (
        not isinstance(data, dict)
        or type(data.get("version")) is not int
        or data["version"] != 1
    ):
        raise ValueError("must be a JSON object with version 1")
    domains = _string_list(data, "domains")
    suffixes = _string_list(data, "suffixes")
    exact = _string_list(data, "exact")
    if any(not suffix.startswith(".") or len(suffix) < 2 for suffix in suffixes):
        raise ValueError("every suffix must start with a dot and name a domain")
    return Allowlist(frozenset(domains), tuple(suffixes), frozenset(exact))


def tracked_files(root: str) -> list[str] | None:
    """Tracked paths of the repository at `root`, or None when it is no git repository."""
    try:
        out = subprocess.run(
            ["git", "-C", root, "ls-files", "-z"], capture_output=True, check=True
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return [os.fsdecode(name) for name in out.split(b"\0") if name]


def read_text(path: Path) -> str | None:
    """Text of the file at `path`; None for a file that cannot be read and for a binary file."""
    try:
        with path.open("rb") as handle:
            head = handle.read(_SNIFF_BYTES)
            if b"\0" in head:
                return None
            data = head + handle.read()
    except OSError:
        return None
    return data.decode("utf-8", errors="replace")


def scan_text(text: str, allow: Allowlist) -> set[tuple[int, str]]:
    """Line number and rule of each finding of E1 and E2 in `text`."""
    found: set[tuple[int, str]] = set()
    for number, line in enumerate(text.split("\n"), 1):
        if "@" in line:
            for match in _ADDRESS.finditer(line):
                if not allow.allows(match.group(0).lower(), match.group(1).lower()):
                    found.add((number, "E1"))
        if _SHELL.search(line) or _ASSIGN.search(line):
            found.add((number, "E2"))
    for pattern, group in ((_LIST, "flag"), (_LOOKUP, 0)):
        for match in pattern.finditer(text):
            found.add((text.count("\n", 0, match.start(group)) + 1, "E2"))
    return found


def profile_pattern() -> re.Pattern[str] | None:
    """Whole-word pattern of the host profile folder names, or None when the host has none."""
    folder = Path(keychain_secret.real_home()) / "antigravity_homes"
    try:
        names = sorted(entry.name for entry in folder.iterdir() if entry.is_dir())
    except OSError:
        return None
    names = [n for n in names if len(n) >= _MIN_PROFILE_NAME and n != "default"]
    if not names:
        return None
    return re.compile(r"\b(?:" + "|".join(map(re.escape, names)) + r")\b")


def parse_diff_added_lines(diff_text: str) -> list[tuple[str, int, str]]:
    """Extract `(path, new_line, content)` for added lines inside unified diff hunks."""
    added: list[tuple[str, int, str]] = []
    current_path: str | None = None
    in_hunk = False
    new_line = 0
    remaining_old = 0
    remaining_new = 0
    for raw_line in diff_text.split("\n"):
        if not in_hunk:
            if raw_line.startswith("diff --git "):
                current_path = None
            elif raw_line.startswith("+++ "):
                target = raw_line[4:]
                if target == "/dev/null":
                    current_path = None
                elif target.startswith("b/"):
                    current_path = target[2:]
                else:
                    current_path = target
            else:
                match = _HUNK_HEADER_RE.match(raw_line)
                if match:
                    remaining_old = (
                        int(match.group(2)) if match.group(2) is not None else 1
                    )
                    new_line = int(match.group(3))
                    remaining_new = (
                        int(match.group(4)) if match.group(4) is not None else 1
                    )
                    in_hunk = remaining_old > 0 or remaining_new > 0
            continue
        if raw_line.startswith("\\"):
            continue
        if raw_line.startswith("+") and remaining_new > 0:
            if current_path is not None:
                added.append((current_path, new_line, raw_line[1:]))
            new_line += 1
            remaining_new -= 1
        elif raw_line.startswith("-") and remaining_old > 0:
            remaining_old -= 1
        elif raw_line.startswith("diff --git "):
            in_hunk = False
            current_path = None
            continue
        elif match := _HUNK_HEADER_RE.match(raw_line):
            remaining_old = int(match.group(2)) if match.group(2) is not None else 1
            new_line = int(match.group(3))
            remaining_new = int(match.group(4)) if match.group(4) is not None else 1
            in_hunk = remaining_old > 0 or remaining_new > 0
            continue
        if remaining_old == 0 and remaining_new == 0:
            in_hunk = False
    return added


def diff_added_lines(
    root: str, *, staged: bool, base: str | None
) -> list[tuple[str, int, str]] | None:
    """Added lines from staged changes or `<base>...HEAD`, or None when git diff fails."""
    cmd = [
        "git",
        "-C",
        root,
        "-c",
        "core.quotepath=false",
        "diff",
        "-U0",
        "--no-color",
        "--no-ext-diff",
    ]
    if staged:
        cmd.append("--cached")
    elif base is not None:
        cmd.append(f"{base}...HEAD")
    try:
        out = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=True,
            encoding="utf-8",
            errors="replace",
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_diff_added_lines(out)


def _report_findings(
    findings: dict[str, set[tuple[int, str]]],
    *,
    mirrors: bool,
    profile_files: int,
    scanned: int,
) -> int:
    total = sum(len(hits) for hits in findings.values())
    counted = 0
    for name in sorted(findings):
        if name.endswith(_VIETNAMESE_SUFFIX) and not mirrors:
            counted += len(findings[name])
            continue
        for number, rule in sorted(findings[name]):
            print(f"{name}:{number} {rule}")
    if counted:
        print(
            f"{counted} findings in Vietnamese documents (run with --mirrors to list)"
        )
    if profile_files:
        print(f"WARN E3 {profile_files} tracked files name a host profile directory")
    if total:
        print(f"check-exposure: {total} findings")
        return 1
    print(f"check-exposure: ok ({scanned} files)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="check-exposure",
        description="Report address tokens, literal keychain passwords and host profile names in tracked files.",
    )
    parser.add_argument("--root", default=".", help="repository to scan (default: .)")
    parser.add_argument(
        "--allowlist",
        default=str(DEFAULT_ALLOWLIST),
        help="allowlist file (default: exposure_allowlist.json beside this script)",
    )
    parser.add_argument(
        "--mirrors",
        action="store_true",
        help="list findings in documents in Vietnamese (.vi.md) instead of counting them",
    )
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument(
        "--staged",
        action="store_true",
        help="scan only added lines in staged changes (failing on E3 matches)",
    )
    scope.add_argument(
        "--base",
        default=None,
        help="scan only added lines in `<base>...HEAD` (failing on E3 matches)",
    )
    args = parser.parse_args(argv)

    try:
        allow = load_allowlist(Path(args.allowlist))
    except ValueError as exc:
        print(f"error: allowlist {args.allowlist}: {exc}", file=sys.stderr)
        return 2

    profiles = profile_pattern()
    findings: dict[str, set[tuple[int, str]]] = {}
    scanned = profile_files = 0
    if args.staged or args.base is not None:
        added = diff_added_lines(args.root, staged=args.staged, base=args.base)
        if added is None:
            print(f"error: unable to read git diff in {args.root}", file=sys.stderr)
            return 2
        files_seen: set[str] = set()
        for name, number, content in added:
            files_seen.add(name)
            line_hits: set[tuple[int, str]] = {
                (number, rule) for _, rule in scan_text(content, allow)
            }
            if profiles and profiles.search(content):
                line_hits.add((number, "E3"))
            if line_hits:
                findings.setdefault(name, set()).update(line_hits)
        scanned = len(files_seen)
    else:
        names = tracked_files(args.root)
        if names is None:
            print(f"error: not a git repository: {args.root}", file=sys.stderr)
            return 2
        for name in names:
            text = read_text(Path(args.root) / name)
            if text is None:
                continue
            scanned += 1
            if profiles and profiles.search(text):
                profile_files += 1
            hits = scan_text(text, allow)
            if hits:
                findings[name] = hits

    return _report_findings(
        findings, mirrors=args.mirrors, profile_files=profile_files, scanned=scanned
    )


if __name__ == "__main__":
    sys.exit(main())
