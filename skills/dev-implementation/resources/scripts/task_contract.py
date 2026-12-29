#!/usr/bin/env python3
"""Parse a task file's Verification contract, and fingerprint the worktree it is checked in.

Shared by run_task_checks.py and the other scripts that read task files, so every one of them reads a
task identically. Python 3 standard library only.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import _stack_lifecycle_registry as registry
from _epic_docs import is_task_markdown, iter_task_files, resolve_epic_doc
from check_bdd_traceability import covers_of, extract_covers_ids, iter_unfenced_lines
from result_reports import Case, belongs, duplicate_cases, verdicts


def _module_origin_matches(mod: Any, target: Path) -> bool:
    mod_file = getattr(mod, "__file__", None)
    if not isinstance(mod_file, str) or not mod_file:
        return False
    try:
        return Path(mod_file).resolve() == target.resolve()
    except OSError:
        return False


def _load_module_from_path(
    name: str,
    module_path: Path,
    *,
    search_dirs: Sequence[Path] = (),
) -> Any:
    resolved = module_path.resolve()
    if not resolved.is_file():
        raise ModuleNotFoundError(f"No module named {name!r}", name=name)
    existing = sys.modules.get(name)
    if existing is not None and _module_origin_matches(existing, resolved):
        return existing
    added_dirs: list[str] = []
    for candidate_dir in (resolved.parent, *search_dirs):
        dir_str = str(candidate_dir.resolve())
        if dir_str not in sys.path:
            sys.path.insert(0, dir_str)
            added_dirs.append(dir_str)
    try:
        spec = importlib.util.spec_from_file_location(name, resolved)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load module {name!r} from {resolved}")
        mod = importlib.util.module_from_spec(spec)
        prev = sys.modules.get(name)
        sys.modules[name] = mod
        try:
            spec.loader.exec_module(mod)
        except Exception:
            if prev is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = prev
            raise
        return mod
    finally:
        for dir_str in reversed(added_dirs):
            while dir_str in sys.path:
                sys.path.remove(dir_str)


PHASES = ("RED", "MEASURE", "GREEN", "REGRESSION", "TIER-B", "TIER-C")
HEADER = ["ID", "Phase", "Command", "Expect", "Needs"]
NONE_CELL = ("—", "-")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
EXIT_CLAUSE = re.compile(r"exit (?:(\d+)|non-zero)")
CLAUSE = re.compile(r'; (?:contains "([^"]*)"|results (\S+))')
NEEDS_NAME = re.compile(r"[A-Z_][A-Z0-9_]*")
ROW_ID = re.compile(r"V[0-9]+")
CODE_SPAN = re.compile(r"`([^`]+)`")
RED_NA = re.compile(r"^RED:\s*n/a\s*[—-]\s*(.+?)\s*$")
ALLOWED_BULLET = re.compile(
    r"^- `([^`]+)`((?:\s*(?:(?P<new>\(new\))|(?P<delete>\(delete\))|(?P<amend>\(amend\))|\(L\d+(?:\s*[-–:]\s*L?\d+)?\)|::\s*`?[A-Za-z_][\w.]*`?|[—–-]\s+(?P<reason>.*)))*)\s*$"
)
EVIDENCE_BULLET = re.compile(
    r"^- `([^`]+)`(?:\s*(?:(?P<new>\(new\))|(?P<derived>\(derived\))|[—–-]\s+(?P<reason>.*)))*\s*$"
)
_INNER_LINE_RANGE_RE = re.compile(r"\s*\(L\d+(?:\s*[-–:]\s*L?\d+)?\)\s*$")
EVIDENCE_FILE_RE = re.compile(
    r"^\.devtool/epic/[A-Za-z0-9_-]+/evidence/[A-Za-z0-9_.-]+$"
)
CONTRACT_SYNC_FILE = ".agents/contract_sync.json"
ENVIRONMENT_HEADING = re.compile(r"^## (?:\d+\.\s*)?Verification Environment\s*$")
INTERPRETERS = {
    "python",
    "python3",
    "bash",
    "sh",
    "zsh",
    "node",
    "deno",
    "ruby",
    "perl",
}
CONTROL_TOKENS = {"&&", "||", ";", "|"}
EXCLUDE_DEVTOOL = ":(exclude).devtool"
DIFF_PLAIN = (
    "--no-ext-diff",
    "--no-color",
)  # user diff settings must not change a patch id
DOD_REFERENCE = re.compile(
    r"\((V[0-9]+(?:,\s*V[0-9]+)*|Gate 5)\)\.?(?:\s*(?:[—–-]|\(|\[)\s*[^\n]*)?\s*$"
)
UNCHECKED_DOD_PREFIX = re.compile(r"^\[\s\]\s+")
CHECKED_DOD_PREFIX = re.compile(r"^\[[xX]\]\s+")
COMPLETED_AT_RE = re.compile(
    r"""^completedAt:[ \t]*(?!null\b|~(?=\s|$)|"null"|'null'|""|''|[ \t]*$)(\S+)""",
    re.MULTILINE,
)
DEPENDS_ON_EPIC_RE = re.compile(
    r"^-\s*\*\*(?:Depends on epic|Phụ thuộc vào epic)\*\*:\s*(.+)$", re.MULTILINE
)
SPEC_ERRATA_ITEM_RE = re.compile(
    r"^-\s*\*\*\[(SE-\d+)\]\s*([^*]+)\*\*:\s*(.+)$", re.MULTILINE
)


class ContractError(Exception):
    """A task file or HLD the parser cannot accept; the message names the row or section."""


@dataclass(frozen=True)
class Expect:
    exit_code: int | None
    nonzero: bool
    contains: tuple[str, ...]
    results: str | None


@dataclass(frozen=True)
class Row:
    id: str
    phase: str
    command: str
    expect_text: str
    expect: Expect
    needs: tuple[str, ...]


@dataclass(frozen=True)
class AllowedPath:
    pattern: str
    new: bool
    amend: bool = False
    reason: str = ""
    derived: bool = False
    delete: bool = False


@dataclass(frozen=True)
class ExistingTestChange:
    path: str
    kind: str  # "changed-lines" | "deleted" | "renamed" | "skip-marker"
    # `changed-lines` only: the base line ranges removed or replaced, e.g. "3-4, 8"
    base_lines: str = ""


@dataclass(frozen=True)
class EpicLayout:
    root: Path
    epic_dir: Path
    hld: Path
    scenarios: Path
    evidence: Path


def section(text: str, title: str) -> str | None:
    """Body under `## <title>` up to the next `## ` heading; fenced lines never count as headings."""
    body: list[str] = []
    found = False
    fence: str | None = None
    for line in text.splitlines():
        marker = FENCE.match(line)
        if marker:
            if fence is None:
                fence = marker.group(1)
            elif marker.group(1)[0] == fence[0] and len(marker.group(1)) >= len(fence):
                fence = None
        elif fence is None and line.startswith("## "):
            if found:
                break
            found = line[3:].strip() == title
            continue
        if found:
            body.append(line)
    return "\n".join(body) if found else None


def parse_expect(text: str) -> Expect:
    head = EXIT_CLAUSE.match(text)
    if not head:
        raise ContractError(
            f'Expect must start with "exit <n>" or "exit non-zero": {text!r}'
        )
    position = head.end()
    contains: list[str] = []
    results: str | None = None
    while position < len(text):
        clause = CLAUSE.match(text, position)
        if not clause:
            raise ContractError(f"Expect has an unknown clause: {text!r}")
        if clause.group(1) is not None:
            contains.append(clause.group(1))
        elif results is not None:
            raise ContractError(f"Expect has more than one results clause: {text!r}")
        else:
            results = clause.group(2)
        position = clause.end()
    exit_code = int(head.group(1)) if head.group(1) is not None else None
    return Expect(exit_code, exit_code is None, tuple(contains), results)


def split_cells(line: str) -> list[str]:
    inner = line.strip()
    inner = inner[1:] if inner.startswith("|") else inner
    inner = inner[:-1] if inner.endswith("|") and not inner.endswith("\\|") else inner
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", inner)]


def parse_row(cells: list[str], seen: set[str]) -> Row:
    row_id = cells[0]
    if not ROW_ID.fullmatch(row_id):
        raise ContractError(f"Verification row {row_id!r}: ID must look like V1")
    if row_id in seen:
        raise ContractError(f"Verification row {row_id}: duplicate ID")
    phase, command_cell, expect_text, needs_cell = cells[1:]
    if phase not in PHASES:
        raise ContractError(
            f"Verification row {row_id}: Phase must be one of {', '.join(PHASES)}"
        )
    span = CODE_SPAN.fullmatch(command_cell)
    if not span:
        raise ContractError(
            f"Verification row {row_id}: Command must be exactly one inline code span"
        )
    try:
        expect = parse_expect(expect_text)
    except ContractError as error:
        raise ContractError(f"Verification row {row_id}: {error}") from None
    needs: tuple[str, ...] = ()
    if needs_cell not in NONE_CELL:
        needs = tuple(name.strip() for name in needs_cell.split(","))
        if not all(NEEDS_NAME.fullmatch(name) for name in needs):
            raise ContractError(
                f"Verification row {row_id}: Needs must be — or names like TEST_DATABASE_URL"
            )
    return Row(
        row_id, phase, span.group(1).replace("\\|", "|"), expect_text, expect, needs
    )


def parse_verification(task_text: str) -> tuple[list[Row], str | None]:
    body = section(task_text, "Verification")
    if body is None:
        raise ContractError("task has no ## Verification section")
    lines = body.splitlines()
    table = [line for line in lines if line.lstrip().startswith("|")]
    if not table or split_cells(table[0]) != HEADER:
        raise ContractError(
            "Verification header must be exactly: " + "| " + " | ".join(HEADER) + " |"
        )
    rows: list[Row] = []
    seen: set[str] = set()
    for line in table[2:]:
        cells = split_cells(line)
        if len(cells) != len(HEADER):
            raise ContractError(
                f"Verification row {cells[0]!r}: expected {len(HEADER)} cells, found {len(cells)}"
            )
        rows.append(parse_row(cells, seen))
        seen.add(rows[-1].id)
    reason = next((m.group(1) for m in map(RED_NA.match, lines) if m), None)
    return rows, reason


def parse_allowed_files(task_text: str) -> list[AllowedPath]:
    body = section(task_text, "Files") or ""
    allowed: list[AllowedPath] = []
    listing = False
    for line in body.splitlines():
        if not listing:
            listing = line.strip() == "Allowed files:"
            continue
        bullet = ALLOWED_BULLET.match(line)
        if not bullet:
            break
        pattern = _INNER_LINE_RANGE_RE.sub("", bullet.group(1)).strip()
        allowed.append(
            AllowedPath(
                pattern,
                bool(bullet.group("new")),
                bool(bullet.group("amend")),
                (bullet.group("reason") or "").strip(),
                delete=bool(bullet.group("delete")),
            )
        )
    return allowed


def find_unparseable_allowed_bullets(task_text: str) -> list[str]:
    """`- ` lines of the `Allowed files:` list that `parse_allowed_files` would silently drop."""
    body = section(task_text, "Files") or ""
    unparseable: list[str] = []
    listing = False
    for line in body.splitlines():
        if not listing:
            listing = line.strip() == "Allowed files:"
            continue
        if not line.startswith("- "):
            break
        if not ALLOWED_BULLET.match(line):
            unparseable.append(line)
    return unparseable


def parse_evidence_files(task_text: str) -> list[AllowedPath]:
    body = section(task_text, "Files") or ""
    evidence: list[AllowedPath] = []
    listing = False
    for line in body.splitlines():
        if not listing:
            listing = line.strip() == "Evidence files:"
            continue
        bullet = EVIDENCE_BULLET.match(line)
        if not bullet:
            if not line.strip() and not evidence:
                continue
            break
        evidence.append(
            AllowedPath(
                bullet.group(1),
                bool(bullet.group("new")),
                reason=(bullet.group("reason") or "").strip(),
                derived=bool(bullet.group("derived")),
            )
        )
    return evidence


def parse_protected_paths(hld_text: str) -> list[str]:
    for line in hld_text.splitlines():
        if line.startswith("Protected paths:"):
            return [
                entry.strip()
                for entry in line.split(":", 1)[1].split(",")
                if entry.strip()
            ]
    return []


def parse_integration_test_roots(hld_text: str) -> list[str]:
    """Extract comma-separated paths or globs from `Integration test roots:` line(s)."""
    roots: list[str] = []
    fence: str | None = None
    for line in hld_text.splitlines():
        marker = FENCE.match(line)
        if marker:
            if fence is None:
                fence = marker.group(1)
            elif marker.group(1)[0] == fence[0] and len(marker.group(1)) >= len(fence):
                fence = None
            continue
        if fence is not None:
            continue
        stripped = line.strip()
        if stripped.startswith("Integration test roots:"):
            rest = stripped.split(":", 1)[1]
            for entry in rest.split(","):
                cleaned = entry.strip().strip("`").strip()
                if cleaned:
                    roots.append(cleaned)
    return roots


def parse_read_only_context(task_text: str) -> list[str]:
    """The first inline code span of each bullet under `Read-only context:` in `## Files`."""
    paths: list[str] = []
    listing = False
    for line in (section(task_text, "Files") or "").splitlines():
        if not listing:
            listing = line.strip() == "Read-only context:"
        elif line.startswith("- "):
            span = CODE_SPAN.search(line)
            if span:
                paths.append(span.group(1))
        elif line.strip():
            break
    return paths


def dod_bullets(task_text: str) -> list[str]:
    """Each `## Definition of Done` bullet as one line, wrapped continuation lines joined."""
    bullets: list[str] = []
    for line in (section(task_text, "Definition of Done") or "").splitlines():
        if line.startswith("- "):
            bullets.append(line[2:].strip())
        elif line.strip() and bullets and line[0] in " \t":
            bullets[-1] += " " + line.strip()
    return bullets


def is_gate5_dod_bullet(bullet: str) -> bool:
    """Return True when a Definition of Done bullet is deferred to `(Gate 5)` human review."""
    ref = DOD_REFERENCE.search(bullet)
    return bool(ref and ref.group(1) == "Gate 5")


def unchecked_dod_bullets(task_text: str, *, include_gate5: bool = False) -> list[str]:
    """Return Definition of Done bullets that carry an unchecked `- [ ]` checkbox.

    `(Gate 5)` bullets are exempted by default because `audit_epic.py` collects them
    for Phase 4.1 human sign-off after Gate 4 passes.
    """
    return [
        b
        for b in dod_bullets(task_text)
        if UNCHECKED_DOD_PREFIX.match(b)
        and (include_gate5 or not is_gate5_dod_bullet(b))
    ]


def has_completed_at(task_text: str) -> bool:
    """Return True when leading YAML frontmatter sets a non-null `completedAt` timestamp."""
    if not task_text.startswith("---"):
        return False
    frontmatter = task_text.split("\n---", 1)[0]
    return bool(COMPLETED_AT_RE.search(frontmatter))


_DOD_RESULT_NOTE_AFTER_REF = re.compile(
    r"(\((?:V[0-9]+(?:,\s*V[0-9]+)*|Gate 5)\)\.?)\s*(?:[—–-]|\(|\[)\s*[^\n]*$"
)


def normalize_dod_for_tamper(dod_section: str | None) -> str | None:
    """Normalize Definition of Done checkbox ticks and post-reference mechanical result notes for tamper comparison."""
    if dod_section is None:
        return None
    norm_lines: list[str] = []
    for line in dod_section.splitlines():
        cleaned = re.sub(r"^(\s*[-*]\s+)\[[ xX]\]\s+", r"\1[_] ", line)
        cleaned = _DOD_RESULT_NOTE_AFTER_REF.sub(r"\1", cleaned)
        norm_lines.append(cleaned.rstrip())
    return "\n".join(norm_lines)


INTEGRATION_PLAN_HEADING_RE = re.compile(
    r"^##\s+(?:\d+\.\s*)?Integration Test Plan\s*$", re.IGNORECASE
)
INTEGRATION_RESULTS_RE = re.compile(
    r"^Integration results(?:\s*\((?:(live),\s*)?needs:\s*([A-Z_][A-Z0-9_]*(?:\s*,\s*[A-Z_][A-Z0-9_]*)*)\s*\))?:\s*(.+)$"
)
INTEGRATION_RESULTS_PREFIX_RE = re.compile(r"^Integration results\b", re.IGNORECASE)
INTEGRATION_RESULTS_OUTSIDE_RE = re.compile(
    r"^Integration results(?:\s*\([^)]*\)|\s*:)", re.IGNORECASE
)
ANCHORED_API_ROUTE_RE = re.compile(
    r"(?<![\w./-])(?:https?://[^\s\"'`/]+)?/api/[\w\-/{}.:<>=]*[\w}>]"
)
EXCLUDED_ROUTE_EXTENSIONS = (
    ".rs",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".py",
    ".dart",
    ".kt",
    ".kts",
    ".swift",
    ".go",
    ".md",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".lock",
)
LINE_ANCHOR_TOKEN_RE = re.compile(r"^L\d+(?:\s*[-–:]\s*L?\d+)?$")
SINGLE_OR_RANGE_LINE_RE = re.compile(r"\bL(\d+)(?:\s*[-–:]\s*L?(\d+))?\b")
EXPLICIT_TIER_C2_COMMENT_RE = re.compile(r"#\s*tier:\s*c2\b", re.IGNORECASE)
DEFERRED_LIVE_MARKER_RE = re.compile(
    r"\b(?:deferred|blocked\s+upstream|upstream[- ]blocked|not\s+yet\s+served|pending\s+external|gate\s*5)\b",
    re.IGNORECASE,
)
PROTECTED_CONTRACT_CARRIERS = (
    ".agents/contract_map.json",
    ".agents/contract_sync.json",
)
GREP_BINARIES = frozenset({"grep", "egrep", "fgrep"})
GREP_SHORT_COUNT_RE = re.compile(r"^-[A-Za-z0-9]*c[A-Za-z0-9]*$")
INTERFACE_CHANGE_CUE_RE = re.compile(
    r"\b(?:interface|trait|abstract|protocol|constructor|init|param(?:eter)?s?|argument|field|member|method|signature|struct|extend\w*)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class IntegrationResultSpec:
    command: str
    report: str
    live: bool = False
    needs: tuple[str, ...] = ()


class AllowedLike(Protocol):
    @property
    def pattern(self) -> str: ...

    @property
    def new(self) -> bool: ...


def parse_integration_result_specs(hld_text: str) -> list[IntegrationResultSpec]:
    """Parse canonical `Integration results` directives from unfenced HLD lines."""
    specs: list[IntegrationResultSpec] = []
    for _line_no, raw in iter_unfenced_lines(hld_text):
        stripped = raw.strip()
        match = INTEGRATION_RESULTS_RE.match(stripped)
        if not match:
            continue
        is_live = match.group(1) == "live"
        needs_part = match.group(2)
        body = match.group(3).strip()
        if "->" in body:
            cmd_part, report_part = body.split("->", 1)
            cmd = cmd_part.strip()
            report = report_part.strip()
        else:
            cmd = body
            report = ""
        needs = (
            tuple(v.strip() for v in needs_part.split(",") if v.strip())
            if needs_part is not None
            else ()
        )
        specs.append(
            IntegrationResultSpec(command=cmd, report=report, live=is_live, needs=needs)
        )
    return specs


def parse_integration_results(hld_text: str) -> list[str]:
    """The text after `:` on each valid `Integration results` line, as written."""
    results: list[str] = []
    for _line_no, raw in iter_unfenced_lines(hld_text):
        match = INTEGRATION_RESULTS_RE.match(raw.strip())
        if match:
            results.append(match.group(3).strip())
    return results


def find_malformed_integration_results_lines(hld_text: str) -> list[str]:
    """Return unfenced HLD lines that begin as an `Integration results` directive but fail the grammar."""
    malformed: list[str] = []
    in_plan = False
    for _line_no, raw in iter_unfenced_lines(hld_text):
        stripped = raw.strip()
        if stripped.startswith("## "):
            in_plan = bool(INTEGRATION_PLAN_HEADING_RE.match(stripped))
            continue
        if not stripped:
            continue
        is_candidate = (
            bool(INTEGRATION_RESULTS_PREFIX_RE.match(stripped))
            if in_plan
            else bool(INTEGRATION_RESULTS_OUTSIDE_RE.match(stripped))
        )
        if is_candidate and not INTEGRATION_RESULTS_RE.match(stripped):
            malformed.append(stripped)
    return malformed


def extract_candidate_api_routes(text: str) -> list[str]:
    """Extract anchored `/api/...` HTTP route candidates, excluding source/config/doc paths."""
    routes: list[str] = []
    for match in ANCHORED_API_ROUTE_RE.finditer(text):
        raw = match.group(0)
        if "/src/" in raw or raw.endswith("/src"):
            continue
        if raw.lower().endswith(EXCLUDED_ROUTE_EXTENSIONS):
            continue
        cleaned = raw.split("{", 1)[0].rstrip("/")
        if not cleaned or "/src/" in cleaned or cleaned.endswith("/src"):
            continue
        if cleaned.lower().endswith(EXCLUDED_ROUTE_EXTENSIONS):
            continue
        if cleaned not in routes:
            routes.append(cleaned)
    return routes


def is_line_anchor_token(token: str) -> bool:
    """True when `token` is a single-line (`L769`) or line-range (`L10-L20`) anchor."""
    return bool(LINE_ANCHOR_TOKEN_RE.fullmatch(token.strip()))


def _tokenize_shell(command: str) -> list[str]:
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        return list(lexer)
    except ValueError:
        return command.split()


def _unwrap_command_tokens(tokens: Sequence[str]) -> list[str]:
    items = strip_wrappers(list(tokens))
    while items and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", items[0]):
        items = items[1:]
    return items


def _split_top_level_chains(command: str) -> list[str]:
    chains: list[str] = []
    buf: list[str] = []
    quote = ""
    depth = 0
    i = 0
    n = len(command)
    while i < n:
        ch = command[i]
        if quote:
            buf.append(ch)
            if ch == "\\" and quote == '"' and i + 1 < n:
                i += 1
                buf.append(command[i])
            elif ch == quote:
                quote = ""
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            buf.append(ch)
            buf.append(command[i + 1])
            i += 2
            continue
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
            i += 1
            continue
        if ch in ("(", "{"):
            depth += 1
            buf.append(ch)
            i += 1
            continue
        if ch in (")", "}") and depth > 0:
            depth -= 1
            buf.append(ch)
            i += 1
            continue
        if depth == 0:
            if ch == ";":
                seg = "".join(buf).strip()
                if seg:
                    chains.append(seg)
                buf = []
                i += 1
                continue
            if command.startswith("&&", i):
                seg = "".join(buf).strip()
                if seg:
                    chains.append(seg)
                buf = []
                i += 2
                continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        chains.append(tail)
    return chains


def _split_top_level_pipes(segment: str) -> list[str]:
    stages: list[str] = []
    buf: list[str] = []
    quote = ""
    depth = 0
    i = 0
    n = len(segment)
    while i < n:
        ch = segment[i]
        if quote:
            buf.append(ch)
            if ch == "\\" and quote == '"' and i + 1 < n:
                i += 1
                buf.append(segment[i])
            elif ch == quote:
                quote = ""
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            buf.append(ch)
            buf.append(segment[i + 1])
            i += 2
            continue
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
            i += 1
            continue
        if ch in ("(", "{"):
            depth += 1
            buf.append(ch)
            i += 1
            continue
        if ch in (")", "}") and depth > 0:
            depth -= 1
            buf.append(ch)
            i += 1
            continue
        if depth == 0 and ch == "|":
            if segment.startswith("||", i):
                buf.append("||")
                i += 2
                continue
            stages.append("".join(buf).strip())
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    stages.append("".join(buf).strip())
    return stages


def _stage_has_unguarded_grep_count(stage: str) -> bool:
    stripped = stage.strip()
    while len(stripped) >= 2 and (
        (stripped[0] == "(" and stripped[-1] == ")")
        or (stripped[0] == "{" and stripped[-1] == "}")
    ):
        stripped = stripped[1:-1].strip()
    tokens = _tokenize_shell(stripped)
    if not tokens:
        return False
    for idx, tok in enumerate(tokens[:-1]):
        if tok == "||" and tokens[idx + 1] in ("true", ":"):
            return False
    unwrapped = _unwrap_command_tokens(tokens)
    if not unwrapped or Path(unwrapped[0]).name not in GREP_BINARIES:
        return False
    skip_next = False
    for tok in unwrapped[1:]:
        if skip_next:
            skip_next = False
            continue
        if tok in CONTROL_TOKENS or tok == "--":
            break
        if tok in (
            "-e",
            "--regexp",
            "-f",
            "--file",
            "-m",
            "--max-count",
            "-A",
            "-B",
            "-C",
        ):
            skip_next = True
            continue
        if tok == "--count" or (
            tok.startswith("-")
            and not tok.startswith("--")
            and GREP_SHORT_COUNT_RE.match(tok)
        ):
            return True
    return False


def check_unsatisfiable_grep_count_pipe(
    command: str, exit_code: int | None
) -> str | None:
    """Reject `grep -c ... |` without `|| true` when `Expect` requires `exit 0` under `bash -o pipefail`."""
    if exit_code != 0:
        return None
    for chain in _split_top_level_chains(command):
        stages = _split_top_level_pipes(chain)
        if len(stages) < 2:
            continue
        for upstream in stages[:-1]:
            if _stage_has_unguarded_grep_count(upstream):
                return (
                    "unsatisfiable 'grep -c ... |' pipeline under 'bash -o pipefail' with 'exit 0' "
                    "(grep -c exits 1 on 0 matches); use '! grep -q PATTERN <file>' instead"
                )
    return None


def _iter_subcommands(command: str) -> list[list[str]]:
    tokens = _tokenize_shell(command)
    subs: list[list[str]] = []
    cur: list[str] = []
    for tok in tokens:
        if tok in CONTROL_TOKENS:
            if cur:
                subs.append(cur)
                cur = []
        else:
            cur.append(tok)
    if cur:
        subs.append(cur)
    return subs


def check_sync_contracts_diff_check_conflict(
    command: str,
    allowed_patterns: Sequence[str],
    path_matches_fn: Callable[[str, str], bool] | None = None,
) -> str | None:
    """Reject `sync_contracts.py diff-check` when protected contract carriers are in `Allowed files`."""
    matcher = path_matches_fn or path_matches
    has_carrier = any(
        pat.removeprefix("./") == carrier or matcher(pat, carrier)
        for pat in allowed_patterns
        for carrier in PROTECTED_CONTRACT_CARRIERS
    )
    if not has_carrier:
        return None
    for sub in _iter_subcommands(command):
        has_script = any(Path(tok).name == "sync_contracts.py" for tok in sub)
        if has_script and "diff-check" in sub:
            return (
                "sync_contracts.py diff-check cannot run in a task Verification row when "
                ".agents/contract_map.json or .agents/contract_sync.json is in Allowed files "
                "(diff-check rejects dirty protected contract paths); validate JSON/schema + "
                "'sync_contracts.py check' in the task row and run 'diff-check' at post-commit pr/epic gates"
            )
    return None


BDD_TRACEABILITY_REQUIRED_FLAGS = {
    "plan": (
        ("--scenarios", "<bdd_scenarios.md>"),
        ("--tasks", "<task_*.md ...>"),
    ),
    "tests": (
        ("--scenarios", "<bdd_scenarios.md>"),
        ("--roots", "<test_dir ...>"),
    ),
}


def _has_flag_value(tail: Sequence[str], flag: str) -> bool:
    return any(
        (tok == flag and idx + 1 < len(tail) and not tail[idx + 1].startswith("-"))
        or (tok.startswith(flag + "=") and bool(tok.split("=", 1)[1]))
        for idx, tok in enumerate(tail[1:], start=1)
    )


def check_bdd_traceability_plan_flags(command: str) -> str | None:
    """Require each mode's mandatory flags whenever a Verification row calls `check_bdd_traceability.py plan|tests`."""
    for sub in _iter_subcommands(command):
        script_idx = next(
            (
                i
                for i, tok in enumerate(sub)
                if Path(tok).name == "check_bdd_traceability.py"
            ),
            None,
        )
        if script_idx is None:
            continue
        tail = sub[script_idx + 1 :]
        if not tail or tail[0] not in BDD_TRACEABILITY_REQUIRED_FLAGS:
            continue
        required = BDD_TRACEABILITY_REQUIRED_FLAGS[tail[0]]
        if not all(_has_flag_value(tail, flag) for flag, _ in required):
            first, second = required
            return (
                f"check_bdd_traceability.py {tail[0]} requires both {first[0]} {first[1]} "
                f"and {second[0]} {second[1]} flags"
            )
    return None


