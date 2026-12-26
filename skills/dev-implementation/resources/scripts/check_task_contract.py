#!/usr/bin/env python3
"""Check the task files, HLD, or standalone plans against the task contract.

Usage:
  check_task_contract.py [--design] [--verbose] [--json] --hld <epic_dir>.md --tasks <task_*.md ...>
  check_task_contract.py [--design] [--verbose] [--json] --tasks <task_*.md ...>
  check_task_contract.py [--verbose] [--json] --check-plan <plan.md>

Without `--hld` (a backlog card of an epic that has no HLD yet) only the checks of the task
files themselves run, and a note on stderr names the HLD checks that were skipped.
Accepts `<epic_dir>.md` or legacy `<epic_dir>.en.md` for `--hld`, and resolves
`bdd_scenarios` English-only via `_epic_docs.resolve_epic_doc` (`bdd_scenarios.md`,
else legacy `bdd_scenarios.en.md`; Vietnamese `*.vi.md` mirrors are never read).
Emits a compact 1-line `Result: 0 problems — PASS` on success by default; `--verbose`
adds `Implicit protected paths: ...`; `--json` prints structured JSON; failures print
all `<task stem>:<row or section>: <problem>` or `<hld file name>: <problem>` lines,
the implicit protected paths, and the Result line. Exit codes: 0 no problem; 1 problems;
2 usage error. Python 3 standard library only.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import fnmatch
import importlib
import importlib.util
import json
import os
import posixpath
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
KIT_ROOT = _SCRIPT_DIR.parents[3]
_SCRIPTS_DIR = KIT_ROOT / "scripts"
_SCRIPT_DIR_STR = str(_SCRIPT_DIR)
if _SCRIPT_DIR_STR in sys.path:
    if sys.path[0] != _SCRIPT_DIR_STR:
        sys.path.remove(_SCRIPT_DIR_STR)
        sys.path.insert(0, _SCRIPT_DIR_STR)
else:
    sys.path.insert(0, _SCRIPT_DIR_STR)
import _stack_lifecycle_registry as registry
import resolve_task_quality_plan as rtqp
from _epic_docs import iter_task_files, resolve_epic_doc
from _stack_lifecycle_registry import TierBContractAdapter, TierCTaxonomy
from task_contract import (
    SINGLE_OR_RANGE_LINE_RE,
    check_bdd_traceability_plan_flags,
    check_cargo_lock_pairing,
    check_deferred_tier_c2_needs,
    check_sync_contracts_diff_check_conflict,
    check_unsatisfiable_grep_count_pipe,
    extract_covers_ids,
    find_malformed_integration_results_lines,
)


def _load_task_review_policy() -> Any:
    policy_path = (_SCRIPTS_DIR / "_task_review_policy.py").resolve()
    existing = sys.modules.get("_task_review_policy")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(str(existing.__file__)).resolve() == policy_path:
            return existing
    if policy_path.is_file():
        spec = importlib.util.spec_from_file_location(
            "_task_review_policy", str(policy_path)
        )
        if spec is None or spec.loader is None:
            raise ImportError(f"Cannot load _task_review_policy from {policy_path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules["_task_review_policy"] = module
        try:
            spec.loader.exec_module(module)
        except Exception:
            if existing is not None:
                sys.modules["_task_review_policy"] = existing
            else:
                sys.modules.pop("_task_review_policy", None)
            raise
        return module
    return importlib.import_module("_task_review_policy")


task_review_policy: Any = _load_task_review_policy()

tc: Any = importlib.import_module("task_contract")
cb: Any = importlib.import_module("check_bdd_traceability")
rr: Any = importlib.import_module("result_reports")
sts: Any = importlib.import_module("sync_task_status")
ceo: Any = importlib.import_module("compute_execution_order")
UsageError: type[Exception] = cb.UsageError
covers_of: Any = cb.covers_of
read_text: Any = cb.read_text

SECTIONS = (
    "Files",
    "Verification",
    "Definition of Done",
    "Stop and Report If",
    "Decisions Already Made",
)
ROW_PREFIX = re.compile(r"^Verification row [^:]+: ")
STATUS = re.compile(r'^status:\s*"?([A-Za-z_-]+)"?\s*$', re.MULTILINE)
REVIEW_TIER_LINE = re.compile(r"^review_tier:\s*(.*)$")
LABELS_LINE = re.compile(r"^labels:\s*(.*)$")
GLOB_CHARS = re.compile(r"[*?\[]")
WEAK_ASSERTION_RE = re.compile(
    r"\b(should be truthy|is valid|should work|returns non-empty)\b", re.IGNORECASE
)
RESERVED_RUNNER_EVIDENCE = re.compile(r"^task_.*\.json$")
NON_PORTABLE_PATH_RE = re.compile(
    r"(?:/Users/|/home/|~/|\.claude/plugins/cache/|\.gemini/config/plugins/)"
)
SURGICAL_LINE_THRESHOLD = 200
LOCKFILE_NAMES = frozenset(
    {"uv.lock", "package-lock.json", "pubspec.lock", "Cargo.lock", "Podfile.lock"}
)
ANCHOR_SECTIONS = frozenset(
    {
        "files",
        "impact analysis & blast radius",
        "impact analysis and blast radius",
        "impact analysis",
        "impact & design",
        "decisions already made",
        "file anchor map",
    }
)
LINE_RANGE_RE = re.compile(r"\bL(\d+)\s*[-–:]\s*L?(\d+)\b")
NON_SYMBOL_WORDS = frozenset(
    {
        "new",
        "add",
        "update",
        "modify",
        "edit",
        "fix",
        "remove",
        "delete",
        "file",
        "files",
        "line",
        "lines",
        "section",
        "sections",
        "module",
        "test",
        "tests",
        "general",
        "todo",
        "done",
        "none",
    }
)


class Checker:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.problems: list[str] = []
        self.warnings: list[str] = []
        proc = subprocess.run(
            ["git", "ls-files", "-z"],
            check=False,
            cwd=root,
            capture_output=True,
            text=True,
        )
        self.in_git_repo = proc.returncode == 0
        self.tracked = set(proc.stdout.split("\0")) - {""}

    def ignored(self, path: str) -> bool:
        return (
            subprocess.run(
                ["git", "check-ignore", "-q", "--", path],
                check=False,
                cwd=self.root,
                capture_output=True,
            ).returncode
            == 0
        )

    def problem(self, where: str, text: str) -> None:
        self.problems.append(f"{where}: {text}")

    def is_tracked(self, path: str) -> bool:
        return path in self.tracked

    def matches_tracked(self, pattern: str) -> bool:
        return any(_glob_matches(pattern, name) for name in self.tracked)


def read_file(path: Path) -> str:
    try:
        return str(read_text(path))
    except OSError as error:
        raise UsageError(f"cannot read {path}: {error.strerror or error}") from None


def table_rows(check: Checker, stem: str, text: str) -> list[Any]:
    """Parse the Verification table row by row, reporting every bad row rather than the first."""
    body = tc.section(text, "Verification")
    if body is None:
        return []
    table = [line for line in body.splitlines() if line.lstrip().startswith("|")]
    if not table or tc.split_cells(table[0]) != tc.HEADER:
        check.problem(
            f"{stem}:Verification",
            "Verification header must be exactly: | " + " | ".join(tc.HEADER) + " |",
        )
        return []
    rows: list[Any] = []
    seen: set[str] = set()
    for line in table[2:]:
        cells = tc.split_cells(line)
        try:
            if len(cells) != len(tc.HEADER):
                raise tc.ContractError(
                    f"Verification row {cells[0]!r}: expected {len(tc.HEADER)} cells, found {len(cells)}"
                )
            rows.append(tc.parse_row(cells, seen))
            if rows[-1].phase != "TIER-C" and rows[-1].expect.results:
                check.problem(
                    f"{stem}:{cells[0]}", "results is allowed only on TIER-C rows"
                )
        except tc.ContractError as error:
            check.problem(f"{stem}:{cells[0]}", ROW_PREFIX.sub("", str(error)))
        seen.add(cells[0])
    return rows


def check_structure(
    check: Checker,
    stem: str,
    path: Path,
    text: str,
    rows: list[Any],
    *,
    design: bool = False,
    allow_historical: bool = False,
) -> None:
    for title in SECTIONS:
        if tc.section(text, title) is None:
            check.problem(f"{stem}:{title}", "section is missing")
    if tc.section(text, "Files") is not None and not tc.parse_allowed_files(text):
        check.problem(f"{stem}:Files", "Allowed files lists no entry")
    v_sec = tc.section(text, "Verification")
    if v_sec is not None:
        reason = next(
            (m.group(1) for m in map(tc.RED_NA.match, v_sec.splitlines()) if m), None
        )
        if not any(row.phase == "RED" for row in rows) and not (
            reason and reason.strip()
        ):
            check.problem(
                f"{stem}:Verification", "no RED row and no RED: n/a line with a reason"
            )
        if covers_of(path) and not any(
            row.phase == "TIER-C" and row.expect.results for row in rows
        ):
            check.problem(
                f"{stem}:Verification", "Covers line but no TIER-C row with results"
            )
    ids = {row.id for row in rows}
    task_status = _task_status(text)
    require_checkbox = (
        design
        and not allow_historical
        and task_status not in EXISTING_NEW_EXEMPT_STATUSES
    )
    for bullet in tc.dod_bullets(text):
        if require_checkbox and not (
            tc.UNCHECKED_DOD_PREFIX.match(bullet) or tc.CHECKED_DOD_PREFIX.match(bullet)
        ):
            check.problem(
                f"{stem}:Definition of Done",
                f"{bullet} must start with a '- [ ]' (or '- [x]') checkbox",
            )
        reference = tc.DOD_REFERENCE.search(bullet)
        if not reference:
            check.problem(
                f"{stem}:Definition of Done",
                f"{bullet} ends with no (V<n>) or (Gate 5) reference",
            )
            continue
        missing = [
            name
            for name in re.findall(r"V[0-9]+", reference.group(1))
            if name not in ids
        ]
        if missing:
            check.problem(
                f"{stem}:Definition of Done",
                f"{bullet} references {', '.join(missing)}, which the table lacks",
            )
    if (
        task_status == "done" or tc.has_completed_at(text)
    ) and tc.unchecked_dod_bullets(text):
        check.problem(
            f"{stem}:Definition of Done",
            "task status is 'done' (or completedAt is set) while Definition of Done still contains unchecked '- [ ]' item(s)",
        )
    has_executable = any(row.phase in ("RED", "GREEN", "REGRESSION") for row in rows)
    if has_executable:
        decisions = tc.section(text, "Decisions Already Made")
        clean_decisions = decisions.strip().lower() if decisions else ""
        if (
            not decisions
            or not clean_decisions
            or clean_decisions in ("none", "none.", "n/a")
        ):
            check.problem(
                f"{stem}:Decisions Already Made",
                "executable task requires grounded facts, cannot be empty or 'None'",
            )


EXISTING_NEW_EXEMPT_STATUSES = frozenset({"done", "review", "in-progress"})


def _task_status(text: str) -> str:
    if not text.startswith("---"):
        return ""
    match = STATUS.search(text.split("\n---", 1)[0])
    return match.group(1).strip() if match else ""


def _strip_yaml_inline_comment(raw: str) -> str:
    in_quote: str | None = None
    for idx, ch in enumerate(raw):
        if in_quote is not None:
            if ch == in_quote:
                in_quote = None
        elif ch in ('"', "'"):
            in_quote = ch
        elif ch == "#" and (idx == 0 or raw[idx - 1].isspace()):
            return raw[:idx].strip()
    return raw.strip()


def _unquote_yaml_scalar(raw: str) -> str:
    val = _strip_yaml_inline_comment(raw)
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
        return val[1:-1].strip()
    return val


def _split_yaml_flow_items(inner: str) -> list[str]:
    items: list[str] = []
    start = 0
    in_quote: str | None = None
    for idx, ch in enumerate(inner):
        if in_quote is not None:
            if ch == in_quote:
                in_quote = None
        elif ch in ('"', "'"):
            in_quote = ch
        elif ch == ",":
            items.append(inner[start:idx])
            start = idx + 1
    items.append(inner[start:])
    return items


def _extract_frontmatter_labels(fm_lines: Sequence[str]) -> list[str]:
    for idx, line in enumerate(fm_lines):
        match = LABELS_LINE.match(line)
        if not match:
            continue
        rest = _strip_yaml_inline_comment(match.group(1))
        if rest.startswith("[") and rest.endswith("]"):
            inner = rest[1:-1].strip()
            if not inner:
                return []
            return [
                cleaned
                for item in _split_yaml_flow_items(inner)
                if (cleaned := _unquote_yaml_scalar(item))
            ]
        if not rest:
            labels: list[str] = []
            for sub in fm_lines[idx + 1 :]:
                if not sub.strip() or sub.lstrip().startswith("#"):
                    continue
                item_match = re.match(r"^\s*-\s+(.*)$", sub)
                if not item_match:
                    break
                cleaned = _unquote_yaml_scalar(item_match.group(1))
                if cleaned:
                    labels.append(cleaned)
            return labels
        cleaned = _unquote_yaml_scalar(rest)
        return [cleaned] if cleaned else []
    return []


def check_frontmatter_review_tier(check: Checker, stem: str, text: str) -> None:
    """Validate optional frontmatter `review_tier` and warn when `skip` suppresses high-risk labels."""
    norm_text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not norm_text.startswith("---\n") or "\n---" not in norm_text:
        return
    fm_lines = norm_text.split("\n---", 1)[0].splitlines()[1:]
    warned_skip = False
    for line in fm_lines:
        match = REVIEW_TIER_LINE.match(line)
        if not match:
            continue
        raw_val = _strip_yaml_inline_comment(match.group(1))
        try:
            tier = task_review_policy.validate_review_tier(raw_val)
        except ValueError as exc:
            check.problem(f"{stem}:frontmatter", str(exc))
            continue
        if tier == "skip" and not warned_skip:
            labels = _extract_frontmatter_labels(fm_lines)
            matched = {
                lbl.strip().lower() for lbl in labels if lbl.strip()
            } & task_review_policy.HIGH_RISK_LABELS
            if matched:
                check.warnings.append(
                    f"{stem}:frontmatter: review_tier 'skip' suppresses routine label review "
                    f"on high-risk labels {sorted(matched)}"
                )
                warned_skip = True


def _holds_inline_tests(check: Checker, path: str) -> bool:
    """True for a Rust file whose tests are inline: a trailing test module or an unsplittable file."""
    if not path.endswith(".rs"):
        return False
    try:
        source = (check.root / path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return registry.split_rust_inline_tests(source).kind in ("trailing", "unsplittable")


def check_amend(
    check: Checker, stem: str, entries: Sequence[Any], created: set[str]
) -> None:
    """Report the `(amend)` bullets that cannot authorise a change to a pre-existing test."""
    planned = {_normalize_rel_claim(path) for path in created}
    routing_globs = registry.test_path_globs(check.root)
    for entry in (e for e in entries if e.amend):
        path = entry.pattern
        if not entry.reason:
            check.problem(f"{stem}:Files", f"(amend) requires a reason: {path}")
        if entry.new:
            check.problem(
                f"{stem}:Files", f"(amend) cannot be combined with (new): {path}"
            )
        if GLOB_CHARS.search(path):
            check.problem(f"{stem}:Files", f"(amend) requires an exact path: {path}")
        elif not (
            check.is_tracked(path)
            or (check.root / path).is_file()
            or _normalize_rel_claim(path) in planned
        ):
            check.problem(f"{stem}:Files", f"(amend) path does not exist: {path}")
        elif (check.root / path).is_file() and not (
            registry.is_test_path(path, routing_globs)
            or _holds_inline_tests(check, path)
        ):
            check.problem(f"{stem}:Files", f"(amend) path is not a test: {path}")


def check_delete(
    check: Checker, stem: str, entries: Sequence[Any], planned: set[str]
) -> None:
    """Report the `(delete)` bullets that do not name one existing file."""
    created = {_normalize_rel_claim(path) for path in planned}
    for entry in (e for e in entries if e.delete):
        path = entry.pattern
        if entry.new:
            check.problem(
                f"{stem}:Files", f"(delete) cannot be combined with (new): {path}"
            )
        if (
            GLOB_CHARS.search(path)
            or path.endswith("/")
            or (check.root / path).is_dir()
        ):
            check.problem(f"{stem}:Files", f"(delete) requires an exact path: {path}")
        elif not (check.is_tracked(path) or _normalize_rel_claim(path) in created):
            check.problem(f"{stem}:Files", f"(delete) path does not exist: {path}")


def _new_dir_base(norm: str) -> str | None:
    """Base directory of a `(new)` directory, package or glob claim; None for a file claim."""
    if norm.endswith(("/**", "/*")) or not Path(norm).suffix:
        return norm.removesuffix("/**").removesuffix("/*").rstrip("/")
    return None


def _grounded_new_claims(
    check: Checker, entries: Sequence[Any], ancestor_new_files: set[str]
) -> set[str]:
    """`(new)` Allowed claims with a parent, grandparent or planned ancestor directory.

    Claims are settled bottom-up by path depth, and only an already grounded directory claim
    grounds its descendants, so no claim witnesses itself and ungrounded siblings never
    witness each other.
    """
    ancestors = {_normalize_rel_claim(claim) for claim in ancestor_new_files}
    grounded_dirs: set[str] = set()
    for claim in ancestors:
        base = _new_dir_base(claim)
        if base:
            grounded_dirs.add(base)
        grounded_dirs.update(
            parent.as_posix() for parent in Path(claim).parents if parent.parts
        )
    grounded: set[str] = set()
    patterns = {entry.pattern for entry in entries if entry.new}
    for pattern in sorted(
        patterns, key=lambda p: len(Path(_normalize_rel_claim(p)).parts)
    ):
        norm = _normalize_rel_claim(pattern)
        parent = (check.root / pattern).parent
        rel_parent = Path(norm).parent.as_posix()
        rel_grand = Path(rel_parent).parent.as_posix()
        planned_ancestor_dir = any(
            (
                rel_parent not in ("", ".")
                and (
                    p.startswith(rel_parent + "/")
                    or tc.path_matches(p, f"{rel_parent}/_probe")
                )
            )
            or (
                rel_grand not in ("", ".")
                and (
                    p.startswith(rel_grand + "/")
                    or tc.path_matches(p, f"{rel_grand}/_probe")
                )
            )
            for p in ancestor_new_files
        )
        if (
            parent.exists()
            or parent.parent.exists()
            or planned_ancestor_dir
            or rel_parent in ancestors
            or rel_grand in ancestors
            or any(
                norm == d or norm.startswith(d + "/") or tc.path_matches(d, norm)
                for d in grounded_dirs
            )
        ):
            grounded.add(pattern)
            base = _new_dir_base(norm)
            if base is None and not parent.exists():
                base = rel_parent
            if base:
                grounded_dirs.add(base)
    return grounded


def check_allowed(
    check: Checker,
    stem: str,
    text: str,
    design: bool,
    prereq_files: set[str] | None = None,
    *,
    ancestor_new_files: set[str] | None = None,
    allow_existing_done_new: bool = False,
    task_status: str = "",
    created: set[str] | None = None,
) -> None:
    skip_existing = (
        allow_existing_done_new and task_status in EXISTING_NEW_EXEMPT_STATUSES
    )
    known_planned = (prereq_files or set()) | (ancestor_new_files or set())
    entries = tc.parse_allowed_files(text)
    if not skip_existing:
        for line in tc.find_unparseable_allowed_bullets(text):
            check.problem(f"{stem}:Files", f"unparseable Allowed files bullet: {line}")
    grounded_new: set[str] = set()
    if design:
        check_amend(check, stem, entries, created or set())
        if task_status != "done" and not allow_existing_done_new:
            check_delete(check, stem, entries, created or set())
        grounded_new = _grounded_new_claims(check, entries, ancestor_new_files or set())
    for entry in entries:
        pattern = entry.pattern
        if entry.delete:
            continue
        if entry.new:
            if design:
                if (check.root / pattern).exists():
                    if not skip_existing:
                        check.problem(
                            f"{stem}:Files",
                            f"{pattern} is marked (new) but already exists",
                        )
                elif pattern not in grounded_new:
                    check.problem(
                        f"{stem}:Files",
                        f"{pattern} (new) has no parent or grandparent directory",
                    )
        elif known_planned and any(
            tc.path_matches(p, pattern) or tc.path_matches(pattern, p)
            for p in known_planned
        ):
            pass
        elif pattern.endswith("/") or (
            not check.is_tracked(pattern)
            and not GLOB_CHARS.search(pattern)
            and (check.root / pattern).is_dir()
        ):
            check.problem(
                f"{stem}:Files", f"{pattern} is a directory; list files or a glob"
            )
        elif not check.is_tracked(pattern) and GLOB_CHARS.search(pattern):
            if not check.matches_tracked(pattern):
                check.problem(f"{stem}:Files", f"{pattern} matches no tracked file")
        elif not check.is_tracked(pattern):
            check.problem(f"{stem}:Files", f"{pattern} is not tracked by git")


def check_evidence(
    check: Checker,
    stem: str,
    text: str,
    design: bool,
    *,
    allow_existing_done_new: bool = False,
    task_status: str = "",
) -> None:
    skip_existing = (
        allow_existing_done_new and task_status in EXISTING_NEW_EXEMPT_STATUSES
    )
    for entry in tc.parse_evidence_files(text):
        pattern = entry.pattern
        parts = Path(pattern).parts
        if (
            pattern.endswith("/")
            or ".." in parts
            or not tc.EVIDENCE_FILE_RE.match(pattern)
        ):
            check.problem(
                f"{stem}:Files",
                f"Evidence file {pattern} must reside under .devtool/epic/<epic_dir>/evidence/ without '..' segments",
            )
            continue
        if RESERVED_RUNNER_EVIDENCE.match(Path(pattern).name):
            check.problem(
                f"{stem}:Files",
                f"Evidence file {pattern} collides with reserved 'task_*.json' runner records",
            )
            continue
        if (
            design
            and entry.new
            and (check.root / pattern).exists()
            and not skip_existing
        ):
            check.problem(
                f"{stem}:Files",
                f"Evidence file {pattern} is marked (new) but already exists",
            )


def _normalize_rel_claim(pattern: str) -> str:
    """Normalize a relative claim path without corrupting leading dot-directories."""
    norm = Path(pattern).as_posix()
    while norm.startswith("./"):
        norm = norm[2:]
    return norm


def _normalize_ownership_path(raw: str) -> str:
    """Normalize an Allowed files entry by stripping annotations, symbols, backticks, and leading ./."""
    item = raw.strip()
    if item.startswith("`"):
        m = re.match(r"^`([^`]+)`", item)
        candidate = m.group(1) if m else item.replace("`", "")
    else:
        candidate = item.replace("`", "")
    candidate = re.split(
        r"\s+(?:::|—|–|-)\s+|:(?:\s+|(?=L\d+))", candidate, maxsplit=1
    )[0]
    candidate = re.sub(r"\s*\([^)]*\)\s*", " ", candidate).strip()
    candidate = candidate.replace("`", "").strip()
    if candidate:
        candidate = candidate.split()[0]
    while candidate.startswith("./"):
        candidate = candidate[2:]
    return candidate


def _allowed_ownership_paths(text: str) -> list[str]:
    body = tc.section(text, "Files") or ""
    paths: list[str] = []
    listing = False
    for line in body.splitlines():
        stripped = line.strip()
        if not listing:
            listing = stripped == "Allowed files:"
            continue
        if stripped.startswith(("- ", "* ")):
            norm = _normalize_ownership_path(stripped[2:])
            if norm and norm not in paths:
                paths.append(norm)
        elif stripped:
            break
    return paths


def _task_id_map(tasks: dict[Path, str]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for path, text in tasks.items():
        stem = path.stem
        mapping[stem] = stem
        if text.startswith("---"):
            fm = text.split("\n---", 1)[0]
            m = re.search(r'^id:\s*"?([^"\n]+)"?', fm, re.MULTILINE)
            if m:
                mapping.setdefault(m.group(1).strip(), stem)
    return mapping


def _glob_matches(pattern: str, path: str) -> bool:
    """Match a POSIX path against an fnmatch-style glob respecting '/' boundaries.

    '*', '?', and '[...]' (fnmatch '[!...]' negation) match within one path segment and
    never cross '/'. A standalone '**' segment matches zero or more path segments,
    except a trailing '/**' requires at least one child segment.
    """
    if pattern.endswith("/"):
        pattern = pattern + "**"
    pat_parts = pattern.split("/")
    path_parts = path.split("/")
    trailing_double_star = len(pat_parts) > 1 and pat_parts[-1] == "**"

    @cache
    def _match(pi: int, si: int) -> bool:
        if pi == len(pat_parts):
            return si == len(path_parts)
        seg = pat_parts[pi]
        if seg == "**":
            if pi == len(pat_parts) - 1:
                return si < len(path_parts) if trailing_double_star else True
            return _match(pi + 1, si) or (si < len(path_parts) and _match(pi, si + 1))
        if si >= len(path_parts) or not fnmatch.fnmatchcase(path_parts[si], seg):
            return False
        return _match(pi + 1, si + 1)

    return _match(0, 0)


def _ownership_repo_files(check: Checker) -> set[str]:
    """Return repo-relative POSIX paths from git ls-files, or by walking root outside git."""
    in_git = getattr(check, "in_git_repo", None)
    if in_git is True:
        return set(check.tracked)
    if in_git is None:
        if check.tracked:
            return set(check.tracked)
        probe = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            check=False,
            cwd=check.root,
            capture_output=True,
            text=True,
        )
        if probe.returncode == 0:
            return set(check.tracked)
    files: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(check.root):
        dirnames[:] = sorted(d for d in dirnames if d != ".git")
        for fname in sorted(filenames):
            files.add((Path(dirpath) / fname).relative_to(check.root).as_posix())
    return files


def _classify_ownership_entry(check: Checker, entry: str, repo_files: set[str]) -> str:
    """Classify a normalized ownership entry as 'glob', 'dir', or 'literal'."""
    if entry not in repo_files and GLOB_CHARS.search(entry):
        return "glob"
    if entry.endswith("/") or (check.root / entry).is_dir():
        return "dir"
    return "literal"


def _expand_ownership_entry(entry: str, kind: str, universe: list[str]) -> set[str]:
    """Expand a glob or directory entry against the sorted universe; literals keep {entry}."""
    if kind == "literal":
        return {entry}
    if kind == "dir":
        prefix = "" if entry in (".", "./") else entry.rstrip("/") + "/"
        return {p for p in universe if p.startswith(prefix)}
    return {p for p in universe if _glob_matches(entry, p)}


def _blocked_ancestors(
    tasks: dict[Path, str], ordered_paths: list[Path]
) -> dict[str, set[str]]:
    """Build transitive Blocked-by ancestor map keyed by task stem."""
    id_map = _task_id_map(tasks)
    direct_blockers: dict[str, set[str]] = {}
    for path in ordered_paths:
        dep_section = ceo.parse_dependencies_section(tasks[path])
        blockers = ceo.parse_blockers(dep_section)
        direct_blockers[path.stem] = {id_map.get(b, b) for b in blockers}
    ancestors: dict[str, set[str]] = {}
    for stem, blockers_set in direct_blockers.items():
        seen: set[str] = set()
        stack = list(blockers_set)
        while stack:
            cur = stack.pop()
            if cur in seen or cur == stem:
                continue
            seen.add(cur)
            stack.extend(direct_blockers.get(cur, ()))
        ancestors[stem] = seen
    return ancestors


def _emit_pair_ownership_problems(
    check: Checker,
    task_a: str,
    entries_a: list[tuple[str, str, set[str]]],
    task_b: str,
    entries_b: list[tuple[str, str, set[str]]],
) -> None:
    """Report R-OWN for overlapping literal or expanded entries between two parallel tasks."""
    literal_shared: list[str] = []
    expanded_conflicts: list[tuple[str, str, str]] = []
    for entry_a, kind_a, set_a in entries_a:
        for entry_b, kind_b, set_b in entries_b:
            if kind_a == "literal" and kind_b == "literal":
                if entry_a == entry_b and entry_a not in literal_shared:
                    literal_shared.append(entry_a)
                continue
            overlap = sorted(set_a & set_b)
            if overlap:
                expanded_conflicts.append((entry_a, entry_b, overlap[0]))
    if literal_shared:
        check.problem(
            f"{task_a}:Ownership",
            f"R-OWN {task_a} and {task_b} both own {', '.join(literal_shared)} with no Blocked by path between them",
        )
    for entry_a, entry_b, shared_path in expanded_conflicts:
        check.problem(
            f"{task_a}:Ownership",
            f"R-OWN {task_a} and {task_b} both own {shared_path} (via {entry_a} and {entry_b}) with no Blocked by path between them",
        )


def check_exclusive_ownership(check: Checker, tasks: dict[Path, str]) -> None:
    """Fail with R-OWN when parallel tasks without a Blocked by path claim overlapping Allowed files.

    Globs ('*', '?', '[') and directories (trailing '/' or existing repository directory)
    expand deterministically against tracked files (or walked tree outside git) plus every
    literal entry of every task. Matching respects '/' boundaries ('*' does not cross '/';
    standalone '**' segments match zero or more segments).
    """
    ordered_paths = sorted(tasks.keys(), key=lambda p: p.stem)
    ancestors = _blocked_ancestors(tasks, ordered_paths)
    repo_files = _ownership_repo_files(check)
    raw_entries = {
        path.stem: _allowed_ownership_paths(tasks[path]) for path in ordered_paths
    }
    classified = {
        stem: [
            (entry, _classify_ownership_entry(check, entry, repo_files))
            for entry in entries
        ]
        for stem, entries in raw_entries.items()
    }
    all_literals = {
        entry
        for items in classified.values()
        for entry, kind in items
        if kind == "literal"
    }
    universe = sorted(repo_files | all_literals)
    expanded = {
        stem: [
            (entry, kind, _expand_ownership_entry(entry, kind, universe))
            for entry, kind in items
        ]
        for stem, items in classified.items()
    }
    stems = [p.stem for p in ordered_paths]
    for idx, task_a in enumerate(stems):
        for task_b in stems[idx + 1 :]:
            if task_b in ancestors[task_a] or task_a in ancestors[task_b]:
                continue
            _emit_pair_ownership_problems(
                check, task_a, expanded[task_a], task_b, expanded[task_b]
            )


def check_duplicate_new_claims(check: Checker, tasks: dict[Path, str]) -> None:
    """Reject duplicate (new) Allowed or Evidence path claims across multiple tasks."""
    new_owners: dict[str, list[str]] = {}
    for path, text in tasks.items():
        stem = path.stem
        for entry in tc.parse_allowed_files(text):
            if entry.new:
                norm = _normalize_rel_claim(entry.pattern)
                owners = new_owners.setdefault(norm, [])
                if stem not in owners:
                    owners.append(stem)
        for entry in tc.parse_evidence_files(text):
            if entry.new:
                norm = _normalize_rel_claim(entry.pattern)
                owners = new_owners.setdefault(norm, [])
                if stem not in owners:
                    owners.append(stem)
    for pattern, owners in sorted(new_owners.items()):
        if len(owners) > 1:
            check.problem(
                f"{owners[0]}:Files",
                f"duplicate (new) claim for {pattern} across multiple tasks ({', '.join(owners)})",
            )


SEARCH_PROGRAMS = {"grep", "egrep", "fgrep", "rg", "sed", "awk"}
_PY_INTERPRETER_RE = re.compile(r"python(?:3(?:\.\d+)?)?")
_ENV_ASSIGNMENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=.*")


@dataclass(frozen=True)
class _InterpreterSpec:
    value_flags: frozenset[str]
    inline_flags: frozenset[str]
    module_flags: frozenset[str] = frozenset()
    plus_options: bool = False
    repeatable_inline: bool = False
    subcommand_inline: str | None = None


@dataclass(frozen=True)
class _InterpreterScan:
    filtered_tokens: list[str]
    script_idx: int | None
    module_idx: int | None


_INTERPRETER_SPECS: Mapping[str, _InterpreterSpec] = {
    "python": _InterpreterSpec(
        value_flags=frozenset({"-W", "-X", "-Q", "--check-hash-based-pycs"}),
        inline_flags=frozenset({"-c"}),
        module_flags=frozenset({"-m"}),
    ),
    "shell": _InterpreterSpec(
        value_flags=frozenset({"-o", "+o", "-O", "+O", "--rcfile", "--init-file"}),
        inline_flags=frozenset({"-c"}),
        plus_options=True,
    ),
    "node": _InterpreterSpec(
        value_flags=frozenset(
            {
                "-r",
                "--require",
                "--import",
                "--loader",
                "--experimental-loader",
                "-C",
                "--conditions",
                "--input-type",
                "--env-file",
                "--env-file-if-exists",
                "--watch-path",
                "--diagnostic-dir",
                "--redirect-warnings",
                "--openssl-config",
                "--icu-data-dir",
                "--title",
            }
        ),
        inline_flags=frozenset({"-e", "--eval", "-p", "--print"}),
        repeatable_inline=True,
    ),
    "ruby": _InterpreterSpec(
        value_flags=frozenset({"-I", "-r", "-C", "-E", "-F", "-K"}),
        inline_flags=frozenset({"-e"}),
        repeatable_inline=True,
    ),
    "perl": _InterpreterSpec(
        value_flags=frozenset({"-I", "-M", "-m", "-F"}),
        inline_flags=frozenset({"-e", "-E"}),
        repeatable_inline=True,
    ),
    "deno": _InterpreterSpec(
        value_flags=frozenset(
            {
                "-c",
                "--config",
                "--import-map",
                "--lock",
                "--cert",
                "--location",
                "--seed",
                "--v8-flags",
            }
        ),
        inline_flags=frozenset(),
        subcommand_inline="eval",
    ),
}


def _interpreter_family(token: str) -> str | None:
    name = Path(token).name
    if _PY_INTERPRETER_RE.fullmatch(name):
        return "python"
    if name in ("sh", "bash", "zsh", "dash", "ksh"):
        return "shell"
    if name in ("node", "deno", "ruby", "perl"):
        return name
    return None


def _unwrap_launcher_index(tokens: Sequence[str]) -> int:
    """Index of the underlying command token past leading env/uv/poetry/npx/fvm launchers."""
    idx = 0
    n = len(tokens)
    while idx < n:
        if _ENV_ASSIGNMENT_RE.fullmatch(tokens[idx]):
            idx += 1
            continue
        head = Path(tokens[idx]).name
        if head == "env":
            idx += 1
            while idx < n:
                tok = tokens[idx]
                if tok == "--":
                    idx += 1
                    break
                if (
                    tok in ("-u", "--unset", "-C", "--chdir", "-S", "--split-string")
                    and idx + 1 < n
                ):
                    idx += 2
                elif tok.startswith("-") or _ENV_ASSIGNMENT_RE.fullmatch(tok):
                    idx += 1
                else:
                    break
            continue
        if head in ("uv", "poetry"):
            scan, seen_run = idx + 1, False
            while scan < n:
                tok = tokens[scan]
                if not seen_run and tok == "run":
                    seen_run = True
                    scan += 1
                elif tok == "--":
                    scan += 1
                    break
                elif not tok.startswith("-"):
                    break
                elif tok in _PY_WRAPPER_VALUE_FLAGS and scan + 1 < n:
                    scan += 2
                else:
                    scan += 1
            if not seen_run:
                break
            idx = scan
            continue
        if head == "npx":
            scan = idx + 1
            while scan < n:
                tok = tokens[scan]
                if tok == "--":
                    scan += 1
                    break
                if tok in ("-p", "--package", "-c", "--call") and scan + 1 < n:
                    scan += 2
                elif tok.startswith("-"):
                    scan += 1
                else:
                    break
            idx = scan
            continue
        if head == "fvm":
            idx += 1
            if idx < n and tokens[idx] == "exec":
                idx += 1
            continue
        break
    return idx


def _scan_python_short_cluster(
    tokens: Sequence[str],
    idx: int,
    spec: _InterpreterSpec,
    kept: list[str],
) -> tuple[int, int | None, bool]:
    tok = tokens[idx]
    flags = tok[1:]
    for pos, ch in enumerate(flags):
        is_last = pos == len(flags) - 1
        if f"-{ch}" in spec.value_flags:
            kept.append(tok)
            if is_last and idx + 1 < len(tokens):
                kept.append(tokens[idx + 1])
                return idx + 2, None, False
            return idx + 1, None, False
        if ch == "c":
            kept.extend(tokens[idx + 2 if is_last else idx + 1 :])
            return len(tokens), None, True
        if ch == "m":
            kept.append(tok)
            mod_idx = idx + 1 if is_last and idx + 1 < len(tokens) else None
            kept.extend(tokens[idx + 1 :])
            return len(tokens), mod_idx, True
    kept.append(tok)
    return idx + 1, None, False


def _scan_shell_short_cluster(
    tokens: Sequence[str],
    idx: int,
    kept: list[str],
) -> tuple[int, bool]:
    tok = tokens[idx]
    flags = tok[1:]
    if tok.startswith("+"):
        kept.append(tok)
        if flags.isalpha() and flags.endswith(("o", "O")) and idx + 1 < len(tokens):
            kept.append(tokens[idx + 1])
            return idx + 2, False
        return idx + 1, False
    if tok.startswith("-c="):
        kept.extend(tokens[idx + 1 :])
        return len(tokens), True
    if flags.isalpha():
        has_o = "o" in flags or "O" in flags
        if "c" in flags and has_o:
            kept.append(tok)
            if idx + 1 < len(tokens):
                kept.append(tokens[idx + 1])
            kept.extend(tokens[idx + 3 :])
            return len(tokens), True
        if "c" in flags:
            kept.extend(tokens[idx + 2 :])
            return len(tokens), True
        if flags.endswith(("o", "O")):
            kept.append(tok)
            if idx + 1 < len(tokens):
                kept.append(tokens[idx + 1])
                return idx + 2, False
            return idx + 1, False
    kept.append(tok)
    return idx + 1, False


def _scan_interpreter_prefix(
    tokens: Sequence[str], interpreter_idx: int = 0
) -> _InterpreterScan:
    """Scan an interpreter's option prefix, stripping inline code and locating any script or `-m` module."""
    if interpreter_idx < 0 or interpreter_idx >= len(tokens):
        return _InterpreterScan(list(tokens), None, None)
    family = _interpreter_family(tokens[interpreter_idx])
    if family is None:
        return _InterpreterScan(list(tokens), None, None)
    spec = _INTERPRETER_SPECS[family]
    kept = list(tokens[: interpreter_idx + 1])
    idx = interpreter_idx + 1
    n = len(tokens)
    saw_inline = False
    script_idx: int | None = None
    module_idx: int | None = None

    while idx < n:
        tok = tokens[idx]
        if tok == "--":
            kept.append(tok)
            if not saw_inline and idx + 1 < n:
                script_idx = idx + 1
            kept.extend(tokens[idx + 1 :])
            break
        if tok in spec.module_flags:
            kept.append(tok)
            if idx + 1 < n:
                module_idx = idx + 1
                kept.extend(tokens[idx + 1 :])
            break
        if tok in spec.inline_flags:
            idx = min(idx + 2, n)
            if not spec.repeatable_inline:
                kept.extend(tokens[idx:])
                break
            saw_inline = True
            continue
        if "=" in tok and tok.split("=", 1)[0] in spec.inline_flags:
            idx += 1
            if not spec.repeatable_inline:
                kept.extend(tokens[idx:])
                break
            saw_inline = True
            continue
        if tok in spec.value_flags:
            kept.append(tok)
            if idx + 1 < n:
                kept.append(tokens[idx + 1])
                idx += 2
            else:
                idx += 1
            continue
        if tok.startswith("--"):
            kept.append(tok)
            idx += 1
            continue
        if (tok.startswith("-") and len(tok) > 1) or (
            spec.plus_options and tok.startswith("+") and len(tok) > 1
        ):
            if family == "python":
                idx, module_idx, done = _scan_python_short_cluster(
                    tokens, idx, spec, kept
                )
                if done:
                    break
                continue
            if family == "shell":
                idx, done = _scan_shell_short_cluster(tokens, idx, kept)
                if done:
                    break
                continue
            if (
                tok.startswith("-")
                and len(tok) > 2
                and tok[1:].isalpha()
                and f"-{tok[-1]}" in spec.inline_flags
                and all(
                    f"-{ch}" not in spec.value_flags
                    and f"-{ch}" not in spec.inline_flags
                    for ch in tok[1:-1]
                )
            ):
                idx = min(idx + 2, n)
                if not spec.repeatable_inline:
                    kept.extend(tokens[idx:])
                    break
                saw_inline = True
                continue
            kept.append(tok)
            idx += 1
            continue
        if spec.subcommand_inline is not None and tok == spec.subcommand_inline:
            kept.append(tok)
            idx += 1
            while idx < n and tokens[idx].startswith("-") and tokens[idx] != "--":
                kept.append(tokens[idx])
                idx += 1
            if idx < n and tokens[idx] == "--":
                kept.append(tokens[idx])
                idx += 1
            if idx < n:
                kept.extend(tokens[idx + 1 :])
            break
        script_idx = None if saw_inline else idx
        kept.extend(tokens[idx:])
        break

    return _InterpreterScan(kept, script_idx, module_idx)


