#!/usr/bin/env python3
from __future__ import annotations

"""Mirror one epic task's Kanban status across every checkout of this repo.

`dev-implementation` runs an epic inside an isolated worktree, but the same
task files are also checked out in the main workspace -- and `dev-designer`
writes each task twice, into `.devtool/features/` and into
`.devtool/epic/<epic_dir>/`. Writing a status to only one of those four copies
leaves every other Kanban board stale for the whole epic.

This script writes them all:

    sync_task_status.py task <task_id> <status>
    sync_task_status.py epic <epic_dir> <status>

`task` mode rewrites `status`, `modified`, and -- on `done` -- `completedAt` in
the frontmatter of every copy of that task, in every checkout `git worktree
list` reports. `epic` mode rewrites the Meta Data `Status` line of the Epic
Overview resolved English-only via `_epic_docs.resolve_epic_doc` (`<epic_dir>.md`,
else legacy `<epic_dir>.en.md`; Vietnamese `*.vi.md` mirrors are never touched).

Only matched lines change; every other key and the whole document body survive
byte-for-byte. Frontmatter is parsed with the same hand-rolled regex idiom as
compute_execution_order.py -- deliberately no PyYAML, so this stays stdlib-only.
"""
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from typing import Any

try:
    from datetime import UTC
except ImportError:
    UTC = timezone.utc  # type: ignore[attr-defined]
from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parent
_KIT_SCRIPTS_DIR = Path(__file__).resolve().parents[4] / "scripts"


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


_state_envelope: Any
_state_envelope_path = _KIT_SCRIPTS_DIR / "_state_envelope.py"
if _state_envelope_path.is_file():
    try:
        _state_envelope = _load_module_from_path(
            "_state_envelope", _state_envelope_path
        )
    except ImportError:
        _state_envelope = None
else:
    _state_envelope = None

_load_module_from_path("_epic_docs", _SCRIPTS_DIR / "_epic_docs.py")
_load_module_from_path(
    "_stack_lifecycle_registry", _SCRIPTS_DIR / "_stack_lifecycle_registry.py"
)
_load_module_from_path("result_reports", _SCRIPTS_DIR / "result_reports.py")
_cbt: Any = _load_module_from_path(
    "check_bdd_traceability", _SCRIPTS_DIR / "check_bdd_traceability.py"
)
COVERS_LINE: Any = _cbt.COVERS_LINE
FENCE: Any = _cbt.FENCE
ID_SHAPE: Any = _cbt.ID_SHAPE
ID_TOKEN: Any = _cbt.ID_TOKEN
LEADING_TAG: Any = _cbt.LEADING_TAG
SCENARIO_LINE: Any = _cbt.SCENARIO_LINE
extract_covers_ids: Any = _cbt.extract_covers_ids

_resume_context: Any
_resume_context_path = _KIT_SCRIPTS_DIR / "resume_context.py"
if _resume_context_path.is_file():
    try:
        _resume_context = _load_module_from_path("resume_context", _resume_context_path)
    except ImportError:
        _resume_context = None
else:
    _resume_context = None

_worktree_usage_path = _KIT_SCRIPTS_DIR / "_worktree_usage.py"
if _worktree_usage_path.is_file():
    try:
        REVIEW_WORKTREE_MARKER: Any = _load_module_from_path(
            "_worktree_usage", _worktree_usage_path
        ).REVIEW_WORKTREE_MARKER
    except ImportError:
        REVIEW_WORKTREE_MARKER = ".d3nexus_review_worktree"
else:
    REVIEW_WORKTREE_MARKER = ".d3nexus_review_worktree"

_ed: Any = _load_module_from_path("_epic_docs", _SCRIPTS_DIR / "_epic_docs.py")
resolve_epic_doc: Any = _ed.resolve_epic_doc
_slug_utils: Any = _load_module_from_path("slug_utils", _SCRIPTS_DIR / "slug_utils.py")
parse_frontmatter: Any = _slug_utils.parse_frontmatter
sanitize_slug: Any = _slug_utils.sanitize_slug
tc: Any = _load_module_from_path("task_contract", _SCRIPTS_DIR / "task_contract.py")

TASK_STATUSES = ("backlog", "todo", "in-progress", "review", "done")
FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)
TASK_FILE_PATTERN = re.compile(r"^task_[0-9]+.*\.md$")


def is_task_file(path: Path) -> bool:
    """Return True if path is a task file (e.g. task_01_name.md), excluding epic overview docs."""
    if not TASK_FILE_PATTERN.match(path.name) or path.name.endswith(
        (".en.md", ".vi.md")
    ):
        return False
    return not (
        path.parent.parent.name == "epic" and path.name == f"{path.parent.name}.md"
    )


def task_files_in(directory: Path) -> list[Path]:
    """List sorted task files in directory matching task_[0-9]+.*.md, ignoring overview docs."""
    if not directory.is_dir():
        return []
    return [p for p in sorted(directory.glob("task_*.md")) if is_task_file(p)]


def transform_outside_code(text: str, fn: Callable[[str], str]) -> str:
    """Apply fn to text outside fenced code blocks and inline code spans."""
    lines = text.splitlines(keepends=True)
    out: list[str] = []
    non_fence_chunk: list[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0

    fence_open_re = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})")
    fence_close_re = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})\s*$")

    def flush_non_fence() -> None:
        if non_fence_chunk:
            chunk = "".join(non_fence_chunk)
            out.append(_transform_outside_inline_spans(chunk, fn))
            non_fence_chunk.clear()

    for line in lines:
        if not in_fence:
            m = fence_open_re.match(line)
            if m:
                flush_non_fence()
                in_fence = True
                fence_char = m.group(1)[0]
                fence_len = len(m.group(1))
                out.append(line)
            else:
                non_fence_chunk.append(line)
        else:
            m = fence_close_re.match(line)
            if m and m.group(1)[0] == fence_char and len(m.group(1)) >= fence_len:
                in_fence = False
            out.append(line)

    flush_non_fence()
    return "".join(out)


_PARAGRAPH_SPLIT_RE = re.compile(r"(\r?\n(?:[ \t]*\r?\n)+)")
_INLINE_CODE_SPAN_RE = re.compile(r"(?<!`)(`+)(?!`)([\s\S]*?)(?<!`)\1(?!`)")


def _transform_outside_inline_spans(chunk: str, fn: Callable[[str], str]) -> str:
    """Apply fn outside inline backtick spans, scoped strictly to single paragraphs."""
    parts = _PARAGRAPH_SPLIT_RE.split(chunk)
    out: list[str] = []
    for idx, segment in enumerate(parts):
        if idx % 2 == 1:
            out.append(segment)
            continue
        last_end = 0
        for m in _INLINE_CODE_SPAN_RE.finditer(segment):
            start, end = m.span()
            if start > last_end:
                out.append(fn(segment[last_end:start]))
            out.append(m.group(0))
            last_end = end
        if last_end < len(segment):
            out.append(fn(segment[last_end:]))
    return "".join(out)


def now_iso() -> str:
    """UTC, seconds precision, Zulu suffix -- e.g. 2026-09-14T10:23:45Z."""
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def set_frontmatter_field(text: str, key: str, value: str | None) -> str:
    """Set `key: "value"` or `key: null` inside the leading frontmatter block only.

    A key that is absent is inserted directly after `status:`, so task files
    written before this script existed (no `modified`, no `completedAt`) keep
    working instead of silently losing the field. Body text is never scanned.
    """
    match = FRONTMATTER_RE.match(text)
    if not match:
        return text
    block = match.group(1)
    if value is None or value == "null":
        new_line = f"{key}: null"
    else:
        new_line = f'{key}: "{value}"'
    key_re = re.compile(rf"^{re.escape(key)}\s*:.*$", re.MULTILINE)
    if key_re.search(block):
        new_block = key_re.sub(lambda _m: new_line, block, count=1)
    else:
        status_re = re.compile(r"^status\s*:.*$", re.MULTILINE)
        if status_re.search(block):
            new_block = status_re.sub(
                lambda m: m.group(0) + "\n" + new_line, block, count=1
            )
        else:
            new_block = block + "\n" + new_line
    return text[: match.start(1)] + new_block + text[match.end(1) :]


def parse_worktree_list(output: str) -> list[Path]:
    """Extract checkout roots from `git worktree list --porcelain` output.

    Git always reports the main worktree first, and callers rely on that
    ordering -- Phase 4's main-checkout restore uses roots[0]. Paths may
    contain spaces, so take everything after the first token.
    """
    return [
        Path(line[len("worktree ") :])
        for line in output.splitlines()
        if line.startswith("worktree ")
    ]


def parse_worktree_branches(output: str) -> list[tuple[Path, str | None]]:
    """Extract (path, branch) pairs from `git worktree list --porcelain` output.

    Branch is the full ref string (e.g. 'refs/heads/epic/name') or None if detached.
    """
    entries: list[tuple[Path, str | None]] = []
    current_path: Path | None = None
    current_branch: str | None = None

    for line in output.splitlines():
        if line.startswith("worktree "):
            if current_path is not None:
                entries.append((current_path, current_branch))
            current_path = Path(line[len("worktree ") :])
            current_branch = None
        elif line.startswith("branch "):
            current_branch = line[len("branch ") :]
        elif line == "detached":
            current_branch = None

    if current_path is not None:
        entries.append((current_path, current_branch))

    return entries


_SLOT_WORKTREE_RE = re.compile(r"-slot-\d+$")


def _is_slot_worktree(path: Path) -> bool:
    """Return True if path is an ephemeral parallel worker pool slot worktree."""
    return path.parent.name == ".worktrees" and bool(
        _SLOT_WORKTREE_RE.search(path.name)
    )


def _current_checkout_root() -> Path | None:
    """Return current git top-level checkout path, or None if unavailable."""
    res = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode == 0 and res.stdout.strip():
        return Path(res.stdout.strip())
    return None


def checkout_roots() -> list[Path]:
    """Every non-slot checkout of this repo, main worktree first."""
    result = subprocess.run(
        ["git", "worktree", "list", "--porcelain"],
        capture_output=True,
        text=True,
        check=True,
    )
    return [p for p in parse_worktree_list(result.stdout) if not _is_slot_worktree(p)]


def _epic_branch_refs(slug_or_dir: str) -> set[str]:
    """Return refs/heads/epic/* variants matching an epic slug or directory name."""
    clean = sanitize_slug(slug_or_dir) or slug_or_dir
    variants = {
        slug_or_dir,
        slug_or_dir.replace("_", "-"),
        slug_or_dir.replace("-", "_"),
        clean,
        clean.replace("_", "-"),
        clean.replace("-", "_"),
    }
    return {f"refs/heads/epic/{variant}" for variant in variants if variant}


def _branch_belongs_to_other_epic(
    branch: str | None, target_branches: set[str]
) -> bool:
    """Return True if branch is a refs/heads/epic/* ref outside target_branches."""
    return bool(
        branch
        and branch.startswith("refs/heads/epic/")
        and branch not in target_branches
    )


