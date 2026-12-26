#!/usr/bin/env python3
"""Atomic runtime state envelope and dual-root transactional persistence.

Centralizes canonical-root `fcntl.flock` transactions, monotonic `generation`
versioning, sibling-temp `os.replace()` writes, and namespaced domain envelopes
for `.devtool/state/<epic_slug>.heartbeat.json`, `pending_decision.json`, and
`quality_active.json` across primary repository and active worktree roots.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
import contextlib
import copy
from datetime import datetime, timedelta, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import threading
from typing import Any, TypeVar, cast
import uuid

SCHEMA_VERSION = 1
ENVELOPE_LOCK_NAME = ".state_envelope.lock"
DEFAULT_QUALITY_TTL_SEC = 300
TERMINAL_QUALITY_STATUSES = frozenset({"passed", "failed", "aborted", "stale"})
QUALITY_RUN_RETENTION_DAYS = 14
KIT_ROOT = Path(__file__).resolve().parents[1]
_SLOT_WORKTREE_RE = re.compile(r"-slot-\d+$")

T = TypeVar("T")

_LOCK_REGISTRY_GUARD = threading.Lock()
_INPROC_PATH_LOCKS: dict[Path, threading.RLock] = {}
_ACTIVE_FLOCKS: dict[Path, tuple[int, Any]] = {}


@contextlib.contextmanager
def _state_lock(primary_devtool_dir: Path) -> Iterator[None]:
    """Acquire a reentrant thread+process exclusive lock on the primary repository's state lock file."""
    state_dir = primary_devtool_dir / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    lock_file = (state_dir / ENVELOPE_LOCK_NAME).resolve()
    with _LOCK_REGISTRY_GUARD:
        rlock = _INPROC_PATH_LOCKS.setdefault(lock_file, threading.RLock())
    rlock.acquire()
    try:
        active = _ACTIVE_FLOCKS.get(lock_file)
        if active is None:
            handle = lock_file.open("a+", encoding="utf-8")
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            except BaseException:
                with contextlib.suppress(OSError):
                    handle.close()
                raise
            _ACTIVE_FLOCKS[lock_file] = (1, handle)
        else:
            depth, handle = active
            _ACTIVE_FLOCKS[lock_file] = (depth + 1, handle)
        try:
            yield
        finally:
            cur_depth, cur_handle = _ACTIVE_FLOCKS[lock_file]
            if cur_depth > 1:
                _ACTIVE_FLOCKS[lock_file] = (cur_depth - 1, cur_handle)
            else:
                _ACTIVE_FLOCKS.pop(lock_file, None)
                with contextlib.suppress(OSError):
                    fcntl.flock(cur_handle.fileno(), fcntl.LOCK_UN)
                with contextlib.suppress(OSError):
                    cur_handle.close()
    finally:
        rlock.release()


def _utc_now_iso() -> str:
    """Return current UTC ISO-8601 timestamp with seconds precision."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse_iso_datetime(raw: object) -> datetime | None:
    """Parse an ISO-8601 timestamp string into a UTC-aware datetime."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _safe_int(value: object, default: int = 0) -> int:
    """Return value when it is an exact integer (excluding bool), else default."""
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return default


_STATE_SNAPSHOT_HEADER_RE = re.compile(
    r"^(?:#\s*(?:Active Epic:|Epic State\b|Global Context\b)|"
    r"(?:-\s*)?\*\*(?:Stage|Status)\*\*\s*:|"
    r"##\s*(?:Repo/Task Status|Next Immediate Step):)",
    re.MULTILINE,
)
_PROSE_HEADING_RE = re.compile(r"^#\s+\S", re.MULTILINE)


def is_valid_state_markdown_text(text: str, *, filename: str = "") -> bool:
    """Return True iff `text` carries canonical `.devtool/state/*.md` snapshot headers."""
    fname = Path(filename).name if filename else ""
    if fname.startswith(".") or fname.lower().endswith(".vi.md"):
        return False
    stripped = text.strip()
    if not stripped:
        return False
    if _STATE_SNAPSHOT_HEADER_RE.search(stripped):
        return True
    return bool(fname == "general.md" and not _PROSE_HEADING_RE.search(stripped))


def is_valid_state_markdown_file(path: Path) -> bool:
    """Return True iff `path` is a valid state snapshot `.md` file (never reading `*.vi.md`)."""
    if (
        not path.is_file()
        or path.name.startswith(".")
        or path.name.lower().endswith(".vi.md")
    ):
        return False
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            head = handle.read(4096)
    except OSError:
        return False
    return is_valid_state_markdown_text(head, filename=path.name)


def validate_state_dir_markdown(state_dir: Path) -> list[str]:
    """Return diagnostics for non-envelope prose `.md` files dropped into `.devtool/state/`."""
    if not state_dir.is_dir():
        return []
    issues: list[str] = []
    for md_path in sorted(state_dir.glob("*.md")):
        if md_path.name.startswith("."):
            continue
        if md_path.name.lower().endswith(".vi.md"):
            issues.append(
                f"{md_path}: forbidden Vietnamese mirror inside .devtool/state/"
            )
            continue
        if not is_valid_state_markdown_file(md_path):
            issues.append(
                f"{md_path}: non-envelope prose markdown file in .devtool/state/ "
                "(missing # Active Epic / # Epic State / # Global Context / **Stage**: / **Status**: header)"
            )
    return issues


def _validate_state_filename(filename: str) -> str:
    """Validate a state filename as a safe single relative basename."""
    if not filename or filename in {".", ".."} or Path(filename).name != filename:
        raise ValueError(f"Invalid state filename: {filename!r}")
    return filename


def _sanitize_epic_slug(epic_slug: str) -> str:
    """Return a filesystem-safe epic slug without path separators."""
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", epic_slug.strip()).strip("-.")
    return cleaned or "general"


def epic_slug_variants(epic_slug: str) -> list[str]:
    """Return deduplicated sanitized hyphen/underscore variants of `epic_slug`."""
    safe = _sanitize_epic_slug(epic_slug)
    variants: list[str] = []
    for cand in (safe, safe.replace("_", "-"), safe.replace("-", "_")):
        if cand and cand not in variants:
            variants.append(cand)
    return variants


def _run_git(cwd: Path, *args: str) -> str | None:
    """Run a git command inside cwd and return stripped stdout on success."""
    if not any((p / ".git").exists() for p in (cwd, *cwd.parents)):
        return None
    try:
        res = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
        )
    except (OSError, ValueError):
        return None
    if res.returncode != 0:
        return None
    out = res.stdout.strip()
    return out or None


def _resolve_git_path(cwd: Path, flag: str) -> Path | None:
    """Resolve a path returned by `git rev-parse <flag>` relative to cwd."""
    raw = _run_git(cwd, "rev-parse", flag)
    if raw is None:
        return None
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = cwd / candidate
    return candidate.resolve()


