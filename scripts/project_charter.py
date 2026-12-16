#!/usr/bin/env python3
"""Load, validate, and query a repository's `.agents/config/charter.json`.

Standard library only. Every lifecycle consumer imports this module rather than
parsing the charter file on its own.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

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
CANDIDATE_LOAD_BEARING_GLOBS: tuple[str, ...] = (
    "rules/**",
    ".agents/quality/**",
    "hooks/**",
    "hooks.json",
    "plugin.json",
    ".claude-plugin/**",
    ".codex-plugin/**",
    "scripts/verify.sh",
    "shared-contracts/**",
    "migrations/**",
    "alembic/**",
    "alembic.ini",
    "infra/**",
    "Cargo.toml",
    "crates/*/Cargo.toml",
    "apps/*/package.json",
    "pyproject.toml",
    "docker-compose*.yml",
    "pubspec.yaml",
    "packages/native_security/**",
    "android/app/build.gradle*",
    "ios/Runner/Info.plist",
    "build.gradle*",
    "settings.gradle*",
    "gradle/libs.versions.toml",
    "buildSrc/**",
    "app/build.gradle*",
    "app/proguard-rules.pro",
    "app/src/main/AndroidManifest.xml",
    "konsist-test/**",
    "packages/*/api/**",
    "features/*/api/**",
    "Project.swift",
    "Workspace.swift",
    "Tuist.swift",
    "Tuist/**",
    "Package.swift",
    "ArchTests/**",
    "App/Resources/Info.plist",
    "**/*.entitlements",
)
CANDIDATE_BEHAVIOUR_DOC_GLOBS: tuple[str, ...] = (
    "skills/**/*.md",
    "rules/**/*.md",
    "AGENTS.md",
    "PROJECT_RULES.md",
    ".agents/rules/**",
)
_DISCOVER_SKIP_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".worktrees",
        ".devtool",
        "node_modules",
        "target",
        "build",
        "__pycache__",
        ".venv",
        "venv",
        ".dart_tool",
        "Pods",
        ".mypy_cache",
        ".ruff_cache",
        ".pytest_cache",
    }
)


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


def _should_skip_relpath(rel_posix: str) -> bool:
    if not rel_posix or rel_posix.lower().endswith(".vi.md"):
        return True
    parts = Path(rel_posix).parts
    return any(part in _DISCOVER_SKIP_DIRS for part in parts)


def _strip_leading_dot_slash(path: str) -> str:
    rel = path.strip()
    while rel.startswith("./"):
        rel = rel[2:]
    return rel


def _is_excluded_git_relpath(rel_posix: str) -> bool:
    if not rel_posix or rel_posix.lower().endswith(".vi.md"):
        return True
    parts = Path(rel_posix).parts
    return ".devtool" in parts or ".worktrees" in parts


def _discover_repo_files(root: Path) -> list[str]:
    """Return sorted repo-relative POSIX file paths using git tracking when inside a git work tree."""
    in_git = _git(root, "rev-parse", "--is-inside-work-tree")
    if in_git.returncode == 0 and in_git.stdout.strip().lower() == b"true":
        tracked = _git(root, "ls-files", "-z")
        if tracked.returncode == 0 and tracked.stdout:
            return sorted(
                {
                    rel
                    for raw in tracked.stdout.decode("utf-8", errors="replace").split(
                        "\0"
                    )
                    if (rel := _strip_leading_dot_slash(raw))
                    and not _is_excluded_git_relpath(rel)
                }
            )
        if tracked.returncode == 0:
            fallback = _git(
                root, "ls-files", "-z", "--cached", "--others", "--exclude-standard"
            )
            if fallback.returncode == 0 and fallback.stdout:
                return sorted(
                    {
                        rel
                        for raw in fallback.stdout.decode(
                            "utf-8", errors="replace"
                        ).split("\0")
                        if (rel := _strip_leading_dot_slash(raw))
                        and not _should_skip_relpath(rel)
                    }
                )
            return []

    discovered: set[str] = set()
    try:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in _DISCOVER_SKIP_DIRS]
            base = Path(dirpath)
            for filename in filenames:
                rel = (base / filename).relative_to(root).as_posix()
                if not _should_skip_relpath(rel):
                    discovered.add(rel)
    except OSError:
        pass
    return sorted(discovered)


def scaffold_charter(
    root: Path,
    *,
    tier: str | None = None,
    max_awaiting: int = DEFAULT_MAX_AWAITING,
) -> dict[str, Any]:
    """Build and validate a stack-aware charter document whose globs all match existing files."""
    repo_root = Path(root)
    if tier is None:
        effective_tier = (
            "oss"
            if (repo_root / "plugin.json").is_file()
            or (repo_root / ".claude-plugin" / "plugin.json").is_file()
            else "client-production"
        )
    else:
        effective_tier = tier

    discovered = _discover_repo_files(repo_root)
    load_bearing = [
        glob
        for glob in CANDIDATE_LOAD_BEARING_GLOBS
        if any(path_matches(glob, rel) for rel in discovered)
    ]
    behaviour_docs = [
        glob
        for glob in CANDIDATE_BEHAVIOUR_DOC_GLOBS
        if any(path_matches(glob, rel) for rel in discovered)
    ]
    doc: dict[str, Any] = {
        "schema_version": 1,
        "tier": effective_tier,
        "load_bearing_paths": load_bearing,
        "behaviour_doc_paths": behaviour_docs,
        "max_epics_awaiting_finish": max_awaiting,
    }
    parse_charter(json.dumps(doc))
    return doc


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Inspect, validate, or scaffold `.agents/config/charter.json`."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_show = sub.add_parser("show", help="Display the repository charter.")
    p_show.add_argument(
        "--repo",
        default=".",
        help="Path to the repository root (default: current directory).",
    )
    p_show.add_argument(
        "--json",
        action="store_true",
        help="Emit charter metadata as JSON.",
    )

    p_val = sub.add_parser("validate", help="Validate the repository charter.")
    p_val.add_argument(
        "--repo",
        default=".",
        help="Path to the repository root (default: current directory).",
    )

    p_init = sub.add_parser(
        "init", help="Scaffold a stack-aware `.agents/config/charter.json`."
    )
    p_init.add_argument(
        "--repo",
        default=".",
        help="Path to the repository root (default: current directory).",
    )
    p_init.add_argument(
        "--tier",
        default=None,
        help=f"Charter tier ({', '.join(TIERS)}). Auto-detected when omitted.",
    )
    p_init.add_argument(
        "--max-awaiting",
        type=int,
        default=DEFAULT_MAX_AWAITING,
        help=f"Maximum epics awaiting finish (default: {DEFAULT_MAX_AWAITING}).",
    )
    p_init.add_argument(
        "--force",
        action="store_true",
        help="Overwrite an existing charter file.",
    )
    p_init.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the generated charter JSON without writing to disk.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for `d3nexus charter <show|validate|init>`."""
    args = _build_parser().parse_args(argv)
    repo = Path(args.repo).resolve()
    if not repo.is_dir():
        sys.stderr.write(f"error: repository path does not exist: {repo}\n")
        return 2

    if args.command == "show":
        try:
            charter = load_charter(repo)
        except CharterError as exc:
            sys.stderr.write(f"error: {exc}\n")
            return 1
        if args.json:
            payload: dict[str, Any]
            if charter is None:
                payload = {
                    "present": False,
                    "path": str(repo / CHARTER_PATH),
                    "tier": "none",
                    "load_bearing_paths": [],
                    "behaviour_doc_paths": [],
                    "max_epics_awaiting_finish": DEFAULT_MAX_AWAITING,
                }
            else:
                payload = {
                    "present": True,
                    "path": str(repo / CHARTER_PATH),
                    "schema_version": 1,
                    "tier": charter.tier,
                    "load_bearing_paths": list(charter.load_bearing_paths),
                    "behaviour_doc_paths": list(charter.behaviour_doc_paths),
                    "max_epics_awaiting_finish": charter.max_epics_awaiting_finish,
                }
            print(json.dumps(payload, indent=2))
        else:
            print(summary(charter))
        return 0

    if args.command == "validate":
        try:
            charter = load_charter(repo)
        except CharterError as exc:
            sys.stderr.write(f"error: {exc}\n")
            return 1
        print(summary(charter))
        return 0

    if args.command == "init":
        if args.tier is not None and args.tier not in TIERS:
            sys.stderr.write(
                f"error: tier '{args.tier}' is not one of {', '.join(TIERS)}\n"
            )
            return 2
        if args.max_awaiting < 1:
            sys.stderr.write("error: --max-awaiting must be at least 1\n")
            return 2

        target = repo / CHARTER_PATH
        if target.exists() and not args.force and not args.dry_run:
            sys.stderr.write(
                f"error: {target} already exists (pass --force to overwrite)\n"
            )
            return 2

        try:
            doc = scaffold_charter(
                repo,
                tier=args.tier,
                max_awaiting=args.max_awaiting,
            )
            rendered = json.dumps(doc, indent=2) + "\n"
            charter = parse_charter(rendered)
        except CharterError as exc:
            sys.stderr.write(f"error: {exc}\n")
            return 1

        if args.dry_run:
            sys.stdout.write(rendered)
            return 0

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(rendered, encoding="utf-8")
        print(f"Wrote {target} ({summary(charter)})")
        return 0

    sys.stderr.write(f"error: unknown command '{args.command}'\n")
    return 2


if __name__ == "__main__":
    sys.exit(main())