def check_deferred_tier_c2_needs(
    command: str,
    needs: Sequence[str],
    hld_text: str,
) -> str | None:
    """Reject per-task `# tier: C2` rows whose `Needs` variable is marked deferred/blocked upstream in HLD."""
    if not needs or not EXPLICIT_TIER_C2_COMMENT_RE.search(command):
        return None
    unfenced = [line for _ln, line in iter_unfenced_lines(hld_text)]
    for need in needs:
        need_re = re.compile(rf"\b{re.escape(need)}\b")
        for line in unfenced:
            if INTEGRATION_RESULTS_RE.match(line.strip()):
                continue
            if need_re.search(line) and DEFERRED_LIVE_MARKER_RE.search(line):
                return (
                    f"Tier C2 row depends on Needs '{need}' which the HLD marks deferred/blocked upstream; "
                    f"move this live command to HLD 'Integration results (live, needs: {need}): ...' "
                    "and reference '(Gate 5)' in Definition of Done"
                )
    return None


def check_cargo_lock_pairing(
    allowed_patterns: Sequence[str],
    row_commands: Sequence[str],
    cargo_lock_tracked: bool,
    path_matches_fn: Callable[[str, str], bool] | None = None,
) -> str | None:
    """Fail when `Allowed files` touches `Cargo.toml` without tracked `Cargo.lock` (unless all cargo rows pass `--locked`)."""
    if not cargo_lock_tracked:
        return None
    if not any(Path(pat).name == "Cargo.toml" for pat in allowed_patterns):
        return None
    matcher = path_matches_fn or path_matches
    if any(
        pat.removeprefix("./") == "Cargo.lock" or matcher(pat, "Cargo.lock")
        for pat in allowed_patterns
    ):
        return None

    cargo_subs: list[list[str]] = []
    for cmd in row_commands:
        for sub in _iter_subcommands(cmd):
            unwrapped = _unwrap_command_tokens(sub)
            if not unwrapped or Path(unwrapped[0]).name != "cargo":
                continue
            rest = [tok for tok in unwrapped[1:] if not tok.startswith("+")]
            if rest and rest[0] == "fmt":
                continue
            cargo_subs.append(unwrapped)

    if cargo_subs and all("--locked" in sub for sub in cargo_subs):
        return None
    return (
        "Allowed files includes Cargo.toml in a repository with tracked Cargo.lock, "
        "but Cargo.lock is omitted from Allowed files (add Cargo.lock or pass --locked to every cargo command)"
    )