def _existing_anchor(path: Path) -> Path | None:
    """Return path or its nearest existing directory ancestor."""
    current = path
    if current.is_file():
        current = current.parent
    while not current.exists():
        parent = current.parent
        if parent == current:
            return None
        current = parent
    return current if current.is_dir() else current.parent


def _is_slot_worktree(path: Path) -> bool:
    """Return True when path is an ephemeral worker-pool slot or replay worktree."""
    if path.name == "replay_worktree":
        return True
    return path.parent.name == ".worktrees" and bool(
        _SLOT_WORKTREE_RE.search(path.name)
    )


def _parse_worktree_branches(output: str) -> list[tuple[Path, str | None]]:
    """Parse `(worktree_path, branch_ref)` entries from `git worktree list --porcelain`."""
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


def resolve_shared_devtool_dirs(start_path: Path | None = None) -> list[Path]:
    """Return deduplicated `.devtool/` directories ordered primary repo first, worktree second."""
    target = Path(start_path) if start_path is not None else Path.cwd()
    if target.name == ".devtool":
        target = target.parent
    anchor = _existing_anchor(target)
    if anchor is None:
        return [(target.resolve() / ".devtool")]

    common_dir = _resolve_git_path(anchor, "--git-common-dir")
    worktree_root = _resolve_git_path(anchor, "--show-toplevel")
    primary_root = common_dir.parent if common_dir is not None else None
    if worktree_root is not None and worktree_root.name == "replay_worktree":
        return [(worktree_root / ".devtool").resolve()]

    is_pool_slot = (
        worktree_root is not None
        and primary_root is not None
        and worktree_root != primary_root
        and _is_slot_worktree(worktree_root)
    )
    candidate_roots = (primary_root,) if is_pool_slot else (primary_root, worktree_root)

    ordered: list[Path] = []
    seen: set[Path] = set()
    for root in candidate_roots:
        if root is None:
            continue
        devtool_dir = (root / ".devtool").resolve()
        if devtool_dir not in seen:
            seen.add(devtool_dir)
            ordered.append(devtool_dir)

    if not ordered:
        base = target.parent if target.is_file() else target
        ordered.append((base / ".devtool").resolve())
    return ordered


def _normalize_devtool_dir(path: Path) -> Path:
    """Normalize either a checkout root or a `.devtool` path into a resolved `.devtool` dir."""
    resolved = Path(path).resolve()
    return (
        resolved if resolved.name == ".devtool" else (resolved / ".devtool").resolve()
    )


def _discover_active_mirror_dirs(primary_root: Path, filename: str) -> list[Path]:
    """Find existing linked non-slot worktree `.devtool` dirs tracking this state file."""
    porcelain = _run_git(primary_root, "worktree", "list", "--porcelain")
    if not porcelain:
        return []

    epic_slug: str | None = None
    epic_names: set[str] = set()
    if filename.endswith(".heartbeat.json"):
        epic_slug = filename[: -len(".heartbeat.json")]
        epic_names = {
            epic_slug,
            epic_slug.replace("-", "_"),
            epic_slug.replace("_", "-"),
        }

    mirrors: list[Path] = []
    primary_resolved = primary_root.resolve()
    for wt_path, branch in _parse_worktree_branches(porcelain):
        wt_resolved = wt_path.resolve()
        if wt_resolved == primary_resolved or _is_slot_worktree(wt_resolved):
            continue
        wt_devtool = (wt_resolved / ".devtool").resolve()
        if not wt_devtool.is_dir():
            continue
        state_file = wt_devtool / "state" / filename
        has_variant_state = any(
            (wt_devtool / "state" / f"{name}.heartbeat.json").is_file()
            or is_valid_state_markdown_file(wt_devtool / "state" / f"{name}.md")
            for name in epic_names
        )
        branch_refs = {f"refs/heads/epic/{name}" for name in epic_names}
        is_matching_epic = epic_slug is not None and (
            branch in branch_refs or wt_resolved.name in epic_names
        )
        if state_file.is_file() or has_variant_state or is_matching_epic:
            mirrors.append(wt_devtool)
    return mirrors


def _collect_target_devtool_dirs(
    start_path: Path | None,
    filename: str,
    extra_devtool_dirs: Sequence[Path] | None = None,
) -> list[Path]:
    """Assemble deduplicated target `.devtool` dirs with primary root first."""
    ordered: list[Path] = []
    seen: set[Path] = set()

    def _add(devtool_dir: Path) -> None:
        resolved = devtool_dir.resolve()
        if resolved not in seen:
            seen.add(resolved)
            ordered.append(resolved)

    shared = resolve_shared_devtool_dirs(start_path)
    for d in shared:
        _add(d)
    for d in _discover_active_mirror_dirs(shared[0].parent, filename):
        _add(d)
    if extra_devtool_dirs:
        for extra in extra_devtool_dirs:
            _add(_normalize_devtool_dir(extra))
    return ordered


def resolve_epic_envelope_slug(
    start_path: Path | None,
    epic_slug: str,
    *,
    extra_devtool_dirs: Sequence[Path] | None = None,
) -> str:
    """Resolve the single canonical state envelope slug for `epic_slug` across mirrors.

    Converges onto an already-established `<variant>.heartbeat.json` or `<variant>.md`
    when exactly one `-`/`_` variant exists on disk; when both variants coexist from a
    legacy split, returns `_sanitize_epic_slug(epic_slug)` so the caller's transaction
    merges and removes the duplicate variant.
    """
    safe = _sanitize_epic_slug(epic_slug)
    variants = epic_slug_variants(epic_slug)
    if len(variants) <= 1:
        return safe

    target_dirs = _collect_target_devtool_dirs(
        start_path,
        f"{safe}.heartbeat.json",
        extra_devtool_dirs,
    )
    existing_variants: list[str] = []
    for variant in variants:
        if any(
            (d / "state" / f"{variant}.heartbeat.json").is_file()
            or is_valid_state_markdown_file(d / "state" / f"{variant}.md")
            for d in target_dirs
        ):
            existing_variants.append(variant)

    if len(existing_variants) == 1:
        return existing_variants[0]
    if len(existing_variants) > 1:
        return safe

    pdec_variants: list[str] = []
    for d in target_dirs:
        empty_pdec: dict[str, Any] = {}
        pdec = read_json_safe(d / "state" / "pending_decision.json", empty_pdec)
        decisions = pdec.get("decisions") if isinstance(pdec, dict) else None
        if isinstance(decisions, dict):
            for variant in variants:
                if variant in decisions and variant not in pdec_variants:
                    pdec_variants.append(variant)
    if len(pdec_variants) == 1:
        return pdec_variants[0]
    return safe


_GIT_COMMON_DIRS: dict[Path, Path] = {}


