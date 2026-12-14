#!/usr/bin/env python3
"""Mechanical checks for a document work item — the Kind: document path of quality_check.

Prose instructions to "check every link resolves" are exactly the kind of step that gets
skipped under load, so the mechanical half of Gate 2 is a script rather than a checklist.

Usage:
  check_document.py FILE [FILE ...]           run the mechanical checks
  check_document.py --require-toc FILE ...    require a complete table of contents
  check_document.py --require-bilingual FILE ... require matching .en.md/.vi.md files
  check_document.py --require-spec-sections FILE ... require Non-Goals and Shipped Announcement
  check_document.py --changed-files F [F ...] apply the refusal rule and exit

--require-toc and --require-bilingual apply to lifecycle deliverables. They are opt-in because
task files, epic records and SKILL.md files are not deliverables and were never meant to carry
either contract. --require-spec-sections applies to dev-brainstorming specs only, for the same
reason.

Exit 0 clean, 1 on any finding.
"""
from __future__ import annotations

import argparse
import pathlib
import re
import subprocess
import sys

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


def strip_code(text: str) -> str:
    """Blank out fenced blocks and inline code spans, preserving line numbering.

    A document that documents the placeholder check would otherwise fail it — observed, not
    hypothetical. verify.sh step 3 strips the same way before checking links.
    """
    out, fenced = [], False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            out.append("")
            continue
        out.append("" if fenced else re.sub(r"`[^`]*`", "", line))
    return "\n".join(out)


def anchor(heading: str) -> str:
    h = re.sub(r"^#+\s*", "", heading).rstrip().lower()
    h = re.sub(r"[^\w\s-]", "", h)
    return "#" + h.replace(" ", "-")


def check_file(path: pathlib.Path, require_toc: bool = False) -> list:
    findings = []
    raw = path.read_text()
    prose = strip_code(raw)
    lines = prose.split("\n")
    raw_lines = raw.split("\n")

    for i, line in enumerate(lines, 1):
        m = PLACEHOLDER.search(line)
        if m:
            findings.append((path, i, f"placeholder {m.group(1)} in prose"))

    fences = sum(1 for ln in raw_lines if ln.lstrip().startswith("```"))
    if fences % 2:
        findings.append((path, 0, f"unbalanced code fences ({fences} found)"))

    # Markdown lint & Diagram lint checks
    fence_len = 0
    fence_lang = ""
    in_flowchart = False
    in_digraph = False

    for i, rline in enumerate(raw_lines, 1):
        stripped = rline.strip()
        lstripped = rline.lstrip()

        # Check for code fence start/end
        m_fence = re.match(r"^(?P<fence>`{3,}|~{3,})(?P<lang>\S*)", lstripped)
        if m_fence:
            cur_len = len(m_fence.group("fence"))
            if fence_len == 0:
                # Opening fence
                fence_len = cur_len
                fence_lang = m_fence.group("lang").lower()
                if not fence_lang:
                    findings.append((path, i, "fenced code block missing language tag (MD040)"))
                in_flowchart = False
                in_digraph = False
                continue
            elif cur_len >= fence_len and not m_fence.group("lang"):
                # Closing fence
                fence_len = 0
                fence_lang = ""
                in_flowchart = False
                in_digraph = False
                continue

        # Outside code blocks
        if fence_len == 0:
            # Check heading without space after #: e.g. #Heading
            if re.match(r"^#{1,6}[^ \t#]", rline):
                findings.append((path, i, f"no space after '#' in heading (MD018): {stripped}"))
            continue

        # Inside code blocks (fence_len > 0)
        if fence_lang == "mermaid":
            # Check for legacy graph syntax
            m_graph = re.match(r"^graph\s+(TD|LR|TB|RL|BT)", stripped)
            if m_graph:
                findings.append((path, i, f"legacy Mermaid syntax '{stripped}' — use 'flowchart {m_graph.group(1)}' instead"))
            elif stripped.startswith("flowchart"):
                in_flowchart = True
            elif stripped == "stateDiagram":
                findings.append((path, i, "legacy Mermaid syntax 'stateDiagram' — use 'stateDiagram-v2' instead"))

            if in_flowchart:
                # Check unquoted parentheses/brackets/colons in node labels
                unquoted_sq = re.search(r'\b\w+\[(?!\s*["`\'])([^\]]*[\(\):][^\]]*)\]', stripped)
                if unquoted_sq:
                    findings.append((path, i, f"unquoted special characters in Mermaid node label: {unquoted_sq.group(0)} (enclose in double quotes)"))
                unquoted_dia = re.search(r'\b\w+\{(?!\s*["`\'])([^\}]*[\(\):][^\}]*)\}', stripped)
                if unquoted_dia:
                    findings.append((path, i, f"unquoted special characters in Mermaid diamond label: {unquoted_dia.group(0)} (enclose in double quotes)"))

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

    headings = [anchor(ln) for ln in raw_lines if re.match(r"^#{1,6} ", ln)]
    for i, line in enumerate(lines, 1):
        for link in re.findall(r"\]\(([^)]+)\)", line):
            if link.startswith(("http://", "https://", "mailto:")) or "<" in link:
                continue
            if link.startswith("#"):
                if link.lower() not in headings:
                    findings.append((path, i, f"anchor has no matching heading: {link}"))
                continue
            target = (path.parent / link.split("#")[0]).resolve()
            if not target.exists():
                findings.append((path, i, f"link does not resolve: {link}"))

    if require_toc:
        sections = [ln for ln in raw_lines if re.match(r"^##\s+", ln)]
        plan_tasks = [ln for ln in raw_lines if re.match(r"^###\s+Task\s+", ln)]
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
    return [len(match.group(1))
            for line in path.read_text().splitlines()
            if (match := re.match(r"^(#{1,6})\s+", line))]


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
        findings += check_file(path, require_toc=args.require_toc)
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