def find_cross_wave_interface_test_warnings(
    ordered_tasks: Sequence[tuple[Path, str]],
    ancestors_by_stem: dict[str, set[str]],
    parse_allowed_fn: Callable[[str], Sequence[AllowedLike]],
    section_fn: Callable[[str, str], str | None],
    is_test_fn: Callable[[str], bool],
    path_matches_fn: Callable[[str, str], bool] | None = None,
) -> list[str]:
    """Warn when Task B (ordered after Task A) extends an interface/class/constructor symbol `S`
    referenced in Task A alongside a `(new)` test file absent from Task B's `Allowed files` (#2281).
    """
    matcher = path_matches_fn or path_matches
    warnings: list[str] = []
    target_header_re = re.compile(
        r"^\s*-\s*\*\*(?:Target Files & Symbols|Target files and symbols)\*\*:\s*(.*)$",
        re.IGNORECASE,
    )
    sub_bullet_re = re.compile(r"^\s*-\s+`([^`]+)`:\s*(.*)$")
    code_span_re = re.compile(r"`([^`]+)`")
    type_ident_re = re.compile(r"^[A-Z][A-Za-z0-9_]*$")
    status_done_re = re.compile(r'^status:\s*["\']?done["\']?\s*$', re.MULTILINE)

    new_tests_by_task: list[tuple[Path, str, list[str]]] = []
    for path_a, text_a in ordered_tasks:
        allowed_a = parse_allowed_fn(text_a)
        new_tests = [
            ap.pattern
            for ap in allowed_a
            if ap.new
            and is_test_fn(ap.pattern)
            and not any(c in ap.pattern for c in "*?[")
        ]
        if new_tests:
            new_tests_by_task.append((path_a, text_a, new_tests))

    if not new_tests_by_task:
        return warnings

    order_index = {p.stem: idx for idx, (p, _t) in enumerate(ordered_tasks)}

    for path_b, text_b in ordered_tasks:
        if text_b.startswith("---") and status_done_re.search(
            text_b.split("\n---", 1)[0]
        ):
            continue
        impact_body = None
        for heading in (
            "Impact Analysis & Blast Radius",
            "Impact analysis & blast radius",
            "Impact Analysis and Blast Radius",
        ):
            impact_body = section_fn(text_b, heading)
            if impact_body:
                break
        if not impact_body:
            continue

        changed_symbols: list[str] = []
        in_targets = False
        for line in impact_body.splitlines():
            if target_header_re.match(line):
                in_targets = True
                continue
            if in_targets:
                if re.match(r"^\s*-\s+\*\*", line) or (
                    line.startswith("- ") and not line.startswith("  - ")
                ):
                    break
                sub_m = sub_bullet_re.match(line)
                if not sub_m:
                    continue
                target_path, rest = sub_m.group(1).strip(), sub_m.group(2)
                if is_test_fn(target_path):
                    continue
                if not INTERFACE_CHANGE_CUE_RE.search(
                    rest
                ) and not INTERFACE_CHANGE_CUE_RE.search(text_b):
                    continue
                for raw_tok in code_span_re.findall(rest):
                    base_sym = raw_tok.strip().removesuffix("()").split(".", 1)[0]
                    if type_ident_re.match(base_sym) and len(base_sym) >= 3:
                        if INTERFACE_CHANGE_CUE_RE.search(rest) or re.search(
                            rf"`{re.escape(base_sym)}`[^\n]*{INTERFACE_CHANGE_CUE_RE.pattern}"
                            rf"|{INTERFACE_CHANGE_CUE_RE.pattern}[^\n]*`{re.escape(base_sym)}`",
                            text_b,
                            re.IGNORECASE,
                        ):
                            if base_sym not in changed_symbols:
                                changed_symbols.append(base_sym)

        if not changed_symbols:
            continue

        allowed_b = [ap.pattern for ap in parse_allowed_fn(text_b)]
        anc_b = ancestors_by_stem.get(path_b.stem, set())

        for path_a, text_a, new_tests_a in new_tests_by_task:
            if path_a == path_b:
                continue
            anc_a = ancestors_by_stem.get(path_a.stem, set())
            if path_b.stem in anc_a:
                continue
            if path_a.stem not in anc_b and order_index.get(
                path_a.stem, 0
            ) >= order_index.get(path_b.stem, 0):
                continue

            missing_tests = [
                tf
                for tf in new_tests_a
                if not any(
                    bp.removeprefix("./") == tf.removeprefix("./") or matcher(bp, tf)
                    for bp in allowed_b
                )
            ]
            if not missing_tests:
                continue

            for sym in changed_symbols:
                if re.search(rf"\b{re.escape(sym)}\b", text_a):
                    warnings.append(
                        f"{path_b.name}: extends interface/constructor/struct symbol '{sym}' "
                        f"referenced by earlier {path_a.name}, whose (new) test file(s) "
                        f"({', '.join(missing_tests)}) are missing from {path_b.name} Allowed files"
                    )
    return warnings