def _git_common_dir_once(path: Path) -> Path | None:
    """Return path's git common dir, spawning git only the first time it is found.

    Only the harness guard uses this: it runs on every state write of a test run, and
    each spawn it repeated sat inside the quality_active.json heartbeat windows.
    """
    known = _GIT_COMMON_DIRS.get(path)
    if known is None:
        known = _resolve_git_path(path, "--git-common-dir")
        if known is not None:
            _GIT_COMMON_DIRS[path] = known
    return known


def is_kit_telemetry_suppressed(
    devtool_dir: Path, env: Mapping[str, str] | None = None
) -> bool:
    """Return True when a test harness is active and devtool_dir belongs to this kit's checkout family."""
    active = os.environ if env is None else env
    if not (active.get("PYTEST_CURRENT_TEST") or active.get("VERIFY_SH_ACTIVE") == "1"):
        return False
    if devtool_dir.resolve() == (KIT_ROOT / ".devtool").resolve():
        return True
    anchor = _existing_anchor(devtool_dir)
    target_common = _git_common_dir_once(anchor) if anchor is not None else None
    if target_common is None:
        return False
    return target_common == _git_common_dir_once(KIT_ROOT)


def _prune_finished_quality_runs(
    next_state: dict[str, Any], prior_runs: object, now: datetime
) -> None:
    """Drop finished runs past the retention window that this transaction did not write."""
    runs = next_state.get("runs")
    if not isinstance(runs, dict) or not isinstance(prior_runs, dict):
        return
    cutoff = now - timedelta(days=QUALITY_RUN_RETENTION_DAYS)
    for run_id, entry in list(runs.items()):
        if not isinstance(entry, dict) or prior_runs.get(run_id) != entry:
            continue
        status = entry.get("status")
        finished = _parse_iso_datetime(
            entry.get("finished_at") or entry.get("updated_at")
        )
        if (
            isinstance(status, str)
            and status in TERMINAL_QUALITY_STATUSES
            and finished is not None
            and finished < cutoff
        ):
            del runs[run_id]


def read_json_safe(path: Path, default: T) -> T:
    """Read JSON from path, returning a deep copy of default on missing, empty, or corrupt data."""
    try:
        if not path.is_file():
            return copy.deepcopy(default)
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return copy.deepcopy(default)
        parsed = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return copy.deepcopy(default)

    if isinstance(default, dict) and not isinstance(parsed, dict):
        return copy.deepcopy(default)
    if isinstance(default, list) and not isinstance(parsed, list):
        return copy.deepcopy(default)
    return cast(T, parsed)


