#!/usr/bin/env python3
"""Mechanical checks for a document work item — the Kind: document path of quality_check.

Prose instructions to "check every link resolves" are exactly the kind of step that gets
skipped under load, so the mechanical half of Gate 2 is a script rather than a checklist.

Usage:
  check_document.py FILE [FILE ...]           run the mechanical checks
  check_document.py --require-toc FILE ...    require a complete table of contents
  check_document.py --require-bilingual FILE ... require matching .en.md/.vi.md files
  check_document.py --require-spec-sections FILE ... require Non-Goals and Shipped Announcement
  check_document.py --check-tracked-links FILE ... require local links to be git-tracked/staged
  check_document.py --changed-files F [F ...] apply the refusal rule and exit

--require-toc and --require-bilingual apply to lifecycle deliverables. They are opt-in because
task files, epic records and SKILL.md files are not deliverables and were never meant to carry
either contract. --require-spec-sections applies to dev-brainstorming specs only, for the same
reason.

Exit 0 clean, 1 on any finding.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import re
import subprocess
import sys
import urllib.parse

# Extensions that ship in a build. A document work item that touches one of these is
# development work, whatever the Kind field claims.
SHIPPED_SUFFIXES = {
    ".dart", ".kt", ".kts", ".java", ".swift", ".m", ".mm", ".h", ".c", ".cc", ".cpp",
    ".gradle", ".pbxproj", ".plist", ".xml", ".yaml", ".yml", ".json", ".lock",
    ".ts", ".tsx", ".js", ".jsx", ".py", ".rb", ".go", ".rs",
}
# …except these, which are documentation or workspace infrastructure despite the extension.
SHIPPED_EXCEPTIONS = re.compile(r"(?:^|/)(\.devtool|docs|\.github)/|(?:^|/)CHANGELOG\.md$")

PLACEHOLDER = re.compile(r"\b(TBD|TODO|FIXME|XXX)\b")

TOC_HEADING = re.compile(
    r"^##\s+.*(?:table of contents|contents|mục lục)\s*$", re.IGNORECASE
)

_FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_FENCE_CLOSE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})\s*$")
_THEMATIC_BREAK_RE = re.compile(r"^([-*_])(?:\s*\1){2,}\s*$")
_LIST_ITEM_RE = re.compile(r"^([-+*]|\d{1,9}[.)])(?:( +)(.*)|$)")
_STATE_DECL_RE = re.compile(
    r'^state\s+(?:"[^"]*"|(?!-+>)\S+)(?:\s+as\s+\w+)?(?=\s|$|\{)'
)
_STATE_NOTE_RE = re.compile(r"^note\s+(?:left|right)\s+of\b", re.IGNORECASE)
_STATE_END_NOTE_RE = re.compile(r"^end\s+note\b", re.IGNORECASE)
_STATE_TRANSITION_RE = re.compile(r"^.+?-->.+?:\s*(.+)$")
_EXEMPT_LINK_PREFIXES = ("http://", "https://", "mailto:", "conversation://")

_GIT_INDEX_PATH_CACHE: dict[pathlib.Path, pathlib.Path] = {}
_TRACKED_INDEX_CACHE: dict[tuple[pathlib.Path, int, int], frozenset[str]] = {}


def _match_list_item_content_col(expanded_line: str, base_col: int) -> int | None:
    """Return the CommonMark list-item content column if ``expanded_line`` starts a list item."""
    stripped = expanded_line.lstrip(" ")
    if not stripped:
        return None
    indent = len(expanded_line) - len(stripped)
    if indent > base_col + 3:
        return None
    if _THEMATIC_BREAK_RE.match(stripped):
        return None
    m_list = _LIST_ITEM_RE.match(stripped)
    if not m_list:
        return None
    marker = m_list.group(1)
    spaces = m_list.group(2) or ""
    rest = m_list.group(3) or ""
    if not rest.strip() or len(spaces) >= 5:
        return indent + len(marker) + 1
    return indent + len(marker) + len(spaces)


def _scan_fence_lines(
    raw_lines: list[str],
) -> tuple[list[tuple[int, str, str, str]], bool]:
    """Classify each line as unfenced or fence open/body/close per CommonMark list-aware rules."""
    events: list[tuple[int, str, str, str]] = []
    list_cols: list[int] = []
    open_fence = ""
    fence_lang = ""
    fence_container_col = 0

    for line_no, line in enumerate(raw_lines, 1):
        expanded = line.expandtabs(4)
        stripped = expanded.lstrip(" ")
        is_blank = not stripped
        indent = len(expanded) - len(stripped)

        if open_fence:
            if is_blank:
                events.append((line_no, line, "fence_body", fence_lang))
                continue
            if fence_container_col > 0 and indent < fence_container_col:
                open_fence = ""
                fence_lang = ""
                fence_container_col = 0
            else:
                rel = expanded[fence_container_col:]
                m_close = _FENCE_CLOSE_RE.match(rel)
                if (
                    m_close
                    and m_close.group(1)[0] == open_fence[0]
                    and len(m_close.group(1)) >= len(open_fence)
                ):
                    open_fence = ""
                    fence_lang = ""
                    fence_container_col = 0
                    events.append((line_no, line, "fence_close", ""))
                    continue
                events.append((line_no, line, "fence_body", fence_lang))
                continue

        if is_blank:
            events.append((line_no, line, "unfenced", ""))
            continue

        while list_cols and indent < list_cols[-1]:
            list_cols.pop()
        base_col = list_cols[-1] if list_cols else 0

        rel = expanded[base_col:]
        m_open = _FENCE_OPEN_RE.match(rel)
        if m_open and not (m_open.group(1)[0] == "`" and "`" in m_open.group(2)):
            open_fence = m_open.group(1)
            info_tokens = m_open.group(2).strip().split()
            fence_lang = info_tokens[0].lower() if info_tokens else ""
            fence_container_col = base_col
            events.append((line_no, line, "fence_open", fence_lang))
            continue

        new_col = _match_list_item_content_col(expanded, base_col)
        if new_col is not None:
            list_cols.append(new_col)
            after_marker = expanded[new_col:]
            m_inline_open = _FENCE_OPEN_RE.match(after_marker)
            if m_inline_open and not (
                m_inline_open.group(1)[0] == "`" and "`" in m_inline_open.group(2)
            ):
                open_fence = m_inline_open.group(1)
                info_tokens = m_inline_open.group(2).strip().split()
                fence_lang = info_tokens[0].lower() if info_tokens else ""
                fence_container_col = new_col
                events.append((line_no, line, "fence_open", fence_lang))
                continue

        events.append((line_no, line, "unfenced", ""))

    return events, bool(open_fence)


def _iter_fence_states(raw_lines: list[str]) -> tuple[list[tuple[int, str]], bool]:
    """Return ``(unfenced_numbered_lines, has_unclosed_fence)`` per CommonMark fence rules."""
    events, has_unclosed = _scan_fence_lines(raw_lines)
    unfenced = [
        (line_no, line) for line_no, line, kind, _ in events if kind == "unfenced"
    ]
    return unfenced, has_unclosed


def strip_code(text: str) -> str:
    """Blank out fenced blocks and inline code spans, preserving line numbering.

    A document that documents the placeholder check would otherwise fail it — observed, not
    hypothetical. verify.sh step 3 strips the same way before checking links.
    """
    raw_lines = text.split("\n")
    unfenced, _ = _iter_fence_states(raw_lines)
    out = [""] * len(raw_lines)
    for line_no, line in unfenced:
        out[line_no - 1] = re.sub(r"`[^`]*`", "", line)
    return "\n".join(out)


def _resolve_local_link_target(
    doc_path: pathlib.Path, link: str
) -> tuple[pathlib.Path | None, str | None]:
    """Resolve a local Markdown link or ``file://`` URI, returning ``(target, error)``."""
    if link.startswith(_EXEMPT_LINK_PREFIXES) or "<" in link or link.startswith("#"):
        return None, None
    if link.startswith("file://"):
        parsed = urllib.parse.urlparse(link)
        if parsed.netloc not in ("", "localhost") or not parsed.path:
            return None, f"link does not resolve: {link}"
        target = pathlib.Path(urllib.parse.unquote(parsed.path))
        if not target.exists():
            return None, f"link does not resolve: {link}"
        return target.resolve(), None

    raw_target = link.split("#", 1)[0]
    candidate = doc_path.parent / raw_target
    if not candidate.exists() and "%" in raw_target:
        decoded = doc_path.parent / urllib.parse.unquote(raw_target)
        if decoded.exists():
            candidate = decoded
    resolved = candidate.resolve()
    if not resolved.exists():
        return None, f"link does not resolve: {link}"
    return resolved, None