def verification_environment(hld_text: str) -> str | None:
    """Body of the `## Verification Environment` section, numbered or not; None when the heading is absent."""
    body: list[str] = []
    found = False
    fence: str | None = None
    for line in hld_text.splitlines():
        marker = FENCE.match(line)
        if marker:
            fence = (
                marker.group(1)
                if fence is None
                else (None if marker.group(1)[0] == fence[0] else fence)
            )
        elif fence is None and line.startswith("## "):
            if found:
                break
            found = bool(ENVIRONMENT_HEADING.match(line))
            continue
        if found:
            body.append(line)
    return "\n".join(body) if found else None


def path_matches(pattern: str, path: str) -> bool:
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


def git_run(
    root: Path,
    *args: str,
    env: dict[str, str] | None = None,
    stdin: bytes | None = None,
) -> bytes:
    done = subprocess.run(
        ["git", *args], cwd=root, env=env, input=stdin, capture_output=True
    )
    if done.returncode != 0:
        raise ContractError(
            f"git {' '.join(args)} failed: {done.stderr.decode(errors='replace').strip()}"
        )
    return done.stdout


def strip_wrappers(tokens: list[str]) -> list[str]:
    while tokens:
        if tokens[:2] in (["uv", "run"], ["poetry", "run"]):
            tokens = tokens[2:]
        elif tokens[0] in ("npx", "fvm"):
            tokens = tokens[1:]
        elif tokens[0] == "env":
            tokens = tokens[1:]
            while tokens and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", tokens[0]):
                tokens = tokens[1:]
        else:
            break
    return tokens