def atomic_write_json(path: Path, payload: Mapping[str, Any]) -> Path:
    """Atomically write JSON payload via sibling temporary file, fsync, and `os.replace()`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(dict(payload), indent=2, ensure_ascii=False) + "\n"
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
    return path


def _read_highest_snapshot(
    devtool_dirs: Sequence[Path],
    filename: str,
    default: Mapping[str, Any],
) -> tuple[dict[str, Any], int]:
    """Select the highest-generation valid snapshot across mirrors merged with default."""
    best_snapshot: dict[str, Any] = {}
    best_gen = -1
    for devtool_dir in devtool_dirs:
        empty_snap: dict[str, Any] = {}
        candidate = read_json_safe(devtool_dir / "state" / filename, empty_snap)
        if not candidate:
            continue
        gen = _safe_int(candidate.get("generation"), 0)
        if gen > best_gen:
            best_gen = gen
            best_snapshot = candidate

    merged = copy.deepcopy(dict(default))
    if best_snapshot:
        for key, value in best_snapshot.items():
            merged[key] = copy.deepcopy(value)
    return merged, max(best_gen, 0)


def _is_preservable_mirror_slot(slot_val: object) -> bool:
    """Return True when a slot entry from a sibling mirror represents live/review state."""
    if not isinstance(slot_val, Mapping):
        return False
    if (
        slot_val.get("pass1_tree_sha")
        or int(slot_val.get("review_passes_used") or 0) > 0
    ):
        slot_path = slot_val.get("path")
        return not slot_path or Path(str(slot_path)).is_dir()
    status = str(slot_val.get("status") or "").strip().lower()
    if status in {"working", "review", "initializing"}:
        slot_path = slot_val.get("path")
        return not slot_path or Path(str(slot_path)).is_dir()
    return False


def _read_merged_heartbeat_snapshot(
    devtool_dirs: Sequence[Path],
    canonical_slug: str,
    variants: Sequence[str],
    default: Mapping[str, Any],
) -> tuple[dict[str, Any], int]:
    """Read and merge `.heartbeat.json` across mirrors and `-`/`_` variants with max generation."""
    candidates: list[tuple[int, int, str, dict[str, Any]]] = []
    ordered_variants = [canonical_slug, *(v for v in variants if v != canonical_slug)]
    for v_rank, variant in enumerate(ordered_variants):
        fname = f"{variant}.heartbeat.json"
        for devtool_dir in devtool_dirs:
            empty_snap: dict[str, Any] = {}
            snap = read_json_safe(devtool_dir / "state" / fname, empty_snap)
            if not snap:
                continue
            gen = _safe_int(snap.get("generation"), 0)
            candidates.append((gen, -v_rank, variant, snap))

    if not candidates:
        return copy.deepcopy(dict(default)), 0

    candidates.sort(key=lambda item: (item[0], item[1]))
    best_gen, _, best_variant, best_snapshot = candidates[-1]

    merged = copy.deepcopy(dict(default))
    for key, value in best_snapshot.items():
        merged[key] = copy.deepcopy(value)

    best_slots_raw = best_snapshot.get("slots")
    merged_slots: dict[str, Any] = (
        copy.deepcopy(dict(best_slots_raw))
        if isinstance(best_slots_raw, Mapping)
        else {}
    )
    for cand_gen, _, cand_variant, cand_snap in candidates[:-1]:
        cand_slots = cand_snap.get("slots")
        if isinstance(cand_slots, Mapping) and cand_slots:
            is_variant_split = cand_variant != best_variant
            for s_key, s_val in cand_slots.items():
                key_str = str(s_key)
                if key_str in merged_slots:
                    continue
                if (
                    is_variant_split
                    or not best_slots_raw
                    or cand_gen >= best_gen
                    or _is_preservable_mirror_slot(s_val)
                ):
                    merged_slots[key_str] = copy.deepcopy(s_val)
        if cand_variant != best_variant:
            for meta_key in (
                "stage",
                "sub_step",
                "sub_step_detail",
                "review_state",
                "checkpoint",
                "active_wave",
                "pic",
                "tally",
            ):
                if not merged.get(meta_key) and cand_snap.get(meta_key):
                    merged[meta_key] = copy.deepcopy(cand_snap[meta_key])
    merged["slots"] = merged_slots
    return merged, max(best_gen, 0)


def _cleanup_stale_heartbeat_variants(
    devtool_dirs: Sequence[Path],
    canonical_slug: str,
    variants: Sequence[str],
) -> None:
    """Remove reconciled non-canonical `<variant>.heartbeat.json` files under `_state_lock`."""
    for variant in variants:
        if variant == canonical_slug:
            continue
        fname = f"{variant}.heartbeat.json"
        for devtool_dir in devtool_dirs:
            stale = devtool_dir / "state" / fname
            if stale.is_file():
                with contextlib.suppress(OSError):
                    stale.unlink()


def _write_versioned_mirror(path: Path, payload: Mapping[str, Any]) -> None:
    """Write payload atomically after verifying target does not already hold a newer generation."""
    empty_existing: dict[str, Any] = {}
    existing = read_json_safe(path, empty_existing)
    existing_gen = _safe_int(existing.get("generation"), 0) if existing else 0
    incoming_gen = _safe_int(payload.get("generation"), 0)
    if existing and incoming_gen < existing_gen:
        raise ValueError(
            f"Refusing stale state write generation {incoming_gen} < {existing_gen} at {path}"
        )
    atomic_write_json(path, payload)


def run_state_transaction(
    start_path: Path | None,
    filename: str,
    mutator: Callable[[dict[str, Any]], Mapping[str, Any] | None],
    default: Mapping[str, Any] | None = None,
    *,
    extra_devtool_dirs: Sequence[Path] | None = None,
    on_commit: Callable[[Sequence[Path], dict[str, Any]], None] | None = None,
    snapshot_reader: Callable[
        [Sequence[Path], str, Mapping[str, Any]], tuple[dict[str, Any], int]
    ]
    | None = None,
) -> dict[str, Any]:
    """Execute a locked read-modify-write state transaction with monotonic generation mirrors."""
    safe_filename = _validate_state_filename(filename)
    base_default = dict(default) if default is not None else {}
    target_dirs = [
        d
        for d in _collect_target_devtool_dirs(
            start_path, safe_filename, extra_devtool_dirs
        )
        if not is_kit_telemetry_suppressed(d)
    ]
    if not target_dirs:
        dropped = copy.deepcopy(base_default)
        dropped["generation"] = 0
        mutated = mutator(dropped)
        return copy.deepcopy(dropped if mutated is None else dict(mutated))

    reader = snapshot_reader or _read_highest_snapshot
    with _state_lock(target_dirs[0]):
        working, current_gen = reader(target_dirs, safe_filename, base_default)
        working["generation"] = current_gen
        prior_runs = copy.deepcopy(working.get("runs"))
        mutated = mutator(working)
        next_state = (
            copy.deepcopy(working) if mutated is None else copy.deepcopy(dict(mutated))
        )
        if safe_filename == "quality_active.json":
            _prune_finished_quality_runs(
                next_state, prior_runs, datetime.now(timezone.utc)
            )

        if "generation" in next_state:
            requested_gen = _safe_int(next_state.get("generation"), current_gen)
            if requested_gen < current_gen:
                raise ValueError(
                    f"Stale state generation {requested_gen} < {current_gen} for {safe_filename}"
                )

        next_gen = current_gen + 1
        schema_ver = _safe_int(next_state.get("schema_version"), SCHEMA_VERSION)
        next_state["schema_version"] = schema_ver if schema_ver > 0 else SCHEMA_VERSION
        next_state["generation"] = next_gen

        for devtool_dir in target_dirs:
            _write_versioned_mirror(devtool_dir / "state" / safe_filename, next_state)

        if on_commit is not None:
            on_commit(target_dirs, next_state)

        return copy.deepcopy(next_state)


def _review_transition_key(review_state: object) -> tuple[str, int, str]:
    """Return `(kind, round, phase)` for detecting review_state transitions."""
    if not isinstance(review_state, Mapping):
        return ("", 0, "")
    return (
        str(review_state.get("kind") or ""),
        _safe_int(review_state.get("round"), 0),
        str(review_state.get("phase") or ""),
    )


def _trailing_event_message(state: Mapping[str, Any]) -> str:
    """Return the stripped trailing event message from `state['events']`, or empty."""
    raw_events = state.get("events")
    if not isinstance(raw_events, list) or not raw_events:
        return ""
    tail = raw_events[-1]
    if not isinstance(tail, Mapping):
        return ""
    return str(tail.get("message") or "").strip()


def _build_event_stream_record(
    ts: str,
    state: Mapping[str, Any],
    message: str,
) -> dict[str, Any]:
    """Build a compact JSONL event record from committed heartbeat state."""
    review_val = state.get("review_state")
    return {
        "ts": ts,
        "stage": str(state.get("stage") or ""),
        "sub_step": str(state.get("sub_step") or ""),
        "sub_step_detail": str(state.get("sub_step_detail") or ""),
        "message": message,
        "review_state": copy.deepcopy(dict(review_val))
        if isinstance(review_val, Mapping)
        else None,
    }


def _append_epic_event_stream(
    target_dirs: Sequence[Path],
    safe_slug: str,
    event_record: Mapping[str, Any],
) -> None:
    """Append one compact JSONL event record to `.devtool/logs/events_<safe_slug>.jsonl` across mirrors."""
    line = (
        json.dumps(dict(event_record), ensure_ascii=False, separators=(",", ":")) + "\n"
    )
    for devtool_dir in target_dirs:
        log_path = devtool_dir / "logs" / f"events_{safe_slug}.jsonl"
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open("a", encoding="utf-8") as handle:
                handle.write(line)
                handle.flush()
                os.fsync(handle.fileno())
        except OSError:
            continue


def append_dispatch_record(
    root: Path, epic: str | None, record: Mapping[str, Any]
) -> None:
    """Append one compact JSONL dispatch record to the primary `.devtool/logs/dispatch_<safe_slug>.jsonl`.

    Best-effort telemetry: returns without writing when `epic` is empty or the kit's own
    checkout is under a test harness, and never raises.
    """
    if not epic:
        return
    try:
        devtool_dir = resolve_shared_devtool_dirs(root)[0]
        if is_kit_telemetry_suppressed(devtool_dir):
            return
        line = (
            json.dumps(
                dict(record), ensure_ascii=False, separators=(",", ":"), default=str
            )
            + "\n"
        )
        log_path = devtool_dir / "logs" / f"dispatch_{_sanitize_epic_slug(epic)}.jsonl"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(line)
    except (OSError, ValueError):
        return


def _default_heartbeat_payload(epic_slug: str) -> dict[str, Any]:
    """Return initial heartbeat envelope structure for `epic_slug`."""
    return {
        "schema_version": SCHEMA_VERSION,
        "generation": 0,
        "epic_slug": epic_slug,
        "stage": "",
        "sub_step": "",
        "sub_step_detail": "",
        "review_state": None,
        "active_wave": None,
        "active_tasks": [],
        "slots": {},
        "last_event": "",
        "events": [],
        "updated_at": _utc_now_iso(),
    }


def update_epic_heartbeat(
    start_path: Path | None,
    epic_slug: str,
    *,
    stage: str | None = None,
    sub_step: str | None = None,
    sub_step_detail: str | None = None,
    review_state: Mapping[str, Any] | None = None,
    active_wave: int | None = None,
    active_tasks: Sequence[str] | None = None,
    active_task: str | None = None,
    slots: Mapping[str, Any] | None = None,
    slot_updates: Mapping[str, Any] | None = None,
    remove_slots: Sequence[str] | None = None,
    replace_slots: bool = False,
    last_event: str | None = None,
    updated_at: str | None = None,
    pic: str | None = None,
    tally: Mapping[str, int] | None = None,
    quota_snapshot: Mapping[str, Any] | None = None,
    max_events: int = 20,
    extra_devtool_dirs: Sequence[Path] | None = None,
) -> dict[str, Any]:
    """Transactionally update `<epic_slug>.heartbeat.json` across shared devtool mirrors."""
    variants = epic_slug_variants(epic_slug)
    safe_slug = resolve_epic_envelope_slug(
        start_path, epic_slug, extra_devtool_dirs=extra_devtool_dirs
    )
    resolved_epic_slug = (
        epic_slug if _sanitize_epic_slug(epic_slug) == safe_slug else safe_slug
    )
    filename = f"{safe_slug}.heartbeat.json"
    default_payload = _default_heartbeat_payload(resolved_epic_slug)
    pending_stream_record: list[dict[str, Any]] = []

    def _mutate(state: dict[str, Any]) -> None:
        pending_stream_record.clear()
        prev_stage = str(state.get("stage") or "")
        prev_sub_step = str(state.get("sub_step") or "")
        prev_review_key = _review_transition_key(state.get("review_state"))
        prev_msg = _trailing_event_message(state)

        state["epic_slug"] = resolved_epic_slug
        if stage is not None:
            state["stage"] = stage
        if sub_step is not None:
            state["sub_step"] = sub_step
        if sub_step_detail is not None:
            state["sub_step_detail"] = sub_step_detail
        if review_state is not None:
            existing_rev = state.get("review_state")
            new_rev = copy.deepcopy(dict(review_state))
            if isinstance(existing_rev, dict):
                same_kind = existing_rev.get("kind") == new_rev.get("kind")
                same_round = existing_rev.get("round") == new_rev.get("round")
                if same_kind and same_round and new_rev.get("phase") != "reviewing":
                    merged_rev = dict(existing_rev)
                    merged_rev.update(new_rev)
                    state["review_state"] = merged_rev
                else:
                    state["review_state"] = new_rev
            else:
                state["review_state"] = new_rev
        if active_wave is not None:
            state["active_wave"] = active_wave
        if active_tasks is not None or active_task is not None:
            combined_tasks: list[str] = []
            if active_tasks is not None:
                combined_tasks.extend(str(t) for t in active_tasks if str(t))
            if active_task is not None and str(active_task):
                combined_tasks.append(str(active_task))
            state["active_tasks"] = list(dict.fromkeys(combined_tasks))
        if pic is not None:
            state["pic"] = pic
        if tally is not None:
            state["tally"] = dict(tally)
        if quota_snapshot:
            state["quota_snapshot"] = copy.deepcopy(dict(quota_snapshot))
        if last_event is not None:
            state["last_event"] = last_event
        now_ts = updated_at or _utc_now_iso()
        state["updated_at"] = now_ts

        raw_events = state.get("events")
        events_list: list[dict[str, str]] = (
            [dict(e) for e in raw_events if isinstance(e, dict)]
            if isinstance(raw_events, list)
            else []
        )
        curr_stage = str(state.get("stage") or "")
        curr_sub_step = str(state.get("sub_step") or "")
        msg_str = str(last_event).strip() if last_event is not None else ""
        if msg_str:
            if events_list and events_list[-1].get("message") == msg_str:
                events_list[-1]["ts"] = now_ts
                if curr_stage:
                    events_list[-1]["stage"] = curr_stage
                if curr_sub_step:
                    events_list[-1]["sub_step"] = curr_sub_step
            else:
                events_list.append(
                    {
                        "ts": now_ts,
                        "stage": curr_stage,
                        "sub_step": curr_sub_step,
                        "message": msg_str,
                    }
                )
        cap = max(1, int(max_events))
        state["events"] = events_list[-cap:]

        curr_review_key = _review_transition_key(state.get("review_state"))
        has_new_message = bool(msg_str) and msg_str != prev_msg
        has_state_transition = (
            curr_stage != prev_stage
            or curr_sub_step != prev_sub_step
            or curr_review_key != prev_review_key
        )
        if has_new_message or has_state_transition:
            review_label = (
                f"{curr_review_key[0]}:{curr_review_key[2]}".strip(":")
                if curr_review_key != prev_review_key
                else ""
            )
            event_msg = (
                msg_str
                or str(state.get("sub_step_detail") or "").strip()
                or curr_sub_step
                or curr_stage
                or review_label
            )
            if event_msg:
                pending_stream_record.append(
                    _build_event_stream_record(now_ts, state, event_msg)
                )

        current_slots = state.get("slots")
        merged_slots = (
            dict(current_slots)
            if isinstance(current_slots, dict) and not replace_slots
            else {}
        )
        for patch in (slots, slot_updates):
            if patch is None:
                continue
            for slot_key, slot_val in patch.items():
                key_str = str(slot_key)
                if slot_val is None:
                    merged_slots.pop(key_str, None)
                else:
                    merged_slots[key_str] = copy.deepcopy(slot_val)
        if remove_slots:
            for slot_key in remove_slots:
                merged_slots.pop(str(slot_key), None)
        state["slots"] = merged_slots

    def _commit_stream(
        target_dirs: Sequence[Path], _committed_state: dict[str, Any]
    ) -> None:
        _cleanup_stale_heartbeat_variants(target_dirs, safe_slug, variants)
        if pending_stream_record:
            _append_epic_event_stream(target_dirs, safe_slug, pending_stream_record[0])

    return run_state_transaction(
        start_path,
        filename,
        _mutate,
        default=default_payload,
        extra_devtool_dirs=extra_devtool_dirs,
        on_commit=_commit_stream,
        snapshot_reader=lambda dirs, _fname, dflt: _read_merged_heartbeat_snapshot(
            dirs, safe_slug, variants, dflt
        ),
    )


def read_epic_heartbeat(start_path: Path | None, epic_slug: str) -> dict[str, Any]:
    """Read the highest-generation `<safe_slug>.heartbeat.json` across mirrors, or empty dict."""
    variants = epic_slug_variants(epic_slug)
    safe_slug = resolve_epic_envelope_slug(start_path, epic_slug)
    filename = f"{safe_slug}.heartbeat.json"
    target_dirs = _collect_target_devtool_dirs(start_path, filename)
    snapshot, gen = _read_merged_heartbeat_snapshot(
        target_dirs, safe_slug, variants, {}
    )
    return snapshot if gen > 0 or snapshot else {}


def _normalize_checkpoint_block(
    checkpoint: Mapping[str, Any],
    *,
    fallback_wave: object = None,
) -> dict[str, Any]:
    """Normalize a checkpoint mapping into the canonical heartbeat checkpoint schema."""
    at_raw = checkpoint.get("at")
    at_val = (
        str(at_raw).strip()
        if isinstance(at_raw, str) and at_raw.strip()
        else _utc_now_iso()
    )
    wave_raw = checkpoint.get("wave", fallback_wave)
    if wave_raw is None:
        wave_val: int | None = None
    elif isinstance(wave_raw, int) and not isinstance(wave_raw, bool):
        wave_val = wave_raw
    else:
        wave_val = _safe_int(wave_raw, 0)

    tasks_done_raw = checkpoint.get("tasks_done")
    tasks_done = (
        [str(item) for item in tasks_done_raw if str(item)]
        if isinstance(tasks_done_raw, (list, tuple))
        else []
    )
    tasks_in_flight_raw = checkpoint.get("tasks_in_flight")
    tasks_in_flight = (
        [str(item) for item in tasks_in_flight_raw if str(item)]
        if isinstance(tasks_in_flight_raw, (list, tuple))
        else []
    )
    block: dict[str, Any] = {
        "event": str(checkpoint.get("event") or ""),
        "at": at_val,
        "persona": str(checkpoint.get("persona") or "orchestrator"),
        "head_sha": str(checkpoint.get("head_sha") or ""),
        "wave": wave_val,
        "tasks_done": tasks_done,
        "tasks_in_flight": tasks_in_flight,
        "next_step": str(checkpoint.get("next_step") or ""),
        "turns_since_checkpoint": _safe_int(
            checkpoint.get("turns_since_checkpoint"), 0
        ),
        "low_quota": bool(checkpoint.get("low_quota", False)),
    }
    warning_raw = checkpoint.get("warning")
    if isinstance(warning_raw, str) and warning_raw.strip():
        block["warning"] = warning_raw.strip()
    elif warning_raw is not None and warning_raw != "":
        block["warning"] = warning_raw
    for opt_key in ("brief_role", "model", "effort"):
        opt_raw = checkpoint.get(opt_key)
        if isinstance(opt_raw, str):
            if opt_raw.strip():
                block[opt_key] = opt_raw.strip()
        elif opt_raw is not None and opt_raw != "":
            block[opt_key] = str(opt_raw)
    quota_snap_raw = checkpoint.get("quota_snapshot")
    if isinstance(quota_snap_raw, Mapping) and quota_snap_raw:
        block["quota_snapshot"] = copy.deepcopy(dict(quota_snap_raw))
    return block


def update_epic_checkpoint(
    primary_root: Path,
    epic_slug: str,
    checkpoint: Mapping[str, Any],
    *,
    extra_devtool_dirs: Sequence[Path] | None = None,
) -> dict[str, Any]:
    """Transactionally store `checkpoint` on every heartbeat mirror and append one checkpoint event."""
    variants = epic_slug_variants(epic_slug)
    safe_slug = resolve_epic_envelope_slug(
        primary_root, epic_slug, extra_devtool_dirs=extra_devtool_dirs
    )
    resolved_epic_slug = (
        epic_slug if _sanitize_epic_slug(epic_slug) == safe_slug else safe_slug
    )
    filename = f"{safe_slug}.heartbeat.json"
    default_payload = _default_heartbeat_payload(resolved_epic_slug)
    pending_record: list[dict[str, Any]] = []

    def _mutate(state: dict[str, Any]) -> None:
        pending_record.clear()
        state["epic_slug"] = resolved_epic_slug
        block = _normalize_checkpoint_block(
            checkpoint, fallback_wave=state.get("active_wave")
        )
        state["checkpoint"] = copy.deepcopy(block)
        if "quota_snapshot" in block:
            state["quota_snapshot"] = copy.deepcopy(block["quota_snapshot"])
        state["updated_at"] = _utc_now_iso()
        next_step = str(block.get("next_step") or "")
        event_name = str(block.get("event") or "")
        summary = f"checkpoint:{event_name}" + (f" -> {next_step}" if next_step else "")
        event_record: dict[str, Any] = {
            "category": "checkpoint",
            "ts": block["at"],
            "event": event_name,
            "persona": block["persona"],
            "head_sha": block["head_sha"],
            "wave": block["wave"],
            "next_step": next_step,
            "low_quota": block["low_quota"],
            "stage": str(state.get("stage") or ""),
            "sub_step": str(state.get("sub_step") or ""),
            "sub_step_detail": str(state.get("sub_step_detail") or ""),
            "message": summary,
            "checkpoint": copy.deepcopy(block),
        }
        for opt_key in ("brief_role", "model", "effort"):
            if opt_key in block:
                event_record[opt_key] = block[opt_key]
        pending_record.append(event_record)

    def _commit_stream(
        target_dirs: Sequence[Path], _committed_state: dict[str, Any]
    ) -> None:
        _cleanup_stale_heartbeat_variants(target_dirs, safe_slug, variants)
        if pending_record:
            _append_epic_event_stream(target_dirs, safe_slug, pending_record[0])

    committed = run_state_transaction(
        primary_root,
        filename,
        _mutate,
        default=default_payload,
        extra_devtool_dirs=extra_devtool_dirs,
        on_commit=_commit_stream,
        snapshot_reader=lambda dirs, _fname, dflt: _read_merged_heartbeat_snapshot(
            dirs, safe_slug, variants, dflt
        ),
    )
    stored = committed.get("checkpoint")
    return copy.deepcopy(stored) if isinstance(stored, dict) else {}


def _sync_pending_decision_summary(state: dict[str, Any]) -> None:
    """Recompute top-level compatibility fields from active entries in `decisions`."""
    decisions = state.get("decisions")
    if not isinstance(decisions, dict):
        decisions = {}
        state["decisions"] = decisions

    active_entries: list[tuple[str, dict[str, Any]]] = [
        (epic_key, entry)
        for epic_key, entry in decisions.items()
        if isinstance(entry, dict) and entry.get("active", True)
    ]
    if not active_entries:
        state["active"] = False
        state["epic"] = None
        state["decision_id"] = None
        return

    active_entries.sort(key=lambda item: (str(item[1].get("created_at", "")), item[0]))
    latest_epic, latest_entry = active_entries[-1]
    state["active"] = True
    state["epic"] = latest_entry.get("epic", latest_epic)
    state["decision_id"] = latest_entry.get("decision_id")


def record_pending_decision(
    start_path: Path | None,
    epic_slug: str,
    reason: str,
    *,
    kind: str = "approval",
    decision_id: str | None = None,
    stage: str = "",
    worktree: str | Path | None = None,
    extra_devtool_dirs: Sequence[Path] | None = None,
) -> dict[str, Any]:
    """Record an epic-namespaced pending human decision in `pending_decision.json`."""
    now_iso = _utc_now_iso()
    dec_id = decision_id or (
        f"dec-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:4]}"
    )
    wt_value = (
        str(Path(worktree).resolve())
        if worktree is not None
        else str(resolve_shared_devtool_dirs(start_path)[-1].parent)
    )
    default_payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generation": 0,
        "active": False,
        "epic": None,
        "decision_id": None,
        "decisions": {},
    }

    def _mutate(state: dict[str, Any]) -> None:
        decisions = state.get("decisions")
        if not isinstance(decisions, dict):
            decisions = {}
            state["decisions"] = decisions
        decisions[epic_slug] = {
            "decision_id": dec_id,
            "active": True,
            "epic": epic_slug,
            "kind": kind,
            "reason": reason,
            "stage": stage,
            "worktree": wt_value,
            "created_at": now_iso,
        }
        _sync_pending_decision_summary(state)

    return run_state_transaction(
        start_path,
        "pending_decision.json",
        _mutate,
        default=default_payload,
        extra_devtool_dirs=extra_devtool_dirs,
    )


def clear_pending_decision(
    start_path: Path | None,
    epic_slug: str,
    decision_id: str | None = None,
    *,
    extra_devtool_dirs: Sequence[Path] | None = None,
) -> dict[str, Any]:
    """Clear only the matching epic (and optional decision_id) from `pending_decision.json`."""
    default_payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generation": 0,
        "active": False,
        "epic": None,
        "decision_id": None,
        "decisions": {},
    }
    target_dirs = _collect_target_devtool_dirs(
        start_path, "pending_decision.json", extra_devtool_dirs
    )
    if not any((d / "state" / "pending_decision.json").is_file() for d in target_dirs):
        return copy.deepcopy(default_payload)

    def _mutate(state: dict[str, Any]) -> None:
        decisions = state.get("decisions")
        if not isinstance(decisions, dict):
            decisions = {}
            state["decisions"] = decisions
        matched_any = False
        for key_cand in dict.fromkeys([epic_slug, *epic_slug_variants(epic_slug)]):
            entry = decisions.get(key_cand)
            if isinstance(entry, dict):
                matched_any = True
                if decision_id is None or entry.get("decision_id") == decision_id:
                    decisions.pop(key_cand, None)
        if (
            not matched_any
            and not decisions
            and state.get("epic")
            in {
                epic_slug,
                *epic_slug_variants(epic_slug),
            }
        ):
            if decision_id is None or state.get("decision_id") == decision_id:
                state["active"] = False
                state["epic"] = None
                state["decision_id"] = None
        _sync_pending_decision_summary(state)

    return run_state_transaction(
        start_path,
        "pending_decision.json",
        _mutate,
        default=default_payload,
        extra_devtool_dirs=extra_devtool_dirs,
    )


EPIC_EXECUTION_STATES = frozenset({"doing", "pending", "cancelled"})


def _normalize_execution_slug(slug: str) -> str:
    return re.sub(r"[-_]+", "_", str(slug or "").strip().lower()).strip("_")


def read_epic_execution_states(
    start_path: Path | None,
    *,
    extra_devtool_dirs: Sequence[Path] | None = None,
) -> dict[str, dict[str, str]]:
    """Read the highest-generation `epic_execution_state.json` states mapping."""
    target_dirs = _collect_target_devtool_dirs(
        start_path, "epic_execution_state.json", extra_devtool_dirs
    )
    if not any(
        (d / "state" / "epic_execution_state.json").is_file() for d in target_dirs
    ):
        return {}
    snapshot, _ = _read_highest_snapshot(
        target_dirs,
        "epic_execution_state.json",
        {"schema_version": SCHEMA_VERSION, "generation": 0, "states": {}},
    )
    raw_states = snapshot.get("states")
    if not isinstance(raw_states, dict):
        return {}
    result: dict[str, dict[str, str]] = {}
    for slug_key, entry in raw_states.items():
        if not isinstance(entry, dict):
            continue
        st_val = str(entry.get("state") or "").strip().lower()
        if st_val not in ("pending", "cancelled"):
            continue
        result[str(slug_key)] = {
            "state": st_val,
            "reason": str(entry.get("reason") or "").strip(),
            "updated_at": str(entry.get("updated_at") or "").strip(),
        }
    return result


def set_epic_execution_state(
    start_path: Path | None,
    epic_slug: str,
    state: str,
    *,
    reason: str = "",
    extra_devtool_dirs: Sequence[Path] | None = None,
) -> dict[str, Any]:
    """Persist an epic's UI execution tab state (`doing`, `pending`, or `cancelled`)."""
    norm_state = str(state or "").strip().lower()
    if norm_state not in EPIC_EXECUTION_STATES:
        raise ValueError(
            f"Invalid execution state '{state}'. Expected one of: doing, pending, cancelled"
        )
    clean_slug = str(epic_slug or "").strip()
    if not clean_slug:
        raise ValueError("epic_slug must be non-empty")
    clean_reason = str(reason or "").strip()
    if norm_state in ("pending", "cancelled") and not clean_reason:
        raise ValueError(f"Reason is required when moving an epic to '{norm_state}'")

    default_payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generation": 0,
        "states": {},
    }
    norm_target = _normalize_execution_slug(clean_slug)
    now_iso = _utc_now_iso()

    def _mutate(payload: dict[str, Any]) -> None:
        states = payload.get("states")
        if not isinstance(states, dict):
            states = {}
            payload["states"] = states
        # Remove any existing slug variant first to avoid duplicate _ / - entries
        for existing_key in list(states.keys()):
            if _normalize_execution_slug(existing_key) == norm_target:
                states.pop(existing_key, None)
        if norm_state in ("pending", "cancelled"):
            states[clean_slug] = {
                "state": norm_state,
                "reason": clean_reason,
                "updated_at": now_iso,
            }
        # The dashboard parks a quiet spec-only entry by itself; a resume must outlast that.
        resumed = payload.get("resumed")
        if not isinstance(resumed, dict):
            resumed = {}
        resumed = {
            key: value
            for key, value in resumed.items()
            if _normalize_execution_slug(key) != norm_target
        }
        if norm_state == "doing":
            resumed[clean_slug] = now_iso
        payload["resumed"] = resumed

    updated = run_state_transaction(
        start_path,
        "epic_execution_state.json",
        _mutate,
        default=default_payload,
        extra_devtool_dirs=extra_devtool_dirs,
    )

    if norm_state in ("pending", "cancelled"):
        for slug_variant in {
            clean_slug,
            clean_slug.replace("_", "-"),
            clean_slug.replace("-", "_"),
        }:
            clear_pending_decision(
                start_path,
                slug_variant,
                extra_devtool_dirs=extra_devtool_dirs,
            )

    return updated