def _checkout_branch(root: Path) -> str | None:
    """Return full symbolic branch ref (e.g. refs/heads/epic/foo) for root, or None."""
    if not (root / ".git").exists():
        return None
    res = subprocess.run(
        ["git", "-C", str(root), "symbolic-ref", "-q", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode == 0 and res.stdout.strip():
        return res.stdout.strip()
    return None


def _resolve_slug_for_candidates(
    candidates: Sequence[tuple[Path, str | None]],
    epic_dir: str,
) -> str:
    """Resolve epic slug from eligible non-slot checkouts without trusting unrelated epic/* branches."""
    initial_branches = _epic_branch_refs(epic_dir)
    for path, branch in candidates:
        if not (branch and branch.startswith("refs/heads/epic/")):
            continue
        candidate_slug = find_epic_slug(path, epic_dir)
        if candidate_slug and branch in (
            initial_branches | _epic_branch_refs(candidate_slug)
        ):
            return candidate_slug

    for path, branch in candidates:
        if branch and branch.startswith("refs/heads/epic/"):
            continue
        candidate_slug = find_epic_slug(path, epic_dir)
        if candidate_slug:
            return candidate_slug

    return sanitize_slug(epic_dir) or epic_dir


def epic_checkout_roots(epic_dir: str) -> list[Path]:
    """Return eligible non-slot checkouts owned by this epic, with an epic-holding root first.

    Filters EVERY candidate checkout (including current_root) by slot exclusion and
    branch ownership: any checkout on an unrelated `refs/heads/epic/<other>` branch is
    strictly excluded even when it inherited `.devtool/epic/<epic_dir>/` from base.
    """
    top = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=True,
    )
    current_root = Path(top.stdout.strip())
    current_resolved = current_root.resolve()

    wt_result = subprocess.run(
        ["git", "worktree", "list", "--porcelain"],
        capture_output=True,
        text=True,
        check=True,
    )
    entries = parse_worktree_branches(wt_result.stdout)
    non_slot_entries = [
        (path, branch) for path, branch in entries if not _is_slot_worktree(path)
    ]

    current_branch: str | None = None
    for path, branch in entries:
        if path.resolve() == current_resolved:
            current_branch = branch
            break
    if current_branch is None:
        current_branch = _checkout_branch(current_root)

    ordered_for_slug = sorted(
        non_slot_entries,
        key=lambda item: 0 if item[0].resolve() == current_resolved else 1,
    )
    slug = _resolve_slug_for_candidates(ordered_for_slug, epic_dir)
    target_branches = _epic_branch_refs(epic_dir) | _epic_branch_refs(slug)

    current_eligible = not _is_slot_worktree(
        current_root
    ) and not _branch_belongs_to_other_epic(current_branch, target_branches)

    matching_worktrees: list[Path] = []
    seen: set[Path] = set()
    if current_eligible:
        seen.add(current_resolved)
    for path, branch in non_slot_entries:
        if branch in target_branches:
            resolved = path.resolve()
            if resolved not in seen:
                seen.add(resolved)
                matching_worktrees.append(path)

    current_has_epic = (current_root / ".devtool" / "epic" / epic_dir).is_dir()
    matching_with_epic = [
        path
        for path in matching_worktrees
        if (path / ".devtool" / "epic" / epic_dir).is_dir()
    ]
    matching_without_epic = [
        path
        for path in matching_worktrees
        if not (path / ".devtool" / "epic" / epic_dir).is_dir()
    ]

    roots: list[Path] = []
    if current_eligible and (
        current_branch in target_branches or current_has_epic or not matching_with_epic
    ):
        roots.append(current_root)
        roots.extend(matching_with_epic)
        roots.extend(matching_without_epic)
    else:
        roots.extend(matching_with_epic)
        roots.extend(matching_without_epic)
        if current_eligible:
            roots.append(current_root)

    return roots


def task_targets(root: Path, task_id: str) -> list[Path]:
    """Every copy of one task inside one checkout: features, features/done, + each epic dir."""
    candidates = [
        root / ".devtool" / "features" / f"{task_id}.md",
        root / ".devtool" / "features" / "done" / f"{task_id}.md",
    ]
    candidates.extend(sorted((root / ".devtool" / "epic").glob(f"*/{task_id}.md")))
    return [path for path in candidates if path.is_file()]


def epic_of(path: Path) -> str | None:
    val = parse_frontmatter(path.read_text()).get("epic")
    return sanitize_slug(val) if val else None


def expected_epic(roots: list[Path], task_id: str) -> str | None:
    """The epic this task_id belongs to, per the authoritative features copy (or epic copy if archived).

    Task ids are `task_<number>_<name>`, so a name like `task_1_setup` can
    plausibly exist under two different epics -- and `task_targets`' `*/` glob
    would match both. Callers use this value to refuse any copy whose own
    `epic:` differs. Checked main-worktree-first; mirrors cannot disagree.
    """
    for root in roots:
        for features_dir in (
            root / ".devtool" / "features",
            root / ".devtool" / "features" / "done",
        ):
            features = features_dir / f"{task_id}.md"
            if features.is_file():
                return epic_of(features)
        for epic_copy in sorted((root / ".devtool" / "epic").glob(f"*/{task_id}.md")):
            if epic_copy.is_file():
                return epic_of(epic_copy)
    return None


def _same_epic_slug(left: str | None, right: str | None) -> bool:
    """Compare two epic identifiers ignoring dash/underscore, formatting, and case differences."""
    if not left or not right:
        return False
    norm_left = (sanitize_slug(left) or left).strip().lower().replace("_", "-")
    norm_right = (sanitize_slug(right) or right).strip().lower().replace("_", "-")
    return bool(norm_left and norm_left == norm_right)


def _canonical_envelope_slug(
    epic_slug: str,
    start_path: Path | None = None,
    extra_devtool_dirs: Sequence[Path] | None = None,
) -> str:
    """Resolve canonical epic slug via `_state_envelope` without forcibly rewriting underscores."""
    cleaned = (sanitize_slug(epic_slug) or epic_slug).strip()
    if _state_envelope is not None and hasattr(
        _state_envelope, "resolve_epic_envelope_slug"
    ):
        return str(
            _state_envelope.resolve_epic_envelope_slug(
                start_path,
                cleaned or epic_slug,
                extra_devtool_dirs=extra_devtool_dirs,
            )
        )
    return cleaned or epic_slug.strip()


def _order_summary_roots(
    active_roots: Sequence[Path],
    target_devtool_dirs: Sequence[Path],
    primary_root: Path | None,
) -> list[Path]:
    """Order checkout roots so active worktrees precede primary_root during summary reads."""
    current_root = _current_checkout_root()
    primary_resolved = primary_root.resolve() if primary_root is not None else None
    candidates = list(active_roots) + [d.parent for d in target_devtool_dirs]
    ordered: list[Path] = []
    seen: set[Path] = set()

    def _add(root_path: Path) -> None:
        resolved = root_path.resolve()
        if resolved not in seen:
            seen.add(resolved)
            ordered.append(root_path)

    if current_root is not None and not _is_slot_worktree(current_root):
        cur_res = current_root.resolve()
        if primary_resolved is None or cur_res != primary_resolved:
            if any(c.resolve() == cur_res for c in candidates):
                _add(current_root)
    for cand in candidates:
        if primary_resolved is None or cand.resolve() != primary_resolved:
            _add(cand)
    for cand in candidates:
        if primary_resolved is not None and cand.resolve() == primary_resolved:
            _add(cand)
    return ordered


def _collect_epic_task_summary(
    roots: Sequence[Path], epic_slug: str
) -> tuple[dict[str, int], list[str], str | None]:
    """Return `(tally, active_task_ids, next_todo_id)` across `roots` for `epic_slug`."""
    tally = board_tally(list(roots), epic_slug)
    active_tasks: list[str] = []
    next_todo: str | None = None
    seen_tasks: set[str] = set()
    for root in roots:
        search_dirs = [
            root / ".devtool" / "features",
            root / ".devtool" / "features" / "done",
        ]
        search_dirs.extend(sorted((root / ".devtool" / "epic").glob("*")))
        for directory in search_dirs:
            if not directory.is_dir():
                continue
            for path in task_files_in(directory):
                task_id = path.stem
                if task_id in seen_tasks:
                    continue
                fm = parse_frontmatter(path.read_text(encoding="utf-8"))
                if not _same_epic_slug(fm.get("epic"), epic_slug):
                    continue
                seen_tasks.add(task_id)
                status = fm.get("status")
                if status in ("in-progress", "review"):
                    active_tasks.append(task_id)
                elif status == "todo" and next_todo is None:
                    next_todo = task_id
    return tally, active_tasks, next_todo


def _extract_existing_decisions(state_md: Path) -> str:
    """Extract existing locked decision bullets from `.devtool/state/<epic>.md`."""
    if not state_md.is_file():
        return ""
    lines = state_md.read_text(encoding="utf-8").splitlines()
    captured: list[str] = []
    in_section = False
    for line in lines:
        stripped = line.strip()
        if stripped == "## Recent Decisions Locked:":
            in_section = True
            continue
        if in_section:
            if stripped.startswith("## "):
                break
            if stripped and stripped != "- Initialized state snapshot":
                captured.append(stripped)
    return "\n".join(captured)


def _sync_runtime_envelope_and_memory(
    active_roots: Sequence[Path],
    epic_slug: str,
    *,
    stage: str,
    last_event: str,
    clear_decision: bool,
) -> None:
    """Atomically refresh heartbeat JSON, clear owned decision, and sync Two-Tier Memory."""
    if not active_roots or not epic_slug or _state_envelope is None:
        return
    anchor = active_roots[0]
    raw_safe = _state_envelope._sanitize_epic_slug(epic_slug)

    target_devtool_dirs: list[Path] = []
    seen_dt: set[Path] = set()

    def _add_dt(devtool_dir: Path) -> None:
        resolved = devtool_dir.resolve()
        if resolved not in seen_dt:
            seen_dt.add(resolved)
            target_devtool_dirs.append(resolved)

    primary_root: Path | None = None
    if (anchor / ".git").exists():
        for shared_dt in _state_envelope.resolve_shared_devtool_dirs(anchor):
            _add_dt(shared_dt)
        if target_devtool_dirs:
            primary_root = target_devtool_dirs[0].parent
            for variant in _state_envelope.epic_slug_variants(epic_slug):
                for mirror_dt in _state_envelope._discover_active_mirror_dirs(
                    primary_root, f"{variant}.heartbeat.json"
                ):
                    _add_dt(mirror_dt)
    for root in active_roots:
        if (root / ".devtool").is_dir() and not _is_slot_worktree(root):
            _add_dt(root / ".devtool")
    if not target_devtool_dirs:
        _add_dt(anchor / ".devtool")

    envelope_slug = _canonical_envelope_slug(
        epic_slug, anchor, extra_devtool_dirs=target_devtool_dirs
    )
    safe_slug = _state_envelope._sanitize_epic_slug(envelope_slug)

    summary_roots = _order_summary_roots(
        active_roots, target_devtool_dirs, primary_root
    )
    tally, active_tasks, next_todo = _collect_epic_task_summary(
        summary_roots, epic_slug
    )

    existing_hb = _state_envelope.read_epic_heartbeat(anchor, envelope_slug)
    existing_slots = existing_hb.get("slots") if isinstance(existing_hb, dict) else None
    if isinstance(existing_slots, dict):
        for s_info in existing_slots.values():
            if not isinstance(s_info, dict):
                continue
            s_status = str(s_info.get("status") or "").strip().lower()
            s_task = str(s_info.get("task_id") or "").strip()
            s_path = s_info.get("path")
            if (
                s_status in ("working", "review")
                and s_task
                and s_task not in active_tasks
                and (not s_path or Path(str(s_path)).is_dir())
            ):
                active_tasks.append(s_task)

    _state_envelope.update_epic_heartbeat(
        anchor,
        envelope_slug,
        stage=stage,
        active_tasks=active_tasks,
        last_event=last_event,
        tally=tally,
        extra_devtool_dirs=target_devtool_dirs,
    )
    if clear_decision:
        _state_envelope.clear_pending_decision(
            anchor,
            envelope_slug,
            extra_devtool_dirs=target_devtool_dirs,
        )

    tally_str = ", ".join(f"{k}: {v}" for k, v in tally.items() if v > 0) or "empty"
    status_line = f"{stage} [{tally_str}]"
    if active_tasks:
        next_step = f"Continue {active_tasks[0]}"
    elif next_todo:
        next_step = f"Start {next_todo}"
    else:
        next_step = "Verify epic completion"

    decisions_text = ""
    md_candidates = list(
        dict.fromkeys(
            [
                f"{envelope_slug}.md",
                f"{safe_slug}.md",
                f"{epic_slug}.md",
                f"{raw_safe}.md",
                *(f"{v}.md" for v in _state_envelope.epic_slug_variants(epic_slug)),
            ]
        )
    )
    for md_name in md_candidates:
        for dt_dir in target_devtool_dirs:
            decisions_text = _extract_existing_decisions(dt_dir / "state" / md_name)
            if decisions_text:
                break
        if decisions_text:
            break
    if not decisions_text:
        decisions_text = f"- {last_event}"

    if _resume_context is not None:
        _resume_context.write_epic_state(
            target_devtool_dirs[0].parent,
            envelope_slug,
            decisions=decisions_text,
            status=status_line,
            next_step=next_step,
            refresh_heartbeat=False,
            sync_title=False,
            mirror_roots=[d.parent for d in target_devtool_dirs],
        )


def _replace_dod_section(text: str, new_dod_body: str) -> str:
    """Replace the body under `## Definition of Done` with `new_dod_body`."""
    lines = text.splitlines(keepends=True)
    out: list[str] = []
    in_dod = False
    replaced = False
    fence: str | None = None
    for line in lines:
        marker = tc.FENCE.match(line)
        if marker:
            if fence is None:
                fence = marker.group(1)
            elif marker.group(1)[0] == fence[0] and len(marker.group(1)) >= len(fence):
                fence = None
        elif fence is None and line.startswith("## "):
            if in_dod:
                in_dod = False
            elif line[3:].strip() == "Definition of Done":
                in_dod = True
                replaced = True
                out.append(line)
                out.append(f"{new_dod_body}\n")
                continue
        if not in_dod:
            out.append(line)
    return "".join(out) if replaced else text


def _propagate_ticked_dod(targets: list[Path]) -> None:
    """If any target copy has ticked all DoD checkboxes `[x]`, propagate that DoD section to sibling copies."""
    ticked_dod: str | None = None
    ticked_norm: str | None = None
    for path in targets:
        text = path.read_text(encoding="utf-8")
        bullets = tc.dod_bullets(text)
        if (
            bullets
            and not tc.unchecked_dod_bullets(text)
            and any(tc.CHECKED_DOD_PREFIX.match(b) for b in bullets)
        ):
            ticked_dod = tc.section(text, "Definition of Done")
            if ticked_dod is not None:
                ticked_norm = tc.normalize_dod_for_tamper(ticked_dod)
                break
    if ticked_dod is None:
        return
    for path in targets:
        text = path.read_text(encoding="utf-8")
        target_dod = tc.section(text, "Definition of Done")
        if tc.normalize_dod_for_tamper(target_dod) != ticked_norm:
            raise ValueError(
                f"TASK_TAMPERED_ERROR: Definition of Done criteria in {path} differ from ticked copy"
            )
        if tc.unchecked_dod_bullets(text):
            path.write_text(_replace_dod_section(text, ticked_dod), encoding="utf-8")


def sync_task(
    roots: list[Path], task_id: str, new_status: str
) -> tuple[list[Path], list[str]]:
    """Synchronize a task's status across all checkout roots."""
    exp_epic = expected_epic(roots, task_id)
    written: list[Path] = []
    notes: list[str] = []
    touched_roots: list[Path] = []
    now = now_iso()

    if new_status == "done":
        all_valid_targets: list[Path] = []
        for root in roots:
            for path in task_targets(root, task_id):
                file_epic = epic_of(path)
                if exp_epic and file_epic and not _same_epic_slug(file_epic, exp_epic):
                    continue
                all_valid_targets.append(path)
        _propagate_ticked_dod(all_valid_targets)
        for path in all_valid_targets:
            if tc.unchecked_dod_bullets(path.read_text(encoding="utf-8")):
                raise ValueError(
                    f"Cannot mark {task_id} done: {path} still has unchecked '- [ ]' items in Definition of Done"
                )

    for root in roots:
        targets = task_targets(root, task_id)
        root_wrote = False
        for path in targets:
            file_epic = epic_of(path)
            if exp_epic and file_epic and not _same_epic_slug(file_epic, exp_epic):
                notes.append(
                    f"Skipped {path}: belongs to epic '{file_epic}', expected '{exp_epic}'"
                )
                continue
            text = path.read_text()
            text = set_frontmatter_field(text, "status", new_status)
            text = set_frontmatter_field(text, "modified", now)
            if new_status == "done":
                text = set_frontmatter_field(text, "completedAt", now)
            else:
                fm = parse_frontmatter(text)
                if "completedAt" in fm and fm["completedAt"] != "null":
                    text = set_frontmatter_field(text, "completedAt", "null")
            path.write_text(text)
            written.append(board_location(root, path, new_status))
            root_wrote = True
        if root_wrote:
            touched_roots.append(root)

    if written and exp_epic and touched_roots:
        _sync_runtime_envelope_and_memory(
            touched_roots,
            exp_epic,
            stage=f"Stage 3 ({new_status}: {task_id})",
            last_event=f"sync_task {task_id} -> {new_status}",
            clear_decision=new_status in ("in-progress", "done"),
        )

    return written, notes


def board_location(root: Path, path: Path, status: str) -> Path:
    """Move a features copy into features/done when it becomes done, and back when it leaves done.

    Epic mirrors stay put. A copy already at the target is replaced by the one just written.
    """
    features = root / ".devtool" / "features"
    content = path.read_text(encoding="utf-8")
    if status == "done" and path.parent == features:
        target = features / "done" / path.name
        content = transform_outside_code(
            content,
            lambda t: re.sub(r"\]\(\.\./epic/", r"](../../epic/", t),
        )
    elif status != "done" and path.parent == features / "done":
        target = features / path.name
        content = transform_outside_code(
            content,
            lambda t: re.sub(r"\]\(\.\./\.\./epic/", r"](../epic/", t),
        )
    else:
        return path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    if path != target and path.exists():
        path.unlink()
    return target


def board_tally(roots: list[Path], epic_slug: str) -> dict[str, int]:
    """Tally task counts per status for the given epic, counting each task once."""
    tally = {status: 0 for status in TASK_STATUSES}
    seen_tasks: set[str] = set()
    for root in roots:
        search_dirs = [
            root / ".devtool" / "features",
            root / ".devtool" / "features" / "done",
        ]
        search_dirs.extend(sorted((root / ".devtool" / "epic").glob("*")))
        for features_dir in search_dirs:
            if not features_dir.is_dir():
                continue
            for path in task_files_in(features_dir):
                task_id = path.stem
                if task_id in seen_tasks:
                    continue
                fm = parse_frontmatter(path.read_text())
                if _same_epic_slug(fm.get("epic"), epic_slug):
                    seen_tasks.add(task_id)
                    status = fm.get("status")
                    if status in tally:
                        tally[status] += 1
    return tally


def find_epic_slug(root: Path, epic_dir: str) -> str | None:
    """Find the epic slug from the epic's HLD overview or contained tasks."""
    epic_path = root / ".devtool" / "epic" / epic_dir
    if not epic_path.is_dir():
        return None
    doc = resolve_epic_doc(epic_path, epic_dir)
    if doc is not None:
        match = re.search(
            r"^-\s*\*\*(?:Epic)\*\*:\s*(.+)$",
            doc.read_text(encoding="utf-8"),
            re.MULTILINE,
        )
        if match:
            slug = sanitize_slug(match.group(1))
            if slug:
                return slug
    for task_file in task_files_in(epic_path):
        slug = epic_of(task_file)
        if slug:
            return slug
    return sanitize_slug(epic_dir)


def find_epic_dir_for_slug(root: Path, epic_slug: str) -> str | None:
    """Find the epic directory name matching the given epic slug."""
    epics_parent = root / ".devtool" / "epic"
    if not epics_parent.is_dir():
        return None
    for sub in sorted(epics_parent.iterdir()):
        if not sub.is_dir():
            continue
        slug = find_epic_slug(root, sub.name)
        if slug == epic_slug:
            return sub.name
    # Fallback to name heuristic: replace hyphens with underscores
    candidate = epic_slug.replace("-", "_")
    if (epics_parent / candidate).is_dir():
        return candidate
    return None


def fix_task_markdown_links(text: str, epic_dir: str) -> str:
    """Rewrite task links when relocated into .devtool/epic/<epic_dir>/."""

    def _fix(t: str) -> str:
        t = re.sub(
            r"\]\((?:\.\./)+epic/" + re.escape(epic_dir) + r"/([^)]+)\)", r"](\1)", t
        )
        t = re.sub(r"\]\(\.\./\.\./features/(?:done/)?(task_[^)]+\.md)\)", r"](\1)", t)
        return t

    return transform_outside_code(text, _fix)


def fix_epic_overview_links(text: str) -> str:
    """Rewrite Section 8 links in the resolved English overview (<epic_dir>.md, else legacy .en.md) to local task_*.md."""
    return re.sub(
        r"\]\(\.\./\.\./features/(?:done/)?(task_[^)]+\.md)\)", r"](\1)", text
    )


def archive_superpowers_docs(
    root: Path, epic_dir: str, epic_slug: str | None
) -> list[Path]:
    """Relocate any specs or plans matching this epic from docs/superpowers/ to the epic dir."""
    moved: list[Path] = []
    dest_dir = root / ".devtool" / "epic" / epic_dir
    if not dest_dir.is_dir():
        return moved
    patterns = {epic_dir}
    if epic_slug:
        patterns.add(epic_slug)
        patterns.add(epic_slug.replace("-", "_"))
        patterns.add(epic_slug.replace("_", "-"))

    for sub in ("plans", "specs"):
        sp_dir = root / "docs" / "superpowers" / sub
        if not sp_dir.is_dir():
            continue
        for f in sorted(sp_dir.glob("*.md")):
            if any(pat in f.name for pat in patterns):
                dest_file = dest_dir / f.name
                if not dest_file.exists():
                    f.rename(dest_file)
                    moved.append(dest_file)
                else:
                    f.unlink()
                    moved.append(dest_file)
        non_keep = [f for f in sp_dir.iterdir() if f.name != ".gitkeep"]
        if not non_keep:
            (sp_dir / ".gitkeep").touch()
    return moved


def archive_epic_tasks(
    roots: list[Path], epic_dir: str
) -> tuple[list[Path], list[Path]]:
    """Move all done tasks of an epic from features/done into .devtool/epic/<epic_dir>/,

    clean up source files, rewrite links to local format, and retain .gitkeep.
    Returns (archived_files, cleaned_source_files).
    """
    archived: list[Path] = []
    cleaned: list[Path] = []

    for root in roots:
        dest_dir = root / ".devtool" / "epic" / epic_dir
        epic_slug = find_epic_slug(root, epic_dir)
        target_slug = epic_slug or sanitize_slug(epic_dir) or epic_dir
        target_slugs = {
            target_slug,
            target_slug.replace("-", "_"),
            target_slug.replace("_", "-"),
        }

        matching_tasks: list[Path] = []
        for fdir in (
            root / ".devtool" / "features",
            root / ".devtool" / "features" / "done",
        ):
            if not fdir.is_dir():
                continue
            for task_file in task_files_in(fdir):
                file_epic = epic_of(task_file)
                if file_epic and file_epic not in target_slugs:
                    continue
                matching_tasks.append(task_file)

        if not dest_dir.is_dir() and not matching_tasks:
            continue

        dest_dir.mkdir(parents=True, exist_ok=True)

        # 1. Relocate task files from features and features/done
        for task_file in matching_tasks:
            dest_file = dest_dir / task_file.name
            if dest_file.exists():
                mirror_fm = parse_frontmatter(task_file.read_text(encoding="utf-8"))
                canonical_text = dest_file.read_text(encoding="utf-8")
                for field in ("status", "modified", "completedAt"):
                    if field in mirror_fm:
                        canonical_text = set_frontmatter_field(
                            canonical_text, field, str(mirror_fm[field])
                        )
                canonical_text = fix_task_markdown_links(canonical_text, epic_dir)
                dest_file.write_text(canonical_text, encoding="utf-8")
            else:
                content = task_file.read_text(encoding="utf-8")
                content = fix_task_markdown_links(content, epic_dir)
                dest_file.write_text(content, encoding="utf-8")
            archived.append(dest_file)
            task_file.unlink()
            cleaned.append(task_file)

        # 2. Ensure existing tasks in dest_dir have clean links
        for task_file in task_files_in(dest_dir):
            content = task_file.read_text()
            fixed = fix_task_markdown_links(content, epic_dir)
            if fixed != content:
                task_file.write_text(fixed)
                if task_file not in archived:
                    archived.append(task_file)

        # 3. Fix Section 8 links in the resolved English epic overview document
        doc = resolve_epic_doc(dest_dir, epic_dir)
        if doc is not None:
            doc_content = doc.read_text(encoding="utf-8")
            fixed_doc = fix_epic_overview_links(doc_content)
            if fixed_doc != doc_content:
                doc.write_text(fixed_doc, encoding="utf-8")

        # 4. Relocate superpowers specs & plans if any exist for this epic
        archive_superpowers_docs(root, epic_dir, epic_slug)

        # 5. Ensure .gitkeep exists in features/done if directory is empty
        done_dir = root / ".devtool" / "features" / "done"
        if done_dir.is_dir():
            non_keep = [f for f in done_dir.iterdir() if f.name != ".gitkeep"]
            if not non_keep:
                (done_dir / ".gitkeep").touch()

    return archived, cleaned


def sync_epic(
    roots: list[Path], epic_dir: str, new_status: str
) -> tuple[list[Path], list[Path]]:
    """Update Status line in Meta Data for the resolved English HLD across all checkouts.

    Returns (matched_docs, written_docs).
    """
    matched: list[Path] = []
    written: list[Path] = []
    touched_roots: list[Path] = []
    status_patterns: tuple[tuple[re.Pattern[str], str], ...] = (
        (
            re.compile(
                r"^((?:>\s*)?(?:-\s*)?\*\*Status(?:\*\*:\s*|:\*\*\s*)).*$",
                re.MULTILINE | re.IGNORECASE,
            ),
            rf"\g<1>{new_status}",
        ),
        (
            re.compile(
                r"^(\|\s*\*{0,2}Status\*{0,2}\s*\|\s*)[^|\n\r]+?(\s*\|)\s*$",
                re.MULTILINE | re.IGNORECASE,
            ),
            rf"\g<1>{new_status}\g<2>",
        ),
        (
            re.compile(
                r"^(Status:\s*)[^\n\r]+$",
                re.MULTILINE | re.IGNORECASE,
            ),
            rf"\g<1>{new_status}",
        ),
    )
    for root in roots:
        epic_path = root / ".devtool" / "epic" / epic_dir
        if not epic_path.is_dir():
            continue
        doc = resolve_epic_doc(epic_path, epic_dir)
        if doc is None:
            continue
        matched.append(doc)
        touched_roots.append(root)
        text = doc.read_text(encoding="utf-8")
        for status_re, repl in status_patterns:
            if status_re.search(text):
                new_text = status_re.sub(repl, text, count=1)
                if new_text != text:
                    doc.write_text(new_text, encoding="utf-8")
                written.append(doc)
                break

    if new_status.strip().lower() == "done":
        archive_epic_tasks(roots, epic_dir)

    if matched and touched_roots:
        epic_slug = next(
            (slug for r in touched_roots if (slug := find_epic_slug(r, epic_dir))),
            None,
        )
        if epic_slug:
            norm_status = new_status.strip().lower()
            _sync_runtime_envelope_and_memory(
                touched_roots,
                epic_slug,
                stage=new_status,
                last_event=f"sync_epic {epic_dir} -> {new_status}",
                clear_decision=norm_status in ("in progress", "in-progress", "done"),
            )

    return matched, written


def _discover_done_epics(root: Path) -> set[str]:
    """Return epic directories referenced by completed tasks in root/.devtool/features/done/."""
    discovered: set[str] = set()
    done_dir = root / ".devtool" / "features" / "done"
    if not done_dir.is_dir():
        return discovered
    for task_file in task_files_in(done_dir):
        slug = epic_of(task_file)
        if slug:
            epic_dir = find_epic_dir_for_slug(root, slug)
            if epic_dir:
                discovered.add(epic_dir)
    return discovered


def _filter_roots_for_epic(roots: Sequence[Path], epic_dir: str) -> list[Path]:
    """Filter candidate roots for epic_dir, skipping slots and unrelated refs/heads/epic/* checkouts."""
    root_branches = [
        (root, _checkout_branch(root)) for root in roots if not _is_slot_worktree(root)
    ]
    slug = _resolve_slug_for_candidates(root_branches, epic_dir)
    target_branches = _epic_branch_refs(epic_dir) | _epic_branch_refs(slug)
    return [
        root
        for root, branch in root_branches
        if not _branch_belongs_to_other_epic(branch, target_branches)
    ]


def _epics_to_archive(root: Path, finished: list[str], named: str | None) -> list[str]:
    """The finished epics that `archive-done` archives when `--all` is not given.

    A name on the command line decides; else the epic behind `refs/heads/epic/` of the current branch;
    else the only finished epic. A name matches an epic when `_epic_branch_refs` of the name shares an
    entry with that of the epic folder or of its slug. Several finished epics and no name raise `ValueError`.
    """
    prefix = "refs/heads/epic/"
    branch = _checkout_branch(root)
    name = named or (
        branch.removeprefix(prefix) if branch and branch.startswith(prefix) else None
    )
    if name is None:
        if len(finished) > 1:
            raise ValueError(
                f"{len(finished)} epics are finished: {', '.join(finished)}. "
                "Name one with --epic-dir, or pass --all."
            )
        return finished
    wanted = _epic_branch_refs(name)
    return [
        epic_dir
        for epic_dir in finished
        if wanted
        & (
            _epic_branch_refs(epic_dir)
            | _epic_branch_refs(find_epic_slug(root, epic_dir) or epic_dir)
        )
    ]


def archive_all_done_epics(roots: list[Path]) -> list[str]:
    """Find all completed tasks in .devtool/features/done/ and archive them into their epics.

    Returns the list of epic_dirs that were archived and marked Done.
    """
    epics_to_archive: set[str] = set()
    for root in roots:
        if _is_slot_worktree(root):
            continue
        epics_to_archive.update(_discover_done_epics(root))

    archived_dirs: list[str] = []
    for epic_dir in sorted(epics_to_archive):
        scoped_roots = _filter_roots_for_epic(roots, epic_dir)
        if not scoped_roots:
            continue
        sync_epic(scoped_roots, epic_dir, "Done")
        archived_dirs.append(epic_dir)

    return archived_dirs


def code_epic_dir(root: Path, task_id: str) -> str | None:
    """The epic directory of this checkout's copy of the task when that epic is a code epic, else None."""
    is_code_epic = tc.is_code_epic

    for features in (
        root / ".devtool" / "features",
        root / ".devtool" / "features" / "done",
    ):
        if (features / f"{task_id}.md").is_file():
            slug = epic_of(features / f"{task_id}.md")
            epic_dir = find_epic_dir_for_slug(root, slug) if slug else None
            if epic_dir:
                hld_doc = resolve_epic_doc(
                    root / ".devtool" / "epic" / epic_dir, epic_dir
                )
                if hld_doc is not None and is_code_epic(hld_doc):
                    return epic_dir
            return None
    return None


def done_gate_failures(task_id: str) -> list[str]:
    """Messages refusing `task <id> done` for a code epic's task; empty when the gate does not apply or passes."""
    ContractError = tc.ContractError
    evaluate_done_gate = tc.evaluate_done_gate
    section = tc.section
    unchecked_dod_bullets = tc.unchecked_dod_bullets

    top = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        check=False,
        capture_output=True,
        text=True,
    )
    if top.returncode != 0:
        return []
    root = Path(top.stdout.strip())
    exp_epic = expected_epic([root], task_id)
    local_targets = [
        p
        for p in task_targets(root, task_id)
        if not (exp_epic and epic_of(p) and not _same_epic_slug(epic_of(p), exp_epic))
    ]
    has_ticked_sibling = False
    ticked_sibling_norm: str | None = None
    if local_targets:
        norms = {
            tc.normalize_dod_for_tamper(
                section(p.read_text(encoding="utf-8"), "Definition of Done")
            )
            for p in local_targets
        }
        if len(norms) > 1:
            return [
                "condition 9: TASK_TAMPERED_ERROR: Definition of Done criteria altered between task copies"
            ]
        for p in local_targets:
            t_text = p.read_text(encoding="utf-8")
            bullets = tc.dod_bullets(t_text)
            if (
                bullets
                and not unchecked_dod_bullets(t_text)
                and any(tc.CHECKED_DOD_PREFIX.match(b) for b in bullets)
            ):
                has_ticked_sibling = True
                ticked_sibling_norm = tc.normalize_dod_for_tamper(
                    section(t_text, "Definition of Done")
                )
                break
        if not has_ticked_sibling and any(
            unchecked_dod_bullets(p.read_text(encoding="utf-8")) for p in local_targets
        ):
            return [
                "condition 9: Definition of Done contains unchecked '- [ ]' item(s) — "
                "tick '[x]' with mechanical verification summary before marking done"
            ]
    epic_dir = code_epic_dir(root, task_id)
    if epic_dir is None:
        if (
            any(
                code_epic_dir(other, task_id)
                for other in checkout_roots()
                if other.resolve() != root.resolve()
            )
            and not local_targets
        ):
            return [
                "run the done gate in the checkout that holds the task and its evidence (the epic worktree)"
            ]
        return []
    mirror = root / ".devtool" / "epic" / epic_dir / f"{task_id}.md"
    if (
        not mirror.is_file()
        or section(mirror.read_text(encoding="utf-8"), "Verification") is None
    ):
        return [
            (
                f"retrofit required: {mirror} has no Verification section — retrofit it through "
                "dev-designer's Updating an Existing Epic"
            )
        ]
    try:
        failures = evaluate_done_gate(mirror)
        if has_ticked_sibling:
            mirror_norm = tc.normalize_dod_for_tamper(
                section(mirror.read_text(encoding="utf-8"), "Definition of Done")
            )
            if ticked_sibling_norm != mirror_norm:
                failures.append(
                    "condition 9: TASK_TAMPERED_ERROR: Definition of Done criteria altered from epic mirror"
                )
            else:
                failures = [
                    f
                    for f in failures
                    if not f.startswith(
                        "condition 9: Definition of Done contains unchecked"
                    )
                ]
        return failures
    except ContractError as error:
        return [f"condition 1: {error}"]