def _split_subcommands(tokens: list[str]) -> list[list[str]]:
    subcommands: list[list[str]] = []
    current: list[str] = []
    for token in tokens:
        if token in tc.CONTROL_TOKENS:
            if current:
                subcommands.append(current)
                current = []
        else:
            current.append(token)
    if current:
        subcommands.append(current)
    return subcommands


def _drop_inline_code(tokens: Sequence[str], interpreter_idx: int = 0) -> list[str]:
    """Remove each `-c`/`-e` inline-code payload: it is program text, not a path.

    Only the interpreter's own option prefix is filtered. The script filename, `-m`, or any
    other first positional token ends it: what follows is that program's arguments, whose
    `-c <config>` is a real path.
    """
    return _scan_interpreter_prefix(tokens, interpreter_idx).filtered_tokens


def command_paths(command: str) -> tuple[list[str], str | None]:
    """Path-like tokens of a command, and its executable when that is a bare name."""
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return [], None
    paths: list[str] = []
    subcommands = _split_subcommands(tokens)

    for sub_tokens in subcommands:
        wrapper_dir = registry._extract_monorepo_dir_wrapper(sub_tokens)
        interp_idx = _unwrap_launcher_index(sub_tokens)
        unwrapped = list(sub_tokens[interp_idx:])
        prog = Path(unwrapped[0]).name if unwrapped else ""

        tokens_to_scan = list(sub_tokens)
        if prog in SEARCH_PROGRAMS and len(unwrapped) > 1:
            pattern_idx: int | None = None
            for idx, tok in enumerate(sub_tokens):
                if tok in ("-e", "--regexp") and idx + 1 < len(sub_tokens):
                    pattern_idx = idx + 1
                    break
            if pattern_idx is None:
                has_f = any(tok in ("-f", "--file") for tok in sub_tokens)
                if not has_f:
                    for idx in range(interp_idx + 1, len(sub_tokens)):
                        tok = sub_tokens[idx]
                        if not tok.startswith("-"):
                            pattern_idx = idx
                            break
            if pattern_idx is not None:
                tokens_to_scan = [
                    t for i, t in enumerate(sub_tokens) if i != pattern_idx
                ]
        if _interpreter_family(prog) is not None:
            tokens_to_scan = _drop_inline_code(tokens_to_scan, interp_idx)

        for token in tokens_to_scan:
            value = (
                token.split("=", 1)[1]
                if token.startswith("-") and "=" in token
                else token
            )
            if (
                "/" in value
                and not value.startswith("-")
                and not re.search(r"[*$]|://", value)
            ):
                clean_path = value.split("::", 1)[0]
                if clean_path.startswith("/"):
                    paths.append(posixpath.normpath(clean_path))
                else:
                    norm_rel = clean_path.removeprefix("./")
                    paths.append(
                        _resolve_target_with_wrapper_dir(norm_rel, wrapper_dir)
                        if wrapper_dir
                        else norm_rel
                    )

    program = tc.strip_wrappers([t for t in tokens if t not in tc.CONTROL_TOKENS])
    first = program[0] if program else None
    return paths, first if first and "/" not in first else None


def check_grounding(
    check: Checker,
    stem: str,
    text: str,
    rows: list[Any],
    created: set[str],
    *,
    skip_placeholder_paths: bool = False,
) -> None:
    for context in tc.parse_read_only_context(text):
        if not (check.root / context).exists() and not any(
            tc.path_matches(p, context) or tc.path_matches(context, p) for p in created
        ):
            check.problem(
                f"{stem}:Files",
                f"Read-only context {context} does not exist and is not (new) in any task",
            )
    for row in rows:
        try:
            lexer = shlex.shlex(row.command, posix=True, punctuation_chars=True)
            lexer.whitespace_split = True
            cmd_tokens = list(lexer)
        except ValueError:
            cmd_tokens = []
        for sub in _split_subcommands(cmd_tokens):
            if sub and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=.*", sub[0]):
                check.problem(
                    f"{stem}:{row.id}",
                    f"inline environment assignment '{sub[0]}' must be prefixed with 'env' (e.g. 'env {sub[0]} ...')",
                )
        paths, executable = command_paths(row.command)
        for path in paths:
            if skip_placeholder_paths and (
                "{skills_dir}" in path or "{base_ref}" in path
            ):
                continue
            if (
                not (check.root / path).exists()
                and not check.ignored(path)
                and not any(
                    tc.path_matches(p, path) or tc.path_matches(path, p)
                    for p in created
                )
            ):
                check.problem(
                    f"{stem}:{row.id}",
                    f"{path} does not exist, is not ignored by git and is not (new) in any task",
                )
        if (
            executable
            and executable != "d3nexus"
            and "=" not in executable
            and shutil.which(executable) is None
        ):
            check.warnings.append(
                f"warning: {stem}:{row.id}: executable {executable} not found on PATH"
            )


@dataclass
class _ParserModel:
    """The options and subcommands one argparse parser accepts, as its `add_*` calls declare them."""

    options: set[str] = field(default_factory=set)
    arity: dict[str, int] = field(
        default_factory=dict
    )  # option -> values it consumes; absent: none known
    children: dict[str, _ParserModel] = field(default_factory=dict)
    opaque: bool = (
        False  # filled in dynamically: no option of this parser can be judged
    )


@dataclass
class _Subparsers:
    parent: _ParserModel


_PARSER_BUILDER_METHODS = frozenset({"add_argument", "add_subparsers", "add_parser"})
_VALUELESS_ACTIONS = frozenset(
    {
        "store_true",
        "store_false",
        "store_const",
        "append_const",
        "count",
        "help",
        "version",
        "BooleanOptionalAction",
    }
)
_PARSE_KNOWN_METHODS = frozenset(
    {"parse_known_args", "parse_intermixed_args", "parse_known_intermixed_args"}
)


def _trailing_name(node: ast.AST) -> str:
    """`argparse.ArgumentParser` -> `ArgumentParser`; the call target's last identifier."""
    if isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


def _str_constant(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _option_arity(node: ast.Call) -> int:
    """Values one occurrence of an `add_argument` option consumes: 1 by default, 0 for flag actions or a variable `nargs`."""
    arity = 1
    for kw in node.keywords:
        if kw.arg == "action" and (
            (_str_constant(kw.value) or _trailing_name(kw.value)) in _VALUELESS_ACTIONS
        ):
            return 0
        if kw.arg == "nargs":
            count = kw.value.value if isinstance(kw.value, ast.Constant) else None
            arity = count if isinstance(count, int) else 0
    return arity


class _ArgparseModeler:
    """Runs a script's top-level code abstractly, following the calls that build its parsers."""

    MAX_INLINE_CALLS = 400

    def __init__(self, tree: ast.Module) -> None:
        self.tree = tree
        self.functions = {
            node.name: node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef)
        }
        self.parser_classes = {"ArgumentParser"}
        grew = True
        while grew:
            grew = False
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.ClassDef)
                    and node.name not in self.parser_classes
                    and any(
                        _trailing_name(base) in self.parser_classes
                        for base in node.bases
                    )
                ):
                    self.parser_classes.add(node.name)
                    grew = True
        self.relevant = self._parser_building_functions()
        self.constructed: list[_ParserModel] = []
        self.derived: set[int] = (
            set()
        )  # ids of subcommand parsers and `parents=` parsers
        self.returned: Any = None
        self.budget = self.MAX_INLINE_CALLS
        self.stack: list[str] = []

    def _parser_building_functions(self) -> set[str]:
        def calls(func: ast.FunctionDef) -> set[str]:
            return {
                _trailing_name(node)
                for node in ast.walk(func)
                if isinstance(node, ast.Call)
            }

        names = {
            name
            for name, func in self.functions.items()
            if calls(func) & (_PARSER_BUILDER_METHODS | self.parser_classes)
        }
        grew = True
        while grew:
            grew = False
            for name, func in self.functions.items():
                if name not in names and calls(func) & names:
                    names.add(name)
                    grew = True
        return names

    def model(self) -> _ParserModel | None:
        """The one root parser the script builds, or None when it cannot be told."""
        env: dict[str, Any] = {}
        for stmt in self.tree.body:
            self._exec(stmt, env)
        roots = [m for m in self.constructed if id(m) not in self.derived]
        if self.budget < 0:
            return None
        if len(roots) > 1:
            roots = [m for m in roots if m.children]
        return roots[0] if len(roots) == 1 else None

    def _exec(self, node: ast.stmt, env: dict[str, Any]) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            value = self._evaluate(node.value, env)
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name) and value is not None:
                    env[target.id] = value
        elif isinstance(node, ast.Return) and node.value is not None:
            self.returned = self._evaluate(node.value, env)
        elif isinstance(node, ast.Expr):
            self._evaluate(node.value, env)
        elif isinstance(node, ast.Raise) and node.exc is not None:
            self._evaluate(node.exc, env)
        else:
            for name in ("body", "orelse", "finalbody"):
                for child in getattr(node, name, []):
                    self._exec(child, env)
            for handler in getattr(node, "handlers", []):
                for child in handler.body:
                    self._exec(child, env)

    def _evaluate(self, node: ast.AST, env: dict[str, Any]) -> Any:
        if isinstance(node, ast.Name):
            return env.get(node.id)
        if not isinstance(node, ast.Call):
            return None
        func = node.func
        receiver = (
            self._evaluate(func.value, env) if isinstance(func, ast.Attribute) else None
        )
        args = [self._evaluate(arg, env) for arg in node.args]
        kwargs = {
            kw.arg: self._evaluate(kw.value, env)
            for kw in node.keywords
            if kw.arg and kw.arg != "parents"
        }
        name = _trailing_name(func)
        if isinstance(receiver, _ParserModel):
            return self._parser_method(receiver, name, node)
        if isinstance(receiver, _Subparsers):
            return (
                self._add_parser(receiver, node, env) if name == "add_parser" else None
            )
        if name in self.parser_classes:
            model = _ParserModel()
            self.constructed.append(model)
            self._inherit(model, node, env)
            return model
        if isinstance(func, ast.Name) and func.id in self.relevant:
            return self._inline(func.id, node, args, kwargs, env)
        for value in (
            *args,
            *kwargs.values(),
        ):  # a callee we cannot read may add options
            if isinstance(value, _ParserModel):
                value.opaque = True
            elif isinstance(value, _Subparsers):
                value.parent.opaque = True
        return None

    def _parser_method(self, model: _ParserModel, name: str, node: ast.Call) -> Any:
        if name == "add_argument":
            self._add_argument(model, node)
        elif name == "add_subparsers":
            return _Subparsers(model)
        elif name in ("add_argument_group", "add_mutually_exclusive_group"):
            return model
        elif name in _PARSE_KNOWN_METHODS:
            model.opaque = True  # unknown options are tolerated at runtime
        return None

    @staticmethod
    def _add_argument(model: _ParserModel, node: ast.Call) -> None:
        names = [_str_constant(arg) for arg in node.args]
        if any(name is None for name in names):
            model.opaque = True
            return
        flags = [name for name in names if name and name.startswith("-")]
        model.options.update(flags)
        if (arity := _option_arity(node)) > 0:
            model.arity.update(dict.fromkeys(flags, arity))
        for kw in node.keywords:
            if kw.arg == "nargs" and (
                _trailing_name(kw.value) == "REMAINDER"
                or _str_constant(kw.value) == "..."
            ):
                model.opaque = True
            elif (
                kw.arg == "action"
                and _trailing_name(kw.value) == "BooleanOptionalAction"
            ):
                model.options.update(
                    f"--no-{f[2:]}" for f in flags if f.startswith("--")
                )

    def _add_parser(
        self, subparsers: _Subparsers, node: ast.Call, env: dict[str, Any]
    ) -> _ParserModel:
        child = _ParserModel()
        self.derived.add(id(child))
        name = _str_constant(node.args[0]) if node.args else None
        if name is None:
            subparsers.parent.opaque = True
        else:
            subparsers.parent.children[name] = child
        for kw in node.keywords:
            if kw.arg != "aliases":
                continue
            aliases = (
                kw.value.elts if isinstance(kw.value, (ast.List, ast.Tuple)) else []
            )
            for alias in map(_str_constant, aliases):
                if alias is None:
                    subparsers.parent.opaque = True
                else:
                    subparsers.parent.children[alias] = child
        self._inherit(child, node, env)
        return child

    def _inherit(
        self, model: _ParserModel, node: ast.Call, env: dict[str, Any]
    ) -> None:
        for kw in node.keywords:
            if kw.arg != "parents":
                continue
            elements = (
                kw.value.elts
                if isinstance(kw.value, (ast.List, ast.Tuple))
                else [kw.value]
            )
            for element in elements:
                parent = self._evaluate(element, env)
                if isinstance(parent, _ParserModel):
                    model.options |= parent.options
                    model.arity.update(parent.arity)
                    model.opaque = model.opaque or parent.opaque
                    self.derived.add(id(parent))
                else:
                    model.opaque = True

    def _inline(
        self,
        name: str,
        node: ast.Call,
        args: list[Any],
        kwargs: dict[str, Any],
        env: dict[str, Any],
    ) -> Any:
        self.budget -= 1
        if name in self.stack or self.budget < 0:
            return None
        func = self.functions[name]
        params = [arg.arg for arg in func.args.posonlyargs + func.args.args]
        local = {
            param: value for param, value in zip(params, args) if value is not None
        }
        local.update({k: v for k, v in kwargs.items() if k in params and v is not None})
        self.stack.append(name)
        self.returned = None
        for stmt in func.body:
            self._exec(stmt, local)
        result, self.returned = self.returned, None
        self.stack.pop()
        return result


@cache
def _argparse_model(script: str) -> _ParserModel | None:
    """Static argparse model of a script; None when it cannot be read or its parser cannot be told."""
    try:
        tree = ast.parse(Path(script).read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError):
        return None
    return _ArgparseModeler(tree).model()


_SCRIPT_TOKEN_RE = re.compile(r"[\w$./{}-]+\.py")
_KIT_VAR_PREFIXES = ("${D3NEXUS_KIT}/", "$D3NEXUS_KIT/")
_OPTION_RE = re.compile(r"--[A-Za-z][\w-]*")


def _resolve_kit_script(check: Checker, token: str) -> Path | None:
    """The kit-owned script a command token names, or None for a project script or an unknown name."""
    kit_prefix = next((p for p in _KIT_VAR_PREFIXES if token.startswith(p)), None)
    in_kit = check.root.resolve() == KIT_ROOT
    if kit_prefix:
        candidates = [KIT_ROOT / token[len(kit_prefix) :]]
    elif "$" in token:
        return None
    elif "/" not in token:
        if not in_kit and any(
            tracked == token or tracked.endswith("/" + token)
            for tracked in check.tracked
        ):
            return None
        candidates = sorted(
            {
                *KIT_ROOT.glob(f"skills/*/resources/scripts/{token}"),
                *KIT_ROOT.glob(f"scripts/{token}"),
            }
        )
        candidates = candidates if len(candidates) == 1 else []
    else:
        rel = token.removeprefix("./")
        if (
            not rel.startswith(("scripts/", "skills/"))
            or Path(rel).parent.name != "scripts"
        ):
            return None
        if not in_kit and (check.root / rel).is_file():
            return None
        candidates = [KIT_ROOT / rel]
    for path in candidates:
        resolved = path.resolve()
        if resolved.is_file() and resolved.is_relative_to(KIT_ROOT):
            return resolved
    return None


def _script_invocations(command: str) -> list[tuple[str, list[str]]]:
    """`(script token, arguments after it)` for each subcommand whose program is a `*.py` script, run directly or by an interpreter."""
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        tokens = command.split()
    invocations: list[tuple[str, list[str]]] = []
    for sub in _split_subcommands(tokens):
        program = list(sub[_unwrap_launcher_index(sub) :])
        if not program:
            continue
        rest = program[1:]
        if _interpreter_family(program[0]) is not None:
            scan = _scan_interpreter_prefix(program, 0)
            if scan.script_idx is None:
                continue
            program = program[scan.script_idx :]
            rest = program[1:]
        if _SCRIPT_TOKEN_RE.fullmatch(program[0]):
            invocations.append((program[0], rest))
    return invocations


def _decisions_code(text: str) -> list[str]:
    """Inline code spans and fenced lines (backslash continuations joined) of `## Decisions Already Made`."""
    commands: list[str] = []
    fence: str | None = None
    pending = ""
    for line in (tc.section(text, "Decisions Already Made") or "").splitlines():
        marker = tc.FENCE.match(line)
        if marker:
            closes = fence is not None and marker.group(1)[0] == fence[0]
            fence = None if closes else (fence or marker.group(1))
        elif fence is None:
            commands.extend(tc.CODE_SPAN.findall(line))
        elif line.rstrip().endswith("\\"):
            pending += line.rstrip()[:-1] + " "
        else:
            commands.append(pending + line.strip())
            pending = ""
    return commands


_NEGATIVE_NUMBER_RE = re.compile(r"^-(?:\d+\.?|\.\d)\d*(?:[eE][+-]?\d+)?$")


def _is_option_token(token: str, node: _ParserModel) -> bool:
    """Whether `argparse._parse_optional` treats `token` as an option rather than a value."""
    if not token.startswith("-") or token == "-":
        return False
    if token == "--" or token.startswith("--"):
        return True
    if token in node.options or token.split("=", 1)[0] in node.options:
        return True
    return not bool(_NEGATIVE_NUMBER_RE.fullmatch(token))