def _lexical_local_link_target(
    doc_path: pathlib.Path, link: str
) -> pathlib.Path | None:
    """Return the normalized lexical path for a local link without dereferencing a leaf symlink."""
    if link.startswith(_EXEMPT_LINK_PREFIXES) or "<" in link or link.startswith("#"):
        return None
    if link.startswith("file://"):
        parsed = urllib.parse.urlparse(link)
        if parsed.netloc not in ("", "localhost") or not parsed.path:
            return None
        return pathlib.Path(os.path.normpath(urllib.parse.unquote(parsed.path)))

    raw_target = link.split("#", 1)[0]
    base = doc_path.parent.resolve()
    candidate = pathlib.Path(os.path.normpath(str(base / raw_target)))
    if not candidate.exists() and not candidate.is_symlink() and "%" in raw_target:
        decoded_cand = pathlib.Path(
            os.path.normpath(str(base / urllib.parse.unquote(raw_target)))
        )
        if decoded_cand.exists() or decoded_cand.is_symlink():
            return decoded_cand
    return candidate


def _resolve_doc_repo_root(doc_path: pathlib.Path) -> pathlib.Path | None:
    """Resolve the canonical git toplevel for ``doc_path``, or None outside a git repo."""
    probe_dir = doc_path.parent.resolve()
    try:
        proc = subprocess.run(
            ["git", "-C", str(probe_dir), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    top = proc.stdout.strip()
    if proc.returncode != 0 or not top:
        return None
    return pathlib.Path(top).resolve()


def _get_git_index_path(resolved_root: pathlib.Path) -> pathlib.Path | None:
    """Return the cached ``<git_dir>/index`` path for ``resolved_root``."""
    cached = _GIT_INDEX_PATH_CACHE.get(resolved_root)
    if cached is not None:
        return cached
    try:
        proc = subprocess.run(
            ["git", "-C", str(resolved_root), "rev-parse", "--git-path", "index"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    raw_idx = proc.stdout.strip()
    if proc.returncode != 0 or not raw_idx:
        return None
    idx_path = pathlib.Path(raw_idx)
    if not idx_path.is_absolute():
        idx_path = resolved_root / idx_path
    idx_path = idx_path.resolve(strict=False)
    _GIT_INDEX_PATH_CACHE[resolved_root] = idx_path
    return idx_path


def _get_tracked_index(resolved_root: pathlib.Path) -> frozenset[str]:
    """Return the cached ``git ls-files -z`` set keyed by ``(resolved_root, idx_mtime_ns, idx_size)``."""
    idx_path = _get_git_index_path(resolved_root)
    idx_mtime_ns = -1
    idx_size = -1
    if idx_path is not None:
        try:
            st = idx_path.stat()
            idx_mtime_ns = st.st_mtime_ns
            idx_size = st.st_size
        except OSError:
            idx_mtime_ns = -1
            idx_size = -1

    cache_key = (resolved_root, idx_mtime_ns, idx_size)
    cached = _TRACKED_INDEX_CACHE.get(cache_key)
    if cached is not None:
        return cached

    try:
        proc = subprocess.run(
            ["git", "-C", str(resolved_root), "ls-files", "-z"],
            capture_output=True,
            check=False,
        )
    except OSError:
        tracked: frozenset[str] = frozenset()
    else:
        if proc.returncode != 0:
            tracked = frozenset()
        else:
            tracked = frozenset(
                entry.decode("utf-8", errors="surrogateescape")
                for entry in proc.stdout.split(b"\x00")
                if entry
            )

    stale_keys = [k for k in _TRACKED_INDEX_CACHE if k[0] == resolved_root]
    for old_key in stale_keys:
        _TRACKED_INDEX_CACHE.pop(old_key, None)
    _TRACKED_INDEX_CACHE[cache_key] = tracked
    return tracked


def _is_git_tracked_or_staged(
    doc_repo_root: pathlib.Path,
    target: pathlib.Path,
    *,
    lexical_target: pathlib.Path | None = None,
) -> bool:
    """Return True when ``target`` (or a git-tracked lexical symlink) is tracked or staged."""
    resolved_root = doc_repo_root.resolve()
    tracked_set = _get_tracked_index(resolved_root)

    def _matches_tracked(candidate: pathlib.Path) -> bool:
        try:
            rel_posix = candidate.relative_to(resolved_root).as_posix()
        except ValueError:
            return False
        if rel_posix == ".":
            return bool(tracked_set)
        if rel_posix in tracked_set:
            return True
        if candidate.is_dir():
            prefix = f"{rel_posix}/"
            return any(p.startswith(prefix) for p in tracked_set)
        return False

    if lexical_target is not None:
        lex_norm = lexical_target.parent.resolve() / lexical_target.name
        if _matches_tracked(lex_norm):
            return True

    return _matches_tracked(target.resolve())


def anchor(heading: str) -> str:
    h = re.sub(r"^#+\s*", "", heading).rstrip().lower()
    h = re.sub(r"[^\w\s-]", "", h)
    return "#" + h.replace(" ", "-")


def check_file(
    path: pathlib.Path,
    require_toc: bool = False,
    *,
    require_spec_sections: bool = False,
    check_tracked_links: bool = False,
) -> list[tuple[pathlib.Path, int, str]]:
    findings: list[tuple[pathlib.Path, int, str]] = []
    raw = path.read_text()
    prose = strip_code(raw)
    lines = prose.split("\n")
    raw_lines = raw.split("\n")

    for i, line in enumerate(lines, 1):
        m = PLACEHOLDER.search(line)
        if m:
            findings.append((path, i, f"placeholder {m.group(1)} in prose"))

    fence_events, has_unclosed_fence = _scan_fence_lines(raw_lines)
    unfenced_lines = [
        (line_no, line)
        for line_no, line, kind, _ in fence_events
        if kind == "unfenced"
    ]
    if has_unclosed_fence:
        findings.append((path, 0, "unbalanced code fences (unclosed fenced block)"))

    # Markdown lint & Diagram lint checks
    fence_lang = ""
    in_flowchart = False
    in_state_diagram = False
    in_state_note = False
    in_digraph = False

    for i, rline, kind, cur_lang in fence_events:
        stripped = rline.strip()

        if kind == "fence_close":
            fence_lang = ""
            in_flowchart = False
            in_state_diagram = False
            in_state_note = False
            in_digraph = False
            continue

        if kind == "fence_open":
            fence_lang = cur_lang
            if not fence_lang:
                findings.append(
                    (path, i, "fenced code block missing language tag (MD040)")
                )
            in_flowchart = False
            in_state_diagram = False
            in_state_note = False
            in_digraph = False
            continue

        # Outside code blocks
        if kind == "unfenced":
            fence_lang = ""
            in_flowchart = False
            in_state_diagram = False
            in_state_note = False
            in_digraph = False
            # Check heading without space after #: e.g. #Heading
            if re.match(r"^#{1,6}[^ \t#]", rline):
                findings.append((path, i, f"no space after '#' in heading (MD018): {stripped}"))
            continue

        # Inside code blocks
        if fence_lang == "mermaid":
            # Check for legacy graph syntax
            m_graph = re.match(r"^graph\s+(TD|LR|TB|RL|BT)", stripped)
            if m_graph:
                findings.append((path, i, f"legacy Mermaid syntax '{stripped}' — use 'flowchart {m_graph.group(1)}' instead"))
            elif stripped.startswith("flowchart"):
                in_flowchart = True
                in_state_diagram = False
                in_state_note = False
            elif stripped == "stateDiagram":
                findings.append((path, i, "legacy Mermaid syntax 'stateDiagram' — use 'stateDiagram-v2' instead"))
            elif re.match(r"^stateDiagram-v2\b", stripped):
                in_state_diagram = True
                in_flowchart = False
                in_state_note = False

            if in_flowchart:
                # Check unquoted parentheses/brackets/colons in node labels
                unquoted_sq = re.search(r'\b\w+\[(?!\s*["`\'])([^\]]*[\(\):][^\]]*)\]', stripped)
                if unquoted_sq:
                    findings.append((path, i, f"unquoted special characters in Mermaid node label: {unquoted_sq.group(0)} (enclose in double quotes)"))
                unquoted_dia = re.search(r'\b\w+\{(?!\s*["`\'])([^\}]*[\(\):][^\}]*)\}', stripped)
                if unquoted_dia:
                    findings.append((path, i, f"unquoted special characters in Mermaid diamond label: {unquoted_dia.group(0)} (enclose in double quotes)"))

            if in_state_diagram:
                if in_state_note:
                    if _STATE_END_NOTE_RE.match(stripped):
                        in_state_note = False
                    continue
                if not stripped or stripped.startswith("%%"):
                    continue
                if _STATE_NOTE_RE.match(stripped):
                    if ":" not in stripped:
                        in_state_note = True
                    continue
                if _STATE_DECL_RE.match(stripped):
                    continue
                m_trans = _STATE_TRANSITION_RE.match(stripped)
                if m_trans:
                    label = m_trans.group(1)
                    bad_tokens: list[str] = []
                    if ";" in label:
                        bad_tokens.append("';'")
                    if "->" in label:
                        bad_tokens.append("'->'")
                    label_without_arrows = label.replace("-->", "").replace("->", "")
                    if "--" in label_without_arrows:
                        bad_tokens.append("'--'")
                    if bad_tokens:
                        findings.append(
                            (
                                path,
                                i,
                                f"invalid token(s) {', '.join(bad_tokens)} in Mermaid "
                                f"stateDiagram-v2 transition label: {stripped} "
                                "(avoid ';', '--', and '->' after ':')",
                            )
                        )

        elif fence_lang in ("dot", "graphviz"):
            if "digraph" in stripped:
                in_digraph = True
            if in_digraph:
                # Using -- instead of ->
                if re.search(r'\w+\s+--\s+\w+', stripped):
                    findings.append((path, i, "invalid edge operator '--' in digraph — use '->' for directed edges"))
                # Statements should end with semicolon
                if stripped and not stripped.startswith(("//", "#", "/*", "*")) and not stripped.endswith((";", "{", "}")):
                    if not re.match(r"^(di)?graph\b", stripped) and not stripped.startswith("subgraph"):
                        findings.append((path, i, f"missing terminating semicolon ';' in DOT statement: {stripped}"))

    headings = [anchor(ln) for _, ln in unfenced_lines if re.match(r"^#{1,6}\s+", ln)]
    doc_repo_root = _resolve_doc_repo_root(path) if check_tracked_links else None
    for i, line in enumerate(lines, 1):
        for link in re.findall(r"\]\(([^)]+)\)", line):
            if link.startswith(_EXEMPT_LINK_PREFIXES) or "<" in link:
                continue
            if link.startswith("#"):
                if link.lower() not in headings:
                    findings.append((path, i, f"anchor has no matching heading: {link}"))
                continue
            target, err = _resolve_local_link_target(path, link)
            if err is not None:
                findings.append((path, i, err))
                continue
            if check_tracked_links and target is not None and doc_repo_root is not None:
                lexical = _lexical_local_link_target(path, link)
                if not _is_git_tracked_or_staged(
                    doc_repo_root, target, lexical_target=lexical
                ):
                    findings.append(
                        (
                            path,
                            i,
                            f"link target is untracked and will not exist in a worktree: {link}",
                        )
                    )

    if require_toc:
        sections = [ln for _, ln in unfenced_lines if re.match(r"^##\s+", ln)]
        plan_tasks = [ln for _, ln in unfenced_lines if re.match(r"^###\s+Task\s+\d+\b", ln)]
        navigable_headings = sections + plan_tasks
        toc_sections = [ln for ln in sections if TOC_HEADING.match(ln)]
        linked_anchors = set(re.findall(r"\]\((#[^)]+)\)", prose.lower()))
        if not toc_sections:
            findings.append((path, 0, "no table of contents heading — a reader cannot navigate it"))
        for heading in navigable_headings:
            if TOC_HEADING.match(heading):
                continue
            heading_anchor = anchor(heading)
            if heading_anchor not in linked_anchors:
                findings.append((path, 0,
                                 f"table of contents does not link section: {heading}"))
    if require_spec_sections:
        findings += check_spec_sections(path)
    return findings


def spec_sections(raw_lines: list[str]) -> dict[str, tuple[int, list[tuple[int, str]]]]:
    """Map each level-two heading outside a fenced block to its line and its numbered body lines.

    A body runs to the next level-two heading, so deeper headings belong to it. A repeated
    heading keeps its first occurrence. A fence opens only on a line indented by at most three
    spaces, and a backtick run followed by another backtick on the same line is an inline code
    span, not a fence.
    """
    sections: dict[str, tuple[int, list[tuple[int, str]]]] = {}
    body: list[tuple[int, str]] | None = None
    fence = ""
    for number, line in enumerate(raw_lines, 1):
        m_fence = re.match(r" {0,3}(`{3,}|~{3,})(.*)", line)
        if fence:
            if (m_fence and m_fence.group(1)[0] == fence[0]
                    and len(m_fence.group(1)) >= len(fence) and not m_fence.group(2).strip()):
                fence = ""
        elif m_fence and not (m_fence.group(1)[0] == "`" and "`" in m_fence.group(2)):
            fence = m_fence.group(1)
        elif re.match(r"##(\s|$)", line):
            body = []
            sections.setdefault(line.rstrip(), (number, body))
            continue
        if body is not None:
            body.append((number, line))
    return sections


def check_spec_sections(path: pathlib.Path) -> list:
    """Require the sections dev-brainstorming adds to a spec: Non-Goals and Shipped Announcement.

    The announcement is what a user reads in release notes, so it must be plain prose; a code
    span or a fenced block there means the spec describes an implementation, not an outcome.
    """
    findings = []
    sections = spec_sections(path.read_text().split("\n"))
    for heading in ("## Non-Goals", "## Shipped Announcement"):
        if heading not in sections:
            findings.append((path, 0, f'missing section "{heading}"'))
            continue
        start, body = sections[heading]
        if not any(text.strip() for _, text in body):
            findings.append((path, start, f'section "{heading}" is empty'))
        elif heading == "## Shipped Announcement":
            for number, text in body:
                if "`" in text or text.lstrip().startswith("~~~"):
                    findings.append((path, number,
                                     f'"{heading}" must not contain code spans or fenced blocks'))
                    break
    return findings


def check_language_pairs(paths: list[pathlib.Path]) -> list:
    """Require every lifecycle document to have matching English and Vietnamese files."""
    findings = []
    normalized = {path.resolve() for path in paths}
    for path in paths:
        name = path.name
        if name.endswith(".en.md"):
            counterpart = path.with_name(name[:-6] + ".vi.md")
        elif name.endswith(".vi.md"):
            counterpart = path.with_name(name[:-6] + ".en.md")
        else:
            findings.append((path, 0,
                             "lifecycle document must use an .en.md or .vi.md language suffix"))
            continue
        if counterpart.resolve() not in normalized:
            state = "missing" if not counterpart.exists() else "not included in this check"
            findings.append((path, 0, f"language counterpart {state}: {counterpart.name}"))
            continue
        if name.endswith(".en.md"):
            english_structure = heading_structure(path)
            vietnamese_structure = heading_structure(counterpart)
            if english_structure != vietnamese_structure:
                findings.append((path, 0,
                                 "English/Vietnamese heading structure differs: "
                                 f"{english_structure} != {vietnamese_structure}"))
    return findings


def heading_structure(path: pathlib.Path) -> list[int]:
    """Return heading levels so translated pairs can be checked without comparing wording."""
    unfenced_lines, _ = _iter_fence_states(path.read_text().splitlines())
    return [
        len(match.group(1))
        for _, line in unfenced_lines
        if (match := re.match(r"^(#{1,6})\s+", line))
    ]


def _flatten_changed(changed: list[str]) -> list[str]:
    flattened: list[str] = []
    for entry in changed:
        for line in entry.splitlines():
            stripped = line.strip()
            if stripped:
                flattened.append(stripped)
    return flattened


def refusal(changed: list[str]) -> list[str]:
    offenders: list[str] = []
    for f in _flatten_changed(changed):
        p = pathlib.PurePosixPath(f)
        if SHIPPED_EXCEPTIONS.search(str(p)):
            continue
        if p.suffix in SHIPPED_SUFFIXES:
            offenders.append(f)
    return offenders


def _nearest_existing_dir(path: pathlib.Path) -> pathlib.Path:
    cur = path if path.is_dir() else path.parent
    while not cur.exists() and cur != cur.parent:
        cur = cur.parent
    return cur if cur.is_dir() else pathlib.Path.cwd()


def check_git_ignored(paths: list[pathlib.Path]) -> list[tuple[pathlib.Path, str]]:
    """Return `(path, rule_line)` for each file ignored by `.gitignore` inside a git worktree."""
    ignored: list[tuple[pathlib.Path, str]] = []
    for raw_path in paths:
        abs_path = raw_path.expanduser().resolve(strict=False)
        probe_dir = _nearest_existing_dir(abs_path)
        try:
            inside = subprocess.run(
                ["git", "-C", str(probe_dir), "rev-parse", "--is-inside-work-tree"],
                capture_output=True,
                text=True,
                check=False,
            )
            if inside.returncode != 0 or inside.stdout.strip().lower() != "true":
                continue
            chk = subprocess.run(
                ["git", "-C", str(probe_dir), "check-ignore", "-v", "--", str(abs_path)],
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError:
            continue
        if chk.returncode == 0:
            rule_line = chk.stdout.strip() or f".gitignore ignores {raw_path}"
            ignored.append((abs_path, rule_line))
    return ignored


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--changed-files", nargs="*", default=None)
    ap.add_argument("--require-toc", action="store_true",
                    help="require a complete table of contents (lifecycle deliverables)")
    ap.add_argument("--require-bilingual", action="store_true",
                    help="require matching .en.md and .vi.md lifecycle documents")
    ap.add_argument("--require-spec-sections", action="store_true",
                    help="require non-empty Non-Goals and plain-prose Shipped Announcement sections (specs)")
    ap.add_argument("--check-tracked-links", action="store_true",
                    help="fail when a local link resolves to a file not tracked or staged in git")
    ap.add_argument("--check-git-ignore", action="store_true",
                    help="exit 2 when a target spec/plan path is ignored by git")
    args = ap.parse_args()

    if args.check_git_ignore:
        if not args.files:
            print("  FAIL no files given — pass at least one spec or plan path", file=sys.stderr)
            return 2
        ignored = check_git_ignored([pathlib.Path(f) for f in args.files])
        if ignored:
            for abs_path, rule_line in ignored:
                print(f"  GIT_IGNORED_PATH: {rule_line}", file=sys.stderr)
                print(
                    "  Sanctioned options (do NOT run `git add -f` on agent judgment alone):\n"
                    f"    1. Keep untracked and pass absolute path `{abs_path}` to downstream steps/worktrees.\n"
                    "    2. Ask the repository owner for explicit permission before `git add -f`.\n"
                    "    3. Save the spec/plan in a tracked directory (e.g. `.devtool/epic/<epic_dir>/`).",
                    file=sys.stderr,
                )
            return 2
        for raw_f in args.files:
            print(f"  ok   path is not git-ignored: {raw_f}")
        return 0

    if args.changed_files is not None:
        flattened = _flatten_changed(args.changed_files)
        offenders = refusal(flattened)
        if offenders:
            print("  ABORT this is development work, not a document work item:")
            for f in offenders:
                print(f"    ships in the build: {f}")
            print("  Route it through dev-lifecycle. Kind: document cannot verify it.")
            return 1
        print(f"  ok   refusal rule: none of {len(flattened)} changed files ship in the build")
        return 0

    if not args.files:
        print("  FAIL no files given — check the invocation, not the content")
        return 1

    findings = []
    paths = [pathlib.Path(f) for f in args.files]
    for path in paths:
        findings += check_file(
            path,
            require_toc=args.require_toc,
            check_tracked_links=args.check_tracked_links,
        )
        if args.require_spec_sections:
            findings += check_spec_sections(path)
    if args.require_bilingual:
        findings += check_language_pairs(paths)
    for path, line, msg in findings:
        where = f"{path}:{line}" if line else str(path)
        print(f"  FAIL {where} — {msg}")
    print(f"  checked {len(args.files)} documents, {len(findings)} findings")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