DIRECTIVE_RE = re.compile(
    r"(<!--\s*@@FILE:([^@\s>]+)@@\s*-->)\s*\n+(```+)([a-zA-Z0-9_-]*)\n[\s\S]*?\n\3",
    flags=re.MULTILINE,
)


def extract_scenario_blocks(text: str) -> dict[str, list[str]]:
    """Extract individual Gherkin scenario lines keyed by scenario ID."""
    blocks: dict[str, list[str]] = {}
    in_gherkin = False
    fence_marker: str | None = None
    current_id: str | None = None
    current_lines: list[str] = []

    def flush() -> None:
        nonlocal current_id, current_lines
        if current_id is not None:
            while current_lines and not current_lines[-1].strip():
                current_lines.pop()
            if current_lines:
                blocks[current_id] = current_lines
            current_id = None
            current_lines = []

    for line in text.splitlines():
        fence_match = FENCE.match(line)
        if fence_match and fence_marker is None:
            fence_marker = fence_match.group(1)
            in_gherkin = fence_match.group(2).lower() == "gherkin"
            if not in_gherkin:
                flush()
            continue
        if (
            fence_match
            and fence_marker
            and fence_match.group(1)[0] == fence_marker[0]
            and len(fence_match.group(1)) >= len(fence_marker)
            and not fence_match.group(2)
        ):
            fence_marker = None
            in_gherkin = False
            flush()
            continue

        if not in_gherkin:
            continue

        sc_match = SCENARIO_LINE.match(line)
        if sc_match:
            flush()
            rest = sc_match.group(1).strip()
            tag = LEADING_TAG.match(rest)
            if tag and ID_SHAPE.fullmatch(tag.group(1)):
                current_id = tag.group(1)
                current_lines = [line.rstrip()]
            else:
                id_match = ID_TOKEN.search(rest)
                if id_match:
                    current_id = id_match.group(0)
                    current_lines = [line.rstrip()]
        elif current_id is not None:
            current_lines.append(line.rstrip())

    flush()
    return blocks