D3NEXUS_SUBCOMMANDS: dict[str, str] = {
    "check-doc": "skills/doc_quality_check/resources/scripts/check_document.py",
    "check-contract": "skills/dev-implementation/resources/scripts/check_task_contract.py",
    "check-readiness": "skills/dev-implementation/resources/scripts/check_epic_readiness.py",
    "sync-status": "skills/dev-implementation/resources/scripts/sync_task_status.py",
    "run-checks": "skills/dev-implementation/resources/scripts/run_task_checks.py",
}


SHELL_BUILTINS = frozenset(
    {
        "test",
        "[",
        "true",
        "false",
        "cd",
        "set",
        "echo",
        "printf",
        "export",
        "unset",
        "command",
        "builtin",
        "exec",
    }
)


def program_of(command: str, root: Path) -> str | None:
    """The tracked file a command runs, or None when it runs something else."""
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return None
    for index, token in enumerate(tokens):
        if token in CONTROL_TOKENS:
            tokens = tokens[:index]
            break
    tokens = strip_wrappers(tokens)
    if not tokens:
        return None
    candidate: str | None
    first = tokens[0]
    base_first = Path(first).name
    if base_first == "d3nexus":
        if len(tokens) > 1 and tokens[1] in D3NEXUS_SUBCOMMANDS:
            candidate = D3NEXUS_SUBCOMMANDS[tokens[1]]
        else:
            candidate = first
    elif tokens[0] in INTERPRETERS:
        candidate = None
        for i, argument in enumerate(tokens[1:], start=1):
            if argument in ("-m", "-c"):
                break
            if not argument.startswith("-"):
                if (
                    Path(argument).name == "d3nexus"
                    and i + 1 < len(tokens)
                    and tokens[i + 1] in D3NEXUS_SUBCOMMANDS
                ):
                    candidate = D3NEXUS_SUBCOMMANDS[tokens[i + 1]]
                else:
                    candidate = argument
                break
    else:
        candidate = tokens[0]
    if not candidate or candidate in SHELL_BUILTINS:
        return None
    candidate = candidate[2:] if candidate.startswith("./") else candidate
    if (root / candidate).is_dir():  # a deleted tracked program must still resolve
        return None
    tracked = (
        subprocess.run(
            ["git", "ls-files", "--error-unmatch", "--", candidate],
            cwd=root,
            capture_output=True,
        ).returncode
        == 0
    )
    return candidate if tracked else None


def epic_layout(task_file: Path) -> EpicLayout:
    path = Path(task_file).resolve()
    try:
        top = git_run(path.parent, "rev-parse", "--show-toplevel").decode().strip()
    except (ContractError, OSError):
        raise ContractError(f"{task_file} is not inside a git repository") from None
    root = Path(top).resolve()
    parts = path.relative_to(root).parts if path.is_relative_to(root) else ()
    if not (
        len(parts) == 4
        and parts[:2] == (".devtool", "epic")
        and is_task_markdown(parts[3])
    ):
        raise ContractError("pass the task's mirror under .devtool/epic/<epic_dir>/")
    epic_dir = path.parent
    hld = resolve_epic_doc(epic_dir, epic_dir.name) or (
        epic_dir / f"{epic_dir.name}.md"
    )
    scenarios = resolve_epic_doc(epic_dir, "bdd_scenarios") or (
        epic_dir / "bdd_scenarios.md"
    )
    return EpicLayout(
        root, epic_dir, hld, scenarios, epic_dir / "evidence" / f"{path.stem}.json"
    )


def fingerprint(root: Path) -> tuple[str, str | None]:
    """Tree id of the worktree without .devtool/, and its stable patch id against HEAD outside .devtool/."""
    with tempfile.TemporaryDirectory() as scratch:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(scratch) / "index")}
        git_run(root, "read-tree", "HEAD", env=env)
        git_run(
            root,
            "rm",
            "-r",
            "-q",
            "--cached",
            "--ignore-unmatch",
            "--",
            ".devtool",
            env=env,
        )
        git_run(root, "add", "-A", "--", ".", EXCLUDE_DEVTOOL, env=env)
        tree = git_run(root, "write-tree", env=env).decode().strip()
        diff = git_run(
            root,
            "diff",
            *DIFF_PLAIN,
            "--cached",
            "HEAD",
            "--",
            ".",
            EXCLUDE_DEVTOOL,
            env=env,
        )
        patch = (
            git_run(root, "patch-id", "--stable", stdin=diff).decode().split()
            if diff
            else []
        )
    return tree, patch[0] if patch else None