def _unknown_options(model: _ParserModel, args: Sequence[str]) -> list[tuple[str, str]]:
    """`(option, subcommand path)` for each `--option` the parser level it appears under does not define."""
    node = model
    path: list[str] = []
    unknown: list[tuple[str, str]] = []
    values_left = 0
    for token in args:
        if values_left:
            if not _is_option_token(token, node):
                values_left -= 1
                continue
            values_left = 0
        if token in ("--", "...", "…") or node.opaque:
            break
        if token in node.children:
            node = node.children[token]
            path.append(token)
        elif token.startswith("-") and not token.startswith("--"):
            values_left = node.arity.get(token, 0)
        elif token.startswith("--") and "<" not in token and ">" not in token:
            option = token.split("=", 1)[0]
            if "=" not in token:
                values_left = node.arity.get(option, 0)
            if (
                _OPTION_RE.fullmatch(option)
                and option != "--help"
                and option not in node.options
            ):
                unknown.append((option, " ".join(path)))
    return unknown


def check_kit_script_cli_flags(
    check: Checker, stem: str, text: str, rows: Sequence[Any]
) -> None:
    """Fail `--option`s a kit script's argparse parser does not define, in Verification rows and Decisions code."""
    sources = [(f"{stem}:{row.id}", row.command) for row in rows]
    sources += [(f"{stem}:Decisions", code) for code in _decisions_code(text)]
    reported: set[tuple[str, str]] = set()
    for where, command in sources:
        for token, args in _script_invocations(command):
            script = _resolve_kit_script(check, token)
            model = _argparse_model(str(script)) if script else None
            if script is None or model is None:
                continue
            for option, path in _unknown_options(model, args):
                problem = f"{script.name} {path} does not define option {option}"
                if (where, problem) not in reported:
                    reported.add((where, problem))
                    check.problem(where, " ".join(problem.split()))


def check_portable_command(check: Checker, stem: str, row: Any) -> None:
    m = NON_PORTABLE_PATH_RE.search(row.command)
    if m:
        check.problem(
            f"{stem}:{row.id}",
            f"non-portable path '{m.group(0)}' in command; use 'd3nexus <subcommand>' or '$D3NEXUS_KIT/...'",
        )


def check_pytest_k(check: Checker, stem: str, row: Any) -> None:
    try:
        tokens = shlex.split(row.command)
    except ValueError:
        tokens = row.command.split()
    program = tc.strip_wrappers([t for t in tokens if t not in tc.CONTROL_TOKENS])
    if not program or "pytest" not in program[0]:
        return
    for i, token in enumerate(tokens):
        val: str | None = None
        if token == "-k" and i + 1 < len(tokens):
            val = tokens[i + 1]
        elif token.startswith("-k="):
            val = token.split("=", 1)[1]
        elif token.startswith("-k") and len(token) > 2:
            val = token[2:]
        if val is not None and (
            "::" not in val or not val.split("::", 1)[0].endswith(".py")
        ):
            check.problem(
                f"{stem}:{row.id}",
                f"pytest -k expression must use an exact node ID (<file>::<test>), found: {val!r}",
            )


def is_python_task(text: str, rows: list[Any]) -> bool:
    entries = tc.parse_allowed_files(text)
    for entry in entries:
        pat = entry.pattern.lower()
        if pat.endswith(".py") or pat in (
            "pyproject.toml",
            "setup.py",
            "requirements.txt",
            "pipfile",
        ):
            return True
    tier_b_rows = [r for r in rows if r.phase == "TIER-B"]
    for row in tier_b_rows:
        try:
            tokens = shlex.split(row.command)
        except ValueError:
            tokens = row.command.split()
        if "ruff" in tokens or any("ruff" in t for t in tokens):
            return True
    return False


_PY_TOOL_NAMES = frozenset({"ruff", "mypy", "pyright", "ty", "flake8", "pylint"})
_PY_WRAPPER_VALUE_FLAGS = frozenset(
    {
        "--directory",
        "--project",
        "--python",
        "--config-file",
        "--cache-dir",
        "-C",
        "--extra",
        "--group",
        "--with",
        "-p",
        "--package",
        "-u",
        "--unset",
        "-S",
        "--split-string",
    }
)
_PY_CAP_VALUE_FLAGS = frozenset(
    {
        "--extend-select",
        "--select",
        "--ignore",
        "--extend-ignore",
        "--per-file-ignores",
        "--config",
        "--config-file",
        "-c",
        "--target-version",
        "--line-length",
        "--python-version",
        "--pyproject-toml",
        "--exclude",
        "--extend-exclude",
        "--output-format",
        "--format",
        "--cache-dir",
        "--follow-imports",
        "--python-executable",
        "--python-platform",
        "--package",
        "--module",
        "-m",
        "--custom-typeshed-dir",
        "--venvpath",
        "--typeshedpath",
    }
)


def _cap_tool_prefix(cap: Sequence[str]) -> list[str]:
    """Return runner wrappers, Python tool binary, subcommand, and flags before positional targets."""
    idx = 0
    while idx < len(cap):
        tok = cap[idx]
        if tok in _PY_WRAPPER_VALUE_FLAGS and idx + 1 < len(cap):
            idx += 2
            continue
        tool = Path(tok).name
        if tool not in _PY_TOOL_NAMES:
            idx += 1
            continue
        end = idx + 1
        if (tool == "ruff" and end < len(cap) and cap[end] in ("check", "format")) or (
            tool == "ty" and end < len(cap) and cap[end] == "check"
        ):
            end += 1
        while end < len(cap):
            cur = cap[end]
            if cur == "--":
                break
            if cur in _PY_CAP_VALUE_FLAGS:
                end += 2 if end + 1 < len(cap) else 1
                continue
            if cur.startswith("-"):
                end += 1
                continue
            break
        return list(cap[:end])
    return list(cap[:-1]) if len(cap) > 1 else list(cap)


def _extract_py_positional_targets(tail: Sequence[str]) -> list[str]:
    """Extract non-flag positional path arguments from Python tool arguments."""
    targets: list[str] = []
    idx = 0
    in_positional = False
    while idx < len(tail):
        tok = tail[idx]
        if in_positional:
            targets.append(tok)
            idx += 1
            continue
        if tok == "--":
            in_positional = True
            idx += 1
            continue
        if tok in _PY_CAP_VALUE_FLAGS:
            idx += 2
            continue
        if tok.startswith("-"):
            idx += 1
            continue
        targets.append(tok)
        idx += 1
    return targets


def _resolve_target_with_wrapper_dir(target: str, wrapper_dir: str | None) -> str:
    raw = target.strip().replace("\\", "/")
    if raw.startswith("/"):
        return posixpath.normpath(raw)
    clean = raw.removeprefix("./").rstrip("/")
    if not wrapper_dir:
        return posixpath.normpath(clean) if clean else "."
    norm_wrapper = posixpath.normpath(
        wrapper_dir.strip().replace("\\", "/").removeprefix("./").rstrip("/")
    )
    if clean in ("", "."):
        return norm_wrapper
    has_rel_up = any(part == ".." for part in clean.split("/"))
    if not has_rel_up and (
        clean == norm_wrapper or clean.startswith(norm_wrapper + "/")
    ):
        return posixpath.normpath(clean)
    return posixpath.normpath(f"{norm_wrapper}/{clean}")


def _is_test_path(path: str) -> bool:
    norm = path.strip().strip("`").removeprefix("./")
    parts = Path(norm).parts
    name = Path(norm).name.lower()
    return (
        "tests" in parts
        or "test" in parts
        or "integration_test" in parts
        or name.startswith("test_")
        or name.endswith(
            (
                "_test.py",
                "_test.dart",
                "_test.go",
                "_test.rs",
                ".test.ts",
                ".spec.ts",
                ".test.js",
                ".spec.js",
                "test.kt",
                "tests.swift",
            )
        )
    )


def _target_covers_path(target_tok: str, file_path: str) -> bool:
    clean_tok = target_tok.split("::", 1)[0].strip().removeprefix("./").rstrip("/")
    clean_file = file_path.strip().removeprefix("./")
    if not clean_tok or clean_tok.startswith("-"):
        return False
    if clean_tok in (".", clean_file):
        return True
    if GLOB_CHARS.search(clean_tok) and _glob_matches(clean_tok, clean_file):
        return True
    return clean_file.startswith(clean_tok + "/")


def _extract_downstream_caller_tests(text: str) -> list[str]:
    impact_body: str | None = None
    for heading in (
        "Impact Analysis & Blast Radius",
        "Impact Analysis and Blast Radius",
        "Impact analysis & blast radius",
        "Impact Analysis",
    ):
        impact_body = tc.section(text, heading)
        if impact_body:
            break
    if not impact_body:
        return []
    caller_header = re.compile(
        r"^\s*(?:(?:[-*]|\d+[.)])\s*)?(?:#{3,6}\s*)?\*{0,2}Downstream Callers\*{0,2}\s*:?\s*(.*)$",
        re.IGNORECASE,
    )
    in_callers = False
    caller_chunks: list[str] = []
    for line in impact_body.splitlines():
        m = caller_header.match(line)
        if m:
            in_callers = True
            caller_chunks.append(m.group(1))
            continue
        if in_callers:
            if (
                re.match(r"^\s*#{2,6}\s+", line)
                or re.match(r"^\s*(?:[-*]|\d+[.)])\s+\*\*", line)
                or (
                    line.startswith(("- ", "* "))
                    and not line.startswith(("  - ", "  * "))
                )
            ):
                break
            caller_chunks.append(line)
    caller_tests: list[str] = []
    for chunk in caller_chunks:
        for span in tc.CODE_SPAN.findall(chunk):
            cand = span.split("::", 1)[0].strip().removeprefix("./")
            if (
                cand
                and not GLOB_CHARS.search(cand)
                and _is_test_path(cand)
                and cand not in caller_tests
            ):
                caller_tests.append(cand)
    return caller_tests


def _caller_test_exists(check: Checker, caller_test: str) -> bool:
    if (check.root / caller_test).exists() or check.is_tracked(caller_test):
        return True
    if "/" not in caller_test:
        return any(Path(t).name == caller_test for t in check.tracked)
    return False


_CARGO_TEST_TOKEN = "__cargo_test__:"
_TOML_SECTION_RE = re.compile(r"^\[\[?[^\[\],]+\]\]?$")
_CARGO_TEST_TABLE_RE = re.compile(r"^\[\[\s*test\s*\]\]$")
_CARGO_PATH_FIELD_RE = re.compile(r'^path\s*=\s*["\']([^"\']+)["\']')
_CARGO_AUTOTESTS_FIELD_RE = re.compile(r"^autotests\s*=\s*(true|false)$")
_CARGO_NON_PATH_VALUE_FLAGS = frozenset(
    {
        "--test",
        "--bin",
        "--example",
        "--bench",
        "--profile",
        "-E",
        "--filter-expr",
        "--exclude",
        "--features",
        "-F",
        "--jobs",
        "-j",
        "--target",
        "-p",
        "--package",
    }
)


@dataclass(frozen=True)
class _CargoCrate:
    directory: str
    name: str
    targets: Mapping[str, tuple[str, ...]]


def _parse_cargo_test_targets(cargo_toml: Path) -> dict[str, str | None]:
    """Map each `[[test]]` `name` of one manifest to its explicit normalized `path` (or `None`)."""
    content = _read_text_if_not_binary(cargo_toml)
    if content is None:
        return {}
    targets: dict[str, str | None] = {}
    in_test = False
    name: str | None = None
    path: str | None = None
    for raw_line in content.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        if _TOML_SECTION_RE.match(line):
            if in_test and name:
                targets[name] = (
                    posixpath.normpath(path.replace("\\", "/")).removeprefix("./")
                    if path is not None
                    else None
                )
            in_test = bool(_CARGO_TEST_TABLE_RE.match(line))
            name = path = None
        elif in_test:
            name_m = _CARGO_NAME_FIELD_RE.match(line)
            path_m = _CARGO_PATH_FIELD_RE.match(line)
            name = name_m.group(1).strip() if name_m else name
            path = path_m.group(1).strip() if path_m else path
    if in_test and name:
        targets[name] = (
            posixpath.normpath(path.replace("\\", "/")).removeprefix("./")
            if path is not None
            else None
        )
    return targets


def _parse_cargo_autotests(cargo_toml: Path) -> bool:
    """`False` when the `[package]` table sets `autotests = false`: only `[[test]]` targets then exist."""
    content = _read_text_if_not_binary(cargo_toml)
    if content is None:
        return True
    in_package = False
    for raw_line in content.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        if _TOML_SECTION_RE.match(line):
            sec_m = _CARGO_PACKAGE_SECTION_RE.match(line)
            in_package = bool(sec_m and sec_m.group(1).strip() == "package")
            continue
        if in_package:
            auto_m = _CARGO_AUTOTESTS_FIELD_RE.match(line)
            if auto_m:
                return auto_m.group(1) == "true"
    return True


def _resolve_cargo_crate_targets(
    root: Path,
    directory: str,
    tracked: set[str],
    explicit: Mapping[str, str | None],
    autotests: bool,
) -> dict[str, tuple[str, ...]]:
    prefix = f"{directory}/" if directory else ""
    resolved: dict[str, tuple[str, ...]] = {}
    for name, rel in explicit.items():
        if rel is not None:
            resolved[name] = (posixpath.normpath(f"{prefix}{rel}").removeprefix("./"),)
        else:
            resolved[name] = (
                f"{prefix}tests/{name}.rs",
                f"{prefix}tests/{name}/main.rs",
            )
    if not autotests:
        return resolved

    explicit_paths = {p for paths in resolved.values() for p in paths}
    tests_prefix = f"{prefix}tests/"
    candidates: set[str] = {
        rel for rel in tracked if rel.startswith(tests_prefix) and rel.endswith(".rs")
    }
    tests_dir = (root / directory / "tests") if directory else (root / "tests")
    if tests_dir.is_dir():
        try:
            for child in tests_dir.iterdir():
                if child.is_file() and child.suffix == ".rs":
                    candidates.add(f"{tests_prefix}{child.name}")
                elif child.is_dir() and (child / "main.rs").is_file():
                    candidates.add(f"{tests_prefix}{child.name}/main.rs")
        except OSError:
            pass

    for cand_path in sorted(candidates):
        if cand_path in explicit_paths:
            continue
        parts = cand_path[len(tests_prefix) :].split("/")
        stem_name: str | None = None
        if len(parts) == 1 and parts[0].endswith(".rs"):
            stem_name = parts[0][:-3]
        elif len(parts) == 2 and parts[1] == "main.rs":
            stem_name = parts[0]
        if stem_name and stem_name not in explicit:
            resolved[stem_name] = (*resolved.get(stem_name, ()), cand_path)
    return resolved


def _cargo_crates(check: Checker) -> list[_CargoCrate]:
    """Every tracked Cargo package with its repo-relative directory and resolved integration test targets."""
    crates: list[_CargoCrate] = []
    for rel in sorted(check.tracked):
        if Path(rel).name != "Cargo.toml":
            continue
        manifest = check.root / rel
        name = _parse_cargo_package_name(manifest)
        if name:
            raw_dir = Path(rel).parent.as_posix()
            directory = "" if raw_dir == "." else raw_dir
            crates.append(
                _CargoCrate(
                    directory,
                    name,
                    _resolve_cargo_crate_targets(
                        check.root,
                        directory,
                        check.tracked,
                        _parse_cargo_test_targets(manifest),
                        _parse_cargo_autotests(manifest),
                    ),
                )
            )
    return crates


def _owning_cargo_crate(
    caller_path: str, crates: Sequence[_CargoCrate]
) -> _CargoCrate | None:
    matching = [
        crate
        for crate in crates
        if crate.directory == ""
        or caller_path == crate.directory
        or caller_path.startswith(f"{crate.directory}/")
    ]
    return max(matching, key=lambda c: len(c.directory), default=None)


def _cargo_test_token_covers(
    tok: str, caller_test: str, crates: Sequence[_CargoCrate]
) -> bool:
    """Match `__cargo_test__:<pkg>:<stem>` to a test file via manifest-resolved crate targets."""
    pkg_part, _, stem = tok.removeprefix(_CARGO_TEST_TOKEN).partition(":")
    pkg, _, excl_raw = pkg_part.partition("!")
    excluded = set(filter(None, excl_raw.split(",")))
    selected = [
        crate
        for crate in crates
        if (fnmatch.fnmatchcase(crate.name, pkg) if pkg else True)
        and not any(fnmatch.fnmatchcase(crate.name, ex) for ex in excluded)
    ]
    matched_paths = [
        path
        for crate in selected
        for target_name, paths in crate.targets.items()
        if fnmatch.fnmatchcase(target_name, stem)
        for path in paths
    ]
    norm_caller = posixpath.normpath(
        caller_test.strip().replace("\\", "/")
    ).removeprefix("./")
    if "/" not in caller_test:
        if selected or crates:
            return any(Path(p).name == norm_caller for p in matched_paths)
        return any(
            fnmatch.fnmatchcase(norm_caller, Path(p).name)
            for p in (f"**/tests/{stem}.rs", f"**/tests/{stem}/main.rs")
        )
    if selected or _owning_cargo_crate(norm_caller, crates) is not None:
        return norm_caller in matched_paths
    return any(
        _glob_matches(p, norm_caller)
        for p in (f"**/tests/{stem}.rs", f"**/tests/{stem}/main.rs")
    )


def _token_covers_caller_test(
    tok: str, caller_test: str, crates: Sequence[_CargoCrate] = ()
) -> bool:
    if tok.startswith(_CARGO_TEST_TOKEN):
        return _cargo_test_token_covers(tok, caller_test, crates)
    if _target_covers_path(tok, caller_test):
        return True
    if "/" not in caller_test:
        clean_tok = tok.split("::", 1)[0].strip().removeprefix("./").rstrip("/")
        return Path(clean_tok).name == caller_test
    return False


_TEST_SUBCOMMAND_RUNNERS = frozenset(
    {
        "flutter",
        "dart",
        "cargo",
        "swift",
        "playwright",
        "npm",
        "pnpm",
        "yarn",
        "bun",
        "melos",
        "go",
    }
)


def _cargo_test_invocation(sub: Sequence[str]) -> tuple[str, list[str]] | None:
    """`(runner, args)` when `sub` runs `cargo test` (`test`) or `cargo nextest run` (`nextest`)."""
    unwrapped = registry._strip_command_wrappers(sub)
    while unwrapped and _ENV_ASSIGNMENT_RE.fullmatch(unwrapped[0]):
        unwrapped = unwrapped[1:]
    if not unwrapped or Path(unwrapped[0]).name != "cargo":
        return None
    rest = list(unwrapped[1:])
    if rest and rest[0].startswith("+"):
        rest = rest[1:]
    if rest[:1] == ["test"]:
        return "test", rest[1:]
    if rest[:1] == ["nextest"] and "run" in rest[1:]:
        return "nextest", [tok for tok in rest[1:] if tok != "run"]
    return None


def _cargo_flag_values(
    args: Sequence[str], long_flag: str, short_flag: str = ""
) -> list[str]:
    """Values of `--flag v`, `--flag=v` (and `-f v`) before a `--` separator."""
    values: list[str] = []
    pre_dash = list(args[: args.index("--")] if "--" in args else args)
    for idx, tok in enumerate(pre_dash):
        if tok in (long_flag, short_flag) and idx + 1 < len(pre_dash):
            values.append(pre_dash[idx + 1])
        elif tok.startswith(f"{long_flag}=") or (
            short_flag and tok.startswith(f"{short_flag}=")
        ):
            values.append(tok.split("=", 1)[1])
    return values


def _cargo_test_stem_tokens(sub: Sequence[str]) -> list[str]:
    """One `__cargo_test__:<pkg>:<stem>` token per `--test <stem>` and `-p <pkg>` pair."""
    invocation = _cargo_test_invocation(sub)
    if invocation is None:
        return []
    args = invocation[1]
    packages = [
        pkg.split("@", 1)[0] for pkg in _cargo_flag_values(args, "--package", "-p")
    ]
    excludes = [pkg.split("@", 1)[0] for pkg in _cargo_flag_values(args, "--exclude")]
    excl_suffix = f"!{','.join(excludes)}" if excludes else ""
    return [
        f"{_CARGO_TEST_TOKEN}{pkg}{excl_suffix}:{stem}"
        for stem in _cargo_flag_values(args, "--test")
        for pkg in packages or [""]
    ]


def _extract_command_target_tokens(command: str) -> list[str]:
    tokens: list[str] = []
    for sub in _split_sequential_subcommands(command):
        is_cargo_test = _cargo_test_invocation(sub) is not None
        idx = 0
        past_dash_dash = False
        while idx < len(sub):
            tok = sub[idx]
            if tok == "--":
                past_dash_dash = True
            if is_cargo_test and not past_dash_dash:
                if tok in _CARGO_NON_PATH_VALUE_FLAGS:
                    idx += 2
                    continue
                if (
                    tok.startswith("-")
                    and "=" in tok
                    and tok.split("=", 1)[0] in _CARGO_NON_PATH_VALUE_FLAGS
                ):
                    idx += 1
                    continue
                if tok[:2] in {"-p", "-F", "-j", "-E"} and len(tok) > 2:
                    idx += 1
                    continue
            if (
                tok == "test"
                and idx > 0
                and Path(sub[idx - 1]).name.lower() in _TEST_SUBCOMMAND_RUNNERS
            ):
                has_explicit_target = is_cargo_test or any(
                    not tail_tok.startswith("-")
                    and (
                        "/" in tail_tok
                        or tail_tok in ("test", "tests", "integration_test", ".")
                        or _is_test_path(tail_tok)
                    )
                    for tail_tok in sub[idx + 1 :]
                )
                if has_explicit_target:
                    idx += 1
                    continue
            val = tok.split("=", 1)[1] if tok.startswith("-") and "=" in tok else tok
            tokens.append(val)
            idx += 1
        tokens.extend(_cargo_test_stem_tokens(sub))
    return tokens


def _live_hld_command_tokens(hld_text: str) -> list[str]:
    if not hld_text:
        return []
    tokens: list[str] = []
    for spec in tc.parse_integration_result_specs(hld_text):
        if not spec.live and not spec.needs:
            continue
        tokens.extend(_extract_command_target_tokens(spec.command))
    return tokens


def _is_exempt_device_or_live_caller_test(
    caller_test: str,
    live_hld_tokens: Sequence[str],
    crates: Sequence[_CargoCrate] = (),
) -> bool:
    norm = caller_test.strip().replace("\\", "/").removeprefix("./")
    if "integration_test" in Path(norm).parts:
        return True
    return any(_token_covers_caller_test(tok, norm, crates) for tok in live_hld_tokens)


def check_regression_coverage(
    check: Checker,
    stem: str,
    text: str,
    rows: list[Any],
    *,
    hld_text: str = "",
) -> None:
    """Enforce regression coverage for touched modules and Downstream Callers in Verification."""
    test_rows = [r for r in rows if r.phase in ("GREEN", "REGRESSION", "TIER-C")]
    if not test_rows:
        return

    row_tokens: list[str] = []
    for r in test_rows:
        row_tokens.extend(_extract_command_target_tokens(r.command))

    live_hld_tokens = _live_hld_command_tokens(hld_text)
    crates = (
        _cargo_crates(check)
        if any(t.startswith(_CARGO_TEST_TOKEN) for t in (*row_tokens, *live_hld_tokens))
        else []
    )

    # 1. Every host test file explicitly listed under Downstream Callers must be executed
    for caller_test in _extract_downstream_caller_tests(text):
        if _caller_test_exists(check, caller_test):
            if _is_exempt_device_or_live_caller_test(
                caller_test, live_hld_tokens, crates
            ):
                continue
            if not any(
                _token_covers_caller_test(tok, caller_test, crates)
                for tok in row_tokens
            ):
                check.problem(
                    f"{stem}:Verification",
                    f"Downstream caller test {caller_test} listed in Impact Analysis is not executed in any REGRESSION, GREEN, or TIER-C row",
                )

    # 2. Forbid running ONLY newly created unit test files when existing non-test modules are modified
    allowed = tc.parse_allowed_files(text)
    modifies_existing_prod = any(
        not entry.new and not _is_test_path(entry.pattern) for entry in allowed
    )
    new_test_files = {
        entry.pattern.removeprefix("./")
        for entry in allowed
        if entry.new and _is_test_path(entry.pattern)
    }
    if not modifies_existing_prod or not new_test_files:
        return

    has_regression_phase = any(r.phase == "REGRESSION" for r in rows)
    referenced_test_targets: list[str] = []
    for r in test_rows:
        paths, _ = command_paths(r.command)
        for p in paths:
            if p == (r.expect.results or ""):
                continue
            if _is_test_path(p):
                referenced_test_targets.append(p)
        try:
            toks = shlex.split(r.command)
        except ValueError:
            toks = r.command.split()
        for tok in toks:
            clean = tok.split("::", 1)[0].strip().removeprefix("./").rstrip("/")
            if clean in ("tests", "test", "integration_test") or (
                _is_test_path(clean) and clean not in referenced_test_targets
            ):
                referenced_test_targets.append(clean)

    if (
        referenced_test_targets
        and all(t in new_test_files for t in referenced_test_targets)
        and not has_regression_phase
    ):
        check.problem(
            f"{stem}:Verification",
            "Verification only runs newly created test file(s); add a REGRESSION row (or expand GREEN/TIER-C) covering existing module and Downstream Caller tests",
        )


_SEQUENTIAL_CHAIN_TOKENS = frozenset({"&&", ";"})
_CONDITIONAL_OR_PIPE_TOKENS = frozenset({"||", "|"})


def _split_sequential_subcommands(command: str) -> list[list[str]]:
    """Split a shell command into unconditionally sequenced subcommands (`&&` / `;`).

    Subcommands following `||` (failure-only fallback) or `|` (pipe consumer) are
    excluded until the next `&&` or `;` so conditional/piped tails cannot satisfy
    required static verification gates.
    """
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        tokens = command.split()

    subcommands: list[list[str]] = []
    current: list[str] = []
    skip_until_seq = False
    for token in tokens:
        if token in _SEQUENTIAL_CHAIN_TOKENS:
            if current and not skip_until_seq:
                subcommands.append(current)
            current = []
            skip_until_seq = False
        elif token in _CONDITIONAL_OR_PIPE_TOKENS:
            if current and not skip_until_seq:
                subcommands.append(current)
            current = []
            skip_until_seq = True
        elif not skip_until_seq:
            current.append(token)
    if current and not skip_until_seq:
        subcommands.append(current)
    return subcommands


@dataclass(frozen=True)
class _AllowedPyEntry:
    pattern: str
    root: str
    kind: str  # "glob" or "dir"


def _glob_static_root(pattern: str) -> str:
    norm = pattern.strip().replace("\\", "/").removeprefix("./").rstrip("/")
    if not norm:
        return "."
    parts: list[str] = []
    for seg in norm.split("/"):
        if GLOB_CHARS.search(seg):
            break
        parts.append(seg)
    return "/".join(parts) if parts else "."


def _dir_contains_python(
    repo_root: Path | None,
    rel_dir: str,
    raw_pattern: str = "",
) -> bool:
    pattern_is_py = raw_pattern.strip().lower().endswith(".py")
    if repo_root is None:
        return pattern_is_py
    target = repo_root if rel_dir in ("", ".") else repo_root / rel_dir
    if not target.is_dir():
        return pattern_is_py
    for _, dirnames, filenames in os.walk(target):
        dirnames[:] = [
            d
            for d in dirnames
            if d not in (".git", "__pycache__", ".venv", "venv", "node_modules")
        ]
        for fname in filenames:
            if fname.lower().endswith(".py"):
                return True
    return pattern_is_py


def _collect_allowed_py_entries(
    entries: Sequence[Any], repo_root: Path | None = None
) -> tuple[list[str], list[_AllowedPyEntry]]:
    """Return concrete allowed `.py` paths plus glob/directory Python coverage roots."""
    concrete: list[str] = []
    globs_and_dirs: list[_AllowedPyEntry] = []
    seen_roots: set[tuple[str, str]] = set()
    for entry in entries:
        raw = (
            str(getattr(entry, "pattern", entry))
            .strip()
            .replace("\\", "/")
            .removeprefix("./")
        )
        if not raw:
            continue
        if GLOB_CHARS.search(raw):
            suffix = Path(raw).suffix.lower()
            if raw.lower().endswith(".py") or (
                not suffix
                and _dir_contains_python(repo_root, _glob_static_root(raw), raw)
            ):
                root = _glob_static_root(raw)
                key = (raw, "glob")
                if key not in seen_roots:
                    seen_roots.add(key)
                    globs_and_dirs.append(
                        _AllowedPyEntry(pattern=raw, root=root, kind="glob")
                    )
            continue
        if raw.lower().endswith(".py"):
            if raw not in concrete:
                concrete.append(raw)
            continue
        norm_dir = raw.rstrip("/")
        is_dir = raw.endswith("/") or (
            repo_root is not None and bool(norm_dir) and (repo_root / norm_dir).is_dir()
        )
        if is_dir and _dir_contains_python(repo_root, norm_dir or ".", raw):
            dir_root = norm_dir or "."
            key = (dir_root, "dir")
            if key not in seen_roots:
                seen_roots.add(key)
                globs_and_dirs.append(
                    _AllowedPyEntry(pattern=dir_root, root=dir_root, kind="dir")
                )
    return concrete, globs_and_dirs


def _target_matches_allowed_py_root(target_tok: str, entry: _AllowedPyEntry) -> bool:
    clean_tok = (
        target_tok.split("::", 1)[0]
        .strip()
        .replace("\\", "/")
        .removeprefix("./")
        .rstrip("/")
    )
    if not clean_tok or clean_tok.startswith("-"):
        return False
    if clean_tok == entry.pattern or _target_covers_path(clean_tok, entry.root):
        return True
    if entry.kind == "dir":
        return _target_covers_path(entry.root, clean_tok)
    if _glob_matches(entry.pattern, clean_tok):
        return True
    return "**" in entry.pattern and _target_covers_path(entry.root, clean_tok)