def _sync_quality_summary(state: dict[str, Any], preferred_run_id: str) -> None:
    """Keep top-level `quality_active.json` summary synced with active or latest run."""
    runs = state.get("runs")
    if not isinstance(runs, dict) or not runs:
        return
    running_entries = [
        entry
        for entry in runs.values()
        if isinstance(entry, dict) and entry.get("status") == "running"
    ]
    if running_entries:
        preferred = runs.get(preferred_run_id)
        chosen = (
            preferred
            if isinstance(preferred, dict) and preferred.get("status") == "running"
            else max(running_entries, key=lambda e: str(e.get("updated_at", "")))
        )
    else:
        preferred = runs.get(preferred_run_id)
        chosen = (
            preferred
            if isinstance(preferred, dict)
            else max(
                (e for e in runs.values() if isinstance(e, dict)),
                key=lambda e: str(e.get("updated_at", "")),
            )
        )
    state["run_id"] = chosen.get("run_id")
    state["profile"] = chosen.get("profile", "")
    state["status"] = chosen.get("status", "")
    if chosen.get("epic_slug"):
        state["epic_slug"] = chosen.get("epic_slug")
    state["updated_at"] = chosen.get("updated_at", _utc_now_iso())


def update_quality_run(
    start_path: Path | None,
    run_id: str,
    *,
    epic_slug: str | None = None,
    profile: str | None = None,
    status: str = "running",
    provider: str | None = None,
    capability: str | None = None,
    step_index: int | None = None,
    step_total: int | None = None,
    pid: int | None = None,
    host: str | None = None,
    ttl_sec: float | None = None,
    started_at: str | None = None,
    updated_at: str | None = None,
    finished_at: str | None = None,
    elapsed_sec: float | None = None,
    extra_devtool_dirs: Sequence[Path] | None = None,
) -> dict[str, Any]:
    """Transactionally create or update `runs[run_id]` in `quality_active.json`."""
    now_iso = updated_at or _utc_now_iso()
    default_payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generation": 0,
        "run_id": run_id,
        "profile": profile or "",
        "status": status,
        "runs": {},
    }

    def _mutate(state: dict[str, Any]) -> None:
        runs = state.get("runs")
        if not isinstance(runs, dict):
            runs = {}
            state["runs"] = runs
        existing = runs.get(run_id)
        entry: dict[str, Any] = (
            copy.deepcopy(existing) if isinstance(existing, dict) else {}
        )

        entry["run_id"] = run_id
        if epic_slug is not None:
            entry["epic_slug"] = epic_slug
        else:
            entry.setdefault("epic_slug", "")
        if profile is not None:
            entry["profile"] = profile
        else:
            entry.setdefault("profile", "")
        entry["status"] = status
        if provider is not None:
            entry["provider"] = provider
        else:
            entry.setdefault("provider", "")
        if capability is not None:
            entry["capability"] = capability
        else:
            entry.setdefault("capability", "")
        if step_index is not None:
            entry["step_index"] = step_index
        else:
            entry.setdefault("step_index", 0)
        if step_total is not None:
            entry["step_total"] = step_total
        else:
            entry.setdefault("step_total", 0)
        entry["pid"] = pid if pid is not None else entry.get("pid", os.getpid())
        entry["host"] = (
            host if host is not None else entry.get("host", socket.gethostname())
        )
        entry["ttl_sec"] = (
            ttl_sec
            if ttl_sec is not None
            else entry.get("ttl_sec", DEFAULT_QUALITY_TTL_SEC)
        )
        entry["started_at"] = started_at or entry.get("started_at") or now_iso
        entry["updated_at"] = now_iso
        if status in TERMINAL_QUALITY_STATUSES:
            entry["finished_at"] = finished_at or entry.get("finished_at") or now_iso
        else:
            entry["finished_at"] = finished_at
        if elapsed_sec is not None:
            entry["elapsed_sec"] = elapsed_sec
        else:
            entry.setdefault("elapsed_sec", 0.0)

        runs[run_id] = entry
        _sync_quality_summary(state, run_id)

    return run_state_transaction(
        start_path,
        "quality_active.json",
        _mutate,
        default=default_payload,
        extra_devtool_dirs=extra_devtool_dirs,
    )


