#!/usr/bin/env python3
"""Find epics whose work is finished on a commit but which nobody closed.

An epic is *open* on a commit when all its tasks are settled, at least one of them is done, and
neither its HLD status nor `.devtool/PROJECT_LEDGER.md` says so. A branch in that state is ready to
be closed; a base branch in that state holds an epic that was merged without the finish step, and
the tasks dashboard then shows it as almost done for ever.

Everything is read from git objects, never from the working tree: `sync_task_status.py` mirrors task
states into other checkouts, so an uncommitted `done` on the base says nothing about a merge.

Standard library only: the PreToolUse command guard imports this file.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import subprocess

BASE_BRANCHES = ("develop", "main", "master")
GIT_TIMEOUT_SECONDS = 20
LEDGER = ".devtool/PROJECT_LEDGER.md"
KIT_ROOT = Path(__file__).resolve().parents[4]

_DONE = frozenset({"done", "archived", "completed"})
_SETTLED = _DONE | {"cancelled", "canceled", "abandoned"}
_AMBIENT_GIT_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX")
_LEDGER_ROW_RE = re.compile(
    r"^\s*-\s+\*\*\[\d{4}-\d{2}-\d{2}\]\s+`?([\w\-]+)`?\*\*:", re.MULTILINE
)
_FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---", re.DOTALL)
_HLD_STATUS_RE = re.compile(
    r"^(?:>\s*)?(?:[-*]\s+)?(?:\|\s*)?\*{0,2}Status\*{0,2}\s*[:|]\*{0,2}[ \t]*([^|\r\n]+)"
    r"|^#{2,3}\s+Status\s*\n+\s*([^\r\n#|]+)$",
    re.MULTILINE | re.IGNORECASE,
)
_CLOSED_STATUS_RE = re.compile(
    r"^(?:done|completed?|finished)\b|hoàn thành|hoàn tất|abandon|cancel|discard|supersed|hủy"
)
_DESIGN_DOC_RE = re.compile(
    r"^docs/superpowers/(?:specs|plans)/(?:\d{4}-\d{2}-\d{2}-)?(.+?)"
    r"(?:-design|-implementation-plan|-plan)?(?:\.en)?\.md$"
)


@dataclass(frozen=True)
class _Snapshot:
    """The closing state of every epic on one commit, keyed by normalised slug."""

    names: dict[str, str] = field(default_factory=dict)
    open: frozenset[str] = frozenset()
    closed: frozenset[str] = frozenset()
    ledger: frozenset[str] = frozenset()


def normalize_slug(slug: str) -> str:
    return slug.strip().lower().replace("_", "-")


def _git(root: Path, *args: str, stdin: bytes | None = None) -> bytes:
    env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    return subprocess.run(
        ["git", "-C", str(root), *args],
        input=stdin,
        capture_output=True,
        check=True,
        timeout=GIT_TIMEOUT_SECONDS,
        env=env,
    ).stdout


def _lines(root: Path, *args: str) -> list[str]:
    return _git(root, *args).decode("utf-8", "replace").splitlines()


def _read_blobs(root: Path, rev: str, paths: list[str]) -> dict[str, str]:
    """Read many files of one commit with a single git process; missing files are left out."""
    if not paths:
        return {}
    request = "".join(f"{rev}:{path}\n" for path in paths).encode()
    data = _git(root, "cat-file", "--batch", stdin=request)
    texts: dict[str, str] = {}
    pos = 0
    for path in paths:
        end = data.index(b"\n", pos)
        header = data[pos:end]
        pos = end + 1
        if header.endswith(b" missing"):
            continue
        size = int(header.rsplit(b" ", 1)[1])
        texts[path] = data[pos : pos + size].decode("utf-8", "replace")
        pos += size + 1
    return texts


def _frontmatter(text: str, key: str) -> str:
    block = _FRONTMATTER_RE.match(text)
    if block is None:
        return ""
    value = re.search(
        rf"^{key}\s*:\s*[\"']?([^\"'\r\n#]*)", block.group(1), re.MULTILINE
    )
    return value.group(1).strip().lower() if value else ""


def _hld_is_closed(text: str) -> bool:
    status = _HLD_STATUS_RE.search(text)
    if status is None:
        return False
    value = re.sub(r"[*_`]+", "", status.group(1) or status.group(2)).strip().lower()
    return "chưa" not in value and _CLOSED_STATUS_RE.search(value) is not None


def _snapshot(root: Path, rev: str) -> _Snapshot:
    tasks: dict[str, list[str]] = {}
    hlds: dict[str, str] = {}
    cards: list[str] = []
    for path in _lines(
        root,
        "ls-tree",
        "-r",
        "--name-only",
        rev,
        "--",
        ".devtool/epic",
        ".devtool/features",
    ):
        parts = path.split("/")
        name = parts[-1]
        if not name.endswith(".md") or name.endswith(".vi.md"):
            continue
        if parts[1] == "features" and name.startswith("task_"):
            cards.append(path)
        elif parts[1] == "epic" and len(parts) == 4:
            if name.startswith("task_"):
                tasks.setdefault(parts[2], []).append(path)
            elif name == f"{parts[2]}.md" or (
                name == f"{parts[2]}.en.md" and parts[2] not in hlds
            ):
                hlds[parts[2]] = path

    wanted = [p for paths in tasks.values() for p in paths] + [*hlds.values(), *cards]
    texts = _read_blobs(root, rev, [*wanted, LEDGER])
    ledger = frozenset(
        normalize_slug(slug) for slug in _LEDGER_ROW_RE.findall(texts.get(LEDGER, ""))
    )
    card_states: dict[str, list[str]] = {}
    for card in cards:
        text = texts.get(card, "")
        owner = normalize_slug(_frontmatter(text, "epic"))
        card_states.setdefault(owner, []).append(_frontmatter(text, "status"))

    names: dict[str, str] = {}
    is_open: set[str] = set()
    is_closed: set[str] = set(ledger)
    for slug in {*tasks, *hlds}:
        key = normalize_slug(slug)
        names[key] = slug
        if key in ledger or _hld_is_closed(texts.get(hlds.get(slug, ""), "")):
            is_closed.add(key)
            continue
        states = [_frontmatter(texts.get(p, ""), "status") for p in tasks.get(slug, [])]
        states += card_states.get(key, [])
        if _SETTLED.issuperset(states) and _DONE.intersection(states):
            is_open.add(key)
    return _Snapshot(names, frozenset(is_open), frozenset(is_closed), ledger)


def open_epics(root: Path, rev: str) -> list[str]:
    """Return the epics that are finished but not closed on `rev`."""
    snap = _snapshot(root, rev)
    return sorted(snap.names[key] for key in snap.open)


def newly_open_epics(root: Path, base: str, tip: str) -> list[str]:
    """Return the epics that merging `tip` into `base` would leave finished but not closed.

    An epic that was already in that state where the branch forked, or that the base has closed
    since, is not this branch's doing.
    """
    fork = _lines(root, "merge-base", base, tip)[0]
    touched = _lines(
        root,
        "diff",
        "--name-only",
        fork,
        tip,
        "--",
        ".devtool/epic",
        ".devtool/features",
    )
    if not touched:
        return []
    after = _snapshot(root, tip)
    if not after.open:
        return []
    keys = after.open - _snapshot(root, fork).open - _snapshot(root, base).closed
    return sorted(after.names[key] for key in keys)


def unrecorded_designs(root: Path, base: str, tip: str) -> list[str]:
    """Return new standalone designs or plans that `tip` ships together with code, unrecorded.

    A reminder and not a verdict: a plan can be delivered in several branches.
    """
    fork = _lines(root, "merge-base", base, tip)[0]
    added: set[str] = set()
    ships_code = False
    for line in _lines(root, "diff", "--name-status", "--no-renames", fork, tip):
        state, _, path = line.partition("\t")
        if path.startswith((".devtool/", "docs/")):
            doc = _DESIGN_DOC_RE.match(path)
            if state == "A" and doc and not path.endswith(".vi.md"):
                added.add(normalize_slug(doc.group(1)))
        elif not path.endswith(".md"):
            ships_code = True
    if not added or not ships_code:
        return []
    after = _snapshot(root, tip)
    known = after.ledger | _snapshot(root, base).ledger | set(after.names)
    return sorted(
        slug
        for slug in added
        if not any(
            slug == other
            or slug.startswith(f"{other}-")
            or other.startswith(f"{slug}-")
            for other in known
        )
    )


def closing_steps(slugs: list[str]) -> str:
    """Tell an agent how to close finished epics, with commands it can run from the branch."""
    sync = KIT_ROOT / "skills/dev-implementation/resources/scripts/sync_task_status.py"
    resume = KIT_ROOT / "scripts/resume_context.py"
    commands = "; ".join(
        f'python3 "{sync}" epic {slug} Done && '
        f'python3 "{resume}" --complete {slug} "<milestone summary>"'
        for slug in slugs
    )
    return (
        "Finish Gate 4 and Gate 5, then follow the Pre-Finish Hook of the "
        f"finishing-a-development-branch skill: {commands}; commit .devtool/ and docs/"
    )


def recording_step(slugs: list[str]) -> str:
    """Tell an agent how to record finished standalone designs in the project ledger."""
    resume = KIT_ROOT / "scripts/resume_context.py"
    return (
        f"no row in {LEDGER} for the design or plan {', '.join(slugs)}. If its work is complete, run "
        f'python3 "{resume}" --complete <slug> "<milestone summary>" and commit the ledger, '
        "or the tasks dashboard keeps showing it as unfinished"
    )