def _strip_command_wrappers(tokens: Sequence[str]) -> list[str]:
    """Reduce a Python tool invocation to its canonical `<tool> <subcommand> <flags>` tokens.

    Drops `uv run` / `poetry run` (with their options), `env VAR=val` and a leading
    `python -m`, and turns a path-qualified tool (`$VENV/bin/ruff`) into its bare name.
    """
    toks = list(tokens)
    while toks:
        head = Path(toks[0]).name
        if head == "env":
            toks = toks[1:]
            while toks and _ENV_ASSIGNMENT_RE.fullmatch(toks[0]):
                toks = toks[1:]
        elif head in ("uv", "poetry"):
            idx, seen_run = 1, False
            while idx < len(toks):
                tok = toks[idx]
                if not seen_run and tok == "run":
                    seen_run = True
                elif not tok.startswith("-"):
                    break
                elif tok in _PY_WRAPPER_VALUE_FLAGS and idx + 1 < len(toks):
                    idx += 1
                idx += 1
            if not seen_run:
                break
            toks = toks[idx:]
        elif _interpreter_family(head) == "python":
            scan = _scan_interpreter_prefix(toks, 0)
            if scan.module_idx is None or scan.module_idx >= len(toks):
                break
            toks = toks[scan.module_idx :]
        else:
            break
    if toks and Path(toks[0]).name in _PY_TOOL_NAMES:
        toks[0] = Path(toks[0]).name
    return toks


def _matches_python_cap(
    cap: list[str],
    command: str,
    *,
    allowed_py: Sequence[str],
    allowed_py_roots: Sequence[_AllowedPyEntry] = (),
    allow_historical_prefix: bool,
) -> bool:
    """Match a Python static capability against sequential subcommands, whatever launcher spells them.

    A subcommand that carries a launcher or qualifier (`uv run`, `env`, `python -m`, a tool path)
    also matches by its canonical form; a bare tool resolved from PATH never does.
    """
    canonical_cap = _strip_command_wrappers(cap)
    cap_dir = registry._extract_monorepo_dir_wrapper(cap)
    for sub in _split_sequential_subcommands(command):
        wrapper_dir = registry._extract_monorepo_dir_wrapper(sub)
        if _matches_python_cap_sub(
            cap,
            sub,
            wrapper_dir,
            allowed_py=allowed_py,
            allowed_py_roots=allowed_py_roots,
            allow_historical_prefix=allow_historical_prefix,
        ):
            return True
        canonical_sub = _strip_command_wrappers(sub)
        if (
            canonical_sub != sub
            and wrapper_dir == cap_dir
            and _matches_python_cap_sub(
                canonical_cap,
                canonical_sub,
                wrapper_dir,
                allowed_py=allowed_py,
                allowed_py_roots=allowed_py_roots,
                allow_historical_prefix=allow_historical_prefix,
            )
        ):
            return True
    return False


def _matches_python_cap_sub(
    cap: list[str],
    sub: list[str],
    wrapper_dir: str | None,
    *,
    allowed_py: Sequence[str],
    allowed_py_roots: Sequence[_AllowedPyEntry],
    allow_historical_prefix: bool,
) -> bool:
    """One subcommand against one capability, supporting scoped Allowed files."""
    if sub == cap or (len(sub) >= len(cap) and sub[: len(cap)] == cap):
        return True
    prefix = _cap_tool_prefix(cap)
    if not (prefix and len(sub) > len(prefix) and sub[: len(prefix)] == prefix):
        return False
    if allow_historical_prefix:
        return True
    if not allowed_py and not allowed_py_roots:
        return False
    pos_targets = _extract_py_positional_targets(sub[len(prefix) :])
    if not pos_targets:
        return False
    resolved_targets = [
        _resolve_target_with_wrapper_dir(t, wrapper_dir) for t in pos_targets
    ]
    if not all(
        any(_target_covers_path(rt, p) for rt in resolved_targets) for p in allowed_py
    ):
        return False
    if not all(
        any(_target_matches_allowed_py_root(rt, entry) for rt in resolved_targets)
        for entry in allowed_py_roots
    ):
        return False
    cap_tail = cap[len(prefix) :]
    cap_tail_norm = {
        tok.strip().replace("\\", "/").removeprefix("./").rstrip("/") or "."
        for tok in _extract_py_positional_targets(cap_tail)
    }
    cap_tail_raw = set(cap_tail)
    return all(
        any(_target_covers_path(rt, p) for p in allowed_py)
        or any(_target_matches_allowed_py_root(rt, entry) for entry in allowed_py_roots)
        or (
            (t.strip().replace("\\", "/").removeprefix("./").rstrip("/") or ".")
            in cap_tail_norm
        )
        or t in cap_tail_raw
        for t, rt in zip(pos_targets, resolved_targets)
    )


def check_python_tier_b(
    check: Checker,
    stem: str,
    rows: list[Any],
    *,
    text: str = "",
    allow_historical_prefix: bool = False,
) -> None:
    tier_b_rows = [r for r in rows if r.phase == "TIER-B"]
    allowed_py, allowed_py_roots = (
        _collect_allowed_py_entries(tc.parse_allowed_files(text), check.root)
        if text
        else ([], [])
    )
    manifest_path = check.root / ".agents" / "quality" / "python-quality.json"
    if manifest_path.exists():
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            check.problem(
                f"{stem}:Verification",
                "malformed .agents/quality/python-quality.json manifest",
            )
            return
        if not isinstance(data, dict):
            check.problem(
                f"{stem}:Verification",
                "invalid python-quality.json manifest: root must be an object",
            )
            return
        capabilities = data.get("capabilities")
        if not isinstance(capabilities, dict):
            check.problem(
                f"{stem}:Verification",
                "invalid python-quality.json manifest: capabilities must be an object",
            )
            return
        lint_cmd = capabilities.get("lint")
        type_check_cmd = capabilities.get("type_check")
        if (
            not isinstance(lint_cmd, list)
            or not lint_cmd
            or not all(isinstance(x, str) for x in lint_cmd)
        ):
            check.problem(
                f"{stem}:Verification",
                "invalid python-quality.json manifest: lint capability missing or invalid",
            )
            return
        if (
            not isinstance(type_check_cmd, list)
            or not type_check_cmd
            or not all(isinstance(x, str) for x in type_check_cmd)
        ):
            check.problem(
                f"{stem}:Verification",
                "invalid python-quality.json manifest: type_check capability missing or invalid",
            )
            return

        has_lint = any(
            _matches_python_cap(
                lint_cmd,
                r.command,
                allowed_py=allowed_py,
                allowed_py_roots=allowed_py_roots,
                allow_historical_prefix=allow_historical_prefix,
            )
            for r in tier_b_rows
        )
        has_type = any(
            _matches_python_cap(
                type_check_cmd,
                r.command,
                allowed_py=allowed_py,
                allowed_py_roots=allowed_py_roots,
                allow_historical_prefix=allow_historical_prefix,
            )
            for r in tier_b_rows
        )
        if not has_lint:
            check.problem(
                f"{stem}:Verification",
                f"Python task missing registered lint capability ({' '.join(lint_cmd)})",
            )
        if not has_type:
            check.problem(
                f"{stem}:Verification",
                f"Python task missing registered type_check capability ({' '.join(type_check_cmd)})",
            )
        if tier_b_rows and text and not allow_historical_prefix:
            _check_python_tier_b_allowed_coverage(check, stem, text, tier_b_rows)
        return

    # Fallback tooling: ruff + (mypy / pyright / ty) across sequential subcommands
    has_ruff = False
    has_type_checker = False
    for r in tier_b_rows:
        for sub in _split_sequential_subcommands(r.command):
            prog = tc.strip_wrappers(list(sub))
            first = Path(prog[0]).name if prog else ""
            if first == "ruff":
                has_ruff = True
            if first in ("mypy", "pyright", "ty"):
                has_type_checker = True

    if not has_ruff or not has_type_checker:
        missing_tools: list[str] = []
        if not has_ruff:
            missing_tools.append("lint (ruff)")
        if not has_type_checker:
            missing_tools.append("type-check (mypy/pyright/ty)")
        check.problem(
            f"{stem}:Verification",
            f"Python task requires TIER-B direct {', '.join(missing_tools)}",
        )
        return

    if text and not allow_historical_prefix:
        _check_python_tier_b_allowed_coverage(check, stem, text, tier_b_rows)


def _check_python_tier_b_allowed_coverage(
    check: Checker,
    stem: str,
    text: str,
    tier_b_rows: list[Any],
) -> None:
    """When Allowed files includes production and test Python files (or multiple production files), ensure TIER-B lint and type-check cover all Allowed .py files."""
    allowed_entries = tc.parse_allowed_files(text)
    allowed_py = [
        entry.pattern.removeprefix("./")
        for entry in allowed_entries
        if entry.pattern.lower().endswith(".py")
        and not GLOB_CHARS.search(entry.pattern)
        and not entry.delete
    ]
    has_test_py = any(_is_test_path(p) for p in allowed_py)
    prod_py = [p for p in allowed_py if not _is_test_path(p)]
    has_new_test_py = any(
        entry.new
        and entry.pattern.lower().endswith(".py")
        and _is_test_path(entry.pattern)
        for entry in allowed_entries
    )
    has_strict_or_format = any(
        "--strict" in r.command or "ruff format" in r.command for r in tier_b_rows
    )
    if not (
        prod_py
        and has_test_py
        and (has_new_test_py or len(prod_py) > 1 or has_strict_or_format)
    ):
        return

    lint_targets: list[str] = []
    type_targets: list[str] = []
    for r in tier_b_rows:
        for sub in _split_sequential_subcommands(r.command):
            wrapper_dir = registry._extract_monorepo_dir_wrapper(sub)
            unwrapped = registry._strip_command_wrappers(sub)
            if not unwrapped:
                continue
            tool = Path(unwrapped[0]).name
            if tool == "ruff":
                tail = (
                    unwrapped[2:]
                    if len(unwrapped) > 1 and unwrapped[1] in ("check", "format")
                    else unwrapped[1:]
                )
                pos = _extract_py_positional_targets(tail)
                resolved = [
                    _resolve_target_with_wrapper_dir(t, wrapper_dir) for t in pos
                ]
                lint_targets.extend(resolved or [wrapper_dir or "."])
            elif tool in ("mypy", "pyright", "ty"):
                tail = (
                    unwrapped[2:]
                    if tool == "ty" and len(unwrapped) > 1 and unwrapped[1] == "check"
                    else unwrapped[1:]
                )
                pos = _extract_py_positional_targets(tail)
                resolved = [
                    _resolve_target_with_wrapper_dir(t, wrapper_dir) for t in pos
                ]
                type_targets.extend(resolved or [wrapper_dir or "."])

    if lint_targets:
        missing_lint = [
            p
            for p in allowed_py
            if not any(_target_covers_path(t, p) for t in lint_targets)
        ]
        if missing_lint:
            check.problem(
                f"{stem}:Verification",
                f"Python task TIER-B lint must cover all Allowed Python files (including test files); missing: {', '.join(missing_lint)}",
            )
    if type_targets:
        missing_type = [
            p
            for p in allowed_py
            if not any(_target_covers_path(t, p) for t in type_targets)
        ]
        if missing_type:
            check.problem(
                f"{stem}:Verification",
                f"Python task TIER-B type-check must cover all Allowed Python files (including test files); missing: {', '.join(missing_type)}",
            )


def check_weak_bdd(check: Checker, source_name: str, text: str) -> None:
    for line_num, line in enumerate(text.splitlines(), start=1):
        m = WEAK_ASSERTION_RE.search(line)
        if m:
            check.problem(
                f"{source_name}:{line_num}", f"weak BDD assertion found: {m.group(0)!r}"
            )


def _read_text_if_not_binary(path: Path) -> str | None:
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in raw[:8192]:
        return None
    return raw.decode("utf-8", errors="replace")


def _python_symbols(content: str) -> set[str]:
    symbols: set[str] = set()
    try:
        tree = ast.parse(content)
    except SyntaxError:
        for m in re.finditer(
            r"^\s*(?:async\s+def|def|class)\s+([A-Za-z_][A-Za-z0-9_]*)",
            content,
            re.MULTILINE,
        ):
            symbols.add(m.group(1))
        return symbols

    def _visit(node: ast.AST, prefix: str = "") -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            symbols.add(node.name)
            qual = f"{prefix}.{node.name}" if prefix else node.name
            symbols.add(qual)
            for child in node.body:
                _visit(child, qual)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    symbols.add(target.id)
                    if prefix:
                        symbols.add(f"{prefix}.{target.id}")
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            symbols.add(node.target.id)
            if prefix:
                symbols.add(f"{prefix}.{node.target.id}")
        elif isinstance(node, (ast.If, ast.Try, ast.With)):
            for subnode in ast.iter_child_nodes(node):
                _visit(subnode, prefix)

    for top_node in tree.body:
        _visit(top_node)
    return symbols


def _collect_anchor_section_bodies(text: str) -> list[str]:
    bodies: list[str] = []
    current_lines: list[str] | None = None
    fence: str | None = None
    for line in text.splitlines():
        marker = tc.FENCE.match(line)
        if marker:
            if fence is None:
                fence = marker.group(1)
            elif marker.group(1)[0] == fence[0] and len(marker.group(1)) >= len(fence):
                fence = None
        elif fence is None and line.startswith("## "):
            if current_lines is not None:
                bodies.append("\n".join(current_lines))
            heading = line[3:].strip().lower()
            current_lines = [] if heading in ANCHOR_SECTIONS else None
            continue
        if current_lines is not None:
            current_lines.append(line)
    if current_lines is not None:
        bodies.append("\n".join(current_lines))
    return bodies


def _strip_matched_path(line: str, pattern: str) -> tuple[bool, str]:
    full_re = re.compile(rf"(?<![\w/.-]){re.escape(pattern)}(?![\w/.-])")
    base_name = Path(pattern).name
    base_re = re.compile(rf"(?<![\w/.-]){re.escape(base_name)}(?![\w/.-])")
    if full_re.search(line):
        cleaned = line.replace(f"`{pattern}`", "")
        cleaned = full_re.sub("", cleaned)
        return True, cleaned
    if base_re.search(line):
        cleaned = line.replace(f"`{base_name}`", "")
        cleaned = base_re.sub("", cleaned)
        return True, cleaned
    return False, line


def _iter_file_anchor_chunks(
    section_bodies: list[str], pattern: str
) -> list[tuple[str, str]]:
    chunks: list[tuple[str, str]] = []
    for body in section_bodies:
        lines = body.splitlines()
        idx = 0
        while idx < len(lines):
            line = lines[idx]
            matched, cleaned_head = _strip_matched_path(line, pattern)
            if not matched:
                idx += 1
                continue
            raw_parts = [line]
            clean_parts = [cleaned_head]
            if re.match(r"^\s*[-*]\s+", line):
                base_indent = len(line) - len(line.lstrip())
                next_idx = idx + 1
                while next_idx < len(lines):
                    nxt = lines[next_idx]
                    if not nxt.strip():
                        break
                    if (len(nxt) - len(nxt.lstrip())) <= base_indent:
                        break
                    raw_parts.append(nxt)
                    _, cleaned_nxt = _strip_matched_path(nxt, pattern)
                    clean_parts.append(cleaned_nxt)
                    next_idx += 1
            chunks.append(("\n".join(raw_parts), "\n".join(clean_parts)))
            idx += 1
    return chunks


def _extract_symbol_candidates(raw_chunk: str, cleaned_chunk: str) -> list[str]:
    candidates: list[str] = []
    for span in tc.CODE_SPAN.findall(cleaned_chunk):
        cand = span.strip().removesuffix("()").split("[", 1)[0]
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", cand) and not re.fullmatch(
            r"L\d+", cand
        ):
            candidates.append(cand)
    for m in re.finditer(r"::\s*`?([A-Za-z_][A-Za-z0-9_.]*)`?", raw_chunk):
        cand = m.group(1)
        if not re.fullmatch(r"L\d+", cand):
            candidates.append(cand)
    for line in cleaned_chunk.splitlines():
        if ":" not in line:
            continue
        after_colon = line.split(":", 1)[1]
        for tok in re.findall(r"\b([A-Za-z_][A-Za-z0-9_.]*)\b", after_colon):
            if not re.fullmatch(r"L\d+", tok) and tok.lower() not in NON_SYMBOL_WORDS:
                candidates.append(tok)
    return candidates


def _symbol_present_in_file(
    cand: str, is_python: bool, py_symbols: set[str], content: str
) -> bool:
    if is_python:
        return cand in py_symbols or cand.split(".")[-1] in py_symbols
    leaf = cand.split(".")[-1]
    if len(leaf) < 2 or leaf.lower() in NON_SYMBOL_WORDS:
        return False
    return bool(re.search(rf"\b{re.escape(leaf)}\b", content))


def _has_valid_anchor(
    pattern: str, content: str, line_count: int, section_bodies: list[str]
) -> bool:
    is_python = pattern.endswith(".py")
    py_symbols: set[str] | None = None
    for raw_chunk, cleaned_chunk in _iter_file_anchor_chunks(section_bodies, pattern):
        for m in SINGLE_OR_RANGE_LINE_RE.finditer(cleaned_chunk):
            start = int(m.group(1))
            end = int(m.group(2)) if m.group(2) is not None else start
            if 1 <= start <= end <= line_count:
                return True
        candidates = _extract_symbol_candidates(raw_chunk, cleaned_chunk)
        if candidates:
            if is_python and py_symbols is None:
                py_symbols = _python_symbols(content)
            for cand in candidates:
                if _symbol_present_in_file(
                    cand, is_python, py_symbols or set(), content
                ):
                    return True
    return False


def check_surgical_anchors(
    check: Checker, stem: str, text: str, created_by_others: set[str]
) -> None:
    """Require symbol or (L<start>-L<end>) anchors for >200-line tracked Allowed files.

    A file that another task of the epic marks `(new)` needs none: its lines were unknown when
    the plan was written (#2579).
    """
    section_bodies = _collect_anchor_section_bodies(text)
    for entry in tc.parse_allowed_files(text):
        pattern = entry.pattern
        if (
            entry.new
            or entry.delete
            or _normalize_rel_claim(pattern) in created_by_others
            or (not check.is_tracked(pattern) and GLOB_CHARS.search(pattern))
            or pattern.endswith("/")
        ):
            continue
        if not check.is_tracked(pattern):
            continue
        target_path = check.root / pattern
        if (
            not target_path.is_file()
            or target_path.name in LOCKFILE_NAMES
            or target_path.suffix.lower() == ".lock"
        ):
            continue
        content = _read_text_if_not_binary(target_path)
        if content is None:
            continue
        lines = content.splitlines()
        if len(lines) <= SURGICAL_LINE_THRESHOLD:
            continue
        if not _has_valid_anchor(pattern, content, len(lines), section_bodies):
            check.problem(
                f"{stem}:Files",
                f"{pattern} ({len(lines)} lines > {SURGICAL_LINE_THRESHOLD}) lacks a target symbol or (L<start>-L<end>) line-range anchor",
            )


_NPX_VALUE_FLAGS = frozenset(
    {
        "-p",
        "--package",
        "-c",
        "--call",
        "--node-arg",
        "--userconfig",
        "--cache",
        "--prefix",
        "-C",
    }
)
_PLAN_TASK_HEADING_RE = re.compile(r"^###\s+Task\s+(\d+)\b(.*)$")
_PLAN_FILE_LINE_RE = re.compile(
    r"^\s*[-*]\s+\*{0,2}(Create|Modify|Test)\*{0,2}\s*:\s*(.*)$",
    re.IGNORECASE,
)
_PLAN_SUB_BULLET_RE = re.compile(r"^\s+[-*]\s+(.+)$")
_PLAN_RUN_LINE_RE = re.compile(
    r"^\s*(?:[-*]\s+)?\*{0,2}Run\*{0,2}\s*:\s*(.+)$",
    re.IGNORECASE,
)
_PLAN_SHELL_FENCE_LANGS = frozenset({"bash", "sh", "zsh", "shell"})
_PLAN_LINE_RANGE_SUFFIX_RE = re.compile(r":L?\d+(?:[-–]L?\d+)?$")


@dataclass(frozen=True)
class _PlanFileEntry:
    pattern: str
    new: bool
    kind: str


@dataclass(frozen=True)
class _PlanTask:
    number: int
    index: int
    heading: str
    files: tuple[_PlanFileEntry, ...]
    commands: tuple[str, ...]


def _glob_matches_path_or_basename(pattern: str, path: str) -> bool:
    norm_pat = pattern.strip().replace("\\", "/").removeprefix("./")
    norm_path = path.strip().replace("\\", "/").removeprefix("./")
    if not norm_pat or not norm_path:
        return False
    if norm_pat.endswith("/"):
        return norm_path.startswith(norm_pat)
    if registry._glob_matches(norm_pat, norm_path):
        return True
    if "/" not in norm_pat:
        return registry._glob_matches(norm_pat, Path(norm_path).name)
    return False


def _is_stack_test_path(path: str, desc: registry.StackDescriptor) -> bool:
    if registry.TriageSurfaceRegistry.is_test_file(path) or _is_test_path(path):
        return True
    tr = desc.test_routing
    return any(
        _glob_matches_path_or_basename(pat, path)
        for pat in (
            *tr.canonical_test_globs,
            *tr.forbidden_test_globs,
            *tr.lcov_unit_test_globs,
        )
    )


_TEST_ROUTING_KEYS = frozenset(
    {
        "canonical_test_globs",
        "forbidden_test_globs",
        "paired_source_globs",
        "lcov_unit_test_globs",
        "cache_bust_extensions",
    }
)
_WEB_TOUCHED_EXTENSIONS = frozenset(
    {
        ".js",
        ".mjs",
        ".cjs",
        ".ts",
        ".tsx",
        ".jsx",
        ".css",
        ".html",
        ".astro",
        ".jinja",
        ".jinja2",
    }
)
_EXT_PATTERN_RE = re.compile(r"^\.[a-z0-9]+$")