def inject_bdd_scenarios(
    task_text: str,
    canonical_blocks: dict[str, list[str]],
    scenarios_file: str | Path = "bdd_scenarios.md",
) -> str:
    """Inject verbatim Gherkin scenario blocks matching unfenced Covers: into ### BDD SCENARIOS."""
    covers = extract_covers_ids(task_text)
    if not covers:
        return task_text

    missing = [c for c in covers if c not in canonical_blocks]
    if missing:
        scenarios_label = (
            scenarios_file.name if isinstance(scenarios_file, Path) else scenarios_file
        )
        raise ValueError(
            f"Covered scenario(s) missing from {scenarios_label}: {', '.join(missing)}"
        )

    scenario_blocks = ["\n".join(canonical_blocks[c]) for c in covers]
    gherkin_block = "```gherkin\n" + "\n\n".join(scenario_blocks) + "\n```"

    m_block = re.search(
        r"(### BDD SCENARIOS[\s\S]*?^Covers:[^\n]*\n+)(```[a-zA-Z0-9_-]*\n[\s\S]*?\n```)",
        task_text,
        flags=re.MULTILINE,
    )
    if m_block:
        start, end = m_block.span(2)
        return task_text[:start] + gherkin_block + task_text[end:]

    # Match standalone `^Covers:` only outside non-gherkin code fences.
    lines = task_text.splitlines(keepends=True)
    offsets: list[int] = []
    pos = 0
    for ln in lines:
        offsets.append(pos)
        pos += len(ln)

    fence_char = ""
    fence_len = 0
    for idx, ln in enumerate(lines):
        m_fence = FENCE.match(ln)
        if m_fence:
            ticks, info = m_fence.group(1), m_fence.group(2).strip()
            if not fence_char:
                fence_char = ticks[0]
                fence_len = len(ticks)
                continue
            if ticks[0] == fence_char and len(ticks) >= fence_len and not info:
                fence_char = ""
                fence_len = 0
                continue
        if fence_char:
            continue
        if re.match(r"^Covers:[^\n]*", ln):
            line_start = offsets[idx]
            tail_text = task_text[line_start:]
            m_block2 = re.match(
                r"(Covers:[^\n]*\n+)(```[a-zA-Z0-9_-]*\n[\s\S]*?\n```)",
                tail_text,
            )
            if m_block2:
                b_start = line_start + m_block2.start(2)
                b_end = line_start + m_block2.end(2)
                return task_text[:b_start] + gherkin_block + task_text[b_end:]
            m_covers = re.match(r"(Covers:[^\n]*)(\n|$)", tail_text)
            if m_covers:
                c_end = line_start + m_covers.end()
                return (
                    task_text[:c_end]
                    + "\n\n"
                    + gherkin_block
                    + "\n"
                    + task_text[c_end:]
                )
            break

    return task_text


def expand_embedded_files(text: str, source_root: Path) -> str:
    """Expand <!-- @@FILE:<rel_path>@@ --> by replacing the following fenced code block with file contents."""

    def replacer(m: re.Match[str]) -> str:
        directive = m.group(1)
        rel_path_str = m.group(2).strip()
        lang = m.group(4) or ""

        rel_path = Path(rel_path_str)
        if rel_path_str.startswith("/") or ".." in rel_path.parts:
            raise ValueError(
                f"Invalid embedded file path: {rel_path_str} (must be relative without '..')"
            )

        target = source_root / rel_path
        if not target.is_file():
            raise ValueError(
                f"Embedded file not found: {rel_path_str} (looked in {target})"
            )

        content = target.read_text(encoding="utf-8")
        runs = [len(run.group(0)) for run in re.finditer(r"`+", content)]
        max_inner = max(runs, default=0)
        fence_len = max(4, max_inner + 1) if max_inner >= 3 else 3
        fence_str = "`" * fence_len

        return f"{directive}\n{fence_str}{lang}\n{content.rstrip(chr(10))}\n{fence_str}"

    return DIRECTIVE_RE.sub(replacer, text)


def canonicalize_intra_epic_links(text: str, epic_path: Path) -> str:
    """Canonicalize [text](./sibling.md) -> [text](sibling.md) for files within epic_path."""

    def replacer(m: re.Match[str]) -> str:
        label = m.group(1)
        target = m.group(2)
        base_target = target.split("#", 1)[0].split("?", 1)[0]
        if (
            (epic_path / base_target).is_file()
            or (epic_path / f"{base_target}.md").is_file()
            or base_target.startswith("task_")
        ):
            return f"[{label}]({target})"
        return m.group(0)

    return transform_outside_code(
        text, lambda t: re.sub(r"\[([^\]]+)\]\(\./([^)]+)\)", replacer, t)
    )


def rewrite_mirror_links(
    text: str, epic_dir: str, is_done: bool, epic_path: Path
) -> str:
    """Rewrite local intra-epic links to cross-directory links for features/ or features/done/ mirrors."""
    prefix = f"../../epic/{epic_dir}/" if is_done else f"../epic/{epic_dir}/"
    canonical = fix_task_markdown_links(text, epic_dir)

    def replacer(m: re.Match[str]) -> str:
        label = m.group(1)
        target = m.group(2)
        if target.startswith(("http://", "https://", "/", "#", "mailto:", "../", "./")):
            return m.group(0)
        base_target = target.split("#", 1)[0].split("?", 1)[0]
        if (
            (epic_path / base_target).is_file()
            or (epic_path / f"{base_target}.md").is_file()
            or base_target.startswith("task_")
        ):
            return f"[{label}]({prefix}{target})"
        return m.group(0)

    return transform_outside_code(
        canonical, lambda t: re.sub(r"\[([^\]]+)\]\(([^)]+)\)", replacer, t)
    )


def _load_kit_script(module_name: str, filename: str) -> Any | None:
    """Load a kit helper module from `scripts/<filename>` by explicit path."""
    script_path = _KIT_SCRIPTS_DIR / filename
    if not script_path.is_file():
        return None
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(str(existing.__file__)).resolve() == script_path.resolve():
            return existing
    spec = importlib.util.spec_from_file_location(module_name, str(script_path))
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