def _is_local_pid_alive(pid: int) -> bool:
    """Return True if local OS reports process `pid` exists."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _expire_stale_quality_entry(
    entry: dict[str, Any],
    *,
    now: datetime,
    local_host: str,
) -> dict[str, Any]:
    """Transition a running quality entry to `stale` when TTL expired or local PID died."""
    result = copy.deepcopy(entry)
    if result.get("status") != "running":
        return result

    ttl_raw = result.get("ttl_sec")
    ttl_sec = (
        float(ttl_raw)
        if isinstance(ttl_raw, (int, float)) and not isinstance(ttl_raw, bool)
        else 0.0
    )
    updated_dt = _parse_iso_datetime(
        result.get("updated_at") or result.get("started_at")
    )
    if ttl_sec > 0 and updated_dt is not None:
        if (now - updated_dt).total_seconds() > ttl_sec:
            result["status"] = "stale"
            result["stale_reason"] = "ttl_expired"
            return result

    entry_host = str(result.get("host") or "").strip()
    pid_raw = result.get("pid")
    if (
        (not entry_host or entry_host == local_host)
        and isinstance(pid_raw, int)
        and not isinstance(pid_raw, bool)
    ):
        if not _is_local_pid_alive(pid_raw):
            result["status"] = "stale"
            result["stale_reason"] = "dead_pid"
            return result

    return result


def read_quality_runs(
    start_path: Path | None = None,
    *,
    expire_stale: bool = True,
    now_ts: datetime | None = None,
) -> dict[str, dict[str, Any]]:
    """Read `quality_active.json` runs map across shared devtool dirs and expire stale runs."""
    target_dirs = _collect_target_devtool_dirs(start_path, "quality_active.json")
    snapshot, _ = _read_highest_snapshot(target_dirs, "quality_active.json", {})
    if not snapshot:
        return {}

    raw_runs = snapshot.get("runs")
    runs_map: dict[str, dict[str, Any]] = {}
    if isinstance(raw_runs, dict):
        for run_id, entry in raw_runs.items():
            if isinstance(entry, dict):
                runs_map[str(run_id)] = copy.deepcopy(entry)
    elif isinstance(snapshot.get("run_id"), str) and snapshot["run_id"]:
        runs_map[snapshot["run_id"]] = copy.deepcopy(snapshot)

    if not expire_stale:
        return runs_map

    now = (now_ts or datetime.now(timezone.utc)).astimezone(timezone.utc)
    local_host = socket.gethostname()
    return {
        run_id: _expire_stale_quality_entry(entry, now=now, local_host=local_host)
        for run_id, entry in runs_map.items()
    }