def _read_manifest_json(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    if not path.is_file():
        return None, None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, f"malformed {path.name}: {exc}"
    if not isinstance(raw, dict):
        return None, f"invalid {path.name}: root must be a JSON object"
    return raw, None


def _validate_manifest_test_routing(
    manifest: Mapping[str, Any], manifest_name: str
) -> str | None:
    if "test_routing" not in manifest:
        return None
    routing = manifest["test_routing"]
    if not isinstance(routing, dict):
        return f"malformed {manifest_name}: 'test_routing' must be an object"
    for key, val in sorted(routing.items()):
        if key not in _TEST_ROUTING_KEYS:
            return f"malformed {manifest_name}: unknown test_routing field '{key}'"
        if not isinstance(val, list) or not val:
            return f"malformed {manifest_name}: test_routing.{key} must be a non-empty array of strings"
        if key == "cache_bust_extensions":
            for ext in val:
                if not isinstance(ext, str) or not _EXT_PATTERN_RE.match(ext):
                    return (
                        f"malformed {manifest_name}: test_routing.cache_bust_extensions "
                        f"entry {ext!r} must match ^\\.[a-z0-9]+$"
                    )
        else:
            for pat in val:
                if (
                    not isinstance(pat, str)
                    or not pat.strip()
                    or pat.strip().startswith(("/", "\\", "~"))
                    or ".." in pat.replace("\\", "/").split("/")
                ):
                    return (
                        f"malformed {manifest_name}: test_routing.{key} "
                        f"contains invalid relative glob {pat!r}"
                    )
    return None


def _stack_touched_by_files(
    sid: str,
    file_patterns: Sequence[str],
    desc: registry.StackDescriptor | None,
) -> bool:
    if desc is not None and any(
        registry._path_matches_stack(p, desc) for p in file_patterns
    ):
        return True
    if sid == "web":
        for pat in file_patterns:
            norm = pat.strip().replace("\\", "/").removeprefix("./")
            if Path(norm).suffix.lower() in _WEB_TOUCHED_EXTENSIONS:
                return True
    if sid == "python":
        for pat in file_patterns:
            norm = pat.strip().replace("\\", "/").removeprefix("./")
            if norm.lower().endswith(".py") or Path(norm).name in (
                "pyproject.toml",
                "setup.py",
                "requirements.txt",
                "Pipfile",
            ):
                return True
    return False


def _check_unexpanded_placeholders(check: Checker, where: str, command: str) -> None:
    if "{skills_dir}" in command:
        check.problem(
            where,
            "unexpanded manifest placeholder '{skills_dir}'; use \"$D3NEXUS_KIT/skills\"",
        )
    if "{base_ref}" in command:
        check.problem(
            where,
            "unexpanded manifest placeholder '{base_ref}'; expand to an explicit git ref",
        )


def _check_bare_npx(check: Checker, where: str, command: str) -> None:
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        tokens = command.split()
    for sub in _split_subcommands(tokens):
        unwrapped = registry._strip_version_manager_wrappers(sub)
        if not unwrapped or Path(unwrapped[0]).name != "npx":
            continue
        has_no_install = False
        has_yes = False
        has_package = False
        has_positional = False
        idx = 1
        while idx < len(unwrapped):
            tok = unwrapped[idx]
            if tok == "--":
                if idx + 1 < len(unwrapped):
                    has_positional = True
                break
            if tok == "--no-install":
                has_no_install = True
                idx += 1
                continue
            if tok in ("-y", "--yes"):
                has_yes = True
                idx += 1
                continue
            if tok in ("-p", "--package"):
                has_package = True
                idx += 2 if idx + 1 < len(unwrapped) else 1
                continue
            if tok.startswith(("--package=", "-p=")):
                has_package = True
                idx += 1
                continue
            if tok in _NPX_VALUE_FLAGS:
                idx += 2 if idx + 1 < len(unwrapped) else 1
                continue
            if tok.startswith("-"):
                idx += 1
                continue
            has_positional = True
            break
        if has_positional and not has_no_install and not (has_yes and has_package):
            check.problem(
                where,
                "bare 'npx' invocation; use 'npx --no-install <bin>' or 'npx --yes --package <pkg> <bin>'",
            )


def _extract_cap_tokens(caps: Mapping[str, Any] | None, key: str) -> list[str] | None:
    if not isinstance(caps, Mapping):
        return None
    val = caps.get(key)
    if isinstance(val, list) and val and all(isinstance(x, str) for x in val):
        return list(val)
    return None


def _check_intermediate_python_full_repo(
    check: Checker,
    task_label: str,
    cmd_items: Sequence[tuple[str, str]],
    allowed_patterns: Sequence[str],
    py_manifest: Mapping[str, Any] | None,
) -> None:
    touches_py_config = any(
        (
            (norm := pat.strip().replace("\\", "/").removeprefix("./"))
            == "pyproject.toml"
            or norm.endswith("/pyproject.toml")
            or norm == ".agents/quality"
            or norm.startswith(".agents/quality/")
        )
        for pat in allowed_patterns
    )
    if touches_py_config:
        return
    caps = (
        py_manifest.get("capabilities")
        if isinstance(py_manifest, Mapping)
        and isinstance(py_manifest.get("capabilities"), Mapping)
        else None
    )
    lint_cap = _extract_cap_tokens(caps, "lint")
    format_cap = _extract_cap_tokens(caps, "format")
    type_cap = _extract_cap_tokens(caps, "type_check")

    for where, cmd in cmd_items:
        for sub in _split_sequential_subcommands(cmd):
            unwrapped = registry._strip_command_wrappers(sub)
            if not unwrapped:
                continue
            tool = Path(unwrapped[0]).name.lower()
            if tool not in ("ruff", "mypy", "pyright", "ty"):
                continue
            cap: list[str] | None
            if py_manifest is None:
                cap = None
            elif tool == "ruff":
                if len(unwrapped) >= 2 and unwrapped[1] == "format":
                    cap = format_cap if format_cap is not None else lint_cap
                else:
                    cap = lint_cap
            else:
                cap = type_cap
            if rtqp.is_full_repo_python_tier_b_subcommand(sub, cap):
                check.problem(
                    where,
                    f"intermediate task ({task_label}) must scope Python TIER-B '{tool}' to Allowed files instead of full-repo target ('.' or 'src tests')",
                )


def _command_runs_web_lcov_unit_test(command: str, lcov_globs: Sequence[str]) -> bool:
    for sub in _split_sequential_subcommands(command):
        unwrapped = registry._strip_command_wrappers(sub)
        if not unwrapped:
            continue
        if Path(unwrapped[0]).name.lower() == "playwright" or any(
            "playwright" in tok.lower() for tok in unwrapped[:2]
        ):
            continue
        for tok in sub:
            val = tok.split("=", 1)[1] if tok.startswith("-") and "=" in tok else tok
            clean = val.strip().replace("\\", "/").removeprefix("./")
            if not clean or clean.startswith("-"):
                continue
            if any(
                _glob_matches_path_or_basename(g, clean)
                or clean == g.strip().replace("\\", "/").removeprefix("./")
                for g in lcov_globs
            ):
                return True
            dir_prefix = clean.rstrip("/") + "/"
            if dir_prefix != "/" and any(
                g.strip().replace("\\", "/").removeprefix("./").startswith(dir_prefix)
                for g in lcov_globs
            ):
                return True
    return False


def _check_web_lcov_unit_tests(
    check: Checker,
    where: str,
    allowed_entries: Sequence[Any],
    test_commands: Sequence[str],
    web_manifest: Mapping[str, Any] | None,
) -> None:
    if web_manifest is None:
        return
    requires_lcov, lcov_globs = rtqp.web_requires_lcov_unit_tests(web_manifest)
    if not requires_lcov:
        return

    web_prod_js: list[str] = []
    has_lcov_in_allowed = False
    for entry in allowed_entries:
        norm = str(entry.pattern).strip().replace("\\", "/").removeprefix("./")
        if not norm or GLOB_CHARS.search(norm):
            continue
        if any(_glob_matches_path_or_basename(g, norm) for g in lcov_globs):
            has_lcov_in_allowed = True
            continue
        if (
            Path(norm).suffix.lower() in (".js", ".mjs")
            and not registry.TriageSurfaceRegistry.is_test_file(norm)
            and not _is_test_path(norm)
        ):
            web_prod_js.append(norm)

    if not web_prod_js or has_lcov_in_allowed:
        return
    if any(_command_runs_web_lcov_unit_test(cmd, lcov_globs) for cmd in test_commands):
        return
    check.problem(
        where,
        f"Web task touches production JS/MJS ({', '.join(web_prod_js)}) under LCOV diff_coverage "
        f"without a JS unit test matching ({', '.join(lcov_globs)}) in Allowed files or GREEN/REGRESSION rows",
    )


def _check_test_routing_rules(
    check: Checker,
    where: str,
    allowed_entries: Sequence[Any],
    loaded_descriptors: Mapping[str, registry.StackDescriptor],
) -> None:
    for sid, desc in sorted(loaded_descriptors.items()):
        tr = desc.test_routing
        if not (
            tr.canonical_test_globs or tr.forbidden_test_globs or tr.paired_source_globs
        ):
            continue
        allowed_canon = tr.canonical_test_globs + tr.lcov_unit_test_globs
        paired_new_sources: list[str] = []
        has_valid_stack_test = False

        for entry in allowed_entries:
            norm = str(entry.pattern).strip().replace("\\", "/").removeprefix("./")
            if not norm or GLOB_CHARS.search(norm):
                continue
            if not registry._path_matches_stack(norm, desc):
                continue
            is_test = _is_stack_test_path(norm, desc)
            matched_forbidden = next(
                (
                    g
                    for g in tr.forbidden_test_globs
                    if _glob_matches_path_or_basename(g, norm)
                ),
                None,
            )
            if is_test:
                if entry.new and matched_forbidden is not None:
                    hint = (
                        f"; place under canonical_test_globs ({', '.join(tr.canonical_test_globs)})"
                        if tr.canonical_test_globs
                        else ""
                    )
                    check.problem(
                        where,
                        f"test_routing violation: (new) test file '{norm}' matches forbidden_test_globs '{matched_forbidden}'{hint}",
                    )
                elif (
                    entry.new
                    and tr.canonical_test_globs
                    and not any(
                        _glob_matches_path_or_basename(g, norm) for g in allowed_canon
                    )
                ):
                    check.problem(
                        where,
                        f"test_routing violation: (new) test file '{norm}' is outside canonical_test_globs ({', '.join(tr.canonical_test_globs)})",
                    )
                if matched_forbidden is None:
                    has_valid_stack_test = True
            elif (
                entry.new
                and tr.paired_source_globs
                and any(
                    _glob_matches_path_or_basename(g, norm)
                    for g in tr.paired_source_globs
                )
            ):
                paired_new_sources.append(norm)

        if paired_new_sources and not has_valid_stack_test:
            check.problem(
                where,
                f"test_routing violation: (new) source file(s) ({', '.join(paired_new_sources)}) "
                f"match paired_source_globs ({', '.join(tr.paired_source_globs)}) "
                f"without a paired {sid} unit test in Allowed files",
            )


def _check_cache_bust_templates(
    check: Checker,
    where: str,
    allowed_entries: Sequence[Any],
    web_manifest: Mapping[str, Any] | None,
) -> None:
    if web_manifest is None:
        return
    modified_assets = [
        norm
        for entry in allowed_entries
        if not entry.new
        and (norm := str(entry.pattern).strip().replace("\\", "/").removeprefix("./"))
        and not GLOB_CHARS.search(norm)
    ]
    if not modified_assets:
        return
    matched_templates = rtqp.find_cache_bust_templates(
        check.root, modified_assets, web_manifest
    )
    tracked_templates = [
        tpl
        for tpl in matched_templates
        if (not check.in_git_repo) or check.is_tracked(tpl)
    ]
    missing_templates = [
        tpl
        for tpl in tracked_templates
        if not any(
            _target_covers_path(str(entry.pattern), tpl) for entry in allowed_entries
        )
    ]
    if missing_templates:
        check.problem(
            where,
            "cache-bust (?v=) template violation: modifying static asset(s) requires updating "
            f"referencing template(s) in Allowed files; missing: {', '.join(missing_templates)}",
        )


_RUST_INSOURCE_TEST_ATTR_RE = re.compile(
    r"#\[\s*(?:cfg\s*\(\s*test\b|(?:\w+::)*test\b)"
)
_CARGO_PACKAGE_SECTION_RE = re.compile(r"^\s*\[([^\]]+)\]\s*$")
_CARGO_NAME_FIELD_RE = re.compile(r'^\s*name\s*=\s*["\']([^"\']+)["\']')
_CARGO_RESTRICTIVE_VALUE_FLAGS = frozenset({"--test", "--bin", "--example", "--bench"})
_CARGO_RESTRICTIVE_BOOL_FLAGS = frozenset(
    {"--tests", "--examples", "--benches", "--doc"}
)
_CARGO_INSOURCE_TARGET_FLAGS = frozenset({"--lib", "--bins", "--all-targets"})


def _parse_cargo_package_name(cargo_toml: Path) -> str | None:
    content = _read_text_if_not_binary(cargo_toml)
    if content is None:
        return None
    in_package = False
    for raw_line in content.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        if _TOML_SECTION_RE.match(line):
            sec_m = _CARGO_PACKAGE_SECTION_RE.match(line)
            in_package = bool(sec_m and sec_m.group(1).strip() == "package")
            continue
        if in_package:
            name_m = _CARGO_NAME_FIELD_RE.match(line)
            if name_m:
                return name_m.group(1).strip()
    return None


def _crate_has_insource_unit_tests(crate_dir: Path) -> bool:
    src_dir = crate_dir / "src"
    if not src_dir.is_dir():
        return False
    for dirpath, dirnames, filenames in os.walk(src_dir):
        dirnames[:] = sorted(d for d in dirnames if d not in (".git", "target"))
        for fname in sorted(filenames):
            if not fname.endswith(".rs"):
                continue
            content = _read_text_if_not_binary(Path(dirpath) / fname)
            if content and _RUST_INSOURCE_TEST_ATTR_RE.search(content):
                return True
    return False


def _find_enclosing_rust_crate(root: Path, rel_rs_path: str) -> Path | None:
    norm = rel_rs_path.strip().replace("\\", "/").removeprefix("./")
    if not norm.endswith(".rs"):
        return None
    full_path = root / norm
    if not full_path.is_file():
        return None
    cur = full_path.parent
    root_resolved = root.resolve()
    while True:
        try:
            cur_resolved = cur.resolve()
        except OSError:
            return None
        if not cur_resolved.is_relative_to(root_resolved):
            return None
        if (cur / "Cargo.toml").is_file():
            rel_inside = full_path.relative_to(cur)
            if rel_inside.parts and rel_inside.parts[0] == "src":
                return cur
            return None
        if cur_resolved == root_resolved:
            return None
        cur = cur.parent


def _touched_rust_crates_with_insource_tests(
    check: Checker, allowed_entries: Sequence[Any]
) -> list[tuple[Path, str]]:
    candidate_rs: set[str] = set()
    repo_files: set[str] | None = None
    for entry in allowed_entries:
        if getattr(entry, "new", False):
            continue
        pat = (
            str(getattr(entry, "pattern", ""))
            .strip()
            .replace("\\", "/")
            .removeprefix("./")
        )
        if not pat:
            continue
        if GLOB_CHARS.search(pat):
            if repo_files is None:
                repo_files = _ownership_repo_files(check)
            for tracked_rel in repo_files:
                if tracked_rel.endswith(".rs") and _glob_matches(pat, tracked_rel):
                    candidate_rs.add(tracked_rel)
        elif pat.endswith(".rs"):
            candidate_rs.add(pat)

    found: dict[str, tuple[Path, str]] = {}
    for rel_rs in sorted(candidate_rs):
        crate_dir = _find_enclosing_rust_crate(check.root, rel_rs)
        if crate_dir is None:
            continue
        crate_key = crate_dir.relative_to(check.root).as_posix()
        if crate_key in found:
            continue
        pkg_name = _parse_cargo_package_name(crate_dir / "Cargo.toml")
        if not pkg_name:
            continue
        if _crate_has_insource_unit_tests(crate_dir):
            found[crate_key] = (crate_dir, pkg_name)
    return [found[k] for k in sorted(found.keys())]


def _subcommand_runs_rust_crate_unit_tests(
    sub: Sequence[str],
    *,
    cwd_rel: str,
    crate_rel: str,
    crate_name: str,
) -> bool:
    unwrapped = registry._strip_command_wrappers(sub)
    if not unwrapped or Path(unwrapped[0]).name != "cargo":
        return False
    rest = list(unwrapped[1:])
    if rest and rest[0].startswith("+"):
        rest = rest[1:]
    if not rest:
        return False
    cargo_sub = rest[0]
    if cargo_sub == "nextest":
        if "run" not in rest[1:]:
            return False
        args = [tok for tok in rest[1:] if tok != "run"]
    elif cargo_sub in ("test", "llvm-cov"):
        args = rest[1:]
    else:
        return False

    pre_dash = args[: args.index("--")] if "--" in args else args
    packages: list[str] = []
    excluded: set[str] = set()
    filter_exprs: list[str] = []
    manifest_path: str | None = None
    is_workspace = False
    has_positive_insource = False
    has_restrictive_target = False

    idx = 0
    while idx < len(pre_dash):
        tok = pre_dash[idx]
        if tok in ("-p", "--package") and idx + 1 < len(pre_dash):
            packages.append(pre_dash[idx + 1].split("@", 1)[0])
            idx += 2
            continue
        if tok.startswith(("--package=", "-p=")):
            packages.append(tok.split("=", 1)[1].split("@", 1)[0])
            idx += 1
            continue
        if tok == "--exclude" and idx + 1 < len(pre_dash):
            excluded.add(pre_dash[idx + 1].split("@", 1)[0])
            idx += 2
            continue
        if tok.startswith("--exclude="):
            excluded.add(tok.split("=", 1)[1].split("@", 1)[0])
            idx += 1
            continue
        if tok in ("-E", "--filter-expr") and idx + 1 < len(pre_dash):
            filter_exprs.append(pre_dash[idx + 1])
            idx += 2
            continue
        if tok.startswith("--filter-expr="):
            filter_exprs.append(tok.split("=", 1)[1])
            idx += 1
            continue
        if tok == "--manifest-path" and idx + 1 < len(pre_dash):
            manifest_path = pre_dash[idx + 1]
            idx += 2
            continue
        if tok.startswith("--manifest-path="):
            manifest_path = tok.split("=", 1)[1]
            idx += 1
            continue
        if tok in ("--workspace", "--all"):
            is_workspace = True
            idx += 1
            continue
        if tok in _CARGO_INSOURCE_TARGET_FLAGS:
            has_positive_insource = True
            idx += 1
            continue
        if tok in _CARGO_RESTRICTIVE_VALUE_FLAGS:
            has_restrictive_target = True
            idx += 2 if idx + 1 < len(pre_dash) else 1
            continue
        if any(tok.startswith(f"{flag}=") for flag in _CARGO_RESTRICTIVE_VALUE_FLAGS):
            has_restrictive_target = True
            idx += 1
            continue
        if tok in _CARGO_RESTRICTIVE_BOOL_FLAGS:
            has_restrictive_target = True
            idx += 1
            continue
        idx += 1

    if crate_name in excluded:
        return False

    expected_manifest = (
        "Cargo.toml" if crate_rel in ("", ".") else f"{crate_rel}/Cargo.toml"
    )
    covers_crate = False
    if packages:
        covers_crate = crate_name in packages
    elif filter_exprs:
        covers_crate = any(
            re.search(rf"\b{re.escape(crate_name)}\b", expr) for expr in filter_exprs
        )
    elif manifest_path is not None:
        resolved_manifest = _resolve_target_with_wrapper_dir(
            manifest_path, None if cwd_rel in ("", ".") else cwd_rel
        )
        covers_crate = resolved_manifest == expected_manifest or (
            resolved_manifest == "Cargo.toml" and is_workspace
        )
    elif is_workspace:
        covers_crate = True
    else:
        covers_crate = cwd_rel in ("", ".", crate_rel)

    if not covers_crate:
        return False
    return has_positive_insource or not has_restrictive_target


def check_rust_insource_unit_tests(
    check: Checker,
    stem: str,
    allowed_entries: Sequence[Any],
    rows: Sequence[Any],
) -> None:
    """Reject Rust tasks modifying crate src/*.rs with in-source tests when rows only run --test <bin> (#2249)."""
    non_red_rows = [r for r in rows if r.phase in ("GREEN", "REGRESSION", "TIER-C")]
    if not non_red_rows:
        return
    crates = _touched_rust_crates_with_insource_tests(check, allowed_entries)
    if not crates:
        return

    for crate_dir, crate_name in crates:
        crate_rel = crate_dir.relative_to(check.root).as_posix()
        src_label = "src/" if crate_rel in ("", ".") else f"{crate_rel}/src/"
        covered = False
        for row in non_red_rows:
            cwd_rel = "."
            for sub in _split_sequential_subcommands(row.command):
                if len(sub) == 2 and sub[0] == "cd":
                    cwd_rel = _resolve_target_with_wrapper_dir(
                        sub[1], None if cwd_rel in ("", ".") else cwd_rel
                    )
                    continue
                if _subcommand_runs_rust_crate_unit_tests(
                    sub,
                    cwd_rel=cwd_rel,
                    crate_rel=crate_rel,
                    crate_name=crate_name,
                ):
                    covered = True
                    break
            if covered:
                break
        if not covered:
            check.problem(
                f"{stem}:Verification",
                f"Rust task modifies {src_label} with in-source unit tests, "
                f"but no GREEN, REGRESSION, or TIER-C row runs crate '{crate_name}' unit tests "
                f"(add e.g. 'cargo test -p {crate_name} --lib' in REGRESSION instead of only '--test <bin>')",
            )


def check_shift_left_quality_guards(
    check: Checker,
    stem: str,
    allowed_entries: Sequence[Any],
    rows: Sequence[Any],
    *,
    is_intermediate_task: bool = False,
) -> None:
    """Enforce fail-closed Shift-Left quality-layer guards on active design tasks."""
    for row in rows:
        _check_unexpanded_placeholders(check, f"{stem}:{row.id}", row.command)

    quality_dir = check.root / ".agents" / "quality"
    py_manifest, _ = _read_manifest_json(quality_dir / "python-quality.json")
    web_manifest, _ = _read_manifest_json(quality_dir / "web-quality.json")
    file_patterns = [str(entry.pattern) for entry in allowed_entries]

    if is_intermediate_task:
        tier_b_items = [
            (f"{stem}:{row.id}", row.command) for row in rows if row.phase == "TIER-B"
        ]
        _check_intermediate_python_full_repo(
            check,
            stem,
            tier_b_items,
            file_patterns,
            py_manifest,
        )

    if not quality_dir.is_dir():
        return

    loaded_descs, manifest_paths, manifest_errors = registry._load_repo_manifests(
        check.root
    )
    reported_manifests: set[str] = set()

    def _already_reported(manifest_name: str) -> bool:
        return manifest_name in reported_manifests or any(
            p.startswith(f"{stem}:") and manifest_name in p for p in check.problems
        )

    for sid, mpath in sorted(manifest_paths.items()):
        desc_for_match = loaded_descs.get(sid) or registry.BUILTIN_STACKS.get(sid)
        if not _stack_touched_by_files(sid, file_patterns, desc_for_match):
            continue
        m_data, m_err = _read_manifest_json(mpath)
        if m_err is not None:
            if not _already_reported(mpath.name):
                check.problem(f"{stem}:Files", f"invalid .agents/quality/{m_err}")
                reported_manifests.add(mpath.name)
            continue
        matching_reg_err = next((e for e in manifest_errors if mpath.name in e), None)
        if matching_reg_err is not None and not _already_reported(mpath.name):
            check.problem(
                f"{stem}:Files", f"invalid .agents/quality/{matching_reg_err}"
            )
            reported_manifests.add(mpath.name)
        if m_data is not None:
            tr_err = _validate_manifest_test_routing(m_data, mpath.name)
            if tr_err is not None:
                check.problem(f"{stem}:Files", f"invalid .agents/quality/{tr_err}")
                reported_manifests.add(mpath.name)

    green_reg_cmds = [
        row.command for row in rows if row.phase in ("GREEN", "REGRESSION")
    ]
    _check_web_lcov_unit_tests(
        check, f"{stem}:Verification", allowed_entries, green_reg_cmds, web_manifest
    )

    if loaded_descs:
        _check_test_routing_rules(check, f"{stem}:Files", allowed_entries, loaded_descs)

    _check_cache_bust_templates(check, f"{stem}:Files", allowed_entries, web_manifest)


def _task_order_key(path: Path, text: str) -> tuple[int, str, int, str]:
    m_stem = re.match(r"^task[_-]?0*(\d+)(?=[_-]|$)", path.stem, re.IGNORECASE)
    if m_stem:
        return (2, "", int(m_stem.group(1)), path.stem)
    if text.startswith("---"):
        fm = text.split("\n---", 1)[0]
        m_ord = re.search(r'^order:\s*"?([A-Za-z0-9_-]+)"?\s*$', fm, re.MULTILINE)
        if m_ord:
            val = m_ord.group(1)
            m_parts = re.match(r"^([A-Za-z_-]*?)(\d+)$", val)
            if m_parts:
                return (1, m_parts.group(1), int(m_parts.group(2)), path.stem)
            return (1, val, -1, path.stem)
    return (0, path.stem, 0, path.stem)


def _extract_plan_paths(raw_rest: str) -> list[str]:
    before_dash = re.split(r"\s+[—–]\s+", raw_rest.strip(), maxsplit=1)[0].strip()
    if not before_dash:
        return []
    paths: list[str] = []
    for chunk in before_dash.split(","):
        item = chunk.strip()
        if not item:
            continue
        if item.startswith("`"):
            m = re.match(r"^`([^`]+)`", item)
            cand = m.group(1) if m else item.replace("`", "")
        else:
            cand = item.replace("`", "")
        cand = re.sub(r"\s*\([^)]*\)\s*", " ", cand).strip()
        if not cand:
            continue
        cand = cand.split()[0]
        cand = _PLAN_LINE_RANGE_SUFFIX_RE.sub("", cand)
        cand = cand.replace("\\", "/").removeprefix("./").strip()
        if cand and ("/" in cand or "." in cand):
            paths.append(cand)
    return paths


def _flush_plan_fence_commands(lines: Sequence[str], target: list[str]) -> None:
    pending = ""
    for raw_line in lines:
        stripped = raw_line.strip()
        if not pending and (not stripped or stripped.startswith("#")):
            continue
        if stripped.endswith("\\"):
            part = stripped[:-1].rstrip()
            pending = f"{pending} {part}".strip() if pending else part
            continue
        combined = f"{pending} {stripped}".strip() if pending else stripped
        pending = ""
        if combined and not combined.startswith("#"):
            target.append(combined)
    if pending and not pending.startswith("#"):
        target.append(pending)


def _parse_standalone_plan(root: Path, text: str) -> list[_PlanTask]:
    tasks: list[_PlanTask] = []
    cur_num: int | None = None
    cur_heading = ""
    cur_files: list[_PlanFileEntry] = []
    cur_cmds: list[str] = []
    active_file_kind: str | None = None

    fence: str | None = None
    fence_lang = ""
    fence_lines: list[str] = []

    def _finish_task() -> None:
        nonlocal cur_num, cur_heading, cur_files, cur_cmds, active_file_kind
        if cur_num is not None:
            tasks.append(
                _PlanTask(
                    number=cur_num,
                    index=len(tasks),
                    heading=cur_heading,
                    files=tuple(cur_files),
                    commands=tuple(cur_cmds),
                )
            )
        cur_num = None
        cur_heading = ""
        cur_files = []
        cur_cmds = []
        active_file_kind = None

    def _append_plan_files(kind: str, raw_rest: str) -> None:
        for path in _extract_plan_paths(raw_rest):
            is_new = (
                True
                if kind == "create"
                else (False if kind == "modify" else not (root / path).exists())
            )
            entry = _PlanFileEntry(pattern=path, new=is_new, kind=kind)
            if not any(
                existing.pattern == entry.pattern and existing.new == entry.new
                for existing in cur_files
            ):
                cur_files.append(entry)

    for line in text.splitlines():
        marker = tc.FENCE.match(line)
        if marker:
            if fence is None:
                fence = marker.group(1)
                fence_lang = (
                    line[marker.end() :].strip().split()[0].lower()
                    if line[marker.end() :].strip()
                    else ""
                )
                fence_lines = []
            elif marker.group(1)[0] == fence[0] and len(marker.group(1)) >= len(fence):
                if cur_num is not None and fence_lang in _PLAN_SHELL_FENCE_LANGS:
                    _flush_plan_fence_commands(fence_lines, cur_cmds)
                fence = None
                fence_lang = ""
                fence_lines = []
            continue

        if fence is not None:
            if cur_num is not None and fence_lang in _PLAN_SHELL_FENCE_LANGS:
                fence_lines.append(line)
            continue

        m_heading = _PLAN_TASK_HEADING_RE.match(line)
        if m_heading:
            _finish_task()
            cur_num = int(m_heading.group(1))
            cur_heading = line.strip()
            continue

        if cur_num is None:
            continue

        m_file = _PLAN_FILE_LINE_RE.match(line)
        if m_file:
            kind = m_file.group(1).lower()
            rest = m_file.group(2).strip()
            if rest:
                _append_plan_files(kind, rest)
                active_file_kind = None
            else:
                active_file_kind = kind
            continue

        if active_file_kind is not None:
            m_sub = _PLAN_SUB_BULLET_RE.match(line)
            if m_sub:
                _append_plan_files(active_file_kind, m_sub.group(1))
                continue
            if line.strip():
                active_file_kind = None

        m_run = _PLAN_RUN_LINE_RE.match(line)
        if m_run:
            rest = m_run.group(1).strip()
            spans = tc.CODE_SPAN.findall(rest)
            if spans:
                for span in spans:
                    if span.strip():
                        cur_cmds.append(span.strip())
            elif rest:
                cur_cmds.append(rest)

    _finish_task()
    return tasks


def check_standalone_plan(
    check: Checker, plan_path: Path, text: str
) -> dict[str, list[str]]:
    """Validate a standalone `/writing-plans` Markdown document against Shift-Left quality contracts."""
    plan_name = plan_path.name
    plan_tasks = _parse_standalone_plan(check.root, text)
    if not plan_tasks:
        check.problem(f"{plan_name}:Plan", "no '### Task N' sections found in plan")
        return {}

    quality_dir = check.root / ".agents" / "quality"
    loaded_descs, manifest_paths, manifest_errors = registry._load_repo_manifests(
        check.root
    )
    raw_manifests: dict[str, dict[str, Any]] = {}
    raw_manifest_errs: dict[str, str] = {}
    for sid, mpath in manifest_paths.items():
        data, err = _read_manifest_json(mpath)
        if data is not None:
            raw_manifests[sid] = data
        elif err is not None:
            raw_manifest_errs[sid] = err

    py_manifest_path = quality_dir / "python-quality.json"
    py_manifest = raw_manifests.get("python")
    web_manifest = raw_manifests.get("web")

    final_task = max(plan_tasks, key=lambda t: (t.number, t.index))
    final_py_files, final_py_roots = _collect_allowed_py_entries(
        final_task.files, check.root
    )
    program_provenance: dict[str, list[str]] = {}

    for pt in plan_tasks:
        where = f"{plan_name}:Task {pt.number}"
        for cmd in pt.commands:
            prog = tc.program_of(cmd, check.root)
            if prog:
                if where not in program_provenance.setdefault(prog, []):
                    program_provenance[prog].append(where)
            _check_unexpanded_placeholders(check, where, cmd)
            _check_bare_npx(check, where, cmd)

        if len(plan_tasks) >= 2 and pt is not final_task:
            _check_intermediate_python_full_repo(
                check,
                f"Task {pt.number}",
                [(where, cmd) for cmd in pt.commands],
                [f.pattern for f in pt.files],
                py_manifest,
            )

        if quality_dir.is_dir():
            candidate_cmds = list(pt.commands) + (
                list(final_task.commands) if pt is not final_task else []
            )
            task_py_files, task_py_roots = _collect_allowed_py_entries(
                pt.files, check.root
            )
            touches_python = (
                bool(task_py_files)
                or bool(task_py_roots)
                or any(Path(f.pattern).name == "pyproject.toml" for f in pt.files)
            )
            if touches_python and py_manifest_path.is_file():
                if py_manifest is None:
                    check.problem(
                        where, "malformed .agents/quality/python-quality.json manifest"
                    )
                else:
                    py_tr_err = _validate_manifest_test_routing(
                        py_manifest, "python-quality.json"
                    )
                    if py_tr_err is not None:
                        check.problem(where, f"invalid .agents/quality/{py_tr_err}")
                    caps = (
                        py_manifest.get("capabilities")
                        if isinstance(py_manifest.get("capabilities"), Mapping)
                        else None
                    )
                    lint_cap = _extract_cap_tokens(caps, "lint")
                    type_cap = _extract_cap_tokens(caps, "type_check")
                    union_py = list(dict.fromkeys([*task_py_files, *final_py_files]))
                    union_py_roots = list(
                        dict.fromkeys([*task_py_roots, *final_py_roots])
                    )
                    if lint_cap is not None:
                        has_lint = any(
                            _matches_python_cap(
                                lint_cap,
                                cmd,
                                allowed_py=task_py_files,
                                allowed_py_roots=task_py_roots,
                                allow_historical_prefix=False,
                            )
                            for cmd in pt.commands
                        ) or (
                            pt is not final_task
                            and any(
                                _matches_python_cap(
                                    lint_cap,
                                    cmd,
                                    allowed_py=union_py,
                                    allowed_py_roots=union_py_roots,
                                    allow_historical_prefix=False,
                                )
                                for cmd in final_task.commands
                            )
                        )
                        if not has_lint:
                            check.problem(
                                where,
                                f"Python plan task missing registered lint capability ({' '.join(lint_cap)})",
                            )
                    if type_cap is not None:
                        has_type = any(
                            _matches_python_cap(
                                type_cap,
                                cmd,
                                allowed_py=task_py_files,
                                allowed_py_roots=task_py_roots,
                                allow_historical_prefix=False,
                            )
                            for cmd in pt.commands
                        ) or (
                            pt is not final_task
                            and any(
                                _matches_python_cap(
                                    type_cap,
                                    cmd,
                                    allowed_py=union_py,
                                    allowed_py_roots=union_py_roots,
                                    allow_historical_prefix=False,
                                )
                                for cmd in final_task.commands
                            )
                        )
                        if not has_type:
                            check.problem(
                                where,
                                f"Python plan task missing registered type_check capability ({' '.join(type_cap)})",
                            )

            # Surface malformed non-Python manifests or invalid test_routing if touched
            file_patterns = [f.pattern for f in pt.files]
            for sid, mpath in sorted(manifest_paths.items()):
                if sid == "python":
                    continue
                desc_for_match = loaded_descs.get(sid) or registry.BUILTIN_STACKS.get(
                    sid
                )
                if not _stack_touched_by_files(sid, file_patterns, desc_for_match):
                    continue
                if sid in raw_manifest_errs:
                    check.problem(
                        where, f"invalid .agents/quality/{raw_manifest_errs[sid]}"
                    )
                    continue
                err = next((e for e in manifest_errors if mpath.name in e), None)
                if err:
                    check.problem(where, f"invalid .agents/quality/{err}")
                raw_m_data = raw_manifests.get(sid)
                if raw_m_data is not None:
                    tr_err = _validate_manifest_test_routing(raw_m_data, mpath.name)
                    if tr_err is not None:
                        check.problem(where, f"invalid .agents/quality/{tr_err}")

            # Non-Python active stack lint / type_check presence
            subcommands = [
                sub
                for cmd in candidate_cmds
                for sub in _split_sequential_subcommands(cmd)
            ]
            for sid, desc in sorted(loaded_descs.items()):
                if sid == "python":
                    continue
                if not any(
                    registry._path_matches_stack(p, desc) for p in file_patterns
                ):
                    continue
                raw_m = raw_manifests.get(sid, {})
                raw_caps = raw_m.get("capabilities")
                stack_caps: Mapping[str, Any] = (
                    raw_caps if isinstance(raw_caps, Mapping) else {}
                )
                raw_override = raw_m.get("task_tier_b")
                stack_override: Mapping[str, Any] = (
                    raw_override if isinstance(raw_override, Mapping) else {}
                )
                lint_cap_cmds = registry._cap_command_str(
                    stack_caps, "lint", "analyze", "clippy"
                )
                if lint_cap_cmds or "lint_prefixes" in stack_override:
                    lint_prefixes = (
                        desc.default_tier_b.lint_prefixes
                        if "lint_prefixes" in stack_override
                        else lint_cap_cmds
                    )
                    if lint_prefixes and not any(
                        registry._subcommand_matches_prefix(sub, pref)[0]
                        for sub in subcommands
                        for pref in lint_prefixes
                    ):
                        check.problem(
                            where,
                            f"{sid} plan task missing registered lint check (expected one of: {', '.join(lint_prefixes)})",
                        )
                type_cap_cmds = registry._cap_command_str(stack_caps, "type_check")
                if type_cap_cmds or "typecheck_prefixes" in stack_override:
                    type_prefixes = (
                        desc.default_tier_b.typecheck_prefixes
                        if "typecheck_prefixes" in stack_override
                        else type_cap_cmds
                    )
                    if type_prefixes and not any(
                        registry._subcommand_matches_prefix(sub, pref)[0]
                        for sub in subcommands
                        for pref in type_prefixes
                    ):
                        check.problem(
                            where,
                            f"{sid} plan task missing registered type_check check (expected one of: {', '.join(type_prefixes)})",
                        )

            _check_web_lcov_unit_tests(
                check, where, pt.files, pt.commands, web_manifest
            )
            if loaded_descs:
                _check_test_routing_rules(check, where, pt.files, loaded_descs)
            _check_cache_bust_templates(check, where, pt.files, web_manifest)

    return program_provenance


_SUBPROCESS_SPAWN_FUNCS = frozenset(
    {"run", "Popen", "call", "check_call", "check_output"}
)
_VERIFY_SH_ROOT_NAMES = frozenset({"REPO_ROOT", "KIT_ROOT"})
_SHELL_WRAPPER_NAMES = frozenset({"sh", "bash", "zsh", "dash", "ksh"})
_MAX_WRAPPER_DEPTH = 4
_MAX_ENV_SPLIT_EXPANSIONS = 8


def _strip_literal_dot_slash(value: str) -> str:
    clean = value
    while clean.startswith("./"):
        clean = clean.removeprefix("./")
    return clean


def _split_shell_words(text: str) -> list[str]:
    try:
        return shlex.split(text)
    except ValueError:
        return text.split()


def _extract_shell_c_script(tokens: Sequence[str]) -> str | None:
    """Return the command string passed to a POSIX shell `-c` flag, or None."""
    if not tokens or Path(tokens[0]).name not in _SHELL_WRAPPER_NAMES:
        return None
    idx = 1
    while idx < len(tokens):
        tok = tokens[idx]
        if tok == "--":
            return None
        if tok in ("-o", "+o"):
            idx += 2
            continue
        if tok == "-c":
            return tokens[idx + 1] if idx + 1 < len(tokens) else None
        if tok.startswith("-") and not tok.startswith("--") and len(tok) > 1:
            flags = tok[1:]
            if flags.isalpha():
                if "c" in flags and "o" not in flags:
                    return tokens[idx + 1] if idx + 1 < len(tokens) else None
                if "c" in flags and "o" in flags:
                    return tokens[idx + 2] if idx + 2 < len(tokens) else None
                if flags.endswith("o"):
                    idx += 2
                    continue
            idx += 1
            continue
        if tok.startswith(("--", "+")):
            idx += 1
            continue
        break
    return None


def _strip_leading_env_and_detect_verify_sh(
    sub: Sequence[str],
) -> tuple[list[str], bool]:
    """Strip leading KEY=VALUE assignments and env prefixes, noting VERIFY_SH_ACTIVE=1."""
    toks = list(sub)
    verify_sh_active = False
    split_expansions = 0
    while toks:
        head = toks[0]
        if registry._ENV_ASSIGN_RE.match(head):
            if head.startswith("VERIFY_SH_ACTIVE="):
                verify_sh_active = head == "VERIFY_SH_ACTIVE=1"
            toks = toks[1:]
            continue
        if Path(head).name == "env":
            idx = 1
            while idx < len(toks):
                tok = toks[idx]
                if tok in ("-S", "--split-string") and idx + 1 < len(toks):
                    if split_expansions < _MAX_ENV_SPLIT_EXPANSIONS:
                        split_expansions += 1
                        toks[idx : idx + 2] = _split_shell_words(toks[idx + 1])
                        continue
                    idx += 2
                elif (
                    tok.startswith("--split-string=")
                    and split_expansions < _MAX_ENV_SPLIT_EXPANSIONS
                ):
                    split_expansions += 1
                    toks[idx : idx + 1] = _split_shell_words(tok.split("=", 1)[1])
                    continue
                elif (
                    tok.startswith("-S")
                    and len(tok) > 2
                    and split_expansions < _MAX_ENV_SPLIT_EXPANSIONS
                ):
                    split_expansions += 1
                    toks[idx : idx + 1] = _split_shell_words(tok[2:])
                    continue
                elif tok in (
                    "-u",
                    "--unset",
                    "-C",
                    "--chdir",
                ) and idx + 1 < len(toks):
                    if tok in ("-u", "--unset") and toks[idx + 1] == "VERIFY_SH_ACTIVE":
                        verify_sh_active = False
                    idx += 2
                elif tok == "--":
                    idx += 1
                    break
                elif tok.startswith("-"):
                    if tok in (
                        "-i",
                        "--ignore-environment",
                        "-uVERIFY_SH_ACTIVE",
                        "--unset=VERIFY_SH_ACTIVE",
                    ):
                        verify_sh_active = False
                    idx += 1
                elif registry._ENV_ASSIGN_RE.match(tok):
                    if tok.startswith("VERIFY_SH_ACTIVE="):
                        verify_sh_active = tok == "VERIFY_SH_ACTIVE=1"
                    idx += 1
                else:
                    break
            toks = toks[idx:]
            continue
        break
    return toks, verify_sh_active


@cache
def _ast_spawns_full_verify_sh_cached(
    resolved_path: str, mtime_ns: int, size: int
) -> bool:
    del mtime_ns, size
    try:
        source = Path(resolved_path).read_text(encoding="utf-8")
        tree = ast.parse(source, filename=resolved_path)
    except (OSError, SyntaxError, UnicodeDecodeError):
        return False
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (
            isinstance(func, ast.Attribute)
            and func.attr in _SUBPROCESS_SPAWN_FUNCS
            and isinstance(func.value, ast.Name)
            and func.value.id == "subprocess"
        ):
            continue
        cwd_kw = next((kw for kw in node.keywords if kw.arg == "cwd"), None)
        if cwd_kw is not None and not (
            isinstance(cwd_kw.value, ast.Name)
            and cwd_kw.value.id in _VERIFY_SH_ROOT_NAMES
        ):
            continue
        str_constants = [
            sub.value
            for expr in (*node.args, *(kw.value for kw in node.keywords))
            for sub in ast.walk(expr)
            if isinstance(sub, ast.Constant) and isinstance(sub.value, str)
        ]
        if any("scripts/verify.sh" in s for s in str_constants) and not any(
            "--static-only" in s for s in str_constants
        ):
            return True
    return False


def _test_file_spawns_full_verify_sh(py_file: Path) -> bool:
    """Return True when py_file spawns full scripts/verify.sh against repo root."""
    try:
        st = py_file.stat()
        resolved = str(py_file.resolve())
    except OSError:
        return False
    return _ast_spawns_full_verify_sh_cached(resolved, st.st_mtime_ns, st.st_size)


def _find_full_verify_sh_warning(
    check: Checker,
    stem: str,
    row: Any,
    subcommands: Sequence[Sequence[str]],
    *,
    depth: int = 0,
) -> str | None:
    """Return the first full scripts/verify.sh warning for a sequence of subcommands, or None."""
    for sub in subcommands:
        remaining, verify_sh_active = _strip_leading_env_and_detect_verify_sh(sub)
        if verify_sh_active:
            continue
        shell_script = (
            _extract_shell_c_script(remaining) if depth < _MAX_WRAPPER_DEPTH else None
        )
        if shell_script is not None:
            nested_warning = _find_full_verify_sh_warning(
                check,
                stem,
                row,
                registry._split_sequential_subcommands(shell_script),
                depth=depth + 1,
            )
            if nested_warning is not None:
                return nested_warning
            continue
        if "--static-only" not in remaining and any(
            (clean := _strip_literal_dot_slash(tok)) == "scripts/verify.sh"
            or clean.endswith("/scripts/verify.sh")
            for tok in remaining
        ):
            return (
                f"warning: {stem}:{row.id}: {row.phase} row invokes full scripts/verify.sh "
                "without VERIFY_SH_ACTIVE=1; scope task checks to Allowed files or pass --static-only"
            )
        for tok in remaining:
            cand = _strip_literal_dot_slash(tok.split("::", 1)[0])
            if not cand.endswith(".py"):
                continue
            py_file = check.root / cand
            if py_file.is_file() and _test_file_spawns_full_verify_sh(py_file):
                return (
                    f"warning: {stem}:{row.id}: {row.phase} row runs {cand} "
                    "which spawns full scripts/verify.sh without VERIFY_SH_ACTIVE=1"
                )
    return None


MIN_REPEATS = 3
PLAYWRIGHT_VALUE_FLAGS = frozenset(
    {
        "-c",
        "--config",
        "-g",
        "--grep",
        "-gv",
        "--grep-invert",
        "-j",
        "--workers",
        "--browser",
        "--global-timeout",
        "--max-failures",
        "--name",
        "--output",
        "--project",
        "--repeat-each",
        "--reporter",
        "--retries",
        "--shard",
        "--timeout",
        "--trace",
        "--tsconfig",
        "--ui-host",
        "--ui-port",
        "--update-source-method",
    }
)
_PLAYWRIGHT_WORD = r"(?:[^\x00]*/)?playwright(?:@[^\x00]+)?\x00test"
_NPM_PREFIX = r"--prefix\x00[^\x00]+"
# The accepted forms of a `playwright test` command, as words joined with NUL: a closed list.
PLAYWRIGHT_TEST = re.compile(
    rf"(?:{_PLAYWRIGHT_WORD}"
    rf"|npx\x00(?:(?:--no-install|--yes|-y)\x00)*{_PLAYWRIGHT_WORD}"
    rf"|npm\x00(?:{_NPM_PREFIX}\x00exec|exec(?:\x00{_NPM_PREFIX})?)\x00--\x00{_PLAYWRIGHT_WORD}"
    r"|node\x00(?:[^\x00]*/)?@playwright/test/cli\.js\x00test)"
    r"(?:\x00(?P<args>.*))?\Z",
    re.DOTALL,
)
_PLAYWRIGHT_SPEC_RE = re.compile(r"\.(?:spec|test)\.[cm]?[jt]sx?$")
_PLAYWRIGHT_IMPORT_RE = re.compile(r"""['"]@playwright/test['"]""")
_RELATIVE_IMPORT_RE = re.compile(
    r"""\b(?:from|import|require)\s*\(?\s*['"](\.{1,2}/[^'"]+)['"]"""
)
_IMPORT_SUFFIXES = ("", ".ts", ".tsx", ".js", ".mjs")
# Blanks and comments, which may stand between the words of an import.
_JS_GAP = r"(?:\s|//[^\n]*\n|/\*(?:[^*]|\*(?!/))*\*/)*"
# One token of a script: an import with its module name, an escape, a comment or a string.
_JS_TOKEN_RE = re.compile(
    rf"""\b(?P<import>from|import|require){_JS_GAP}(?:\({_JS_GAP})?"""
    r"""(?P<module>'[^'\\\n]*'|"[^"\\\n]*")"""
    r"""|(?P<escape>\\.)|//[^\n]*|/\*.*?\*/"""
    r"""|'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|`(?:\\.|[^`\\])*`""",
    re.DOTALL,
)
_OTHER_TEST_RUNNERS = frozenset({"vitest", "jest", "mocha", "ava", "tap", "uvu"})
# A planned test file with another suffix, such as `.json` or `.xml`, holds no test.
_TEST_SOURCE_SUFFIXES = frozenset(
    {".py", ".dart", ".rs", ".kt", ".kts", ".java", ".swift"}
    | {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}
    | {".go", ".rb", ".sh", ".astro"}
)
_PlaywrightRun = tuple[str, list[str], int]


def _wrapped_command(check: Checker, command: str) -> str:
    """The words behind the first `--test-cmd` of a script that takes this option, joined with NUL; else an empty string."""
    words = command.split("\x00")
    if "--test-cmd" not in words:
        return ""
    interpreted = len(words) > 1 and _interpreter_family(words[0]) is not None
    script = words[1] if interpreted else words[0]
    root = check.root.resolve()
    project = (root / script).resolve()
    path = _resolve_kit_script(check, script) or (
        project if project.is_relative_to(root) else None
    )
    text = _read_text_if_not_binary(path) if path and path.is_file() else None
    if text is None or "--test-cmd" not in text:
        return ""
    return "\x00".join(words[words.index("--test-cmd") + 1 :])


def _playwright_args(check: Checker, tokens: list[str]) -> list[str] | None:
    """The arguments behind `playwright test` when the command has an accepted form, else None."""
    words = list(tokens)
    if words[:1] == ["env"]:
        del words[0]
    while words and _ENV_ASSIGNMENT_RE.fullmatch(words[0]):
        del words[0]
    command = "\x00".join(words)
    match = PLAYWRIGHT_TEST.match(command) or PLAYWRIGHT_TEST.match(
        _wrapped_command(check, command)
    )
    if match is None:
        return None
    args = [] if match["args"] is None else match["args"].split("\x00")
    return None if "--list" in args else args


def _playwright_words(args: Sequence[str]) -> list[tuple[str, str]]:
    """`(option, value)` for each option, and `("", word)` for each word that is no option and no option value."""
    pairs: list[tuple[str, str]] = []
    rest = iter(args)
    for word in rest:
        name, _, value = word.partition("=")
        if not word.startswith("-"):
            pairs.append(("", word))
        elif "=" in word:
            pairs.append((name, value))
        elif word in PLAYWRIGHT_VALUE_FLAGS:
            pairs.append((word, next(rest, "")))
        else:
            pairs.append((word, ""))
    return pairs


def _spec_filters(args: Sequence[str]) -> list[str]:
    """The file filters among the arguments of `playwright test`."""
    return [word for option, word in _playwright_words(args) if not option]


def _repeats(args: Sequence[str]) -> int:
    """The value of the last `--repeat-each` among the arguments of `playwright test`; 0 without a valid one."""
    values = [v for option, v in _playwright_words(args) if option == "--repeat-each"]
    return int(values[-1]) if values and values[-1].isdecimal() else 0


def _filter_selects(file_filter: str, spec: str) -> bool:
    """Whether a filter of `playwright test`, a regular expression with an optional `:line`, selects the spec."""
    pattern = re.sub(r":\d+(?::\d+)?$", "", file_filter)
    try:
        return re.search(pattern, spec) is not None
    except re.error:
        return pattern in spec


def _js_code(path: Path) -> str:
    """The script with comments, strings and template literals blanked; the module names of imports stay."""
    return _JS_TOKEN_RE.sub(
        lambda token: (
            f"{token['import']} {token['module']}"
            if token["import"]
            else token["escape"] or " "
        ),
        _read_text_if_not_binary(path) or "",
    )


def _imports_playwright_directly(path: Path) -> bool:
    return _PLAYWRIGHT_IMPORT_RE.search(_js_code(path)) is not None


def _imports_playwright(check: Checker, path: Path) -> bool:
    """Whether the file imports `@playwright/test`, directly or through one relative import of a file of the project."""
    if _imports_playwright_directly(path):
        return True
    root = check.root.resolve()
    imported = (
        (path.parent / f"{target}{suffix}").resolve()
        for target in _RELATIVE_IMPORT_RE.findall(_js_code(path))
        for suffix in _IMPORT_SUFFIXES
    )
    return any(
        file.is_relative_to(root)
        and file.is_file()
        and _imports_playwright_directly(file)
        for file in imported
    )


_LEAVE_OUT_FLAGS = frozenset(
    {"--exclude", "--ignore", "--ignore-glob", "--deselect", "--testPathIgnorePatterns"}
)


def _split_path_options(
    tokens: Sequence[str],
) -> tuple[list[str], list[str], list[str]]:
    """The words without folder and leave-out options, those folders, and the values that leave out files."""
    kept: list[str] = []
    folders: list[str] = []
    left_out: list[str] = []
    words = iter(tokens)
    for word in words:
        name, equals, value = word.partition("=")
        if name in ("--cwd", "--root", "--rootDir", "--roots", "--projects"):
            folders.append(posixpath.normpath(value if equals else next(words, ".")))
        elif name in _LEAVE_OUT_FLAGS:
            value = value if equals else next(words, "")
            if "::" not in value:  # `file::name` leaves out one test and not the file.
                left_out.append(value)
        else:
            kept.append(word)
    return kept, folders, left_out


def _views(path: str, folders: Sequence[str]) -> tuple[str, ...]:
    """The path, and the path as seen from each working folder that holds it."""
    below = (path.removeprefix(f"{f}/") for f in folders if path.startswith(f"{f}/"))
    return (path, *below)


def _command_runs_file(command: str, path: str) -> bool:
    """Whether a target operand of the command covers the file, or its stem stands as a word in the command.

    A folder option, such as `--cwd`, names a working folder and no target; targets are also read below it.
    A value that leaves files out is no target and no stem, and the command does not run those files.
    A stem with folders in front of it counts only when the file lies in such a folder.
    """
    parts = _split_sequential_subcommands(command)
    if len(parts) > 1:  # What one command leaves out, the next may run.
        return any(_command_runs_file(shlex.join(part), path) for part in parts)
    # `--test` of Node takes no value, so the word behind it is a target like any other.
    tokens, folders, left_out = _split_path_options(
        [token for token in _command_tokens(command) if token != "--test"]
    )
    views = _views(path, folders)
    if any(_target_covers_path(v, view) for v in left_out for view in views):
        return False
    # The top folder of the file is a root, so that a folder without a slash counts.
    if any(
        _target_covers_path(operand, view)
        for view in views
        for operand in _command_target_operands(tokens, Path(view).parts[:1])
    ):
        return True
    folder = f"/{posixpath.dirname(path)}"
    stem = re.escape(Path(path).stem)
    words = " ".join(tokens)
    for found in re.finditer(rf"(?<![\w-]){stem}(?![\w-])", words):
        written = re.search(r"[^\s=:'\"]*/$", words[: found.start()])
        named = posixpath.normpath(written[0]) if written else "."
        if named == "." or folder.endswith(f"/{named}"):
            return True
    return False


def _runner_words(tokens: Sequence[str]) -> list[str]:
    """The words from the program on, launchers removed; the first is its bare name."""
    words = registry._strip_command_wrappers(tokens)
    if words[:1] in (["pnpm"], ["yarn"]):
        words = words[1:]
    return [Path(words[0]).name.split("@")[0], *words[1:]] if words else []


def _starts_other_test_runner(check: Checker, tokens: list[str]) -> bool:
    """Whether the command starts a test runner that the module knows and that is not Playwright."""
    if _playwright_args(check, tokens) is not None:
        return False
    words = _runner_words(tokens)
    if not words:
        return False
    runner = words[0]
    if runner in ("bun", "deno"):
        return words[1:2] == ["test"]
    if runner == "node":
        # The word behind an option such as `--test-reporter` may be its value and is no script.
        words = [runner] + [
            word
            for before, word in zip(words, words[1:])
            if word.startswith("-") or not before.startswith("--test-")
        ]
    script = _scan_interpreter_prefix(words).script_idx
    if runner == "node":
        return "--test" in words[:script]
    started = runner if script is None else Path(words[script]).name
    return started in _OTHER_TEST_RUNNERS or started == "run_safe_node_test.py"


def _is_playwright_spec(
    check: Checker,
    entry: Any,
    spec: str,
    runs: Sequence[_PlaywrightRun],
    rows: Sequence[Any],
) -> bool:
    """Whether an Allowed files entry is a Playwright spec (#2576).

    The command that runs the file decides first, then the imports of the file, and only for a file
    that no command runs the files beside it.
    """
    if entry.delete or GLOB_CHARS.search(spec) or not _PLAYWRIGHT_SPEC_RE.search(spec):
        return False
    if any(_filter_selects(f, spec) for _, filters, _ in runs for f in filters):
        return True
    commands = [
        sub
        for row in rows
        if row.phase in ("RED", "GREEN", "REGRESSION", "TIER-C")
        for sub in _split_sequential_subcommands(row.command)
    ]
    # These programs only read or print a name. `pnpm` and `yarn` stay in front of `test`.
    quiet = _READ_ONLY_CMDS | {"cd", "echo", "printf"}
    running = [
        sub
        for sub in commands
        if Path(next(iter(registry._strip_command_wrappers(sub)), "")).name not in quiet
        and _command_runs_file(shlex.join(sub), spec)
    ]
    if any(_starts_other_test_runner(check, sub) for sub in running):
        return False
    path = check.root / spec
    if path.is_file():
        return _imports_playwright(check, path)
    if running or not path.parent.is_dir():
        return False
    suffixes = Path(spec).suffixes[-2:]
    beside = [
        sibling
        for sibling in path.parent.iterdir()
        if sibling.suffixes[-2:] == suffixes and sibling.is_file()
    ]
    return 2 * sum(_imports_playwright(check, file) for file in beside) > len(beside)


def check_playwright_repeats(
    check: Checker, stem: str, entries: Sequence[Any], rows: Sequence[Any]
) -> None:
    """Report each Playwright spec of the Allowed files that no GREEN or TIER-C row runs with `--repeat-each` of 3 or more."""
    runs: list[_PlaywrightRun] = [
        (row.phase, _spec_filters(args), _repeats(args))
        for row in rows
        for sub in _split_sequential_subcommands(row.command)
        if (args := _playwright_args(check, sub)) is not None
    ]
    for entry in entries:
        spec = _normalize_rel_claim(entry.pattern)
        if not _is_playwright_spec(check, entry, spec, runs, rows):
            continue
        if not any(
            phase in ("GREEN", "TIER-C")
            and repeats >= MIN_REPEATS
            and (not filters or any(_filter_selects(f, spec) for f in filters))
            for phase, filters, repeats in runs
        ):
            check.problem(
                f"{stem}:Verification",
                f"{spec} is a Playwright spec that no GREEN or TIER-C row repeats; "
                f"add --repeat-each={MIN_REPEATS} to a row that runs it "
                "(accepted commands: verification-row-grammar.md)",
            )


def check_full_verify_sh_rows(
    check: Checker,
    stem: str,
    rows: Sequence[Any],
) -> None:
    """Warn when RED, GREEN, or REGRESSION rows directly or indirectly invoke full scripts/verify.sh."""
    for row in rows:
        if row.phase not in ("RED", "GREEN", "REGRESSION"):
            continue
        warning = _find_full_verify_sh_warning(
            check,
            stem,
            row,
            registry._split_sequential_subcommands(row.command),
        )
        if warning is not None:
            check.warnings.append(warning)


_CARGO_RED_EXIT_ONE_ADVICE = {
    "test": (
        "cargo test exits 101 on test failure (not exit 1); "
        "use 'exit 101; contains \"test result: FAILED\"'"
    ),
    "nextest": (
        "cargo nextest run exits 100 on test failure and 101 on build failure "
        "(not exit 1); use 'exit 100; contains \"FAIL\"'"
    ),
}


def check_cargo_red_exit_code(check: Checker, stem: str, rows: Sequence[Any]) -> None:
    """Fail a RED row that runs `cargo test` or `cargo nextest run` yet expects `exit 1` (#2460)."""
    for row in rows:
        if row.phase != "RED" or row.expect.exit_code != 1:
            continue
        for sub in _split_sequential_subcommands(row.command):
            invocation = _cargo_test_invocation(sub)
            if invocation is not None:
                check.problem(
                    f"{stem}:{row.id}", _CARGO_RED_EXIT_ONE_ADVICE[invocation[0]]
                )
                break


_MEMBER_MANIFEST_RE = re.compile(
    r"(?:packages|crates)/[^/]+/(?:pubspec\.yaml|package\.json|Cargo\.toml)"
)
_SUBPACKAGE_RE = re.compile(r"((?:packages|crates)/[^/*?\[]+)/")
_MANIFEST_NAMES = ("pubspec.yaml", "Cargo.toml", "package.json")
_MANIFEST_ROOT_LOCKFILES = {
    "pubspec.yaml": ("pubspec.lock",),
    "package.json": ("pnpm-lock.yaml", "package-lock.json", "yarn.lock"),
}
_SHARED_ROOT_LOCKFILES = tuple(
    dict.fromkeys(lock for locks in _MANIFEST_ROOT_LOCKFILES.values() for lock in locks)
)


def _listed_covers(patterns: Sequence[str], path: str) -> bool:
    """Whether a listed path, glob or directory entry names `path`."""
    return any(
        pat.removeprefix("./") == path
        or tc.path_matches(pat.removeprefix("./"), path)
        or (pat.endswith("/") and path.startswith(pat.removeprefix("./")))
        for pat in patterns
    )


def _subpackage_dir(path: str) -> str | None:
    match = _SUBPACKAGE_RE.match(path.removeprefix("./"))
    return match.group(1) if match else None


def _package_aliases(check: Checker, package_dir: str) -> set[str]:
    aliases = {Path(package_dir).name}
    cargo_name = _parse_cargo_package_name(check.root / package_dir / "Cargo.toml")
    if cargo_name:
        aliases.add(cargo_name)
    return aliases


def _warn_missing_root_lockfile(
    check: Checker, stem: str, patterns: Sequence[str]
) -> None:
    candidates = {p for p in check.tracked if _MEMBER_MANIFEST_RE.fullmatch(p)}
    candidates |= {p for p in patterns if _MEMBER_MANIFEST_RE.fullmatch(p)}
    touched = sorted(m for m in candidates if _listed_covers(patterns, m))
    for manifest_name, lockfiles in _MANIFEST_ROOT_LOCKFILES.items():
        manifests = [m for m in touched if Path(m).name == manifest_name]
        for lockfile in lockfiles if manifests else ():
            if check.is_tracked(lockfile) and not _listed_covers(patterns, lockfile):
                check.warnings.append(
                    f"warning: {stem}: Allowed files touches workspace member manifest "
                    f"{', '.join(manifests)} but tracked root lockfile {lockfile} is absent "
                    f"from Allowed files; add {lockfile} or the worker halts when dependency "
                    "resolution rewrites it"
                )


def _warn_missing_cross_package_manifest(
    check: Checker, stem: str, text: str, patterns: Sequence[str]
) -> None:
    packages = {d for pat in patterns if (d := _subpackage_dir(pat))}
    siblings = packages | {
        d for path in tc.parse_read_only_context(text) if (d := _subpackage_dir(path))
    }
    for package in sorted(packages):
        manifest = next(
            (
                f"{package}/{name}"
                for name in _MANIFEST_NAMES
                if check.is_tracked(f"{package}/{name}")
            ),
            None,
        )
        if manifest is None or _listed_covers(patterns, manifest):
            continue
        manifest_text = _read_text_if_not_binary(check.root / manifest) or ""
        for sibling in sorted(siblings - {package}):
            names = _package_aliases(check, sibling)
            if not any(
                re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", manifest_text)
                for name in names
            ):
                check.warnings.append(
                    f"warning: {stem}: Allowed files under {package} pair with sibling "
                    f"package {sibling}, but {manifest} is missing a dependency on "
                    f"{Path(sibling).name} and is absent from Allowed files; add {manifest} "
                    "so the dependency can be declared"
                )


def check_monorepo_manifest_and_lockfile(
    check: Checker, stem: str, text: str, allowed_patterns: Sequence[str]
) -> None:
    """Warn on workspace member manifests that omit their root lockfile or a sibling manifest (#2048, #2051)."""
    _warn_missing_root_lockfile(check, stem, allowed_patterns)
    _warn_missing_cross_package_manifest(check, stem, text, allowed_patterns)


def check_parallel_lockfile_collisions(check: Checker, tasks: dict[Path, str]) -> None:
    """Warn when two tasks with no Blocked by path both claim the same tracked root lockfile (#2048)."""
    ordered = sorted(tasks, key=lambda p: p.stem)
    ancestors = _blocked_ancestors(tasks, ordered)
    allowed = {p.stem: _allowed_ownership_paths(tasks[p]) for p in ordered}
    stems = [p.stem for p in ordered]
    for lockfile in _SHARED_ROOT_LOCKFILES:
        if not check.is_tracked(lockfile):
            continue
        owners = [s for s in stems if _listed_covers(allowed[s], lockfile)]
        for idx, task_a in enumerate(owners):
            for task_b in owners[idx + 1 :]:
                if task_b not in ancestors[task_a] and task_a not in ancestors[task_b]:
                    check.warnings.append(
                        f"warning: {task_a} and {task_b} both claim shared root lockfile "
                        f"{lockfile} with no Blocked by path between them; one task must "
                        "own it or depend on the other"
                    )


def _command_tokens(command: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError:
        return command.split()


_RESULTS_NON_TARGET_VALUE_FLAGS = frozenset(
    {
        "--junitxml",
        "--junit-xml",
        "--junit-prefix",
        "--outputFile",
        "--output-file",
        "--output",
        "--out",
        "--output-dir",
        "--test-results-dir",
        "-o",
        "--file-reporter",
        "--xunit-output",
        "--json-report-file",
        "--html",
        "--alluredir",
        "--allure-results",
        "--report-log",
        "--result-log",
        "--resultlog",
        "--log-file",
        "--log-cli-file",
        "--debug-file",
        "--lcov-path",
        "--coverage-path",
        "--coverageDirectory",
        "--coverage-output",
        "-c",
        "--config",
        "--config-file",
        "--configuration",
        "--ini",
        "--override-ini",
        "--rootdir",
        "--basetemp",
        "--temp-dir",
        "--confcutdir",
        "--cache-dir",
        "--chdir",
        "-C",
        "--dir",
        "--directory",
        "--project",
        "--prefix",
        "--target-dir",
        "--manifest-path",
        "--cov",
        "--cov-report",
        "--cov-config",
        "--cov-fail-under",
        "--cov-context",
        "-k",
        "-m",
        "--markers",
        "--ignore",
        "--ignore-glob",
        "--deselect",
        "-W",
        "--pythonwarnings",
        "--import-mode",
        "--tb",
        "--maxfail",
        "-n",
        "--numprocesses",
        "--dist",
        "--timeout",
        "--timeout-method",
        "--durations",
        "--durations-min",
        "--seed",
        "--reruns",
        "--reruns-delay",
        "--shard",
        "-r",
        "--reporter",
        "--format",
        "--output-format",
        "--color",
        "--profile",
        "-p",
        "--package",
        "--exclude",
        "--test",
        "--bin",
        "--example",
        "--bench",
        "-F",
        "--features",
        "--target",
        "-E",
        "--filter-expr",
        "-j",
        "--jobs",
        "--test-threads",
        "--flavor",
        "--platform",
        "--dart-define",
        "--dart-define-from-file",
    }
)


def _looks_like_cli_flag(token: str) -> bool:
    return (
        token.startswith("-")
        and token != "-"
        and not bool(_NEGATIVE_NUMBER_RE.fullmatch(token))
    )


def _matches_any_root(path_tok: str, roots: Sequence[str]) -> bool:
    clean = path_tok.strip().removeprefix("./")
    if not clean:
        return False
    return any(_target_covers_path(root, clean) for root in roots if root.strip())


def _strip_runner_subcommand(tokens: Sequence[str]) -> list[str]:
    if not tokens:
        return []
    head = Path(tokens[0]).name.lower()
    rest = list(tokens[1:])
    if head == "cargo":
        if rest and rest[0].startswith("+"):
            rest = rest[1:]
        if rest[:2] == ["nextest", "run"]:
            return rest[2:]
        if rest[:1] == ["test"]:
            return rest[1:]
        return rest
    if head == "vitest" and rest[:1] == ["run"]:
        return rest[1:]
    if head in _TEST_SUBCOMMAND_RUNNERS and rest[:1] == ["test"]:
        return rest[1:]
    return rest


def _command_target_operands(
    tokens: Sequence[str],
    roots: Sequence[str] = (),
    *,
    stop_at_arrow: bool = False,
) -> list[str]:
    """Positional test target operands of a command, excluding launchers, wrapper scripts, and option values."""
    command = (
        tokens[: tokens.index("->")]
        if stop_at_arrow and "->" in tokens
        else list(tokens)
    )
    operands: list[str] = []
    for sub_tokens in _split_subcommands(list(command)):
        unwrapped = list(sub_tokens[_unwrap_launcher_index(sub_tokens) :])
        if not unwrapped:
            continue
        is_unittest_discover = False
        if _interpreter_family(unwrapped[0]) is not None:
            scan = _scan_interpreter_prefix(unwrapped, 0)
            if scan.module_idx is not None:
                mod = unwrapped[scan.module_idx]
                runner_args = unwrapped[scan.module_idx + 1 :]
                is_unittest_discover = mod == "unittest" and runner_args[:1] == [
                    "discover"
                ]
                if is_unittest_discover:
                    runner_args = runner_args[1:]
            elif scan.script_idx is not None:
                script_tok = unwrapped[scan.script_idx]
                if _is_test_path(script_tok) or _matches_any_root(script_tok, roots):
                    operands.append(script_tok)
                runner_args = unwrapped[scan.script_idx + 1 :]
            else:
                runner_args = []
        else:
            if _is_test_path(unwrapped[0]) or _matches_any_root(unwrapped[0], roots):
                operands.append(unwrapped[0])
            runner_args = _strip_runner_subcommand(unwrapped)

        idx = 0
        in_positional = False
        while idx < len(runner_args):
            tok = runner_args[idx]
            if not in_positional:
                if tok == "--":
                    in_positional = True
                    idx += 1
                    continue
                if is_unittest_discover and tok.startswith("--start-directory="):
                    val = tok.split("=", 1)[1].strip()
                    if "/" in val or _matches_any_root(val, roots):
                        operands.append(val)
                    idx += 1
                    continue
                if tok in _RESULTS_NON_TARGET_VALUE_FLAGS:
                    if idx + 1 < len(runner_args) and not _looks_like_cli_flag(
                        runner_args[idx + 1]
                    ):
                        idx += 2
                    else:
                        idx += 1
                    continue
                if _looks_like_cli_flag(tok):
                    idx += 1
                    continue
            clean = tok.split("::", 1)[0].strip()
            if "/" in clean or _matches_any_root(clean, roots):
                operands.append(clean)
            idx += 1
    return operands


def _results_path_operands(tokens: Sequence[str]) -> list[str]:
    """Path operands of an `Integration results` command: not the `-> <path>` output, nor non-target flag values."""
    return _command_target_operands(tokens, stop_at_arrow=True)


def check_hld_r6_coverage(
    check: Checker, stem: str, rows: Sequence[Any], hld_text: str
) -> None:
    """Fail a TIER-C test file under `Integration test roots` that no `Integration results` command runs (#2168).

    A results token covers the file when it names it, a glob matching it, or a directory holding it.
    Coverage is judged once some `Integration results` command names a path, under a root or not;
    a placeholder or wrapper command (`true`, `python3 tool.py all`, `python3 scripts/run_all.py`)
    names none, so it cannot be matched token by token.
    """
    roots = tc.parse_integration_test_roots(hld_text)
    if not roots:
        return
    result_operands = [
        _command_target_operands(_command_tokens(cmd), roots, stop_at_arrow=True)
        for cmd in tc.parse_integration_results(hld_text)
    ]
    if not any(result_operands):
        return
    for row in rows:
        if row.phase != "TIER-C":
            continue
        row_targets = dict.fromkeys(
            _command_target_operands(
                _command_tokens(row.command), roots, stop_at_arrow=False
            )
        )
        for tok in row_targets:
            if not _matches_any_root(tok, roots):
                continue
            if not any(
                _target_covers_path(r, tok) for ops in result_operands for r in ops
            ):
                check.problem(
                    f"{stem}:{row.id}", f"{tok} is in no Integration results command"
                )


_RETURN_SHAPE_CUE_RE = re.compile(
    r"\b(?:return shape|returns|signature|emits warning|output format)\b",
    re.IGNORECASE,
)
_TARGET_SYMBOLS_HEADER_RE = re.compile(
    r"^\s*(?:(?:[-*]|\d+[.)])\s*)?\*{0,2}Target Files (?:&|and) Symbols\*{0,2}\s*:?",
    re.IGNORECASE,
)
_SYMBOL_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_.]*")
MIN_RETURN_SHAPE_SYMBOL_LEN = 5
MAX_RETURN_SHAPE_TEST_FILES = 25


def _target_symbol_chunks(text: str) -> list[str]:
    impact = ""
    for heading in (
        "Impact Analysis & Blast Radius",
        "Impact Analysis and Blast Radius",
        "Impact analysis & blast radius",
        "Impact Analysis",
    ):
        impact = tc.section(text, heading) or ""
        if impact:
            break
    chunks: list[str] = []
    in_targets = False
    for line in impact.splitlines():
        if _TARGET_SYMBOLS_HEADER_RE.match(line):
            in_targets = True
        elif in_targets and (re.match(r"^(?:[-*]\s|\s*#{2,6}\s)", line)):
            in_targets = False
        if in_targets:
            chunks.append(line)
    return chunks


def _existing_target_symbols(check: Checker, text: str) -> list[str]:
    """Symbols under `Target Files & Symbols` that exist in their tracked file and carry no `new` prefix."""
    symbols: dict[str, None] = {}
    content_cache: dict[str, tuple[str | None, set[str]]] = {}
    current_file: str | None = None
    for line in _target_symbol_chunks(text):
        for span in tc.CODE_SPAN.finditer(line):
            raw = span.group(1).strip().removeprefix("./")
            file_part, _, symbol_part = raw.partition("::")
            if check.is_tracked(file_part):
                current_file = file_part
                raw = symbol_part
            if current_file is None or not raw:
                continue
            symbol = raw.removesuffix("()")
            if (
                not _SYMBOL_RE.fullmatch(symbol)
                or re.fullmatch(r"L\d+", symbol)
                or re.search(r"\bnew\s*$", line[: span.start()], re.IGNORECASE)
                or len(symbol.split(".")[-1]) < MIN_RETURN_SHAPE_SYMBOL_LEN
            ):
                continue
            if current_file not in content_cache:
                content = _read_text_if_not_binary(check.root / current_file)
                is_py = current_file.endswith(".py")
                content_cache[current_file] = (
                    content,
                    _python_symbols(content) if content and is_py else set(),
                )
            content, py_symbols = content_cache[current_file]
            if content is not None and _symbol_present_in_file(
                symbol, current_file.endswith(".py"), py_symbols, content
            ):
                symbols[symbol] = None
    return list(symbols)


def _tracked_test_files_naming(check: Checker, symbol: str) -> list[str]:
    done = subprocess.run(
        ["git", "grep", "-lwFIz", "-e", symbol.split(".")[-1]],
        check=False,
        cwd=check.root,
        capture_output=True,
        text=True,
    )
    return sorted(p for p in done.stdout.split("\0") if p and _is_test_path(p))


def check_return_shape_callers(
    check: Checker, stem: str, text: str, allowed_patterns: Sequence[str]
) -> None:
    """Warn when an existing symbol with a return-shape/output cue has test callers the task does not list (#2400)."""
    if not check.in_git_repo or not _RETURN_SHAPE_CUE_RE.search(text):
        return
    listed = [
        *allowed_patterns,
        *tc.parse_read_only_context(text),
        *_extract_downstream_caller_tests(text),
    ]
    for symbol in _existing_target_symbols(check, text):
        matches = _tracked_test_files_naming(check, symbol)
        if not 1 <= len(matches) <= MAX_RETURN_SHAPE_TEST_FILES:
            continue
        unlisted = [path for path in matches if not _listed_covers(listed, path)]
        if unlisted:
            check.warnings.append(
                f"warning: {stem}: {symbol} may change its return shape or output and is "
                f"referenced by {', '.join(unlisted)}, which the task lists in none of "
                "Allowed files, Read-only context, or Downstream Callers"
            )


def check_red_row_without_production_file(
    check: Checker,
    stem: str,
    allowed_entries: Sequence[Any],
    rows: Sequence[Any],
) -> None:
    """Warn when a task has a RED row but every Allowed files entry is a test path."""
    if (
        allowed_entries
        and any(row.phase == "RED" for row in rows)
        and all(_is_test_path(entry.pattern) for entry in allowed_entries)
    ):
        check.warnings.append(
            f"warning: {stem}: RED row has no production file to fail on; "
            'use "RED: n/a — <reason>" or list the production file whose change the test needs'
        )


_REDIR_OPS = frozenset({">", ">>", "<", "1>", "2>", "&>", "1>>", "2>>", "&>>"})
_REDIR_TOKEN_RE = re.compile(r"^(?:\d?&?>{1,2}|\d?<)")
_DART_TEST_VALUE_FLAGS = frozenset(
    {
        "--file-reporter",
        "--reporter",
        "-r",
        "--name",
        "-n",
        "--plain-name",
        "--tags",
        "-t",
        "--exclude-tags",
        "-x",
        "--platform",
        "-p",
        "--concurrency",
        "-j",
        "--timeout",
        "--dart-define",
        "--dart-define-from-file",
        "--flavor",
        "--device-id",
        "-d",
        "--coverage-path",
        "--test-randomize-ordering-seed",
        "--shard-index",
        "--total-shards",
    }
)
_NEXTEST_FILTER_RE = re.compile(r"test\s*\(\s*=?([^)]+)\)")
_CARGO_LIBTEST_VALUE_FLAGS = frozenset(
    {
        "--test-threads",
        "--color",
        "--format",
        "--skip",
        "--logfile",
        "--shuffle-seed",
        "-Z",
    }
)
_CARGO_RUN_VALUE_FLAGS = _CARGO_NON_PATH_VALUE_FLAGS | frozenset(
    {
        "-P",
        "-m",
        "-C",
        "-Z",
        "--manifest-path",
        "--config-file",
        "--tool-config-file",
        "--user-config-file",
        "--target-dir",
        "--color",
        "--config",
        "--message-format",
        "--message-format-version",
        "--test-threads",
        "--build-jobs",
        "--cargo-profile",
        "--default-filter",
        "--partition",
        "--retries",
        "--max-fail",
        "--status-level",
        "--final-status-level",
        "--failure-output",
        "--success-output",
        "--run-ignored",
        "--no-tests",
        "--show-progress",
        "--stress-count",
        "--stress-duration",
        "--archive-file",
        "--archive-format",
        "--extract-to",
        "--workspace-remap",
        "--target-dir-remap",
        "--cargo-metadata",
        "--binaries-metadata",
        "--target-runner",
        "--lockfile-path",
        "--artifact-dir",
    }
)


def _strip_shell_redirections(tokens: Sequence[str]) -> list[str]:
    """Remove shell redirection operators and their target filenames from one subcommand."""
    cleaned: list[str] = []
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if tok in _REDIR_OPS:
            idx += 2
            continue
        if _REDIR_TOKEN_RE.match(tok):
            idx += 1
            continue
        cleaned.append(tok)
        idx += 1
    return cleaned


def _tokenize_shell_subcommands(command: str) -> list[list[str]]:
    """Split a shell command into subcommands with redirections stripped."""
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        tokens = command.split()
    return [_strip_shell_redirections(sub) for sub in _split_subcommands(tokens)]


def _unwrap_runner_tokens(sub: Sequence[str]) -> list[str]:
    unwrapped = registry._strip_command_wrappers(sub)
    while unwrapped and _ENV_ASSIGNMENT_RE.fullmatch(unwrapped[0]):
        unwrapped = unwrapped[1:]
    return unwrapped


def _extract_tier_c_provenance_targets(command: str) -> list[tuple[str, str]]:
    """Extract `(raw_target, stack)` pairs from a TIER-C command for provenance validation."""
    targets: list[tuple[str, str]] = []
    for sub in _tokenize_shell_subcommands(command):
        if not sub:
            continue
        cargo_inv = _cargo_test_invocation(sub)
        if cargo_inv is not None:
            _, args = cargo_inv
            packages = list(
                dict.fromkeys(
                    pkg.split("@", 1)[0]
                    for pkg in _cargo_flag_values(args, "--package", "-p")
                    if pkg.strip()
                )
            )
            stems = list(
                dict.fromkeys(
                    stem for stem in _cargo_flag_values(args, "--test") if stem.strip()
                )
            )
            for stem in stems:
                if GLOB_CHARS.search(stem):
                    continue
                if packages:
                    for pkg in packages:
                        targets.append((f"{pkg}::{stem}", "rust"))
                else:
                    targets.append((stem, "rust"))
            continue

        unwrapped = _unwrap_runner_tokens(sub)
        if not unwrapped:
            continue
        head = Path(unwrapped[0]).name.lower()

        if head in ("flutter", "dart") and unwrapped[1:2] == ["test"]:
            args = unwrapped[2:]
            idx = 0
            positional = False
            while idx < len(args):
                tok = args[idx]
                if not positional:
                    if tok == "--":
                        positional = True
                        idx += 1
                        continue
                    if tok in _DART_TEST_VALUE_FLAGS:
                        idx += 2
                        continue
                    if _looks_like_cli_flag(tok):
                        idx += 1
                        continue
                if tok.endswith(".dart") or "/" in tok:
                    targets.append((tok, "flutter"))
                idx += 1
            continue

        py_args: list[str] | None = None
        if head == "pytest":
            py_args = unwrapped[1:]
        elif head in ("python", "python3") or head.startswith("python3."):
            scan = _scan_interpreter_prefix(unwrapped, 0)
            if scan.module_idx is not None and unwrapped[scan.module_idx] in (
                "pytest",
                "unittest",
            ):
                py_args = unwrapped[scan.module_idx + 1 :]
                if unwrapped[scan.module_idx] == "unittest" and py_args[:1] == [
                    "discover"
                ]:
                    py_args = py_args[1:]
        if py_args is not None:
            idx = 0
            positional = False
            while idx < len(py_args):
                tok = py_args[idx]
                if not positional:
                    if tok == "--":
                        positional = True
                        idx += 1
                        continue
                    if tok in _RESULTS_NON_TARGET_VALUE_FLAGS:
                        idx += 2
                        continue
                    if _looks_like_cli_flag(tok):
                        idx += 1
                        continue
                file_part = tok.split("::", 1)[0].strip()
                if file_part.endswith(".py") or "/" in file_part:
                    targets.append((tok, "python"))
                idx += 1

    return list(dict.fromkeys(targets))


def _extract_single_test_filters(command: str) -> list[str]:
    """Extract explicit test-name filters from pytest, Dart/Flutter, or Cargo test commands."""
    filters: list[str] = []
    for sub in _tokenize_shell_subcommands(command):
        if not sub:
            continue
        cargo_inv = _cargo_test_invocation(sub)
        if cargo_inv is not None:
            _, args = cargo_inv
            for expr in _cargo_flag_values(args, "--filter-expr", "-E"):
                for m in _NEXTEST_FILTER_RE.finditer(expr):
                    val = m.group(1).strip().strip("\"'")
                    if val:
                        filters.append(val)
            if "--" in args:
                dash_idx = args.index("--")
                pre_dash = args[:dash_idx]
                post_dash = args[dash_idx + 1 :]
            else:
                pre_dash = args
                post_dash = []
            idx = 0
            while idx < len(pre_dash):
                tok = pre_dash[idx]
                if tok in _CARGO_RUN_VALUE_FLAGS:
                    idx += 2
                    continue
                if tok.startswith("-"):
                    idx += 1
                    continue
                filters.append(tok)
                idx += 1
            idx = 0
            positional_only = False
            while idx < len(post_dash):
                tok = post_dash[idx]
                if not positional_only:
                    if tok == "--":
                        positional_only = True
                        idx += 1
                        continue
                    if tok in _CARGO_LIBTEST_VALUE_FLAGS:
                        idx += 2
                        continue
                    if tok.startswith("-"):
                        idx += 1
                        continue
                filters.append(tok)
                idx += 1
            continue

        unwrapped = _unwrap_runner_tokens(sub)
        if not unwrapped:
            continue
        head = Path(unwrapped[0]).name.lower()

        if head in ("flutter", "dart") and unwrapped[1:2] == ["test"]:
            args = unwrapped[2:]
            idx = 0
            while idx < len(args):
                tok = args[idx]
                if tok in ("--name", "-n", "--plain-name") and idx + 1 < len(args):
                    filters.append(args[idx + 1])
                    idx += 2
                    continue
                if tok.startswith(("--name=", "--plain-name=")):
                    filters.append(tok.split("=", 1)[1])
                idx += 1
            continue

        py_args: list[str] | None = None
        if head == "pytest":
            py_args = unwrapped[1:]
        elif head in ("python", "python3") or head.startswith("python3."):
            scan = _scan_interpreter_prefix(unwrapped, 0)
            if scan.module_idx is not None and unwrapped[scan.module_idx] == "pytest":
                py_args = unwrapped[scan.module_idx + 1 :]
        if py_args is not None:
            idx = 0
            while idx < len(py_args):
                tok = py_args[idx]
                if tok == "-k" and idx + 1 < len(py_args):
                    filters.append(py_args[idx + 1])
                    idx += 2
                    continue
                if tok.startswith("-k="):
                    filters.append(tok.split("=", 1)[1])
                elif tok.startswith("-k") and len(tok) > 2:
                    filters.append(tok[2:])
                elif "::" in tok and not tok.startswith("-"):
                    filters.append(tok.split("::", 1)[1])
                elif tok in _RESULTS_NON_TARGET_VALUE_FLAGS:
                    idx += 2
                    continue
                idx += 1

    return list(dict.fromkeys(f.strip() for f in filters if f.strip()))


def _check_multi_crate_nextest_warning(
    check: Checker, where: str, command: str
) -> None:
    """Warn when a multi-crate Rust command specifies fewer `--test` targets than `-p` crates (#0052)."""
    for sub in _tokenize_shell_subcommands(command):
        cargo_inv = _cargo_test_invocation(sub)
        if cargo_inv is None:
            continue
        _, args = cargo_inv
        packages = list(
            dict.fromkeys(
                pkg.split("@", 1)[0]
                for pkg in _cargo_flag_values(args, "--package", "-p")
                if pkg.strip()
            )
        )
        stems = list(
            dict.fromkeys(
                stem for stem in _cargo_flag_values(args, "--test") if stem.strip()
            )
        )
        if len(packages) > 1 and 0 < len(stems) < len(packages):
            check.warnings.append(
                f"{where}: multi-crate Rust command specifies {len(packages)} -p crates "
                f"({', '.join(packages)}) with only {len(stems)} --test target(s) "
                f"({', '.join(stems)}); specify one --test target per crate or omit --test "
                f"so all crates are covered"
            )


def _python_target_ast_classnames(
    root: Path, raw_target: str, module_classname: str
) -> list[str]:
    """Extract `<module>.<ClassName>` candidates from top-level classes in a Python target."""
    parts = raw_target.strip().replace("\\", "/").split("::")
    file_part = parts[0].strip()
    while file_part.startswith("./"):
        file_part = file_part[2:]
    if not file_part.endswith(".py"):
        return []
    target_path = Path(file_part)
    if not target_path.is_absolute():
        target_path = root / target_path
    if not target_path.is_file():
        return []
    try:
        tree = ast.parse(
            target_path.read_text(encoding="utf-8"),
            filename=str(target_path),
        )
    except (OSError, SyntaxError, ValueError):
        return []
    selected = parts[1].strip() if len(parts) > 1 and parts[1].strip() else None
    prefix = f"{module_classname}." if module_classname else ""
    return [
        f"{prefix}{node.name}"
        for node in tree.body
        if isinstance(node, ast.ClassDef)
        and (selected is None or node.name == selected)
    ]


def check_tier_c_provenance(
    check: Checker,
    stem: str,
    text: str,
    rows: Sequence[Any],
    allowed_entries: Sequence[Any],
    *,
    hld_text: str = "",
    scenario_tiers: Mapping[str, str] | None = None,
) -> None:
    """Validate TIER-C provenance via result_reports, multi-crate -p warnings, and #2235 filters."""
    _ = hld_text
    tier_c_rows = [row for row in rows if row.phase == "TIER-C"]
    for row in tier_c_rows:
        _check_multi_crate_nextest_warning(check, f"{stem}:{row.id}", row.command)

    covers_ids = extract_covers_ids(text)
    if not covers_ids:
        return

    if not any(row.expect.results for row in tier_c_rows):
        already = f"{stem}:Verification: Covers line but no TIER-C row with results"
        if already not in check.problems:
            check.problem(
                f"{stem}:Verification", "Covers line but no TIER-C row with results"
            )

    merged_tiers: dict[str, str] = dict(scenario_tiers or {})
    for sid, tier in cb.parse_scenario_tiers(text).items():
        if tier or sid not in merged_tiers:
            merged_tiers[sid] = tier

    tier_c_ids = [
        cid
        for cid in covers_ids
        if re.search(r"\bTier\s*C\b", merged_tiers.get(cid, ""), re.IGNORECASE)
    ]

    routing_globs = registry.test_path_globs(check.root)
    allows_test_change = any(
        (entry.new or entry.amend)
        and (
            registry.is_test_path(entry.pattern, routing_globs)
            or _holds_inline_tests(check, entry.pattern)
        )
        for entry in allowed_entries
    )

    for row in tier_c_rows:
        targets = _extract_tier_c_provenance_targets(row.command)
        derived_targets = [
            (raw_target, stack, rr.derive_expected_classname(raw_target, stack))
            for raw_target, stack in targets
        ]
        derived_classnames = [classname for _, _, classname in derived_targets]
        if tier_c_ids:
            for raw_target, stack, classname in derived_targets:
                case = rr.Case("", classname, "passed")
                failing = [
                    cid
                    for cid in tier_c_ids
                    if not rr.is_valid_integration_provenance(case, cid)
                ]
                if failing and stack == "python":
                    ast_classnames = _python_target_ast_classnames(
                        check.root, raw_target, classname
                    )
                    if ast_classnames:
                        failing = [
                            cid
                            for cid in failing
                            if not any(
                                rr.is_valid_integration_provenance(
                                    rr.Case("", cls_name, "passed"), cid
                                )
                                for cls_name in ast_classnames
                            )
                        ]
                if failing:
                    check.problem(
                        f"{stem}:{row.id}",
                        f"TIER-C target {raw_target!r} derives classname {classname!r} "
                        f"which fails integration provenance check for Tier C scenario(s) "
                        f"{', '.join(failing)}; include an integration token "
                        f"(e.g. *_integration, tests/integration/)",
                    )

        if row.expect.results and not allows_test_change:
            filters = _extract_single_test_filters(row.command)
            if len(filters) == 1:
                filter_name = filters[0]
                context_blob = " ".join([filter_name, *derived_classnames])
                if not any(
                    rr.reference_pattern(cid).search(context_blob) for cid in covers_ids
                ):
                    check.problem(
                        f"{stem}:{row.id}",
                        f"TIER-C row filters on single existing test {filter_name!r} "
                        f"lacking any Covers identifier ({', '.join(covers_ids)}) while "
                        f"Allowed files permits no new or amended test",
                    )


def _starts_test_runner(check: Checker, tokens: list[str]) -> bool:
    """Whether the command starts a known test runner, of browser tests or of others."""
    words = _runner_words(tokens)
    return (
        _playwright_args(check, tokens) is not None
        or _starts_other_test_runner(check, tokens)
        or registry._no_tests_runner(shlex.join(tokens)) is not None
        or words[:1] in (["gradle"], ["gradlew"])
        or words[:2] in (["dart", "test"], ["playwright", "test"])
        or (words[:1] == ["xcodebuild"] and "test" in words)
    )


def _runs_every_test(check: Checker, command: str, path: str) -> bool:
    """Whether a test runner of the command names no path, or only `.`, and does not leave the file out."""
    cargo_parts = {"--lib", "--bins", "--examples", "--benches", "--doc"}
    cargo_parts |= _CARGO_RESTRICTIVE_VALUE_FLAGS
    for sub in _split_sequential_subcommands(command):
        if not _starts_test_runner(check, sub):
            continue
        words, folders, left_out = _split_path_options(sub)
        cargo = _cargo_test_invocation(sub)
        options = {word.split("=")[0] for word in cargo[1]} if cargo else set()
        part_only = options & cargo_parts and not options & {"--tests", "--all-targets"}
        views = _views(path, folders)
        if part_only or any(_target_covers_path(v, p) for v in left_out for p in views):
            continue
        # `deno test` reads as a script named `test`; the safe Node runner is a test path itself.
        if all(
            operand in (".", "./", "test")
            or Path(operand).name == "run_safe_node_test.py"
            for operand in _command_target_operands(words)
        ):
            return True
    return False


def warn_ids_outside_tier_c(
    check: Checker,
    stem: str,
    text: str,
    rows: Sequence[Any],
    allowed_entries: Sequence[Any],
    scenario_tiers: Mapping[str, str] | None,
) -> None:
    """Warn about a planned test file that no TIER-C row runs, though a Covers id is Tier A (#2235).

    The done gate reads scenario ids from TIER-C reports only.
    """
    tiers = dict(scenario_tiers or {})
    tiers.update(
        (sid, tier) for sid, tier in cb.parse_scenario_tiers(text).items() if tier
    )
    tier_a_ids = [
        cid
        for cid in extract_covers_ids(text)
        if re.search(r"\bTier\s*A\b", tiers.get(cid, ""), re.IGNORECASE)
    ]
    reported = [row for row in rows if row.phase == "TIER-C" and row.expect.results]
    if not tier_a_ids or not reported:
        return
    routing_globs = registry.test_path_globs(check.root)
    planned = dict.fromkeys(
        _normalize_rel_claim(entry.pattern)
        for entry in allowed_entries
        if entry.new or entry.amend
    )
    for path in planned:
        if (
            GLOB_CHARS.search(path)
            or not registry.is_test_path(path, routing_globs)
            or Path(path).name == "conftest.py"
            or Path(path).suffix not in _TEST_SOURCE_SUFFIXES
        ):
            continue
        run = next(
            (
                row
                for row in rows
                if row.phase in ("RED", "GREEN")
                and _command_runs_file(row.command, path)
            ),
            None,
        )
        if run is None or any(
            _runs_every_test(check, r.command, path)
            or _command_runs_file(r.command, path)
            for r in reported
        ):
            continue
        check.warnings.append(
            f"{stem}:{run.id}: {path} is run here but by no TIER-C row, and scenario ids "
            "count only from TIER-C reports; run it in a TIER-C row or give "
            f"{', '.join(tier_a_ids)} a test there"
        )


_OUT_REDIR_OPS = frozenset({">", ">>", ">|", "1>", "1>>", "2>", "2>>", "&>", "&>>"})
_OUT_REDIR_PREFIX_RE = re.compile(r"^(?:[12&]?>>?|1>\|)(.+)$")
_IN_REDIR_PREFIX_RE = re.compile(r"^<(.+)$")
_EVIDENCE_OUT_FLAGS = frozenset(
    {
        "-o",
        "--out",
        "--output",
        "--out-file",
        "--output-file",
        "--write",
        "--dest",
        "--save",
        "--report",
        "--report-file",
        "--json-out",
        "--results",
        "--result",
        "--to",
        "--target",
        "--junitxml",
        "--csv",
        "--log",
        "--log-file",
    }
)
_EVIDENCE_IN_FLAGS = frozenset(
    {
        "-i",
        "--in",
        "--input",
        "--input-file",
        "--in-file",
        "--src",
        "--source",
        "--from",
        "--read",
        "--file",
        "-f",
        "--data",
        "--baseline",
        "--metrics",
    }
)
_READ_ONLY_CMDS = frozenset(
    {
        "cat",
        "head",
        "tail",
        "grep",
        "egrep",
        "fgrep",
        "rg",
        "awk",
        "sed",
        "jq",
        "yq",
        "wc",
        "sort",
        "uniq",
        "cut",
        "diff",
        "cmp",
        "test",
        "[",
        "stat",
        "sha256sum",
        "shasum",
        "md5sum",
        "ls",
        "file",
        "less",
        "more",
    }
)
_INLINE_WRITE_RE = re.compile(
    r"(?:\bwrite_text\b|\bwrite_bytes\b|\bwriteFile(?:Sync)?\b|\bjson\.dump\b|"
    r"""\bopen\s*\([^)]*['"][wa][+bt]*['"]|\bmode\s*=\s*['"][wa]|\bshutil\.copy|\bos\.replace|\btee\s|>{1,2}\s*)"""
)
_INLINE_READ_RE = re.compile(
    r"(?:\bread_text\b|\bread_bytes\b|\breadFile(?:Sync)?\b|\bjson\.load\b|"
    r"""\bopen\s*\([^)]*\)|\bcat\s|\bjq\s)"""
)
_STATIC_ANALYZER_VALUE_FLAGS = _PY_CAP_VALUE_FLAGS | frozenset(
    {
        "--format",
        "--packages",
        "--target",
        "--sdk",
        "--dart-sdk",
    }
)
_MAX_TIER_B_DIR_SCAN_FILES = 5000


def _split_raw_subcommands(command: str) -> list[list[str]]:
    """Split a shell command into subcommand token lists while preserving redirections."""
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        tokens = command.split()
    return _split_subcommands(tokens)


def _norm_ev_token(tok: str) -> str:
    return tok.strip().strip("'\"").replace("\\", "/").removeprefix("./")


def _classify_evidence_io(
    sub_tokens: Sequence[str],
    ev_path: str,
    evidence_map: Mapping[str, Any],
) -> tuple[bool, bool]:
    """Return `(reads, writes)` describing how `sub_tokens` interacts with `ev_path`."""
    if not sub_tokens:
        return (False, False)
    joined = " ".join(sub_tokens)
    if ev_path not in joined:
        return (False, False)

    reads = False
    writes = False
    has_other_output = False
    explicit_ev_hit = False

    unwrapped = _unwrap_runner_tokens(_strip_shell_redirections(sub_tokens))
    cmd_head = Path(unwrapped[0]).name.lower() if unwrapped else ""

    idx = 0
    while idx < len(sub_tokens):
        tok = sub_tokens[idx]
        if tok in _OUT_REDIR_OPS and idx + 1 < len(sub_tokens):
            target = _norm_ev_token(sub_tokens[idx + 1])
            if target == ev_path:
                writes = True
                explicit_ev_hit = True
            else:
                has_other_output = True
            idx += 2
            continue
        m_out = _OUT_REDIR_PREFIX_RE.match(tok)
        if m_out:
            target = _norm_ev_token(m_out.group(1))
            if target == ev_path:
                writes = True
                explicit_ev_hit = True
            else:
                has_other_output = True
            idx += 1
            continue
        if tok == "<" and idx + 1 < len(sub_tokens):
            if _norm_ev_token(sub_tokens[idx + 1]) == ev_path:
                reads = True
                explicit_ev_hit = True
            idx += 2
            continue
        m_in = _IN_REDIR_PREFIX_RE.match(tok)
        if m_in:
            if _norm_ev_token(m_in.group(1)) == ev_path:
                reads = True
                explicit_ev_hit = True
            idx += 1
            continue
        if tok in _EVIDENCE_OUT_FLAGS and idx + 1 < len(sub_tokens):
            target = _norm_ev_token(sub_tokens[idx + 1])
            if target == ev_path:
                writes = True
                explicit_ev_hit = True
            else:
                has_other_output = True
            idx += 2
            continue
        if tok in _EVIDENCE_IN_FLAGS and idx + 1 < len(sub_tokens):
            if _norm_ev_token(sub_tokens[idx + 1]) == ev_path:
                reads = True
                explicit_ev_hit = True
            idx += 2
            continue
        if "=" in tok and tok.startswith("-"):
            flag_part, val_part = tok.split("=", 1)
            norm_val = _norm_ev_token(val_part)
            flag_lower = flag_part.lower()
            is_out_flag = flag_lower in _EVIDENCE_OUT_FLAGS or any(
                w in flag_lower for w in ("out", "write", "save", "dest", "report")
            )
            is_in_flag = flag_lower in _EVIDENCE_IN_FLAGS or any(
                w in flag_lower for w in ("in", "src", "source", "read", "from")
            )
            if norm_val == ev_path:
                if is_out_flag and not is_in_flag:
                    writes = True
                    explicit_ev_hit = True
                elif is_in_flag:
                    reads = True
                    explicit_ev_hit = True
            elif is_out_flag:
                has_other_output = True
            idx += 1
            continue
        idx += 1

    # Inline interpreter snippets (`python -c "..."`, `bash -c "..."`, `node -e "..."`)
    for i, tok in enumerate(sub_tokens[:-1]):
        if tok in ("-c", "-e") and ev_path in sub_tokens[i + 1]:
            snippet = sub_tokens[i + 1]
            has_w = bool(_INLINE_WRITE_RE.search(snippet))
            has_r = bool(_INLINE_READ_RE.search(snippet))
            if has_w:
                writes = True
                explicit_ev_hit = True
            if has_r and not has_w:
                reads = True
                explicit_ev_hit = True

    if explicit_ev_hit:
        return (reads, writes)

    # Positional argument fallback (not bound by redirection, flag, or inline snippet)
    pos_args = [_norm_ev_token(t) for t in unwrapped[1:] if t and not t.startswith("-")]
    if ev_path not in pos_args:
        return (reads, writes)

    if cmd_head in ("tee", "touch"):
        return (False, True)
    if cmd_head in ("cp", "mv", "install"):
        return (ev_path != pos_args[-1], ev_path == pos_args[-1])
    if cmd_head in _READ_ONLY_CMDS or (
        cmd_head.startswith("python") and "-m" in unwrapped and "json.tool" in unwrapped
    ):
        return (True, False)

    ev_positions = [p for p in pos_args if p in evidence_map]
    if has_other_output or (len(ev_positions) > 1 and ev_path != ev_positions[-1]):
        return (True, False)
    if not evidence_map[ev_path].new:
        return (True, False)
    return (False, True)


def check_measure_evidence_ordering(
    check: Checker,
    stem: str,
    text: str,
    rows: Sequence[Any],
) -> None:
    """Flag any MEASURE row reading an Evidence file not written earlier and not tracked at HEAD."""
    evidence_entries = tc.parse_evidence_files(text)
    if not evidence_entries:
        return
    evidence_map = {
        _normalize_rel_claim(entry.pattern): entry for entry in evidence_entries
    }
    written: set[str] = set()

    for row in rows:
        for sub_tokens in _split_raw_subcommands(row.command):
            sub_written: list[str] = []
            for ev_path in evidence_map:
                reads, writes = _classify_evidence_io(sub_tokens, ev_path, evidence_map)
                if (
                    row.phase == "MEASURE"
                    and reads
                    and ev_path not in written
                    and not check.is_tracked(ev_path)
                ):
                    check.problem(
                        f"{stem}:{row.id}",
                        f"MEASURE row reads Evidence file '{ev_path}' which is not written "
                        "by an earlier row and is not tracked at HEAD",
                    )
                if writes:
                    sub_written.append(ev_path)
            written.update(sub_written)


def _extract_wrapper_dir_from_tokens(sub: Sequence[str]) -> str | None:
    """Extract `--directory` / `--project` / `-C` wrapper directory if present."""
    for idx, tok in enumerate(sub):
        if tok in ("--directory", "--project", "-C") and idx + 1 < len(sub):
            return sub[idx + 1]
        for pref in ("--directory=", "--project="):
            if tok.startswith(pref):
                return tok[len(pref) :]
    return None


def _extract_static_analyzer_targets(
    sub: Sequence[str],
) -> tuple[str, list[str]] | None:
    """Return `(tool_label, positional_targets)` when `sub` runs dart/flutter analyze, ruff, or mypy."""
    unwrapped = _unwrap_runner_tokens(sub)
    if not unwrapped:
        return None
    head = Path(unwrapped[0]).name.lower()
    if (
        _PY_INTERPRETER_RE.fullmatch(head)
        and len(unwrapped) >= 3
        and unwrapped[1] == "-m"
    ):
        unwrapped = unwrapped[2:]
        head = Path(unwrapped[0]).name.lower()

    tool_label = ""
    tail: list[str] = []
    if head in ("dart", "flutter") and unwrapped[1:2] == ["analyze"]:
        tool_label = f"{head} analyze"
        tail = unwrapped[2:]
    elif head == "ruff" and unwrapped[1:2] in (["check"], ["format"]):
        tool_label = f"ruff {unwrapped[1]}"
        tail = unwrapped[2:]
    elif head == "mypy":
        tool_label = "mypy"
        tail = unwrapped[1:]
    else:
        return None

    targets: list[str] = []
    idx = 0
    in_pos = False
    while idx < len(tail):
        tok = tail[idx]
        if in_pos:
            targets.append(tok)
            idx += 1
            continue
        if tok == "--":
            in_pos = True
            idx += 1
            continue
        if tok in _STATIC_ANALYZER_VALUE_FLAGS:
            idx += 2
            continue
        if tok.startswith("-"):
            idx += 1
            continue
        targets.append(tok)
        idx += 1
    return (tool_label, targets)


def check_tier_b_dir_scope_warning(
    check: Checker,
    stem: str,
    allowed_entries: Sequence[Any],
    rows: Sequence[Any],
) -> None:
    """Warn when a TIER-B analyzer targets a directory with gitignored generated files outside Allowed files."""
    if not check.in_git_repo or not allowed_entries:
        return
    allowed_patterns = [
        _normalize_rel_claim(entry.pattern)
        for entry in allowed_entries
        if _normalize_rel_claim(entry.pattern)
    ]
    if not allowed_patterns:
        return

    seen_warnings: set[tuple[str, str, str]] = set()
    for row in rows:
        if row.phase != "TIER-B":
            continue
        for sub in _tokenize_shell_subcommands(row.command):
            parsed = _extract_static_analyzer_targets(sub)
            if parsed is None:
                continue
            tool_label, targets = parsed
            wrapper_dir = _extract_wrapper_dir_from_tokens(sub)
            for raw_target in targets:
                norm_target = _resolve_target_with_wrapper_dir(raw_target, wrapper_dir)
                norm_target = norm_target.removeprefix("./").rstrip("/")
                if not norm_target:
                    norm_target = "."
                target_dir = (
                    check.root if norm_target == "." else (check.root / norm_target)
                )
                if not target_dir.is_dir():
                    continue
                # Skip when task explicitly claims the entire directory.
                if any(
                    pat in (norm_target, f"{norm_target}/", f"{norm_target}/**")
                    for pat in allowed_patterns
                ):
                    continue
                allowed_in_dir = [
                    pat
                    for pat in allowed_patterns
                    if norm_target == "."
                    or pat == norm_target
                    or pat.startswith(f"{norm_target}/")
                ]
                if not allowed_in_dir:
                    continue

                rel_files: list[str] = []
                for dirpath, dirnames, filenames in os.walk(target_dir):
                    dirnames[:] = [d for d in dirnames if d != ".git"]
                    for fname in filenames:
                        rel_p = (
                            (Path(dirpath) / fname).relative_to(check.root).as_posix()
                        )
                        rel_files.append(rel_p)
                        if len(rel_files) >= _MAX_TIER_B_DIR_SCAN_FILES:
                            break
                    if len(rel_files) >= _MAX_TIER_B_DIR_SCAN_FILES:
                        break
                if not rel_files:
                    continue

                ign_proc = subprocess.run(
                    ["git", "check-ignore", "--stdin"],
                    input="\n".join(rel_files) + "\n",
                    cwd=check.root,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if ign_proc.returncode != 0 or not ign_proc.stdout.strip():
                    continue

                ignored_outside = sorted(
                    {
                        line.strip()
                        for line in ign_proc.stdout.splitlines()
                        if line.strip()
                        and not any(
                            pat == line.strip() or _glob_matches(pat, line.strip())
                            for pat in allowed_in_dir
                        )
                    }
                )
                if not ignored_outside:
                    continue

                dedup_key = (row.id, tool_label, norm_target)
                if dedup_key in seen_warnings:
                    continue
                seen_warnings.add(dedup_key)
                sample = ", ".join(ignored_outside[:3])
                more = (
                    f" (+{len(ignored_outside) - 3} more)"
                    if len(ignored_outside) > 3
                    else ""
                )
                scoped_args = " ".join(allowed_in_dir[:4])
                check.warnings.append(
                    f"warning: {stem}:{row.id}: TIER-B `{tool_label}` targets directory "
                    f"'{norm_target}' covering a subset of Allowed files while holding "
                    f"gitignored generated file(s) ({sample}{more}); recommend file-scoped "
                    f"`{tool_label}` arguments (`{tool_label} {scoped_args}`)"
                )


def check_task(
    check: Checker,
    path: Path,
    text: str,
    design: bool,
    created: set[str],
    prereq_files: set[str] | None = None,
    *,
    hld_text: str = "",
    ancestor_new_files: set[str] | None = None,
    allow_existing_done_new: bool = False,
    is_intermediate_task: bool = False,
    scenario_tiers: Mapping[str, str] | None = None,
    sibling_new_files: set[str] | None = None,
) -> None:
    stem = path.stem
    check_frontmatter_review_tier(check, stem, text)
    rows = table_rows(check, stem, text)
    task_status = _task_status(text)
    allow_hist = task_status == "done" or (
        allow_existing_done_new and task_status in EXISTING_NEW_EXEMPT_STATUSES
    )
    check_structure(
        check,
        stem,
        path,
        text,
        rows,
        design=design,
        allow_historical=allow_hist,
    )
    for row in rows:
        if row.expect.results and not check.ignored(row.expect.results):
            check.problem(
                f"{stem}:{row.id}",
                f"results path {row.expect.results} is not ignored by git",
            )
        check_pytest_k(check, stem, row)
        check_portable_command(check, stem, row)
    check_weak_bdd(check, stem, text)
    if design or task_status != "done":
        allowed_entries = tc.parse_allowed_files(text)
        allowed_patterns = [entry.pattern for entry in allowed_entries]
        for row in rows:
            grep_err = check_unsatisfiable_grep_count_pipe(
                row.command, row.expect.exit_code
            )
            if grep_err:
                check.problem(f"{stem}:{row.id}", grep_err)
            sc_err = check_sync_contracts_diff_check_conflict(
                row.command, allowed_patterns, tc.path_matches
            )
            if sc_err:
                check.problem(f"{stem}:{row.id}", sc_err)
            bdd_flag_err = check_bdd_traceability_plan_flags(row.command)
            if bdd_flag_err:
                check.problem(f"{stem}:{row.id}", bdd_flag_err)
            if design and not allow_hist and hld_text:
                c2_defer_err = check_deferred_tier_c2_needs(
                    row.command, row.needs, hld_text
                )
                if c2_defer_err:
                    check.problem(f"{stem}:{row.id}", c2_defer_err)
        if design and not allow_hist:
            cargo_lock_tracked = check.is_tracked("Cargo.lock") or (
                not check.in_git_repo and (check.root / "Cargo.lock").is_file()
            )
            cargo_err = check_cargo_lock_pairing(
                allowed_patterns,
                [r.command for r in rows],
                cargo_lock_tracked,
                tc.path_matches,
            )
            if cargo_err:
                check.problem(f"{stem}:Files", cargo_err)
            check_kit_script_cli_flags(check, stem, text, rows)
            check_cargo_red_exit_code(check, stem, rows)
            check_monorepo_manifest_and_lockfile(check, stem, text, allowed_patterns)
            check_return_shape_callers(check, stem, text, allowed_patterns)
            if hld_text:
                check_hld_r6_coverage(check, stem, rows, hld_text)
            check_tier_c_provenance(
                check,
                stem,
                text,
                rows,
                allowed_entries,
                hld_text=hld_text,
                scenario_tiers=scenario_tiers,
            )
            warn_ids_outside_tier_c(
                check, stem, text, rows, allowed_entries, scenario_tiers
            )
        if is_python_task(text, rows):
            check_python_tier_b(
                check, stem, rows, text=text, allow_historical_prefix=allow_hist
            )
        for where, msg in TierBContractAdapter.validate_tier_b(
            check.root,
            stem,
            [entry for entry in allowed_entries if not entry.delete],
            rows,
            allow_historical_prefix=allow_hist,
        ):
            check.problem(where, msg)
        active_stacks = TierBContractAdapter.resolve_active_stacks(
            check.root,
            [entry.pattern for entry in allowed_entries],
        )
        tier_c_problems, tier_c_warnings = TierCTaxonomy.check_tier_c_rows(
            stem,
            rows,
            active_stacks,
        )
        for where, msg in tier_c_problems:
            check.problem(where, msg)
        check.warnings.extend(tier_c_warnings)
        if not allow_hist:
            check_rust_insource_unit_tests(check, stem, allowed_entries, rows)
        if design and not allow_hist:
            check_regression_coverage(check, stem, text, rows, hld_text=hld_text)
            check_shift_left_quality_guards(
                check,
                stem,
                allowed_entries,
                rows,
                is_intermediate_task=is_intermediate_task,
            )
            check_full_verify_sh_rows(check, stem, rows)
            if not allow_existing_done_new:
                check_playwright_repeats(check, stem, allowed_entries, rows)
            check_measure_evidence_ordering(check, stem, text, rows)
            check_tier_b_dir_scope_warning(check, stem, allowed_entries, rows)
        check_allowed(
            check,
            stem,
            text,
            design,
            prereq_files,
            ancestor_new_files=ancestor_new_files,
            allow_existing_done_new=allow_existing_done_new,
            task_status=task_status,
            created=created,
        )
        if design and task_status != "done":
            check_surgical_anchors(check, stem, text, sibling_new_files or set())
        check_evidence(
            check,
            stem,
            text,
            design,
            allow_existing_done_new=allow_existing_done_new,
            task_status=task_status,
        )
        check_grounding(
            check,
            stem,
            text,
            rows,
            created,
            skip_placeholder_paths=design and not allow_hist,
        )


def check_hld(
    check: Checker,
    hld_path: Path,
    text: str,
    tasks: dict[Path, str],
    created: set[str] | None = None,
    *,
    design: bool = False,
) -> None:
    name = hld_path.name
    if not tc.parse_protected_paths(text):
        check.problem(name, "no Protected paths: line")
    integration_roots = tc.parse_integration_test_roots(text)
    if integration_roots:
        for msg in TierCTaxonomy.validate_integration_test_roots(
            check.root,
            integration_roots,
            check.tracked,
            created or set(),
        ):
            check.problem(name, msg)
    for bad_ir in find_malformed_integration_results_lines(text):
        check.problem(name, f"Malformed Integration results directive: {bad_ir}")
    results = tc.parse_integration_results(text)
    if not results:
        check.problem(name, "no Integration results: line")
    for entry in results:
        command, arrow, report = entry.rpartition(" -> ")
        if not arrow or not command.strip() or not report.strip():
            check.problem(
                name, f"Integration results line is not <command> -> <path>: {entry}"
            )
        elif not check.ignored(report.strip()):
            check.problem(
                name, f"Integration results path {report.strip()} is not ignored by git"
            )
        if design and arrow and command.strip():
            _check_multi_crate_nextest_warning(
                check, f"{name}:Integration results", command.strip()
            )
    environment = tc.verification_environment(text)
    if environment is None or not environment.strip():
        check.problem(name, "## Verification Environment section is missing or empty")
        return
    specs = tc.parse_integration_result_specs(text)
    for spec in specs:
        for need in spec.needs:
            if need not in environment:
                kind_label = "Live integration" if spec.live else "Integration results"
                check.problem(
                    name,
                    f"{kind_label} needs variable '{need}' is not named in the Verification Environment section",
                )
    for path, task_text in tasks.items():
        try:
            rows, _ = tc.parse_verification(task_text)
        except tc.ContractError:
            continue
        for row in rows:
            for need in row.needs:
                if need not in environment:
                    check.problem(
                        f"{path.stem}:{row.id}",
                        f"Needs {need} is not named in the Verification Environment section",
                    )
    bdd_path = resolve_epic_doc(hld_path.parent, "bdd_scenarios")
    if bdd_path is not None:
        try:
            content = read_file(bdd_path)
            check_weak_bdd(check, bdd_path.name, content)
        except UsageError:
            pass


def check_r2_r3_parity(check: Checker, hld_path: Path, tasks: dict[Path, str]) -> None:
    epic_dir = hld_path.parent.name
    bdd_path = resolve_epic_doc(hld_path.parent, "bdd_scenarios")
    canonical_blocks: dict[str, list[str]] = {}
    if bdd_path is not None and bdd_path.is_file():
        try:
            canonical_blocks = sts.extract_scenario_blocks(read_file(bdd_path))
        except UsageError:
            pass

    for task_path, epic_text in tasks.items():
        stem = task_path.stem
        # R3: BDD verbatim check
        covers = extract_covers_ids(epic_text)
        if covers and canonical_blocks:
            task_blocks = sts.extract_scenario_blocks(epic_text)
            for cid in covers:
                if cid in canonical_blocks:
                    if cid in task_blocks and task_blocks[cid] != canonical_blocks[cid]:
                        assert bdd_path is not None
                        check.problem(
                            f"{stem}:BDD",
                            f"scenario {cid} differs from {bdd_path.name} (R3)",
                        )

        # R2: Mirror parity check if mirror exists
        features_dir = check.root / ".devtool" / "features"
        done_dir = features_dir / "done"
        mirror_path = features_dir / task_path.name
        if not mirror_path.is_file():
            mirror_path = done_dir / task_path.name
        if mirror_path.is_file():
            prefix = (
                f"](../../epic/{epic_dir}/"
                if mirror_path.parent == done_dir
                else f"](../epic/{epic_dir}/"
            )
            norm_mirror = read_file(mirror_path).replace(prefix, "](")
            if norm_mirror != epic_text:
                check.problem(
                    f"{stem}:Mirror",
                    "features mirror content differs from epic task (R2)",
                )


def repository_root() -> Path:
    done = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        check=False,
        capture_output=True,
        text=True,
    )
    if done.returncode != 0:
        raise UsageError("not inside a git repository")
    return Path(done.stdout.strip())


HLD_CHECKS_SKIPPED_NOTE = (
    "note: no --hld: skipped the checks that need the epic HLD (HLD declarations and "
    "task table, prerequisite epics, sibling tasks, BDD scenario tiers, R2/R3 parity)"
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--design", action="store_true")
    parser.add_argument("--allow-existing-done-new", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--json", dest="as_json", action="store_true")
    parser.add_argument("--hld", type=Path, default=None)
    parser.add_argument("--tasks", nargs="+", type=Path, default=None)
    parser.add_argument("--check-plan", type=Path, default=None)
    args = parser.parse_args(argv)
    if args.check_plan is not None:
        if args.hld is not None or args.tasks is not None:
            print(
                "error: --check-plan cannot be combined with --hld or --tasks",
                file=sys.stderr,
            )
            return 2
    else:
        if args.hld is None and not args.tasks:
            parser.error("either --check-plan or --tasks (with --hld) is required")
        if not args.tasks:
            parser.error("the following arguments are required: --tasks")

    program_provenance: dict[str, list[str]] = {}
    try:
        check = Checker(repository_root())
        if args.check_plan is not None:
            plan_text = read_file(args.check_plan)
            program_provenance = check_standalone_plan(
                check, args.check_plan, plan_text
            )
        else:
            assert args.tasks is not None
            hld_path: Path | None = args.hld
            hld_text = read_file(hld_path) if hld_path is not None else ""
            tasks = {path: read_file(path) for path in args.tasks}
            all_epic_tasks = dict(tasks)
            epic_folder = hld_path.parent if hld_path is not None else None
            if (
                epic_folder is not None
                and epic_folder.is_dir()
                and epic_folder.parent.name == "epic"
            ):
                resolved_seen = {p.resolve() for p in all_epic_tasks}
                for sib in iter_task_files(epic_folder):
                    if sib.resolve() not in resolved_seen:
                        with_text = sib.read_text(encoding="utf-8", errors="ignore")
                        all_epic_tasks[sib] = with_text
                        resolved_seen.add(sib.resolve())
            ordered_all = sorted(all_epic_tasks.keys(), key=lambda p: p.stem)
            ancestors_map = _blocked_ancestors(all_epic_tasks, ordered_all)
            new_by_stem = {
                p.stem: {
                    _normalize_rel_claim(e.pattern)
                    for e in tc.parse_allowed_files(txt)
                    if e.new
                }
                for p, txt in all_epic_tasks.items()
            }
            prereq_files: set[str] = set()
            if hld_path is not None:
                prereq_dirs, prereq_errors = tc.resolve_prerequisite_epic_dirs(
                    check.root, hld_text, hld_path.parent.name
                )
                for err in prereq_errors:
                    check.problem(str(hld_path), err)
                prereq_files, _ = tc.collect_prerequisite_artifacts(
                    check.root, prereq_dirs
                )
            created = {
                entry.pattern
                for text in all_epic_tasks.values()
                for entry in tc.parse_allowed_files(text)
                if entry.new
            } | prereq_files
            created |= {
                entry.pattern
                for text in all_epic_tasks.values()
                for entry in tc.parse_evidence_files(text)
                if entry.new or entry.derived
            }
            check_duplicate_new_claims(check, tasks)
            final_task_path = (
                max(tasks.keys(), key=lambda p: _task_order_key(p, tasks[p]))
                if len(tasks) >= 2
                else None
            )
            bdd_doc = (
                resolve_epic_doc(hld_path.parent, "bdd_scenarios")
                if hld_path is not None
                else None
            )
            bdd_tiers: dict[str, str] = {}
            if bdd_doc is not None and bdd_doc.is_file():
                with contextlib.suppress(UsageError, OSError):
                    bdd_tiers = cb.scenario_tiers(bdd_doc)
            for path, text in tasks.items():
                anc_new = {
                    pat
                    for anc_stem in ancestors_map.get(path.stem, set())
                    for pat in new_by_stem.get(anc_stem, set())
                }
                check_task(
                    check,
                    path,
                    text,
                    args.design,
                    created,
                    prereq_files,
                    hld_text=hld_text,
                    ancestor_new_files=anc_new,
                    allow_existing_done_new=args.allow_existing_done_new,
                    is_intermediate_task=(
                        final_task_path is not None and path != final_task_path
                    ),
                    scenario_tiers=bdd_tiers,
                    sibling_new_files={
                        pat
                        for other, pats in new_by_stem.items()
                        if other != path.stem
                        for pat in pats
                    },
                )
            if hld_path is not None:
                check_hld(check, hld_path, hld_text, tasks, created, design=args.design)
            else:
                print(HLD_CHECKS_SKIPPED_NOTE, file=sys.stderr)
            if args.design:
                check_exclusive_ownership(check, tasks)
                check_parallel_lockfile_collisions(check, tasks)
                if hld_path is not None:
                    check_r2_r3_parity(check, hld_path, tasks)
                if not check.problems:
                    for path, text in tasks.items():
                        check_red_row_without_production_file(
                            check,
                            path.stem,
                            tc.parse_allowed_files(text),
                            _rows(text),
                        )
            for path, text in tasks.items():
                for row in _rows(text):
                    prog = tc.program_of(row.command, check.root)
                    if prog:
                        prov = f"{path.stem}:{row.id}"
                        if prov not in program_provenance.setdefault(prog, []):
                            program_provenance[prog].append(prov)
    except UsageError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    formatted_programs = [
        f"{prog} ({', '.join(program_provenance[prog])})"
        for prog in sorted(program_provenance.keys())
    ]
    if args.as_json:
        payload = {
            "status": "FAIL" if check.problems else "PASS",
            "problems": list(check.problems),
            "warnings": list(check.warnings),
            "implicit_protected_paths": formatted_programs,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 1 if check.problems else 0

    for warning in check.warnings:
        # Readers of this stream select warnings by this prefix; some are stored without it.
        prefix = "" if warning.startswith("warning: ") else "warning: "
        print(f"{prefix}{warning}", file=sys.stderr)
    if check.problems:
        for problem in check.problems:
            print(problem)
        print(
            f"Implicit protected paths: {', '.join(formatted_programs) if formatted_programs else 'none'}"
        )
        print(f"Result: {len(check.problems)} problems — FAIL")
        return 1

    if args.verbose:
        print(
            f"Implicit protected paths: {', '.join(formatted_programs) if formatted_programs else 'none'}"
        )
    print("Result: 0 problems — PASS")
    return 0


def _rows(text: str) -> list[Any]:
    try:
        parsed: tuple[list[Any], Any] = tc.parse_verification(text)
        return list(parsed[0])
    except tc.ContractError:
        return []


if __name__ == "__main__":
    sys.exit(main())