def _resolve_prereq_worktree_and_branch(
    primary_root: Path,
    root: Path,
    p_dir: str,
    p_slug: str | None,
) -> tuple[Path, str] | None:
    """Locate a non-slot linked worktree on an authorized prerequisite epic branch."""
    candidates = [p_dir, p_dir.replace("_", "-"), p_dir.replace("-", "_")]
    if p_slug:
        candidates.extend([p_slug, p_slug.replace("_", "-"), p_slug.replace("-", "_")])
    norm_targets = {
        c.strip().lower().replace("_", "-") for c in candidates if c and c.strip()
    }
    base_allowed_branches = _epic_branch_refs(p_dir)
    if p_slug:
        base_allowed_branches |= _epic_branch_refs(p_slug)

    wt_roots = list(dict.fromkeys([primary_root / ".worktrees", root / ".worktrees"]))
    for wt_root in wt_roots:
        if not wt_root.is_dir():
            continue
        ordered: list[Path] = []
        seen: set[Path] = set()
        for name in dict.fromkeys(c for c in candidates if c):
            direct = wt_root / name
            if direct not in seen:
                seen.add(direct)
                ordered.append(direct)
        for entry in sorted(wt_root.iterdir()):
            if entry not in seen:
                seen.add(entry)
                ordered.append(entry)
        for wt_cand in ordered:
            if (
                wt_cand.is_symlink()
                or not wt_cand.is_dir()
                or wt_cand.name.startswith(".")
                or _is_slot_worktree(wt_cand)
            ):
                continue
            if wt_cand.name.strip().lower().replace("_", "-") not in norm_targets:
                continue
            if not (wt_cand / ".git").exists():
                continue
            allowed_branches = set(base_allowed_branches)
            wt_slug = find_epic_slug(wt_cand, p_dir)
            if wt_slug and _same_epic_slug(wt_slug, p_slug or p_dir):
                allowed_branches |= _epic_branch_refs(wt_slug)
            wt_branch = _checkout_branch(wt_cand)
            if not wt_branch or wt_branch not in allowed_branches:
                continue
            return wt_cand, wt_branch
    return None


def _find_prereq_worktree(
    primary_root: Path,
    root: Path,
    p_dir: str,
    p_slug: str | None,
) -> Path | None:
    """Locate a non-slot linked worktree directory for prerequisite epic `p_dir`."""
    resolved = _resolve_prereq_worktree_and_branch(primary_root, root, p_dir, p_slug)
    return resolved[0] if resolved is not None else None


def _all_prereq_tasks_done_in_worktree(
    wt_path: Path, p_dir: str, p_slug: str | None
) -> bool:
    """Return True when the prerequisite worktree has >= 1 task and every matching task is `done`."""
    effective_slug = (
        p_slug or find_epic_slug(wt_path, p_dir) or sanitize_slug(p_dir) or p_dir
    )
    epic_variants = list(
        dict.fromkeys(
            [
                p_dir,
                p_dir.replace("_", "-"),
                p_dir.replace("-", "_"),
                effective_slug,
                effective_slug.replace("_", "-"),
                effective_slug.replace("-", "_"),
            ]
        )
    )
    epic_tasks: list[Path] = []
    for variant in epic_variants:
        found = task_files_in(wt_path / ".devtool" / "epic" / variant)
        if found:
            epic_tasks = found
            break

    active_feature_tasks = [
        t
        for t in task_files_in(wt_path / ".devtool" / "features")
        if _same_epic_slug(epic_of(t), effective_slug)
    ]
    done_feature_tasks = [
        t
        for t in task_files_in(wt_path / ".devtool" / "features" / "done")
        if _same_epic_slug(epic_of(t), effective_slug)
    ]

    all_matching = [*epic_tasks, *active_feature_tasks, *done_feature_tasks]
    if not all_matching:
        return False
    return all(
        parse_frontmatter(t.read_text(encoding="utf-8")).get("status") == "done"
        for t in all_matching
    )


_EPHEMERAL_UNTRACKED_BOOKKEEPING: frozenset[str] = frozenset(
    {
        ".devtool/.memory.lock",
        ".devtool/assistant_state.md",
        ".devtool/activity_stream.log",
        "build/quality/gate4_receipt.json",
    }
)

_IDE_TITLE_COLOR_KEYS: frozenset[str] = frozenset(
    {
        "titleBar.activeBackground",
        "titleBar.inactiveBackground",
        "statusBar.background",
        "statusBar.inactiveBackground",
        "titleBar.activeForeground",
        "titleBar.inactiveForeground",
        "statusBar.foreground",
        "statusBar.inactiveForeground",
    }
)


def _is_benign_vscode_title_change(wt_path: Path) -> bool:
    """Return True when `.vscode/settings.json` differs from HEAD only in title/bar-color metadata."""
    try:
        current_raw = (wt_path / ".vscode" / "settings.json").read_text(
            encoding="utf-8"
        )
    except OSError:
        return False

    def _strip(raw: str) -> dict[str, Any] | None:
        try:
            obj = json.loads(raw)
        except ValueError:
            return None
        if not isinstance(obj, dict):
            return None
        cleaned = dict(obj)
        cleaned.pop("window.title", None)
        colors = cleaned.get("workbench.colorCustomizations")
        if isinstance(colors, dict):
            remaining = {
                k: v for k, v in colors.items() if k not in _IDE_TITLE_COLOR_KEYS
            }
            if remaining:
                cleaned["workbench.colorCustomizations"] = remaining
            else:
                cleaned.pop("workbench.colorCustomizations", None)
        return cleaned

    head_proc = subprocess.run(
        ["git", "-C", str(wt_path), "show", "HEAD:.vscode/settings.json"],
        capture_output=True,
        text=True,
        check=False,
    )
    before = _strip(head_proc.stdout if head_proc.returncode == 0 else "{}")
    after = _strip(current_raw)
    if before is None or after is None or before != after:
        return False
    idx_proc = subprocess.run(
        ["git", "-C", str(wt_path), "show", ":0:.vscode/settings.json"],
        capture_output=True,
        text=True,
        check=False,
    )
    if idx_proc.returncode == 0:
        staged = _strip(idx_proc.stdout)
        if staged is None or staged != before:
            return False
    return True


