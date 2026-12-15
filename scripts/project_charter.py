#!/usr/bin/env python3
"""Load, validate, and query a repository's `.agents/config/charter.json`.

Standard library only. Every lifecycle consumer imports this module rather than
parsing the charter file on its own.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

CHARTER_PATH = ".agents/config/charter.json"
TIERS = ("revival", "greenfield", "oss", "client-production")
STRICT_TIER = "client-production"
DEFAULT_MAX_AWAITING = 3
DOC_SUFFIXES = (".md", ".mdx", ".rst", ".txt", ".adoc")

_REQUIRED_KEYS = ("schema_version", "tier")
_ALLOWED_KEYS = frozenset(
    (
        "schema_version",
        "tier",
        "load_bearing_paths",
        "behaviour_doc_paths",
        "max_epics_awaiting_finish",
    )
)
_AMBIENT_GIT_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")


class CharterError(Exception):
    """Raised when a charter cannot be read or fails validation."""


@dataclass(frozen=True)
class Charter:
    tier: str
    load_bearing_paths: tuple[str, ...]
    behaviour_doc_paths: tuple[str, ...]
    max_epics_awaiting_finish: int


def path_matches(pattern: str, path: str) -> bool:
    """Match `path` against `pattern` in the `task_contract.path_matches` glob dialect."""
    regex, index = "", 0
    while index < len(pattern):
        if pattern.startswith("**/", index):
            regex, index = regex + "(?:.*/)?", index + 3
        elif pattern.startswith("**", index):
            regex, index = regex + ".*", index + 2
        elif pattern[index] == "*":
            regex, index = regex + "[^/]*", index + 1
        elif pattern[index] == "?":
            regex, index = regex + "[^/]", index + 1
        else:
            regex, index = regex + re.escape(pattern[index]), index + 1
    return re.fullmatch(regex, path) is not None


def _validate_glob_list(data: dict[str, object], key: str) -> tuple[str, ...]:
    if key not in data:
        return ()
    raw = data[key]
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        raise CharterError(f"key '{key}' has the wrong type")
    return tuple(raw)


def _validate_globs(
    load_bearing: tuple[str, ...], behaviour_doc: tuple[str, ...]
) -> None:
    pairs = (
        ("load_bearing_paths", load_bearing),
        ("behaviour_doc_paths", behaviour_doc),
    )
    for key, globs in pairs:
        for glob in globs:
            if not glob.strip():
                raise CharterError(f"'{key}' holds an empty glob")
    for key, globs in pairs:
        for glob in globs:
            if glob.startswith("/"):
                raise CharterError(f"'{key}' holds an absolute glob: {glob}")


def parse_charter(text: str) -> Charter:
    """Parse and validate charter JSON text, raising `CharterError` on the first problem."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise CharterError("charter is not valid JSON") from exc
    if not isinstance(data, dict):
        raise CharterError("charter is not an object")
    for key in _REQUIRED_KEYS:
        if key not in data:
            raise CharterError(f"missing key '{key}'")
    unknown = sorted(key for key in data if key not in _ALLOWED_KEYS)
    if unknown:
        raise CharterError(f"unknown key '{unknown[0]}'")

    schema_version = data["schema_version"]
    if isinstance(schema_version, bool) or not isinstance(schema_version, int):
        raise CharterError("key 'schema_version' has the wrong type")
    tier = data["tier"]
    if not isinstance(tier, str):
        raise CharterError("key 'tier' has the wrong type")
    load_bearing = _validate_glob_list(data, "load_bearing_paths")
    behaviour_doc = _validate_glob_list(data, "behaviour_doc_paths")
    if "max_epics_awaiting_finish" in data:
        max_awaiting = data["max_epics_awaiting_finish"]
        if isinstance(max_awaiting, bool) or not isinstance(max_awaiting, int):
            raise CharterError("key 'max_epics_awaiting_finish' has the wrong type")
    else:
        max_awaiting = DEFAULT_MAX_AWAITING

    if schema_version != 1:
        raise CharterError("schema_version must be 1")
    if tier not in TIERS:
        raise CharterError(f"tier '{tier}' is not one of {', '.join(TIERS)}")
    if max_awaiting < 1:
        raise CharterError("max_epics_awaiting_finish must be at least 1")
    _validate_globs(load_bearing, behaviour_doc)

    return Charter(
        tier=tier,
        load_bearing_paths=load_bearing,
        behaviour_doc_paths=behaviour_doc,
        max_epics_awaiting_finish=max_awaiting,
    )


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    return subprocess.run(
        ["git", "-C", str(root), *args],
        env=env,
        capture_output=True,
        check=False,
    )


def load_charter(root: Path, ref: str | None = None) -> Charter | None:
    """Load the charter from the working tree (`ref=None`) or from a git commit ref."""
    if ref is None:
        path = root / CHARTER_PATH
        if not path.exists():
            return None
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise CharterError(f"cannot read {CHARTER_PATH}: {exc}") from exc
        return parse_charter(text)

    rev = _git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    if rev.returncode != 0:
        raise CharterError(f"cannot read the charter at {ref}")
    exists = _git(root, "cat-file", "-e", f"{ref}:{CHARTER_PATH}")
    if exists.returncode != 0:
        return None
    shown = _git(root, "show", f"{ref}:{CHARTER_PATH}")
    if shown.returncode != 0:
        raise CharterError(f"cannot read the charter at {ref}")
    try:
        text = shown.stdout.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CharterError(f"cannot read the charter at {ref}") from exc
    return parse_charter(text)


def is_load_bearing(path: str, charter: Charter | None) -> bool:
    """Return True when `charter` is present and `path` is the charter file or matches a load-bearing glob."""
    if charter is None:
        return False
    if path == CHARTER_PATH:
        return True
    return any(path_matches(glob, path) for glob in charter.load_bearing_paths)


def is_production_path(
    path: str, charter: Charter | None, is_test: Callable[[str], bool]
) -> bool:
    """Classify `path` as production code or a declared behaviour document."""
    lower = path.lower()
    if path.startswith(".devtool/") or lower.endswith(".vi.md") or is_test(path):
        return False
    if not any(lower.endswith(suffix) for suffix in DOC_SUFFIXES):
        return True
    if charter is None:
        return False
    return any(path_matches(glob, path) for glob in charter.behaviour_doc_paths)


def first_load_bearing(
    entries: Iterable[tuple[str, bool]],
    tracked: Sequence[str],
    charter: Charter | None,
) -> str | None:
    """Return the smallest load-bearing path in sorted order that `entries` may edit, or None."""
    if charter is None:
        return None
    candidates: set[str] = set()
    for raw_pattern, is_new in entries:
        pattern = raw_pattern
        while pattern.startswith("./"):
            pattern = pattern[2:]
        if is_new:
            candidates.add(pattern)
            continue
        prefix = pattern.rstrip("/")
        matched = [
            name
            for name in tracked
            if path_matches(pattern, name)
            or (bool(prefix) and name.startswith(prefix + "/"))
        ]
        if matched:
            candidates.update(matched)
        else:
            candidates.add(pattern)
    for candidate in sorted(candidates):
        if is_load_bearing(candidate, charter):
            return candidate
    return None


def summary(charter: Charter | None) -> str:
    """Format the single-line charter summary for readiness output."""
    if charter is None:
        return "charter: absent"
    return (
        f"charter: tier={charter.tier} "
        f"load_bearing_paths={len(charter.load_bearing_paths)} "
        f"behaviour_doc_paths={len(charter.behaviour_doc_paths)} "
        f"max_epics_awaiting_finish={charter.max_epics_awaiting_finish}"
    )