def changed_paths(root: Path) -> list[str]:
    raw = git_run(root, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    entries = raw.decode("utf-8", "surrogateescape").split("\0")
    paths: list[str] = []
    index = 0
    while index < len(entries) and entries[index]:
        status, path = entries[index][:2], entries[index][3:]
        paths.append(path)
        index += 1
        if "R" in status or "C" in status:
            paths.append(entries[index])
            index += 1
    return paths


def _name_status(root: Path, revs: list[str]) -> list[tuple[str, str]]:
    """`(status letter, path)` of every change between `revs`; a rename is listed under its old path."""
    raw = git_run(root, "diff", *DIFF_PLAIN, "--name-status", "-M", "-z", *revs)
    fields = raw.decode("utf-8", "surrogateescape").split("\0")
    entries: list[tuple[str, str]] = []
    index = 0
    while index < len(fields) and fields[index]:
        status = fields[index][0]
        entries.append((status, fields[index + 1]))
        index += 3 if status in ("R", "C") else 2
    return entries


def _text_at(root: Path, rev: str | None, path: str) -> str | None:
    """Text of `path` at `rev`, or in the working tree for `None`; `None` when the file is absent."""
    if rev is None:
        try:
            return (root / path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
    try:
        return git_run(root, "show", f"{rev}:{path}").decode("utf-8", "replace")
    except ContractError:
        return None


def _adds_skip_marker(
    surfaces: registry.TriageSurfaceRegistry, path: str, lines: Sequence[str]
) -> bool:
    return any(surfaces.match_test_line(path, "+", line)[1] for line in lines)


def _line_diff(root: Path, revs: list[str], path: str) -> str:
    """`git diff -U0` of one file, with whitespace and blank-line changes ignored."""
    return git_run(
        root,
        "--literal-pathspecs",
        "diff",
        *DIFF_PLAIN,
        "--no-textconv",
        "-U0",
        "-w",
        "--ignore-blank-lines",
        *revs,
        "--",
        path,
    ).decode("utf-8", "replace")


def _removed_ranges(patch: str, first_line: int = 1) -> str:
    """Base lines that the hunks of `patch` remove or replace, from `first_line` on, as `3-4, 8`."""
    ranges: list[str] = []
    for hunk in re.finditer(r"^@@ -(\d+)(?:,(\d+))? ", patch, re.MULTILINE):
        start = max(int(hunk.group(1)), first_line)
        end = int(hunk.group(1)) + int(hunk.group(2) or 1) - 1
        if start <= end:
            ranges.append(str(start) if start == end else f"{start}-{end}")
    return ", ".join(ranges)


def _line_change_kind(
    root: Path,
    revs: list[str],
    path: str,
    surfaces: registry.TriageSurfaceRegistry,
) -> str | None:
    """`changed-lines` for a removed line, `skip-marker` for an added weakening line, else `None`."""
    patch = _line_diff(root, revs, path)
    _, has_hunk, hunks = patch.partition("\n@@")
    lines = hunks.splitlines() if has_hunk else []
    if any(line[:1] == "-" and line[1:].strip() for line in lines):
        return "changed-lines"
    added = [line[1:] for line in lines if line[:1] == "+"]
    return "skip-marker" if _adds_skip_marker(surfaces, path, added) else None


def _inline_tests_kind(
    base_tests: str,
    head_text: str | None,
    path: str,
    surfaces: registry.TriageSurfaceRegistry,
) -> str | None:
    """Compare the trailing test module of a Rust file with the one at head, ignoring blanks and indentation."""
    head_tests = ""
    if head_text is not None:
        head_split = registry.split_rust_inline_tests(head_text)
        head_tests = head_split.tests if head_split.kind == "trailing" else ""
    base = [line.strip() for line in base_tests.splitlines() if line.strip()]
    head = [line.strip() for line in head_tests.splitlines() if line.strip()]
    # `in` on an iterator consumes it, so this asks whether base is a subsequence of head
    remaining = iter(head)
    if not all(line in remaining for line in base):
        return "changed-lines"
    added = list((Counter(head) - Counter(base)).elements())
    return "skip-marker" if _adds_skip_marker(surfaces, path, added) else None


def existing_test_modifications(
    root: Path, base_rev: str, head_rev: str | None = None
) -> list[ExistingTestChange]:
    """Pre-existing test content that `head_rev` (the working tree for `None`) changes, deletes or renames.

    A line removed or changed is a modification; a line only added is not, unless it disables a test.
    Whitespace-only differences are ignored. A Rust file counts for its trailing test module, or for
    its whole content when its test lines cannot be told from its production lines.
    """
    revs = [base_rev] if head_rev is None else [base_rev, head_rev]
    globs = registry.test_path_globs(root)
    surfaces = registry.TriageSurfaceRegistry.from_repo(root)
    found: list[ExistingTestChange] = []
    for status, path in _name_status(root, revs):
        if path.startswith(".devtool/") or status not in ("M", "D", "R"):
            continue
        locked = registry.is_test_path(path, globs)
        split: registry.InlineTestSplit | None = None
        if not locked and path.endswith(".rs"):
            split = registry.split_rust_inline_tests(
                _text_at(root, base_rev, path) or ""
            )
            locked = split.kind == "unsplittable"
        kind: str | None = None
        first_test_line = 1
        if locked:
            kind = {"D": "deleted", "R": "renamed"}.get(status) or _line_change_kind(
                root, revs, path, surfaces
            )
        elif split is not None and split.kind == "trailing":
            head_text = _text_at(root, head_rev, path)
            kind = _inline_tests_kind(split.tests, head_text, path, surfaces)
            first_test_line = split.production.count("\n") + 1
        if kind:
            base_lines = (
                _removed_ranges(_line_diff(root, revs, path), first_test_line)
                if kind == "changed-lines"
                else ""
            )
            found.append(ExistingTestChange(path, kind, base_lines))
    return sorted(found, key=lambda change: (change.path, change.kind))


def red_command_could_not_run(exit_code: int | None) -> bool:
    """True when the shell could not start the command: 126 (not executable) or 127 (not found)."""
    return exit_code in (126, 127)


def integrity_mode(root: Path) -> str:
    """`report` only when the quality registry sets `verification_integrity` to exactly that; else `enforce`."""
    try:
        data = json.loads(
            (root / ".agents" / "quality" / "check_quality.json").read_text(
                encoding="utf-8"
            )
        )
    except (OSError, ValueError):
        return "enforce"
    is_report = (
        isinstance(data, dict) and data.get("verification_integrity") == "report"
    )
    return "report" if is_report else "enforce"


def load_evidence(path: Path) -> dict | None:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def save_evidence(path: Path, data: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def is_code_epic(hld_path: Path) -> bool:
    """True when the epic overview declares `Integration test roots:`, which makes it a code epic."""
    try:
        text = Path(hld_path).read_text(encoding="utf-8")
    except OSError:
        return False
    return any(line.startswith("Integration test roots:") for line in text.splitlines())


def row_problems(rows: list[Row], runs: dict) -> list[str]:
    """Condition 2: each table row needs a PASS record carrying the same command and expect."""
    problems: list[str] = []
    for row in rows:
        run = (
            runs.get(
                "red"
                if row.phase == "RED"
                else "measure"
                if row.phase == "MEASURE"
                else "verify"
            )
            or {}
        )
        record = next((r for r in run.get("rows", []) if r["id"] == row.id), None)
        if record is None or (
            record["outcome"] != "PASS" and record["outcome"] != "BLOCKED"
        ):
            problems.append(
                f"condition 2: row {row.id}: no PASS result in the evidence"
            )
        elif record["outcome"] == "BLOCKED":
            continue
        elif record["command"] != row.command:
            problems.append(
                f"condition 2: row {row.id}: recorded command differs from the table"
            )
        elif record["expect"] != row.expect_text:
            problems.append(
                f"condition 2: row {row.id}: recorded expect differs from the table"
            )
    return problems


def _is_devtool_only_ancestor(
    root: Path,
    red_head: str,
    verify_head: str,
    max_commits: int = 20,
    own_evidence_rel: str | None = None,
) -> bool:
    """True when `red_head` is a linear ancestor of `verify_head` within `max_commits`, touching only `.devtool/` and `CONTRACT_SYNC_FILE`."""
    if not red_head or not verify_head or max_commits < 0:
        return False
    anc = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "merge-base",
            "--is-ancestor",
            red_head,
            verify_head,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if anc.returncode != 0:
        return False
    rev = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "rev-list",
            "--parents",
            f"--max-count={max_commits + 1}",
            f"{red_head}..{verify_head}",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if rev.returncode != 0:
        return False
    lines = [ln.strip() for ln in rev.stdout.splitlines() if ln.strip()]
    if len(lines) > max_commits:
        return False
    shas: list[str] = []
    for line in lines:
        parts = line.split()
        if not parts or len(parts) > 2:
            return False
        shas.append(parts[0])
    for sha in shas:
        shown = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "-c",
                "core.quotepath=false",
                "show",
                "--no-renames",
                "--pretty=format:",
                "--name-only",
                sha,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if shown.returncode != 0:
            return False
        paths = [p.strip() for p in shown.stdout.splitlines() if p.strip()]
        if (
            not paths
            or any(
                not (p.startswith(".devtool/") or p == CONTRACT_SYNC_FILE)
                for p in paths
            )
            or (own_evidence_rel is not None and own_evidence_rel in paths)
        ):
            return False
    return True


def _is_non_allowed_ancestor(
    root: Path,
    red_head: str,
    verify_head: str,
    allowed_patterns: Sequence[str],
    max_commits: int = 20,
    own_evidence_rel: str | None = None,
) -> bool:
    """True when `red_head` is a linear ancestor of `verify_head` within `max_commits` and no intervening commit touched `allowed_patterns` or `own_evidence_rel`."""
    if not red_head or not verify_head or max_commits < 0:
        return False
    anc = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "merge-base",
            "--is-ancestor",
            red_head,
            verify_head,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if anc.returncode != 0:
        return False
    rev = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "rev-list",
            "--first-parent",
            "--parents",
            f"--max-count={max_commits + 1}",
            f"{red_head}..{verify_head}",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if rev.returncode != 0:
        return False
    lines = [ln.strip() for ln in rev.stdout.splitlines() if ln.strip()]
    if len(lines) > max_commits:
        return False
    shas: list[str] = []
    for line in lines:
        parts = line.split()
        if not parts or len(parts) != 2:
            return False
        shas.append(parts[0])
    touched_paths: set[str] = set()
    for sha in shas:
        dt = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "-c",
                "core.quotepath=false",
                "diff-tree",
                "--no-commit-id",
                "--no-renames",
                "--name-only",
                "-r",
                "-z",
                sha,
            ],
            capture_output=True,
            check=False,
        )
        if dt.returncode != 0:
            return False
        touched_paths.update(
            p for p in dt.stdout.decode("utf-8", "replace").split("\0") if p
        )
    if own_evidence_rel is not None and own_evidence_rel in touched_paths:
        return False
    return not any(
        path_matches(pattern, path)
        for path in touched_paths
        for pattern in allowed_patterns
    )


def _red_rows_match_table(rows: Sequence[Row], red_run: dict) -> bool:
    """True when every RED row in `red_run` and the task table match 1-to-1 in command and expect."""
    table_red = [row for row in rows if row.phase == "RED"]
    if not table_red:
        return False
    recorded_rows = [
        r
        for r in red_run.get("rows", [])
        if isinstance(r, dict) and r.get("phase") == "RED"
    ]
    if len(recorded_rows) != len(table_red):
        return False
    recorded_by_id = {str(r.get("id")): r for r in recorded_rows}
    for row in table_red:
        rec = recorded_by_id.get(row.id)
        if (
            rec is None
            or rec.get("command") != row.command
            or rec.get("expect") != row.expect_text
        ):
            return False
    return True


def evaluate_done_gate(task_file: Path) -> list[str]:
    """One message per failed done-gate condition for a task mirror; empty when the gate passes."""
    layout = epic_layout(task_file)
    task_text = Path(task_file).read_text(encoding="utf-8")
    try:
        rows, red_na = parse_verification(task_text)
    except ContractError as error:
        return [f"condition 2: {error}"]
    evidence = load_evidence(layout.evidence)
    if evidence is None:
        return [
            f"condition 1: evidence {layout.evidence} not found in this checkout — record it with "
            "run_task_checks.py and run the done gate in the epic worktree"
        ]
    runs = evidence.get("runs", {})
    needs_red = red_na is None and any(row.phase == "RED" for row in rows)
    needs_measure = any(row.phase == "MEASURE" for row in rows)
    missing = [
        kind
        for kind in (("red",) if needs_red else ())
        + (("measure",) if needs_measure else ())
        + ("verify",)
        if kind not in runs
    ]
    if missing:
        return [
            f"condition 1: evidence {layout.evidence} has no {kind} run"
            for kind in missing
        ]
    problems = row_problems(rows, runs)
    ids = {row.id for row in rows} | {"SCOPE"}
    problems += [
        f"condition 2: {kind} row {r['id']} is {r['outcome']} and no longer in the table"
        for kind, run in runs.items()
        for r in run["rows"]
        if r["id"] not in ids and r["outcome"] not in ("PASS", "BLOCKED")
    ]
    rows_by_id = {row.id: row for row in rows}
    verify_rows = runs.get("verify", {}).get("rows", [])
    has_passing_host_test = any(
        r.get("outcome") == "PASS"
        and (tr := rows_by_id.get(str(r.get("id", "")))) is not None
        and tr.phase in ("GREEN", "REGRESSION")
        for r in verify_rows
    )
    for kind, run in runs.items():
        for r in run["rows"]:
            if r["outcome"] != "BLOCKED":
                continue
            if kind == "verify" and has_passing_host_test:
                tr = rows_by_id.get(r["id"])
                reason_str = r.get("reason")
                if (
                    tr is not None
                    and tr.phase in ("TIER-C", "REGRESSION")
                    and tr.needs
                    and isinstance(reason_str, str)
                    and reason_str.startswith("unset:")
                    and reason_str.split(":", 1)[1].strip() in tr.needs
                ):
                    continue
            problems.append(
                f"condition 3: {kind} row {r['id']} is BLOCKED ({r.get('reason')})"
            )
    evidence_entries = parse_evidence_files(task_text)
    all_evidence_present = bool(evidence_entries) and all(
        (layout.root / ev.pattern).is_file()
        and (layout.root / ev.pattern).stat().st_size > 0
        for ev in evidence_entries
    )
    verify = runs["verify"]
    valid_measure_only = (
        needs_measure
        and runs.get("measure", {}).get("passed") is True
        and all_evidence_present
        and verify.get("patch_id") is None
    )
    if verify["tree"] != fingerprint(layout.root)[0]:
        problems.append(
            "condition 4: the verify run's tree differs from the current tree — "
            "files changed after verification"
        )
    if verify.get("patch_id") is None and not valid_measure_only:
        problems.append(
            "condition 4: verify saw no change outside .devtool — record verify before committing"
        )
    if needs_measure:
        measure = runs["measure"]
        if measure.get("passed") is not True:
            problems.append("condition 2: measure run did not pass")
        if measure.get("tree") != fingerprint(layout.root)[0]:
            problems.append(
                "condition 4: the measure run's tree differs from the current tree"
            )
    if needs_red:
        red = runs["red"]
        red_head = red.get("head")
        verify_head = verify.get("head")
        if red_head != verify_head:
            own_evidence_rel = layout.evidence.relative_to(layout.root).as_posix()
            allowed_patterns = [
                entry.pattern for entry in parse_allowed_files(task_text)
            ]
            if not (
                isinstance(red_head, str)
                and isinstance(verify_head, str)
                and (
                    _is_devtool_only_ancestor(
                        layout.root,
                        red_head,
                        verify_head,
                        own_evidence_rel=own_evidence_rel,
                    )
                    or _is_non_allowed_ancestor(
                        layout.root,
                        red_head,
                        verify_head,
                        allowed_patterns,
                        own_evidence_rel=own_evidence_rel,
                    )
                )
                and _red_rows_match_table(rows, red)
            ):
                problems.append(
                    "condition 5: red and verify were recorded on different commits"
                )
        if red["tree"] == verify["tree"] and not (
            valid_measure_only and red["finished"] <= verify["started"]
        ):
            problems.append(
                "condition 5: the red run's tree equals the verify run's tree — "
                "RED was not recorded before the change"
            )
        if red["finished"] > verify["started"]:
            problems.append(
                "condition 5: the red run finished after the verify run started"
            )
    cases = [
        Case(c["name"], c["classname"], c["status"])
        for r in verify["rows"]
        if r["phase"] == "TIER-C"
        for c in r.get("results", {}).get("digest", {}).get("cases", [])
    ]
    for identifier, (passed, detail) in verdicts(
        covers_of(Path(task_file)), cases
    ).items():
        if not passed:
            problems.append(f"condition 6: {identifier}: {detail}")
        duplicate = duplicate_cases([c for c in cases if belongs(c, identifier)])
        if duplicate:
            problems.append(f"condition 6: {identifier}: {duplicate}")
    scope = next((r for r in verify["rows"] if r["id"] == "SCOPE"), None)
    if scope is None or scope["outcome"] != "PASS":
        detail = "; ".join(scope.get("violations", [])) if scope else "no SCOPE row"
        problems.append(f"condition 7: SCOPE row is not PASS ({detail})")
    for ev in evidence_entries:
        ev_path = layout.root / ev.pattern
        if not ev_path.is_file() or ev_path.stat().st_size == 0:
            problems.append(
                f"condition 8: evidence file {ev.pattern} declared in Evidence files was not created or is empty"
            )
        elif ev.derived:
            verify_digests = runs.get("verify", {}).get("evidence_digests", {})
            sha256 = hashlib.sha256(ev_path.read_bytes()).hexdigest()
            if sha256 != verify_digests.get(ev.pattern):
                problems.append(
                    f"condition 8: derived evidence file {ev.pattern} digest does not match verify run"
                )
        elif needs_measure:
            measure_digests = runs.get("measure", {}).get("evidence_digests", {})
            sha256 = hashlib.sha256(ev_path.read_bytes()).hexdigest()
            if sha256 != measure_digests.get(ev.pattern):
                problems.append(
                    f"condition 8: evidence file {ev.pattern} digest does not match measure run"
                )
    if unchecked_dod_bullets(task_text):
        problems.append(
            "condition 9: Definition of Done contains unchecked '- [ ]' item(s) — "
            "tick '[x]' with mechanical verification summary before marking done"
        )
    head_rel = Path(task_file).resolve().relative_to(layout.root).as_posix()
    head_proc = subprocess.run(
        ["git", "-C", str(layout.root), "show", f"HEAD:{head_rel}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if head_proc.returncode == 0:
        if normalize_dod_for_tamper(
            section(task_text, "Definition of Done")
        ) != normalize_dod_for_tamper(section(head_proc.stdout, "Definition of Done")):
            problems.append(
                "condition 9: TASK_TAMPERED_ERROR: Definition of Done criteria altered from HEAD"
            )
    problems += [
        f"condition 10: (delete) path still exists: {entry.pattern}"
        for entry in parse_allowed_files(task_text)
        if entry.delete and os.path.lexists(layout.root / entry.pattern)
    ]
    return problems


def parse_depends_on_epics(hld_text: str) -> list[str]:
    """Extract comma-separated dependency epic identifiers from HLD text."""
    m = DEPENDS_ON_EPIC_RE.search(hld_text)
    if not m:
        return []
    raw = m.group(1).strip()
    tokens = [t.strip() for t in raw.split(",") if t.strip()]
    result: list[str] = []
    for token in tokens:
        clean = token.strip("`").strip()
        clean = re.sub(r"\s*\([^)]*\)", "", clean).strip()
        if not clean:
            continue
        if clean.lower() in ("none", "none.", "n/a", "không", "-"):
            continue
        if clean not in result:
            result.append(clean)
    return result


def parse_spec_errata(hld_text: str) -> list[tuple[str, str]]:
    """Extract (errata_id, description) tuples from '## Spec Errata' section."""
    sec_text = section(hld_text, "Spec Errata") or section(
        hld_text, "Đính chính Đặc tả (Spec Errata)"
    )
    if not sec_text:
        return []
    items: list[tuple[str, str]] = []
    for line in sec_text.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("- "):
            m = SPEC_ERRATA_ITEM_RE.match(s)
            if not m:
                raise ContractError(
                    "Spec Errata bullet must match '- **[SE-NN] <Section>**: <description>'"
                )
            items.append((m.group(1), m.group(3).strip()))
    return items


def resolve_prerequisite_epic_dirs(
    root: Path, hld_text: str, current_epic_dir: str | None = None
) -> tuple[list[str], list[str]]:
    """Perform depth-first topological resolution of prerequisite epics across .devtool/epic/."""
    sync_task_status: Any = _load_module_from_path(
        "sync_task_status", _SCRIPTS_DIR / "sync_task_status.py"
    )

    ordered_dirs: list[str] = []
    errors: list[str] = []
    visited: set[str] = set()
    visiting: list[str] = []

    def _resolve_dir(ident: str) -> str | None:
        if (root / ".devtool" / "epic" / ident).is_dir():
            return ident
        resolved = sync_task_status.find_epic_dir_for_slug(root, ident)
        if resolved and (root / ".devtool" / "epic" / resolved).is_dir():
            return resolved
        return None

    def _visit(dir_name: str, hld_content: str | None = None) -> None:
        if dir_name in visiting:
            cycle = [*visiting, dir_name]
            errors.append(f"Depends on epic cycle detected: {' -> '.join(cycle)}")
            return
        if dir_name in visited:
            return

        visiting.append(dir_name)

        if hld_content is None:
            hld_file = resolve_epic_doc(root / ".devtool" / "epic" / dir_name, dir_name)
            if hld_file is not None:
                try:
                    content = hld_file.read_text(encoding="utf-8")
                except OSError:
                    content = ""
            else:
                content = ""
        else:
            content = hld_content

        idents = parse_depends_on_epics(content)
        for ident in idents:
            resolved_dir = _resolve_dir(ident)
            if not resolved_dir:
                errors.append(
                    f"Depends on epic '{ident}' does not exist under .devtool/epic/"
                )
            else:
                _visit(resolved_dir)

        visiting.pop()
        visited.add(dir_name)
        if dir_name != current_epic_dir and dir_name not in ordered_dirs:
            ordered_dirs.append(dir_name)

    if current_epic_dir:
        visiting.append(current_epic_dir)
        for ident in parse_depends_on_epics(hld_text):
            resolved_dir = _resolve_dir(ident)
            if not resolved_dir:
                errors.append(
                    f"Depends on epic '{ident}' does not exist under .devtool/epic/"
                )
            else:
                _visit(resolved_dir)
        visiting.pop()
        visited.add(current_epic_dir)
    else:
        for ident in parse_depends_on_epics(hld_text):
            resolved_dir = _resolve_dir(ident)
            if not resolved_dir:
                errors.append(
                    f"Depends on epic '{ident}' does not exist under .devtool/epic/"
                )
            else:
                _visit(resolved_dir)

    return ordered_dirs, errors


def collect_prerequisite_artifacts(
    root: Path, prereq_dirs: list[str]
) -> tuple[set[str], dict[str, set[str]]]:
    """Scan task files in prerequisite epics and collect allowed files and new target symbols."""
    prereq_files: set[str] = set()
    prereq_symbols: dict[str, set[str]] = {}
    target_header_re = re.compile(
        r"^\s*-\s*\*\*(?:Target Files & Symbols|Target files and symbols)\*\*:\s*(.*)$",
        re.IGNORECASE,
    )
    sub_bullet_re = re.compile(r"^\s*-\s+`([^`]+)`:\s*(.*)$")
    new_sym_re = re.compile(r"\bnew\s+(?:`([^`]+)`|([A-Za-z_][\w.]*))")

    for prereq_dir in prereq_dirs:
        dir_path = root / ".devtool" / "epic" / prereq_dir
        if not dir_path.is_dir():
            continue
        for task_path in iter_task_files(dir_path):
            try:
                task_text = task_path.read_text(encoding="utf-8")
            except OSError:
                continue

            for entry in parse_allowed_files(task_text):
                prereq_files.add(entry.pattern)

            impact_body = section(task_text, "Impact Analysis & Blast Radius")
            if not impact_body:
                for heading in (
                    "Impact Analysis & Blast Radius",
                    "Impact analysis & blast radius",
                    "Impact Analysis and Blast Radius",
                ):
                    impact_body = section(task_text, heading)
                    if impact_body:
                        break
            if not impact_body:
                continue

            in_target_symbols = False
            target_lines: list[str] = []
            for line in impact_body.splitlines():
                if target_header_re.match(line):
                    in_target_symbols = True
                    continue
                if in_target_symbols:
                    if re.match(r"^\s*-\s+\*\*", line) or (
                        line.startswith("- ") and not line.startswith("  - ")
                    ):
                        break
                    target_lines.append(line)

            for line in target_lines:
                sub_m = sub_bullet_re.match(line)
                if not sub_m:
                    continue
                path_str = sub_m.group(1).strip()
                rest = sub_m.group(2)
                for sym_m in new_sym_re.finditer(rest):
                    token_raw = sym_m.group(1) or sym_m.group(2)
                    clean_name = token_raw.removesuffix("()")
                    name = clean_name.split(".")[-1]
                    prereq_symbols.setdefault(path_str, set()).add(name)

    return prereq_files, prereq_symbols