def _is_worktree_clean_non_bookkeeping(wt_path: Path, p_dir: str) -> bool:
    """Return True when `git -C <wt> status --porcelain` has no non-bookkeeping changes."""
    proc = subprocess.run(
        ["git", "-C", str(wt_path), "status", "--porcelain", "-z", "-uall"],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        return False

    bookkeeping = _load_kit_script("_bookkeeping_paths", "_bookkeeping_paths.py")

    def _is_exempt(rel_path: str, status_xy: str) -> bool:
        norm = (
            rel_path.strip()
            .strip('"')
            .replace("\\", "/")
            .removeprefix("./")
            .rstrip("/")
        )
        if status_xy == "??" and norm in _EPHEMERAL_UNTRACKED_BOOKKEEPING:
            return True
        if bookkeeping is not None:
            if bookkeeping.is_bookkeeping_path(norm, active_epic=p_dir):
                return True
            if norm == bookkeeping.VSCODE_SETTINGS:
                return bool(
                    bookkeeping.is_title_only_settings_change(wt_path)
                    or _is_benign_vscode_title_change(wt_path)
                )
            return False
        if norm == ".vscode/settings.json":
            return _is_benign_vscode_title_change(wt_path)
        return norm == ".devtool/state" or norm.startswith(".devtool/state/")

    tokens = proc.stdout.split(b"\x00")
    idx = 0
    while idx < len(tokens):
        raw = tokens[idx]
        idx += 1
        if not raw:
            continue
        if len(raw) < 4:
            return False
        status_xy = raw[:2].decode("ascii", errors="replace")
        path1 = raw[3:].decode("utf-8", errors="surrogateescape")
        if not _is_exempt(path1, status_xy):
            return False
        if status_xy[0] in ("R", "C") or status_xy[1] in ("R", "C"):
            if idx < len(tokens):
                path2 = tokens[idx].decode("utf-8", errors="surrogateescape")
                idx += 1
                if path2 and not _is_exempt(path2, status_xy):
                    return False
    return True


def _is_gate4_receipt_certified_for_head(
    wt_path: Path, *, expected_branch_ref: str | None = None
) -> bool:
    """Return True iff `<wt>/build/quality/gate4_receipt.json` is PASS/epic/complete for `<wt>` HEAD."""
    receipt_file = wt_path / "build" / "quality" / "gate4_receipt.json"
    if not receipt_file.is_file():
        return False
    try:
        receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return False
    if not isinstance(receipt, dict):
        return False
    if receipt.get("gate4_complete") is not True:
        return False
    if str(receipt.get("status") or "").strip().upper() != "PASS":
        return False
    if str(receipt.get("profile") or "").strip().lower() != "epic":
        return False

    head_res = subprocess.run(
        ["git", "-C", str(wt_path), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if head_res.returncode != 0 or not head_res.stdout.strip():
        return False
    head_sha = head_res.stdout.strip()
    if expected_branch_ref is not None:
        if _checkout_branch(wt_path) != expected_branch_ref:
            return False
        branch_res = subprocess.run(
            [
                "git",
                "-C",
                str(wt_path),
                "rev-parse",
                "--verify",
                f"{expected_branch_ref}^{{commit}}",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if branch_res.returncode != 0 or branch_res.stdout.strip() != head_sha:
            return False
    return str(receipt.get("repository_sha") or "").strip() == head_sha


def _is_prereq_gate4_worktree_certified(
    root: Path,
    target_slug: str,
    p_dir: str,
) -> bool:
    """Verify armed Full Auto state + clean Gate-4-certified prerequisite worktree."""
    fam = _load_kit_script("full_auto_mode", "full_auto_mode.py")
    if fam is None:
        return False
    expired_halted, _ = fam.enforce_ttl_or_halt(root, target_slug)
    if expired_halted:
        return False
    if not fam.is_full_auto_armed(root, target_slug, allow_stage1_wildcard=False):
        return False

    primary_root = fam.resolve_primary_repo_root(root)
    p_slug = find_epic_slug(root, p_dir) or sanitize_slug(p_dir)
    resolved = _resolve_prereq_worktree_and_branch(primary_root, root, p_dir, p_slug)
    if resolved is None:
        return False
    wt_path, wt_branch = resolved
    if not _all_prereq_tasks_done_in_worktree(wt_path, p_dir, p_slug):
        return False
    if not _is_worktree_clean_non_bookkeeping(wt_path, p_dir):
        return False
    return _is_gate4_receipt_certified_for_head(wt_path, expected_branch_ref=wt_branch)


def check_epic_prerequisites(
    root: Path,
    epic_dir: str,
    *,
    allow_gate4_worktree: bool = False,
) -> list[str]:
    """Check whether all prerequisite epics declared in HLD are Done (or Gate-4-certified when enabled)."""
    hld_path = resolve_epic_doc(root / ".devtool" / "epic" / epic_dir, epic_dir)
    if hld_path is None:
        return [f"HLD overview not found for '{epic_dir}'"]

    hld_text = hld_path.read_text(encoding="utf-8")
    prereq_dirs, errors = tc.resolve_prerequisite_epic_dirs(root, hld_text, epic_dir)
    if errors:
        return list(errors)

    target_slug = find_epic_slug(root, epic_dir) or sanitize_slug(epic_dir) or epic_dir
    blockers: list[str] = []
    for p_dir in prereq_dirs:
        p_hld_path = resolve_epic_doc(root / ".devtool" / "epic" / p_dir, p_dir)
        hld_is_done = False
        if p_hld_path is not None and p_hld_path.is_file():
            p_hld_text = p_hld_path.read_text(encoding="utf-8")
            match = re.search(
                r"^-\s*\*\*Status\*\*:\s*(.+)$",
                p_hld_text,
                re.MULTILINE,
            )
            if match:
                status_str = match.group(1).strip().strip("`").strip('"')
                if status_str.lower().startswith("done"):
                    hld_is_done = True

        if not allow_gate4_worktree:
            is_done = hld_is_done
            if not is_done:
                p_tasks = task_files_in(root / ".devtool" / "epic" / p_dir)
                if p_tasks and all(
                    parse_frontmatter(t.read_text(encoding="utf-8")).get("status")
                    == "done"
                    for t in p_tasks
                ):
                    is_done = True
            if not is_done:
                blockers.append(f"prerequisite epic '{p_dir}' is not Done")
            continue

        if hld_is_done:
            continue
        if not _is_prereq_gate4_worktree_certified(root, target_slug, p_dir):
            blockers.append(
                f"prerequisite epic '{p_dir}' is not Done or Gate-4-certified"
            )

    return blockers


def check_epic_file_conflicts(root: Path, epic_dir: str) -> dict[str, list[str]]:
    """Check Allowed files overlaps between epic_dir and active tasks of other epics."""
    tasks = task_files_in(root / ".devtool" / "epic" / epic_dir)
    target_patterns: list[str] = []
    for t in tasks:
        t_text = t.read_text(encoding="utf-8")
        for entry in tc.parse_allowed_files(t_text):
            if entry.pattern not in target_patterns:
                target_patterns.append(entry.pattern)

    own_epics = {find_epic_slug(root, epic_dir)}
    return _active_task_conflicts(root, target_patterns, own_epics)


def _active_task_conflicts(
    root: Path, target_patterns: list[str], own_epics: set[str | None]
) -> dict[str, list[str]]:
    """Overlaps of the patterns with active tasks of the epics outside `own_epics`."""
    features_dir = root / ".devtool" / "features"
    conflicts: dict[str, set[str]] = {}
    wt_root_dir = root / ".worktrees"

    def _effective_status_in_executing_worktree(
        other_epic_slug: str | None, task_filename: str, fallback_status: str
    ) -> str:
        if not other_epic_slug or not wt_root_dir.is_dir():
            return fallback_status
        norm_other = other_epic_slug.strip().lower().replace("_", "-")
        for wt_cand in sorted(wt_root_dir.iterdir()):
            if (
                wt_cand.is_symlink()
                or not wt_cand.is_dir()
                or wt_cand.name.startswith(".")
                or _is_slot_worktree(wt_cand)
            ):
                continue
            if wt_cand.name.strip().lower().replace("_", "-") != norm_other:
                continue
            done_copy = wt_cand / ".devtool" / "features" / "done" / task_filename
            if done_copy.is_file():
                return "done"
            active_copy = wt_cand / ".devtool" / "features" / task_filename
            if active_copy.is_file():
                wt_fm = parse_frontmatter(active_copy.read_text(encoding="utf-8"))
                wt_st = str(wt_fm.get("status") or "").strip().lower()
                if wt_st:
                    return wt_st
        return fallback_status

    if features_dir.is_dir():
        for other_task in task_files_in(features_dir):
            other_text = other_task.read_text(encoding="utf-8")
            fm = parse_frontmatter(other_text)
            other_epic = fm.get("epic")
            status = _effective_status_in_executing_worktree(
                other_epic, other_task.name, fm.get("status", "").lower()
            )
            if (
                status in ("todo", "in-progress", "in_progress", "review")
                and other_epic not in own_epics
            ):
                for o_entry in tc.parse_allowed_files(other_text):
                    o_pat = o_entry.pattern
                    for t_pat in target_patterns:
                        if tc.path_matches(t_pat, o_pat) or tc.path_matches(
                            o_pat, t_pat
                        ):
                            conflicts.setdefault(other_epic or "unknown", set()).add(
                                t_pat
                            )

    return {ep: sorted(pats) for ep, pats in sorted(conflicts.items())}


_OFF_BOARD_STATE_EXCLUDED_NAMES = frozenset(
    {
        "quality_active.json",
        "review_runtime.json",
        "pending_decision.json",
        "full_auto_mode.json",
    }
)
_OFF_BOARD_STATE_EXCLUDED_SUFFIXES = (
    ".vi.md",
    ".jsonl",
    ".heartbeat.json",
    ".pipeline.json",
    ".lock",
    ".tmp",
)
_ORDERING_KEYWORD_RE = re.compile(
    r"\b(?:queued|rebase|rebased|rebasing|ahead|behind|blocked|blocks|after|before|"
    r"depends|dependency|order|ordering|sequenced|precedes|follows|first|wave)\b",
    re.IGNORECASE,
)
_RUNTIME_SURFACE_RE = re.compile(
    r"(?:(?<![a-z])|(?<=[a-z])(?=[A-Z]))"
    r"(bottom_?sheet|event_?channel|navigator|modal|sheet|dialog|overlay|drawer|routes|router)"
    r"(?![a-z])",
    re.IGNORECASE,
)
_SINGULAR_OWNERSHIP_RE = re.compile(
    r"\b(the\s+open|the\s+current|the\s+first|top-of-stack|top\s+of\s+stack)\b",
    re.IGNORECASE,
)
_GENERIC_DIR_ROOTS = frozenset(
    {
        "",
        ".",
        "src",
        "lib",
        "tests",
        "test",
        "docs",
        "scripts",
        "skills",
        ".devtool",
        "packages",
        "apps",
        "features",
    }
)
_GENERIC_CONTAINER_NAMES = frozenset(
    {
        "src",
        "lib",
        "app",
        "apps",
        "packages",
        "features",
        "screens",
        "pages",
        "views",
        "components",
        "widgets",
        "modules",
        "common",
        "shared",
        "core",
        "utils",
    }
)
_BACKTICK_SPAN_RE = re.compile(r"`([^`\n]+)`")
_INLINE_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_./:-])(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.*?-]+"
)
_BULLET_PATH_RE = re.compile(
    r"^\s*[-*]\s+(?:(?:Modify|Create|Edit|Update|Touch|File|Allow|Path):\s*)?([^\s`]+)",
    re.IGNORECASE | re.MULTILINE,
)
_LINE_ANCHOR_SUFFIX_RE = re.compile(
    r"(?::\d+(?:-\d+)?|#L\d+(?:-L?\d+)?|\s*\(L\d+(?:\s*[-–:]\s*L?\d+)?\))$"
)


def _normalize_candidate_path(raw: str) -> str | None:
    cleaned = raw.strip().strip("\"'()[]{}<>,;")
    cleaned = _LINE_ANCHOR_SUFFIX_RE.sub("", cleaned).strip()
    cleaned = cleaned.rstrip(".,:;)]}\"'")
    if cleaned.startswith("./"):
        cleaned = cleaned[2:]
    if (
        not cleaned
        or any(ch.isspace() for ch in cleaned)
        or cleaned.startswith(("/", "http://", "https://", "file://", "#"))
        or not any(ch.isalnum() for ch in cleaned)
    ):
        return None
    if "/" not in cleaned and "." not in cleaned:
        return None
    return cleaned


def _extract_candidate_paths(text: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()

    def _add(raw: str) -> None:
        norm = _normalize_candidate_path(raw)
        if norm and norm not in seen:
            seen.add(norm)
            found.append(norm)

    for span in _BACKTICK_SPAN_RE.findall(text):
        stripped = span.strip()
        if stripped:
            _add(stripped.split()[0] if " " in stripped else stripped)
    for token in _INLINE_PATH_RE.findall(text):
        _add(token)
    for token in _BULLET_PATH_RE.findall(text):
        _add(token)
    return found


def _collect_epic_allowed_patterns(root: Path, epic_dir: str) -> list[str]:
    patterns: list[str] = []
    for task_file in task_files_in(root / ".devtool" / "epic" / epic_dir):
        t_text = task_file.read_text(encoding="utf-8")
        for entry in tc.parse_allowed_files(t_text):
            if entry.pattern not in patterns:
                patterns.append(entry.pattern)
    return patterns


def _is_excluded_state_file(path: Path, onboard_stems: set[str]) -> bool:
    name = path.name
    if (
        name.startswith(".")
        or name in _OFF_BOARD_STATE_EXCLUDED_NAMES
        or name.endswith(_OFF_BOARD_STATE_EXCLUDED_SUFFIXES)
    ):
        return True
    stem = path.stem.removesuffix(".en")
    return stem in onboard_stems


def _collect_off_board_overlaps(
    root: Path,
    target_patterns: list[str],
    onboard_stems: set[str],
) -> dict[str, list[str]]:
    if not target_patterns:
        return {}
    scan_files: list[Path] = []
    plans_dir = root / "docs" / "superpowers" / "plans"
    if plans_dir.is_dir():
        stale = _stale_plans(root)
        for plan in sorted(plans_dir.glob("*.md")):
            if (
                plan.is_file()
                and not plan.is_symlink()
                and not plan.name.endswith(".vi.md")
                and plan.relative_to(root).as_posix() not in stale
            ):
                scan_files.append(plan)
    state_dir = root / ".devtool" / "state"
    if state_dir.is_dir():
        for state_file in sorted(state_dir.iterdir()):
            if (
                state_file.is_file()
                and not state_file.is_symlink()
                and not _is_excluded_state_file(state_file, onboard_stems)
            ):
                scan_files.append(state_file)

    overlaps: dict[str, list[str]] = {}
    for path in scan_files:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        matched: set[str] = set()
        for cand in _extract_candidate_paths(text):
            for t_pat in target_patterns:
                if tc.path_matches(t_pat, cand) or (
                    ("/" in cand or cand == t_pat) and tc.path_matches(cand, t_pat)
                ):
                    matched.add(t_pat)
        if matched:
            overlaps[path.relative_to(root).as_posix()] = sorted(matched)
    return {rel: overlaps[rel] for rel in sorted(overlaps)}


_GIT_LIMIT_SECONDS = 30
_RECENT_DAYS = 14
_QUALITY_SCRIPTS_DIR = (
    Path(__file__).resolve().parents[3] / "quality_check" / "resources" / "scripts"
)
_SLOT_BRANCH_RE = re.compile(r"refs/heads/(?:epic/(.+)-slot-\d+|worker/(.+)/slot-\d+)")


def _git_text(root: Path, *args: str) -> str:
    """Stdout of `git ...` in `root`; a `RuntimeError` holds the first line of the error.

    No optional lock is taken, so no index of another session's checkout is rewritten.
    """
    try:
        done = subprocess.run(
            ["git", "--no-optional-locks", "-C", str(root), *args],
            capture_output=True,
            timeout=_GIT_LIMIT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(
            f"git {args[0]} did not end within {_GIT_LIMIT_SECONDS} seconds"
        ) from None
    except OSError as error:
        raise RuntimeError(str(error)) from error
    if done.returncode != 0:
        lines = done.stderr.decode(errors="replace").strip().splitlines()
        raise RuntimeError(
            lines[0] if lines else f"git {args[0]} ended with exit {done.returncode}"
        )
    return done.stdout.decode(errors="replace")


def _status_paths(output: str) -> list[str]:
    """Paths of `git status --porcelain -z`; a rename gives the new and the old path."""
    paths: list[str] = []
    fields = iter(output.split("\0"))
    for entry in fields:
        if len(entry) > 3:
            paths.append(entry[3:])
            if "R" in entry[:2] or "C" in entry[:2]:
                paths.append(next(fields, ""))
    return paths


def _files_matching(paths: Sequence[str], patterns: Sequence[str]) -> list[str]:
    return sorted(
        {
            path
            for path in paths
            for pattern in patterns
            if path
            and (tc.path_matches(pattern, path) or tc.path_matches(path, pattern))
        }
    )


def _stale_plans(root: Path) -> set[str]:
    """Tracked plans without a change in the last 14 days; none when git cannot answer."""
    folder = "docs/superpowers/plans"
    try:
        tracked = _git_text(root, "ls-files", "-z", "--", folder)
        committed = _git_text(
            root,
            "log",
            "--no-show-signature",
            f"--since={_RECENT_DAYS}.days",
            "--name-only",
            "--format=",
            "-z",
            "--",
            folder,
        )
        changed = _git_text(root, "status", "--porcelain", "-z", "-uall", "--", folder)
    except RuntimeError:
        return set()
    recent = {name.lstrip("\n") for name in committed.split("\0")}
    return set(tracked.split("\0")) - recent - set(_status_paths(changed))


def _default_base_ref(root: Path) -> tuple[str | None, str | None]:
    """The base branch as the quality gate resolves it, with the registry of `root` if any."""
    try:
        gate: Any = _load_module_from_path(
            "verify_polyglot_registry",
            _QUALITY_SCRIPTS_DIR / "verify_polyglot_registry.py",
        )
    except ImportError as error:
        return None, str(error)
    try:
        registry = json.loads(
            (root / ".agents" / "quality" / "check_quality.json").read_text(
                encoding="utf-8"
            )
        )
    except (OSError, ValueError):
        registry = None
    base, reason = gate.resolve_default_base_ref(root, registry, None)
    return base, reason


def _is_own_branch(ref: str, own_refs: set[str]) -> bool:
    """True for a branch of the epic itself or of one of its worker slots."""
    slot = _SLOT_BRANCH_RE.fullmatch(ref)
    return ref in own_refs or bool(
        slot and f"refs/heads/epic/{slot[1] or slot[2]}" in own_refs
    )


def _branch_overlaps(
    root: Path,
    patterns: Sequence[str],
    own_refs: set[str],
    current_refs: set[str],
    worktree_refs: set[str],
) -> tuple[dict[str, list[str]], list[str]]:
    """Files of `patterns` that unmerged local branches changed, and what was not checked."""
    base, reason = _default_base_ref(root)
    if base is None:
        return {}, [f"branches were not checked: {reason}"]
    try:
        refs = _git_text(
            root,
            "for-each-ref",
            "refs/heads",
            f"--no-merged={base}",
            "--format=%(refname)%09%(committerdate:unix)",
        )
    except RuntimeError as error:
        return {}, [f"branches were not checked: {error}"]

    overlaps: dict[str, list[str]] = {}
    unchecked: list[str] = []
    oldest = time.time() - _RECENT_DAYS * 86400
    for line in refs.splitlines():
        ref, _, committed = line.partition("\t")
        name = ref[len("refs/heads/") :]
        if name.startswith("backup/") or ref in current_refs:
            continue
        if _is_own_branch(ref, own_refs):
            continue
        if int(committed) < oldest and ref not in worktree_refs:
            continue
        try:
            picks = _git_text(root, "cherry", base, ref).splitlines()
            if not any(pick.startswith("+") for pick in picks):
                continue
            fork = _git_text(root, "merge-base", base, ref).strip()
            changed = _git_text(
                root, "diff", "--name-only", "--no-renames", "-z", fork, ref
            )
        except RuntimeError as error:
            unchecked.append(f"{name} was not checked: {error}")
            continue
        files = _files_matching(changed.split("\0"), patterns)
        if files:
            overlaps[name] = files
    return overlaps, unchecked


def _is_left_out_checkout(
    path: Path, ref: str | None, epic_dir: str | None, own_refs: set[str]
) -> bool:
    """True for own work, a throwaway copy, or a folder that is no checkout.

    Without a `.git` entry (a missing folder, a bare repository, a worktree that lost its
    link) git would answer for the checkout around the folder, or not at all.
    """
    if not (path / ".git").exists() or (path / REVIEW_WORKTREE_MARKER).exists():
        return True
    if ref is None:
        if path.name.endswith("-proof"):
            return True
    elif _is_own_branch(ref, own_refs):
        return True
    return bool(
        epic_dir is not None
        and path.parent.name == ".worktrees"
        and re.fullmatch(re.escape(epic_dir) + r"(-slot-\d+)?", path.name)
    )


def git_overlaps(
    root: Path, patterns: Sequence[str], epic_dir: str | None
) -> tuple[dict[str, list[str]], dict[str, list[str]], list[str]]:
    """Who works on files of `patterns` today, as git shows it (`LCD-3`).

    Returns the files of unmerged local branches by branch name, the files with uncommitted
    changes by worktree path, and what was not checked. The current checkout `root` and the
    own work of `epic_dir` are left out.
    """
    if not patterns:
        return {}, {}, []
    patterns = [p + "**" if p.endswith("/") else p for p in patterns]
    own_refs: set[str] = set()
    if epic_dir is not None:
        slug = find_epic_slug(root, epic_dir) or epic_dir
        own_refs = _epic_branch_refs(epic_dir) | _epic_branch_refs(slug)

    unchecked: list[str] = []
    try:
        listing = _git_text(root, "worktree", "list", "--porcelain")
    except RuntimeError as error:
        listing = ""
        unchecked.append(f"worktrees were not checked: {error}")
    checkouts = parse_worktree_branches(listing)
    # A bare repository has no files; one in `<project>/.git` is listed as `<project>`.
    bare = {
        Path(p) for p in re.findall(r"^worktree (.+)\nbare$", listing, re.MULTILINE)
    }
    current = root.resolve()
    current_refs = {ref for path, ref in checkouts if ref and path.resolve() == current}
    worktree_refs = {ref for path, ref in checkouts if ref and path.is_dir()}
    branches, branches_unchecked = _branch_overlaps(
        root, patterns, own_refs, current_refs, worktree_refs
    )
    unchecked += branches_unchecked

    worktrees: dict[str, list[str]] = {}
    for path, ref in checkouts:
        if (
            path in bare
            or path.resolve() == current
            or _is_left_out_checkout(path, ref, epic_dir, own_refs)
        ):
            continue
        main_root = checkouts[0][0]
        name = (
            path.relative_to(main_root).as_posix()
            if main_root in path.parents
            else str(path)
        )
        try:
            status = _git_text(path, "status", "--porcelain", "-z", "-uall")
        except RuntimeError as error:
            unchecked.append(f"{name} was not checked: {error}")
            continue
        files = _files_matching(_status_paths(status), patterns)
        if files:
            worktrees[name] = files
    return dict(sorted(branches.items())), dict(sorted(worktrees.items())), unchecked


def _short_list(files: Sequence[str]) -> str:
    """The first five names, then how many more there are."""
    more = f" and {len(files) - 5} more" if len(files) > 5 else ""
    return ", ".join(files[:5]) + more


def _conflict_notes(analysis: dict[str, Any]) -> list[str]:
    """The lines of `check-conflicts` that never change its exit code."""
    lines = [
        f"note: branch {name} changes {_short_list(files)}"
        for name, files in analysis["branch_overlaps"].items()
    ]
    lines += [
        f"note: worktree {name} has uncommitted changes in {_short_list(files)}"
        for name, files in analysis["worktree_overlaps"].items()
    ]
    lines += [
        f"note: off-board overlap in {rel_path}: {', '.join(pats)}"
        for rel_path, pats in analysis["off_board_overlaps"].items()
    ]
    if analysis["skipped_backlog_epics"]:
        lines.append(
            "note: skipped backlog epics: "
            + ", ".join(analysis["skipped_backlog_epics"])
        )
    lines += [
        f"note: sibling ordering ({item['epic']} [{item['status']}]): {item['note']}"
        for item in analysis["sibling_ordering_notes"]
    ]
    lines += [f"warning: {w['detail']}" for w in analysis["runtime_surface_warnings"]]
    lines += [f"note: {item}" for item in analysis["notes"]]
    return lines


def _read_hld_status_and_text(
    epic_path: Path, epic_dir_name: str
) -> tuple[str, Path | None, str]:
    hld_path = resolve_epic_doc(epic_path, epic_dir_name)
    if hld_path is None or not hld_path.is_file():
        return "", None, ""
    try:
        text = hld_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return "", hld_path, ""
    match = re.search(r"^-\s*\*\*Status\*\*:\s*(.+)$", text, re.MULTILINE)
    status = match.group(1).strip().strip("`").strip('"') if match else ""
    return status, hld_path, text


def _collect_epic_surface_profile(
    root: Path, epic_dir_name: str, hld_text: str
) -> tuple[set[str], set[str], set[str]]:
    epic_path = root / ".devtool" / "epic" / epic_dir_name
    feature_dirs: set[str] = set()
    texts: list[str] = [hld_text] if hld_text else []

    for task_file in task_files_in(epic_path):
        try:
            t_text = task_file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        texts.append(t_text)
        for entry in tc.parse_allowed_files(t_text):
            cur = Path(entry.pattern.replace("\\", "/")).parent
            while len(cur.parts) > 1 and cur.name.lower() in _GENERIC_CONTAINER_NAMES:
                cur = cur.parent
            dir_str = cur.as_posix()
            if (
                cur.parts
                and dir_str not in _GENERIC_DIR_ROOTS
                and cur.parts[0] not in {".devtool", "docs", "tests", "test"}
                and cur.name.lower() not in _GENERIC_CONTAINER_NAMES
            ):
                feature_dirs.add(dir_str)

    bdd_path = resolve_epic_doc(epic_path, "bdd_scenarios")
    if bdd_path is not None and bdd_path.is_file():
        try:
            texts.append(bdd_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            pass

    combined_text = "\n".join(texts)
    surfaces = {
        m.group(1)
        .lower()
        .replace("bottom_sheet", "bottomsheet")
        .replace("eventchannel", "event_channel")
        for m in _RUNTIME_SURFACE_RE.finditer(combined_text)
    }
    ownership = {
        " ".join(m.group(1).lower().split())
        for m in _SINGULAR_OWNERSHIP_RE.finditer(combined_text)
    }
    return feature_dirs, surfaces, ownership


def _path_patterns(path: str, root: Path) -> list[str]:
    """The patterns of one `--files` path, relative to `root`; empty for a path outside of it.

    A folder counts with its own name and everything below it. A link counts as a path of the
    repository and with the place it points to, as far as these lie in the repository.
    """
    full = Path(os.path.normpath(Path.cwd() / path))
    folder = path.endswith("/") or full.is_dir()
    patterns: list[str] = []
    for form in (full, full.parent.resolve() / full.name, full.resolve()):
        if form == root:
            patterns.append("**")
        elif root in form.parents:
            name = form.relative_to(root).as_posix()
            patterns += [name, f"{name}/**"] if folder else [name]
    return list(dict.fromkeys(patterns))


def analyze_epic_conflicts(
    root: Path, epic_dir: str | None, files: Sequence[str] = ()
) -> dict[str, Any]:
    """Run multi-surface conflict analysis across active tasks, branches and worktrees, off-board plans/state, sibling ordering, and runtime surfaces.

    Without an `epic_dir`, `files` are the patterns, active tasks of every epic count, and the
    order of the queue and the shared surfaces, which compare two epics, are left out (`SE-07`).
    """
    target_slug: str | None = None
    target_refs: set[str] = set()
    if epic_dir is None:
        target_patterns = list(files)
        active_conflicts = _active_task_conflicts(root, target_patterns, set())
    else:
        active_conflicts = check_epic_file_conflicts(root, epic_dir)
        target_patterns = _collect_epic_allowed_patterns(root, epic_dir)
        target_slug = (
            find_epic_slug(root, epic_dir) or sanitize_slug(epic_dir) or epic_dir
        )
        target_refs = {
            ref
            for ref in (
                epic_dir,
                target_slug,
                epic_dir.replace("_", "-"),
                epic_dir.replace("-", "_"),
                target_slug.replace("_", "-"),
                target_slug.replace("-", "_"),
            )
            if ref
        }

    onboard_stems: set[str] = set(target_refs)
    epics_root = root / ".devtool" / "epic"
    sibling_dirs: list[Path] = []
    if epics_root.is_dir():
        for cand in sorted(epics_root.iterdir()):
            if cand.is_symlink() or not cand.is_dir():
                continue
            cand_slug = find_epic_slug(root, cand.name) or sanitize_slug(cand.name)
            for ident in (cand.name, cand_slug):
                if ident:
                    onboard_stems.add(ident)
                    onboard_stems.add(ident.replace("_", "-"))
                    onboard_stems.add(ident.replace("-", "_"))
            if cand.name == epic_dir or cand_slug == target_slug:
                continue
            sibling_dirs.append(cand)

    off_board_overlaps = _collect_off_board_overlaps(
        root, target_patterns, onboard_stems
    )

    target_mention_re = re.compile(
        r"(?<![A-Za-z0-9_-])(?:"
        + "|".join(re.escape(ref) for ref in sorted(target_refs, key=len, reverse=True))
        + r")(?![A-Za-z0-9_-])",
        re.IGNORECASE,
    )

    target_dirs: set[str] = set()
    target_surfaces: set[str] = set()
    target_ownership: set[str] = set()
    if epic_dir is not None:
        _t_status, _t_hld, target_hld_text = _read_hld_status_and_text(
            epics_root / epic_dir, epic_dir
        )
        target_dirs, target_surfaces, target_ownership = _collect_epic_surface_profile(
            root, epic_dir, target_hld_text
        )

    skipped_backlog: set[str] = set()
    sibling_ordering_notes: list[dict[str, str]] = []
    runtime_surface_warnings: list[dict[str, Any]] = []

    for sib_dir in sibling_dirs:
        sib_status, sib_hld_path, sib_hld_text = _read_hld_status_and_text(
            sib_dir, sib_dir.name
        )
        sib_tasks = task_files_in(sib_dir)
        sib_statuses: list[str] = []
        for t_file in sib_tasks:
            try:
                fm = parse_frontmatter(t_file.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError):
                continue
            st = str(fm.get("status") or "").strip().lower()
            if st:
                sib_statuses.append(st)

        sib_is_done = sib_status.lower().startswith("done") or (
            bool(sib_statuses) and all(st == "done" for st in sib_statuses)
        )
        if sib_is_done:
            continue

        has_active = any(
            st in ("todo", "in-progress", "in_progress", "review")
            for st in sib_statuses
        )
        has_backlog = any(st == "backlog" for st in sib_statuses)
        if (has_backlog and not has_active) or (
            not sib_statuses
            and ("backlog" in sib_status.lower() or "queued" in sib_status.lower())
        ):
            skipped_backlog.add(sib_dir.name)

        if epic_dir is None:
            continue

        if sib_hld_path is not None and sib_hld_text:
            rel_hld = sib_hld_path.relative_to(root).as_posix()
            for _line_no, raw_line in tc.iter_unfenced_lines(sib_hld_text):
                if target_mention_re.search(raw_line) and _ORDERING_KEYWORD_RE.search(
                    raw_line
                ):
                    sibling_ordering_notes.append(
                        {
                            "epic": sib_dir.name,
                            "status": sib_status or "unknown",
                            "file": rel_hld,
                            "note": raw_line.strip(),
                        }
                    )

        sib_dirs, sib_surfaces, sib_ownership = _collect_epic_surface_profile(
            root, sib_dir.name, sib_hld_text
        )
        shared_dirs = sorted(target_dirs & sib_dirs)
        shared_surfaces = sorted(target_surfaces & sib_surfaces)
        combined_surfaces = sorted(target_surfaces | sib_surfaces)
        combined_ownership = sorted(target_ownership | sib_ownership)
        if combined_ownership and (
            (shared_dirs and target_surfaces and sib_surfaces)
            or (shared_surfaces and target_ownership and sib_ownership)
            or (shared_dirs and target_ownership and sib_ownership)
        ):
            detail = (
                f"shared runtime surface with {sib_dir.name}"
                + (f" under {', '.join(shared_dirs)}" if shared_dirs else "")
                + (
                    f" (surfaces: {', '.join(combined_surfaces)})"
                    if combined_surfaces
                    else ""
                )
                + f" with singular-ownership contract ({', '.join(combined_ownership)})"
            )
            runtime_surface_warnings.append(
                {
                    "epic": sib_dir.name,
                    "shared_dirs": shared_dirs,
                    "surfaces": combined_surfaces,
                    "ownership_phrases": combined_ownership,
                    "detail": detail,
                }
            )

    branch_overlaps, worktree_overlaps, notes = git_overlaps(
        root, target_patterns, epic_dir
    )
    return {
        "epic_dir": epic_dir,
        "active_conflicts": active_conflicts,
        "branch_overlaps": branch_overlaps,
        "worktree_overlaps": worktree_overlaps,
        "notes": notes,
        "off_board_overlaps": off_board_overlaps,
        "skipped_backlog_epics": sorted(skipped_backlog),
        "sibling_ordering_notes": sibling_ordering_notes,
        "runtime_surface_warnings": runtime_surface_warnings,
    }


def promote_epic_tasks(
    roots: list[Path], epic_dir: str, *, force: bool = False
) -> tuple[list[Path], list[str]]:
    """Promote all backlog tasks of an epic across checkouts to todo."""
    if not roots:
        return ([], ["No repository roots found"])
    root = roots[0]

    if not force:
        prereq_blockers = check_epic_prerequisites(root, epic_dir)
        conflicts = check_epic_file_conflicts(root, epic_dir)
        if prereq_blockers or conflicts:
            errors: list[str] = list(prereq_blockers)
            for ep, pats in conflicts.items():
                errors.append(f"conflict with {ep}: {', '.join(pats)}")
            return ([], errors)

    epic_path = root / ".devtool" / "epic" / epic_dir
    if not epic_path.is_dir():
        return ([], [f"Epic directory not found: {epic_path}"])

    promoted_paths: list[Path] = []
    for t_file in task_files_in(epic_path):
        fm = parse_frontmatter(t_file.read_text(encoding="utf-8"))
        if fm.get("status") == "backlog":
            written, _ = sync_task(roots, t_file.stem, "todo")
            promoted_paths.extend(written)

    # Check and update HLD status if queued/backlog
    hld_file = resolve_epic_doc(epic_path, epic_dir)
    if hld_file is not None and hld_file.is_file():
        m = re.search(
            r"^-\s*\*\*Status\*\*:\s*(.+)$",
            hld_file.read_text(encoding="utf-8"),
            re.MULTILINE,
        )
        if m:
            st_val = m.group(1).strip().strip("`").strip('"')
            if "backlog" in st_val.lower() or st_val.lower().startswith("queued"):
                today_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                sync_epic(roots, epic_dir, f"Packaged ({today_iso})")

    return (promoted_paths, [])


def cards_without_epic_file(root: Path, epic_dir: str, labels: set[str]) -> list[Path]:
    """Task cards of `.devtool/features/` and its `done/` that carry one of `labels` and
    whose name is no file of the epic folder, sorted by path.

    The file pattern and the label rule are those of `scan_tasks` in
    `compute_execution_order.py`, which gives readiness its count.
    """
    features = root / ".devtool" / "features"
    epic_path = root / ".devtool" / "epic" / epic_dir
    cards: list[Path] = []
    for folder in (features, features / "done"):
        for path in folder.glob("task_*.md"):
            if (
                path.name.lower().endswith(".vi.md")
                or (epic_path / path.name).is_file()
            ):
                continue
            fm = parse_frontmatter(path.read_text(encoding="utf-8"))
            label = sanitize_slug(fm.get("epic"))
            if label and label in labels:
                cards.append(path)
    return sorted(cards)


def _last_commit_of_epic_file(root: Path, epic_dir: str, name: str) -> str | None:
    """Short id of the last commit that changed an epic file, side branches included.

    The name is read literally, never as a pattern. Empty when git finds no commit;
    `None` when git is missing or fails.
    """
    try:
        text = _git_text(
            root,
            "--literal-pathspecs",
            "log",
            "-1",
            "--full-history",
            "--format=%h",
            "--",
            f".devtool/epic/{epic_dir}/{name}",
        )
    except RuntimeError:
        return None
    return text.strip()


def render_epic_tasks(
    root: Path, epic_dir: str, source_root: Path | None = None
) -> list[Path]:
    """Single-source task render engine: injects BDD, embeds files, and generates features mirrors."""
    epic_path = root / ".devtool" / "epic" / epic_dir
    if not epic_path.is_dir():
        raise ValueError(f"Epic directory not found: {epic_path}")

    source_root = source_root or root
    bdd_file = resolve_epic_doc(epic_path, "bdd_scenarios")
    scenarios_label = (
        bdd_file.name
        if bdd_file is not None
        else "bdd_scenarios.md (or legacy bdd_scenarios.en.md)"
    )
    canonical_blocks: dict[str, list[str]] = {}
    if bdd_file is not None and bdd_file.is_file():
        canonical_blocks = extract_scenario_blocks(bdd_file.read_text(encoding="utf-8"))

    epic_slug = find_epic_slug(root, epic_dir) or sanitize_slug(epic_dir) or epic_dir
    target_slugs = {
        epic_slug,
        epic_slug.replace("-", "_"),
        epic_slug.replace("_", "-"),
        sanitize_slug(epic_dir) or epic_slug,
    }

    # Phase 1: Validate and render in-memory across all tasks.
    # If any task fails validation (unknown scenario ID or missing embed file),
    # the function raises before mutating any canonical or mirror task file on disk.
    render_plan: list[tuple[Path, str, Path, Path, str]] = []
    for task_file in task_files_in(epic_path):
        task_text = task_file.read_text(encoding="utf-8")
        task_text = canonicalize_intra_epic_links(task_text, epic_path)
        task_text = expand_embedded_files(task_text, source_root)
        task_text = inject_bdd_scenarios(task_text, canonical_blocks, scenarios_label)

        fm = parse_frontmatter(task_text)
        is_done = fm.get("status") == "done"

        mirror_dir = (
            root / ".devtool" / "features" / "done"
            if is_done
            else root / ".devtool" / "features"
        )
        other_dir = (
            root / ".devtool" / "features"
            if is_done
            else root / ".devtool" / "features" / "done"
        )

        mirror_path = mirror_dir / task_file.name
        other_path = other_dir / task_file.name
        mirror_text = rewrite_mirror_links(task_text, epic_dir, is_done, epic_path)
        render_plan.append((task_file, task_text, mirror_path, other_path, mirror_text))

    # Phase 2: Atomic write to disk only after all tasks pass Phase 1 validation.
    written_mirrors: list[Path] = []
    for task_file, task_text, mirror_path, other_path, mirror_text in render_plan:
        task_file.write_text(task_text, encoding="utf-8")
        if other_path.is_file():
            other_path.unlink()
        mirror_path.parent.mkdir(parents=True, exist_ok=True)
        mirror_path.write_text(mirror_text, encoding="utf-8")
        written_mirrors.append(mirror_path)

    # A card with the label of the epic and no epic file is a stale copy only when git
    # saw its epic file once; every other card stays, and the output names it.
    for stale in cards_without_epic_file(root, epic_dir, target_slugs):
        shown = stale.relative_to(root).as_posix()
        commit = _last_commit_of_epic_file(root, epic_dir, stale.name)
        if commit:
            stale.unlink()
            print(
                f"Removed stale copy: {shown} (its epic file was last changed in {commit})"
            )
            continue
        reason = (
            "and git could not be asked"
            if commit is None
            else "but git has no record of it in the epic folder"
        )
        print(f"Kept: {shown} has the label of epic {epic_dir}, {reason}")

    return written_mirrors


def main() -> None:
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        description="Mirror one epic task's Kanban status across every checkout of this repo."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    task_parser = subparsers.add_parser("task", help="Sync task status")
    task_parser.add_argument("task_id", help="Task ID (e.g. task_1_setup)")
    task_parser.add_argument("status", help=f"New status ({', '.join(TASK_STATUSES)})")

    epic_parser = subparsers.add_parser("epic", help="Sync epic overview status")
    epic_parser.add_argument(
        "epic_dir", help="Epic directory name (e.g. logging_refactor)"
    )
    epic_parser.add_argument("status", help="New status string (e.g. 'In Progress')")

    archive_parser = subparsers.add_parser(
        "archive-epic",
        help="Archive done tasks of an epic into .devtool/epic/<epic_dir>/",
    )
    archive_parser.add_argument(
        "epic_dir", help="Epic directory name (e.g. logging_refactor)"
    )

    archive_done_parser = subparsers.add_parser(
        "archive-done",
        help="Archive the completed tasks in .devtool/features/done/ of one epic into its epic directory",
    )
    archive_which = archive_done_parser.add_mutually_exclusive_group()
    archive_which.add_argument(
        "--epic-dir",
        metavar="NAME",
        help="Epic to archive; default: the epic of the current epic/<slug> branch, or the only finished epic",
    )
    archive_which.add_argument(
        "--all", action="store_true", help="Archive every finished epic"
    )

    render_parser = subparsers.add_parser(
        "render", help="Render single-source epic tasks into features mirrors"
    )
    render_parser.add_argument(
        "epic_dir", help="Epic directory name (e.g. logging_refactor)"
    )
    render_parser.add_argument(
        "--source-root",
        type=Path,
        default=None,
        help="Root directory for embedded files",
    )

    prereqs_parser = subparsers.add_parser(
        "check-prereqs", help="Check prerequisite epics for an epic"
    )
    prereqs_parser.add_argument("epic_dir", help="Epic directory name")
    prereqs_parser.add_argument(
        "--allow-gate4-worktree",
        action="store_true",
        help="Allow unlanded prerequisites certified by an armed Gate-4 epic worktree receipt",
    )

    conflicts_parser = subparsers.add_parser(
        "check-conflicts", help="Check file pattern conflicts with active epics"
    )
    conflicts_parser.add_argument(
        "epic_dir", nargs="?", help="Epic directory name; give this or --files"
    )
    conflicts_parser.add_argument(
        "--files",
        nargs="+",
        action="extend",
        metavar="PATH",
        help="Paths to check before an epic exists",
    )
    conflicts_parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit full multi-surface conflict analysis as JSON",
    )

    promote_parser = subparsers.add_parser(
        "promote", help="Promote backlog tasks of an epic to todo"
    )
    promote_parser.add_argument("epic_dir", help="Epic directory name")
    promote_parser.add_argument(
        "--force", action="store_true", help="Bypass prerequisite and conflict checks"
    )

    args = parser.parse_args()

    if args.command == "task":
        if args.status not in TASK_STATUSES:
            sys.stderr.write(
                f"Invalid status '{args.status}'. Expected one of: {', '.join(TASK_STATUSES)}\n"
            )
            sys.exit(2)

        failures = done_gate_failures(args.task_id) if args.status == "done" else []
        if failures:
            sys.stderr.write(f"refused: {args.task_id} cannot be marked done\n")
            for failure in failures:
                sys.stderr.write(f"  {failure}\n")
            sys.exit(1)

        current_root = _current_checkout_root()
        roots = (
            [current_root]
            if current_root is not None and _is_slot_worktree(current_root)
            else checkout_roots()
        )
        try:
            written, notes = sync_task(roots, args.task_id, args.status)
        except ValueError as err:
            sys.stderr.write(
                f"refused: {args.task_id} cannot be marked done\n  {err}\n"
            )
            sys.exit(1)
        for note in notes:
            sys.stderr.write(f"Note: {note}\n")

        if not written:
            sys.stderr.write(
                f"Warning: No copies of task '{args.task_id}' found in any checkout.\n"
            )
            sys.exit(1)

        exp_epic = expected_epic(roots, args.task_id)
        if exp_epic:
            primary_root: Path | None = None
            if _state_envelope is not None and roots and (roots[0] / ".git").exists():
                shared_dts = _state_envelope.resolve_shared_devtool_dirs(roots[0])
                if shared_dts:
                    primary_root = shared_dts[0].parent
            tally = board_tally(_order_summary_roots(roots, [], primary_root), exp_epic)
            tally_str = ", ".join(f"{k}: {v}" for k, v in tally.items())
            print(
                f"Updated {len(written)} copies of {args.task_id} -> '{args.status}' "
                f"[Epic '{exp_epic}': {tally_str}]"
            )
        else:
            print(f"Updated {len(written)} copies of {args.task_id} -> '{args.status}'")

    elif args.command == "epic":
        roots = epic_checkout_roots(args.epic_dir)
        matched, written = sync_epic(roots, args.epic_dir, args.status)
        if not matched:
            sys.stderr.write(f"Warning: No epic docs found for '{args.epic_dir}'.\n")
            sys.exit(1)
        print(
            f"Synchronized {len(matched)} epic docs for '{args.epic_dir}' -> '{args.status}'"
        )

    elif args.command == "archive-epic":
        roots = epic_checkout_roots(args.epic_dir)
        archived, cleaned = archive_epic_tasks(roots, args.epic_dir)
        print(
            f"Archived {len(archived)} tasks into .devtool/epic/{args.epic_dir} "
            f"(cleaned {len(cleaned)} from features)"
        )

    elif args.command == "archive-done":
        git_root = _current_checkout_root()
        current_root = git_root or Path.cwd()
        finished = sorted(_discover_done_epics(current_root))
        try:
            chosen = (
                finished
                if args.all
                else _epics_to_archive(current_root, finished, args.epic_dir)
            )
        except ValueError as error:
            sys.stderr.write(f"error: {error}\n")
            sys.exit(1)
        done_epics: list[str] = []
        for epic_dir in chosen:
            target_roots = (
                epic_checkout_roots(epic_dir)
                if git_root is not None
                else [current_root]
            )
            if target_roots:
                sync_epic(target_roots, epic_dir, "Done")
                done_epics.append(epic_dir)
        if done_epics:
            print(
                f"Archived {len(done_epics)} epic(s) into .devtool/epic/: {', '.join(done_epics)}"
            )
        else:
            print("No completed tasks to archive.")

    elif args.command == "render":
        top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            check=False,
            capture_output=True,
            text=True,
        )
        root = Path(top.stdout.strip()) if top.returncode == 0 else Path.cwd()
        try:
            rendered = render_epic_tasks(root, args.epic_dir, args.source_root)
            print(f"Rendered {len(rendered)} tasks for epic '{args.epic_dir}'")
        except (ValueError, FileNotFoundError) as error:
            sys.stderr.write(f"error: {error}\n")
            sys.exit(1)

    elif args.command == "check-prereqs":
        top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            check=False,
            capture_output=True,
            text=True,
        )
        root = Path(top.stdout.strip()) if top.returncode == 0 else Path.cwd()
        blockers = check_epic_prerequisites(
            root,
            args.epic_dir,
            allow_gate4_worktree=args.allow_gate4_worktree,
        )
        if blockers:
            for b in blockers:
                sys.stderr.write(f"error: {b}\n")
            sys.exit(1)
        else:
            print("0 unfinished prerequisites")

    elif args.command == "check-conflicts":
        if (args.epic_dir is None) == (args.files is None):
            conflicts_parser.error("give either an epic directory or --files PATH ...")
        top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            check=False,
            capture_output=True,
            text=True,
        )
        root = Path(top.stdout.strip()) if top.returncode == 0 else Path.cwd()
        patterns: list[str] = []
        for given in args.files or ():
            found = _path_patterns(given, root)
            if not found:
                conflicts_parser.error(
                    f"--files {given} is outside the repository {root}"
                )
            patterns += found
        analysis = analyze_epic_conflicts(root, args.epic_dir, patterns)
        conflicts = analysis["active_conflicts"]
        if args.json_output:
            print(json.dumps(analysis, indent=2, ensure_ascii=False))
        else:
            for ep, pats in conflicts.items():
                sys.stderr.write(f"conflict with {ep}: {', '.join(pats)}\n")
            if not conflicts:
                print("0 conflicts — safe for concurrent execution")
            for line in _conflict_notes(analysis):
                print(line)
        if conflicts:
            sys.exit(1)

    elif args.command == "promote":
        roots = epic_checkout_roots(args.epic_dir)
        promoted, blockers = promote_epic_tasks(roots, args.epic_dir, force=args.force)
        if blockers:
            for b in blockers:
                sys.stderr.write(f"error: {b}\n")
            sys.exit(1)
        else:
            print(
                f"Promoted {len(promoted)} task copies of epic '{args.epic_dir}' to todo"
            )


if __name__ == "__main__":
    main()
