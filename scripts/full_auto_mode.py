#!/usr/bin/env python3
"""Lock-safe Full Auto Mode state engine, pivot-key resolver, and Decision Ledger CLI.

Manages canonical repository-root state in `<primary_root>/.devtool/state/full_auto_mode.json`
and append-only Role 2.1 Circuit-Breaker Decision Ledgers in
`<primary_root>/.devtool/state/full_auto_decisions.<safe_slug>.jsonl`, serialized across
primary checkouts and linked `.worktrees/` checkouts via a single shared `fcntl.flock`
on `.devtool/state/.full_auto.lock`.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterator, Mapping, Sequence
import contextlib
import copy
from datetime import datetime, timedelta, timezone
import fcntl
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
from typing import Any

SCHEMA_VERSION = 1
STATE_FILENAME = "full_auto_mode.json"
LOCK_FILENAME = ".full_auto.lock"
DECISION_FILE_PREFIX = "full_auto_decisions."
DECISION_FILE_SUFFIX = ".jsonl"
REQUIRED_ARBITER_PERSONA = "ai_architect_reviewer"
RULE_PERSONA = "rule"
DEFAULT_BASE_BRANCH = "develop"
DEFAULT_TTL_HOURS = 12.0
MIN_OPTIONS = 2
MAX_OPTIONS = 3
MAX_PIVOTS_PER_KEY = 1
ALLOWED_DECISION_STAGES: tuple[str, ...] = (
    "stage_1",
    "design_critic",
    "gate_1",
    "stage_2",
    "principal_review",
    "gate_2",
    "gate_3",
    "implementation",
    "task_review",
    "cross_model_review",
    "gate4",
)
TASK_SCOPED_DECISION_STAGES: frozenset[str] = frozenset(
    {"implementation", "task_review"}
)
DECISION_SCHEMA_HINT = (
    "Required keys: stage (one of: "
    + ", ".join(ALLOWED_DECISION_STAGES)
    + "), trigger, decided_by_persona ('ai_architect_reviewer'), "
    "options (2-3 [{id, summary, tradeoffs}]), selected_option, rationale. "
    "Optional: round, reported_location, symbol, category, pivot_key, "
    "decided_by_model, contract_gap_note, applied_commit_sha."
)

_DECISION_ID_RE = re.compile(r"^FAD-(\d+)$")
_EXPLICIT_PIVOT_ROUND_SUFFIX_RE = re.compile(
    r"(?:[:/_-](?:round|r|attempt|pass)[-_]?\d+)$", re.IGNORECASE
)
_SYNTHETIC_COLON_ROUND_SUFFIX_RE = re.compile(
    r"(?:[:/](?:round|r|attempt|pass)[-_]?\d+)$", re.IGNORECASE
)
_VALID_TASK_ID_RE = re.compile(r"^task_[a-z0-9_]+$")


class PivotExhaustedError(ValueError):
    """Raised when a structural `pivot_key` has exhausted its +1 Root-Cause Pivot cap."""
_LINE_SPAN_LIST = r"L?\d+(?:\s*[-–:]\s*L?\d+)*(?:\s*,\s*L?\d+(?:\s*[-–:]\s*L?\d+)*)*"
_LINE_ANCHOR_RE = re.compile(
    r"^L\d+(?:\s*[-–:]\s*L?\d+)*(?:\s*,\s*L?\d+(?:\s*[-–:]\s*L?\d+)*)*$",
    re.IGNORECASE,
)
_TRAILING_PAREN_OR_BARE_LINES_RE = re.compile(
    rf"(?:\s*\(\s*(?:lines?\s+{_LINE_SPAN_LIST}"
    rf"|L\d+(?:\s*[-–:]\s*L?\d+)*(?:\s*,\s*L?\d+(?:\s*[-–:]\s*L?\d+)*)*)\s*\)"
    rf"|(?:(?:\s*,\s*|\s+)lines?\s+{_LINE_SPAN_LIST}))\s*$",
    re.IGNORECASE,
)
_TRAILING_COLON_SPAN_WITH_PAREN_RE = re.compile(
    rf":(?P<span>{_LINE_SPAN_LIST})`?\s*\(\s*(?P<note>[^()]+?)\s*\)\s*$",
    re.IGNORECASE,
)
_TRAILING_SYMBOL_PAREN_RE = re.compile(r"\s+\(\s*`?(?P<sym>[A-Za-z_][\w.]*)`?\s*\)\s*$")
_TRAILING_SPAN_RE = re.compile(rf":{_LINE_SPAN_LIST}\s*$", re.IGNORECASE)
_EMBEDDED_IDENT_RE = re.compile(r"^[A-Za-z_][\w.]*$")

_LOCK_REGISTRY_GUARD = threading.Lock()
_INPROC_PATH_LOCKS: dict[Path, threading.RLock] = {}
_ACTIVE_FLOCKS: dict[Path, tuple[int, Any]] = {}


def normalize_epic_slug(raw: str) -> str:
    """Normalize an epic slug to lowercase hyphenated `[a-z0-9-]` form."""
    cleaned = raw.strip().lower().replace("_", "-")
    cleaned = re.sub(r"[^a-z0-9-]+", "", cleaned)
    return cleaned.strip("-")


def _require_epic_slug(raw: str) -> str:
    norm = normalize_epic_slug(raw)
    if not norm:
        raise ValueError(f"Invalid or empty epic slug: {raw!r}")
    return norm


def _utc_now(now_utc: datetime | None = None) -> datetime:
    if now_utc is None:
        return datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        return now_utc.replace(tzinfo=timezone.utc)
    return now_utc.astimezone(timezone.utc)


def _format_utc_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso_utc(raw: object) -> datetime | None:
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


def _load_state_envelope() -> Any:
    """Load sibling `scripts/_state_envelope.py` regardless of caller import path."""
    envelope_path = Path(__file__).resolve().parent / "_state_envelope.py"
    existing = sys.modules.get("_state_envelope")
    if existing is not None and getattr(existing, "__file__", None) == str(
        envelope_path
    ):
        return existing
    spec = importlib.util.spec_from_file_location("_state_envelope", str(envelope_path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load _state_envelope from {envelope_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["_state_envelope"] = mod
    spec.loader.exec_module(mod)
    return mod


def resolve_primary_repo_root(start_path: Path) -> Path:
    """Resolve the canonical primary repository root across main and linked worktrees."""
    resolved = Path(start_path).resolve()
    search_dir = resolved.parent if resolved.is_file() else resolved
    existing_dir = search_dir
    while not existing_dir.exists() and existing_dir.parent != existing_dir:
        existing_dir = existing_dir.parent

    if existing_dir.is_dir() and any(
        (parent / ".git").exists() for parent in (existing_dir, *existing_dir.parents)
    ):
        res = subprocess.run(
            [
                "git",
                "-C",
                str(existing_dir),
                "rev-parse",
                "--path-format=absolute",
                "--git-common-dir",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            raw_common = Path(res.stdout.strip())
            common_path = (
                raw_common.resolve()
                if raw_common.is_absolute()
                else (existing_dir / raw_common).resolve()
            )
            if common_path.name == ".git":
                return common_path.parent

    # Non-git fallback: climb out of `.worktrees/<name>` if present.
    for candidate in (search_dir, *search_dir.parents):
        if candidate.name == ".worktrees" and candidate != search_dir:
            return candidate.parent

    return search_dir


def _state_dir(primary_root: Path) -> Path:
    return primary_root / ".devtool" / "state"


def _state_path(primary_root: Path) -> Path:
    return _state_dir(primary_root) / STATE_FILENAME


def _decision_ledger_path(primary_root: Path, epic_slug: str) -> Path:
    safe_slug = _require_epic_slug(epic_slug)
    return (
        _state_dir(primary_root)
        / f"{DECISION_FILE_PREFIX}{safe_slug}{DECISION_FILE_SUFFIX}"
    )


@contextlib.contextmanager
def _full_auto_lock(primary_root: Path) -> Iterator[None]:
    """Acquire a reentrant thread+process exclusive `fcntl.flock` on `.full_auto.lock`."""
    state_dir = _state_dir(primary_root)
    state_dir.mkdir(parents=True, exist_ok=True)
    lock_file = (state_dir / LOCK_FILENAME).resolve()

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


def _default_state() -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "armed": False,
        "armed_at": None,
        "expires_at": None,
        "armed_by_profile": None,
        "base_branch": DEFAULT_BASE_BRANCH,
        "bootstrap_stage1_wildcard": False,
        "target_epics": [],
        "completed_epics": [],
        "stacked_bases": {},
        "pivot_counts": {},
        "arbiter_extra_round_used": {},
        "disarmed_at": None,
        "disarmed_reason": None,
    }


def _read_raw_state(primary_root: Path) -> dict[str, Any]:
    path = _state_path(primary_root)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f".{path.name}.{os.getpid()}.tmp"
    serialized = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    try:
        with tmp_path.open("w", encoding="utf-8") as handle:
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp_path.unlink()
        raise


def _write_jsonl_atomic(path: Path, records: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f".{path.name}.tmp"
    try:
        with tmp_path.open("w", encoding="utf-8") as handle:
            for rec in records:
                handle.write(json.dumps(rec, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp_path.unlink()
        raise


def _append_jsonl_synced(path: Path, record: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line)
        handle.flush()
        os.fsync(handle.fileno())


def _read_ledger_records(ledger_path: Path) -> list[dict[str, Any]]:
    if not ledger_path.is_file():
        return []
    records: list[dict[str, Any]] = []
    text = ledger_path.read_text(encoding="utf-8")
    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except ValueError as exc:
            raise ValueError(
                f"Corrupt JSONL line {line_no} in {ledger_path}: {exc}"
            ) from exc
        if not isinstance(obj, dict):
            raise TypeError(f"Expected JSON object on line {line_no} in {ledger_path}")
        records.append(obj)
    return records


def _normalized_targets(raw: Mapping[str, Any]) -> list[str]:
    targets_raw = raw.get("target_epics")
    if not isinstance(targets_raw, list):
        return []
    seen: list[str] = []
    for item in targets_raw:
        norm = normalize_epic_slug(str(item))
        if norm and norm not in seen:
            seen.append(norm)
    return seen


def _matches_raw_armed_state(
    raw: Mapping[str, Any],
    epic_slug: str | None = None,
    *,
    allow_stage1_wildcard: bool = False,
) -> bool:
    if raw.get("armed") is not True:
        return False
    targets = _normalized_targets(raw)
    if not targets:
        return bool(
            allow_stage1_wildcard and raw.get("bootstrap_stage1_wildcard") is True
        )
    if epic_slug is None:
        return True
    norm_slug = normalize_epic_slug(epic_slug)
    if not norm_slug:
        return False
    return norm_slug in set(targets)


def read_full_auto_state(root: Path) -> dict[str, Any]:
    """Read raw `full_auto_mode.json` from canonical primary repo root without mutating files."""
    primary_root = resolve_primary_repo_root(root)
    return _read_raw_state(primary_root)


def arm_full_auto(
    root: Path,
    *,
    epics: Sequence[str] = (),
    stage1_bootstrap: bool = False,
    base_branch: str | None = None,
    ttl_hours: float = DEFAULT_TTL_HOURS,
    armed_by_profile: str | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Arm Full Auto Mode for concrete target epics or Stage 1 wildcard bootstrap."""
    norm_epics: list[str] = []
    for raw_epic in epics:
        text = str(raw_epic).strip()
        if not text:
            continue
        norm = _require_epic_slug(text)
        if norm not in norm_epics:
            norm_epics.append(norm)

    if stage1_bootstrap and norm_epics:
        raise ValueError("epics and stage1_bootstrap=True are mutually exclusive")
    if not stage1_bootstrap and not norm_epics:
        raise ValueError("Either non-empty epics or stage1_bootstrap=True is required")

    ttl_val = float(ttl_hours)
    if not math.isfinite(ttl_val) or ttl_val <= 0:
        raise ValueError(
            f"ttl_hours must be a positive finite number, got {ttl_hours!r}"
        )

    clean_base: str | None = None
    if base_branch is not None:
        clean_base = base_branch.strip()
        if not clean_base:
            raise ValueError("base_branch must be a non-empty branch name")

    profile = (
        armed_by_profile.strip()
        if isinstance(armed_by_profile, str) and armed_by_profile.strip()
        else (os.environ.get("AGY_PROFILE") or os.environ.get("USER") or None)
    )

    now = _utc_now(now_utc)
    expires = now + timedelta(hours=ttl_val)

    primary_root = resolve_primary_repo_root(root)
    with _full_auto_lock(primary_root):
        raw = _read_raw_state(primary_root)
        same_unfinished_targets = (
            bool(norm_epics)
            and _normalized_targets(raw) == norm_epics
            and raw.get("disarmed_reason") != "gate5_reached"
        )
        if same_unfinished_targets:
            target_set = set(norm_epics)
            completed_epics: list[str] = []
            for item in raw.get("completed_epics") or []:
                norm_item = normalize_epic_slug(str(item))
                if (
                    norm_item
                    and norm_item in target_set
                    and norm_item not in completed_epics
                ):
                    completed_epics.append(norm_item)

            raw_stacked = raw.get("stacked_bases")
            stacked_bases: dict[str, str] = (
                {
                    str(k): str(v)
                    for k, v in raw_stacked.items()
                    if isinstance(k, str) and isinstance(v, str)
                }
                if isinstance(raw_stacked, dict)
                else {}
            )

            raw_pivots = raw.get("pivot_counts")
            pivot_counts: dict[str, int] = (
                {
                    str(k): int(v)
                    for k, v in raw_pivots.items()
                    if isinstance(k, str)
                    and isinstance(v, int)
                    and not isinstance(v, bool)
                }
                if isinstance(raw_pivots, dict)
                else {}
            )

            raw_extra = raw.get("arbiter_extra_round_used")
            arbiter_extra_round_used: dict[str, bool] = (
                {str(k): bool(v) for k, v in raw_extra.items() if isinstance(k, str)}
                if isinstance(raw_extra, dict)
                else {}
            )

            armed_at_val = (
                str(raw.get("armed_at"))
                if _parse_iso_utc(raw.get("armed_at")) is not None
                else _format_utc_iso(now)
            )
            effective_base = (
                clean_base
                if clean_base is not None
                else (str(raw.get("base_branch") or "").strip() or DEFAULT_BASE_BRANCH)
            )
        else:
            completed_epics = []
            stacked_bases = {}
            pivot_counts = {}
            arbiter_extra_round_used = {}
            armed_at_val = _format_utc_iso(now)
            effective_base = (
                clean_base if clean_base is not None else DEFAULT_BASE_BRANCH
            )

        state: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "armed": True,
            "armed_at": armed_at_val,
            "expires_at": _format_utc_iso(expires),
            "armed_by_profile": profile,
            "base_branch": effective_base,
            "bootstrap_stage1_wildcard": bool(stage1_bootstrap),
            "target_epics": norm_epics,
            "completed_epics": completed_epics,
            "stacked_bases": stacked_bases,
            "pivot_counts": pivot_counts,
            "arbiter_extra_round_used": arbiter_extra_round_used,
            "disarmed_at": None,
            "disarmed_reason": None,
        }
        _write_json_atomic(_state_path(primary_root), state)
    return state


def bind_stage1_epic(root: Path, epic_slug: str) -> dict[str, Any]:
    """Atomically lock an armed Stage 1 wildcard session onto a concrete epic slug."""
    norm_slug = _require_epic_slug(epic_slug)
    primary_root = resolve_primary_repo_root(root)

    with _full_auto_lock(primary_root):
        raw = _read_raw_state(primary_root)
        if raw.get("armed") is not True:
            raise ValueError("Full Auto Mode is not armed; cannot bind Stage 1 epic")

        targets = _normalized_targets(raw)
        is_wildcard = raw.get("bootstrap_stage1_wildcard") is True

        if (not targets and is_wildcard) or targets == [norm_slug]:
            raw["target_epics"] = [norm_slug]
            raw["bootstrap_stage1_wildcard"] = False
        else:
            raise ValueError(
                f"Full Auto Mode is already bound to target_epics={targets!r}; "
                f"cannot rebind to {norm_slug!r}"
            )

        _write_json_atomic(_state_path(primary_root), raw)
        return copy.deepcopy(raw)


def disarm_full_auto(
    root: Path,
    *,
    reason: str = "manual_off",
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Disarm Full Auto Mode while preserving targets, completed epics, pivots, and ledgers."""
    clean_reason = (
        reason.strip() if isinstance(reason, str) and reason.strip() else "manual_off"
    )
    now = _utc_now(now_utc)
    primary_root = resolve_primary_repo_root(root)

    with _full_auto_lock(primary_root):
        raw = _read_raw_state(primary_root)
        state = _default_state()
        state.update(raw)
        state["armed"] = False
        state["disarmed_at"] = _format_utc_iso(now)
        state["disarmed_reason"] = clean_reason
        _write_json_atomic(_state_path(primary_root), state)
        return copy.deepcopy(state)


def is_raw_armed_for_epic(
    root: Path,
    epic_slug: str | None = None,
    *,
    allow_stage1_wildcard: bool = False,
) -> bool:
    """Pure read-only raw membership check ignoring `expires_at`."""
    raw = read_full_auto_state(root)
    return _matches_raw_armed_state(
        raw, epic_slug, allow_stage1_wildcard=allow_stage1_wildcard
    )


def is_full_auto_armed(
    root: Path,
    epic_slug: str | None = None,
    *,
    allow_stage1_wildcard: bool = False,
    now_utc: datetime | None = None,
) -> bool:
    """Pure read-only armed check verifying raw membership and non-expired TTL."""
    raw = read_full_auto_state(root)
    if not _matches_raw_armed_state(
        raw, epic_slug, allow_stage1_wildcard=allow_stage1_wildcard
    ):
        return False
    expires_at = _parse_iso_utc(raw.get("expires_at"))
    if expires_at is None:
        return False
    return _utc_now(now_utc) < expires_at


def enforce_ttl_or_halt(
    root: Path,
    epic_slug: str | None = None,
    *,
    allow_stage1_wildcard: bool = False,
    now_utc: datetime | None = None,
) -> tuple[bool, dict[str, Any] | None]:
    """Detect TTL expiry on an authorized target epic, disarm cleanly, and record halt state.

    Must be called BEFORE branching on `is_full_auto_armed`. Returns `(False, None)` when
    not armed for `epic_slug` or not yet expired; otherwise atomically disarms with
    `disarmed_reason="TTL_EXPIRED"`, records a checkpoint and blocker pending decision,
    and returns `(True, halt_payload)`.
    """
    primary_root = resolve_primary_repo_root(root)
    now = _utc_now(now_utc)
    snapshot: dict[str, Any] | None = None

    with _full_auto_lock(primary_root):
        raw = _read_raw_state(primary_root)
        if not _matches_raw_armed_state(
            raw, epic_slug, allow_stage1_wildcard=allow_stage1_wildcard
        ):
            return False, None

        expires_at = _parse_iso_utc(raw.get("expires_at"))
        if expires_at is not None and now < expires_at:
            return False, None

        state = _default_state()
        state.update(raw)
        state["armed"] = False
        state["disarmed_at"] = _format_utc_iso(now)
        state["disarmed_reason"] = "TTL_EXPIRED"
        _write_json_atomic(_state_path(primary_root), state)
        snapshot = copy.deepcopy(state)

    targets = _normalized_targets(snapshot)
    completed = [
        normalize_epic_slug(str(c))
        for c in (snapshot.get("completed_epics") or [])
        if normalize_epic_slug(str(c))
    ]
    if epic_slug is not None and normalize_epic_slug(epic_slug):
        target_slug = normalize_epic_slug(epic_slug)
    else:
        remaining = [t for t in targets if t not in set(completed)]
        target_slug = (
            remaining[0] if remaining else (targets[0] if targets else "full-auto")
        )

    expires_label = str(snapshot.get("expires_at") or "unknown")
    message = (
        f"Full Auto Mode TTL expired at {expires_label} before advancing epic "
        f"'{target_slug}'. Re-arm with `/full-auto-on --for <hours>` (for example "
        f"`/full-auto-on --for 12`) to resume autonomous execution."
    )
    partial_report = ""
    if completed:
        partial_report = render_decisions_report(
            primary_root, include_partial_recovery=True
        )
        message = f"{message}\n\n{partial_report}"

    envelope = _load_state_envelope()
    envelope.update_epic_checkpoint(
        primary_root,
        target_slug,
        {
            "event": "full_auto_ttl_expired",
            "persona": "orchestrator",
            "next_step": "TTL_EXPIRED",
        },
    )
    envelope.record_pending_decision(
        primary_root,
        target_slug,
        message,
        kind="blocker",
        stage="full_auto_ttl_expired",
    )

    halt_payload: dict[str, Any] = {
        "halt_code": "TTL_EXPIRED",
        "epic_slug": target_slug,
        "expires_at": snapshot.get("expires_at"),
        "disarmed_at": snapshot.get("disarmed_at"),
        "disarmed_reason": "TTL_EXPIRED",
        "target_epics": list(targets),
        "completed_epics": list(completed),
        "message": message,
        "partial_recovery_report": partial_report,
        "state": snapshot,
    }
    return True, halt_payload


def _strip_trailing_line_spans(raw_segment: str) -> str:
    cleaned = raw_segment.strip().strip("`").strip("'\"")
    while True:
        prev = cleaned
        cleaned = _TRAILING_PAREN_OR_BARE_LINES_RE.sub("", cleaned).strip()
        cleaned = cleaned.strip("`").strip("'\"")
        cleaned = _TRAILING_COLON_SPAN_WITH_PAREN_RE.sub("", cleaned).strip()
        cleaned = cleaned.strip("`").strip("'\"")
        cleaned = _TRAILING_SPAN_RE.sub("", cleaned).strip()
        cleaned = cleaned.strip("`").strip("'\"")
        if cleaned == prev:
            break
    return cleaned


def _split_location_and_anchor(reported_location: str) -> tuple[str, str | None]:
    loc = reported_location.strip().strip("`").strip("'\"")
    embedded_symbol: str | None = None
    if "#" in loc:
        path_part, anchor = loc.split("#", 1)
        anchor_clean = (
            _TRAILING_PAREN_OR_BARE_LINES_RE.sub("", anchor.strip())
            .strip()
            .strip("`")
            .strip("'\"")
        )
        if anchor_clean and not _LINE_ANCHOR_RE.fullmatch(anchor_clean):
            embedded_symbol = _strip_trailing_line_spans(anchor_clean) or None
    else:
        path_part = _TRAILING_PAREN_OR_BARE_LINES_RE.sub("", loc).strip()
        colon_paren_match = _TRAILING_COLON_SPAN_WITH_PAREN_RE.search(path_part)
        if colon_paren_match is not None:
            cand = colon_paren_match.group("note").strip().strip("`").strip("'\"")
            if _EMBEDDED_IDENT_RE.fullmatch(cand) and not _LINE_ANCHOR_RE.fullmatch(
                cand
            ):
                embedded_symbol = cand
            path_part = path_part[: colon_paren_match.start()].strip()
        else:
            sym_paren_match = _TRAILING_SYMBOL_PAREN_RE.search(path_part)
            if sym_paren_match is not None:
                cand = sym_paren_match.group("sym").strip().strip("`").strip("'\"")
                if not _LINE_ANCHOR_RE.fullmatch(cand):
                    embedded_symbol = cand
                path_part = path_part[: sym_paren_match.start()].strip()

    no_span = _strip_trailing_line_spans(path_part)
    norm_path = no_span.replace("\\", "/").strip().removeprefix("./").rstrip("/")
    return norm_path, embedded_symbol


def compute_pivot_key(
    reported_location: str,
    *,
    symbol: str | None = None,
    category: str | None = None,
) -> str:
    """Compute a line-shift-resilient structural `pivot_key` with zero filesystem reads."""
    norm_path, embedded_symbol = _split_location_and_anchor(reported_location)
    if not norm_path:
        norm_path = "<unknown-path>"

    discriminator: str | None = None
    if isinstance(symbol, str) and symbol.strip():
        discriminator = symbol.strip().strip("`")
    elif embedded_symbol:
        discriminator = embedded_symbol
    elif isinstance(category, str) and category.strip():
        norm_cat = re.sub(r"[^A-Z0-9_]+", "_", category.strip().upper()).strip("_")
        if norm_cat:
            discriminator = norm_cat

    if not discriminator:
        discriminator = "<file-scope>"

    return f"{norm_path}::{discriminator}"


def _normalize_decision_stage(
    raw_stage_obj: Any, *, include_hint: bool = False
) -> str:
    raw_stage = str(raw_stage_obj or "").strip().lower()
    if raw_stage == "gate_4":
        raw_stage = "gate4"
    if raw_stage not in ALLOWED_DECISION_STAGES:
        msg = (
            f"stage must be one of {list(ALLOWED_DECISION_STAGES)}, "
            f"got {raw_stage_obj!r}"
        )
        if include_hint:
            msg = f"{msg} ({DECISION_SCHEMA_HINT})"
        raise ValueError(msg)
    return raw_stage


def canonicalize_decision_pivot_key(
    epic_slug: str,
    stage: str,
    *,
    trigger: str,
    reported_location: str = "",
    symbol: str | None = None,
    category: str | None = None,
    explicit_pivot: Any = None,
) -> str:
    """Canonicalize and validate a decision `pivot_key` against round-suffix and scope bypasses."""
    norm_slug = _require_epic_slug(epic_slug)
    norm_stage = _normalize_decision_stage(stage)
    trigger_upper = str(trigger or "").strip().upper()

    loc = str(reported_location or "").strip()
    symbol_val = (
        symbol.strip() if isinstance(symbol, str) and symbol.strip() else None
    )
    category_val = (
        category.strip() if isinstance(category, str) and category.strip() else None
    )
    norm_path, embedded_symbol = (
        _split_location_and_anchor(loc) if loc else ("", None)
    )

    if explicit_pivot is not None and not isinstance(explicit_pivot, str):
        raise ValueError(
            f"pivot_key must be a string when provided, got {type(explicit_pivot).__name__}"
        )
    explicit_clean = explicit_pivot.strip() if isinstance(explicit_pivot, str) else ""

    if trigger_upper == "FIX_LOOP":
        loc_no_span = _strip_trailing_line_spans(loc) if loc else ""
        for field_name, field_val in (
            ("reported_location", loc_no_span),
            ("reported_location", norm_path),
            ("symbol", symbol_val.strip("`") if symbol_val else None),
            ("reported_location#symbol", embedded_symbol),
            ("category", category_val.strip("`") if category_val else None),
        ):
            if field_val and _SYNTHETIC_COLON_ROUND_SUFFIX_RE.search(field_val):
                raise ValueError(
                    f"{field_name} contains synthetic round/pass suffix {field_val!r}; "
                    "use the canonical structural location/symbol without round suffixes"
                )

    if loc:
        if trigger_upper == "FIX_LOOP" and not (
            symbol_val or embedded_symbol or category_val
        ):
            raise ValueError(
                "FIX_LOOP decisions require a non-empty 'symbol' (or #symbol anchor) or 'category'"
            )
        canonical_pkey = compute_pivot_key(
            loc, symbol=symbol_val, category=category_val
        )
        if explicit_clean:
            if explicit_clean == canonical_pkey:
                return canonical_pkey
            if _EXPLICIT_PIVOT_ROUND_SUFFIX_RE.search(explicit_clean):
                raise ValueError(
                    f"pivot_key {explicit_clean!r} contains a synthetic round/pass suffix "
                    f"and does not match canonical pivot_key {canonical_pkey!r}"
                )
            raise ValueError(
                f"pivot_key override {explicit_clean!r} does not match "
                f"canonical pivot_key {canonical_pkey!r}"
            )
        return canonical_pkey

    canonical_pkey = f"{norm_stage}:{norm_slug}"
    if norm_stage not in TASK_SCOPED_DECISION_STAGES:
        if explicit_clean and explicit_clean != canonical_pkey:
            if _EXPLICIT_PIVOT_ROUND_SUFFIX_RE.search(explicit_clean):
                raise ValueError(
                    f"pivot_key {explicit_clean!r} contains a synthetic round/pass suffix; "
                    f"expected canonical epic-stage key {canonical_pkey!r}"
                )
            raise ValueError(
                f"pivot_key override {explicit_clean!r} is forbidden on empty-location "
                f"epic-stage decision; expected {canonical_pkey!r}"
            )
        return canonical_pkey

    if explicit_clean:
        if explicit_clean == canonical_pkey:
            return canonical_pkey
        stage_prefix = f"{norm_stage}:"
        if explicit_clean.startswith(stage_prefix):
            target_id = explicit_clean[len(stage_prefix) :]
            if _VALID_TASK_ID_RE.fullmatch(
                target_id
            ) and not _EXPLICIT_PIVOT_ROUND_SUFFIX_RE.search(target_id):
                return explicit_clean
        raise ValueError(
            f"pivot_key {explicit_clean!r} is invalid for task-scoped stage "
            f"{norm_stage!r}; expected {canonical_pkey!r} or '{norm_stage}:task_<id>' "
            "without round/pass suffixes"
        )
    return canonical_pkey


def _git_run(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _is_git_ancestor(repo: Path, ancestor: str, descendant: str) -> bool:
    res = _git_run(repo, "merge-base", "--is-ancestor", ancestor, descendant)
    return res.returncode == 0


def _merge_identity_args(repo: Path) -> list[str]:
    name = _git_run(repo, "config", "user.name").stdout.strip()
    email = _git_run(repo, "config", "user.email").stdout.strip()
    extra: list[str] = []
    if not name:
        extra.extend(["-c", "user.name=d3nexus-full-auto"])
    if not email:
        extra.extend(["-c", "user.email=d3nexus@local"])
    return extra


def resolve_stacked_base_for_epic(
    primary_root: Path,
    child_slug: str,
    prereq_branches: Sequence[str],
) -> tuple[str | None, str | None]:
    """Resolve a deterministic stacked base ref covering all prerequisite branches."""
    child_norm = normalize_epic_slug(child_slug)
    if not child_norm:
        return None, "INCOMPARABLE_PREREQ_CONFLICT: empty child_slug"

    branches: list[str] = []
    for raw_branch in prereq_branches:
        ref = str(raw_branch).strip()
        if ref and ref not in branches:
            branches.append(ref)

    if not branches:
        return None, "INCOMPARABLE_PREREQ_CONFLICT: no prerequisite branches supplied"

    repo = resolve_primary_repo_root(primary_root)
    for ref in branches:
        verify = _git_run(repo, "rev-parse", "--verify", f"{ref}^{{commit}}")
        if verify.returncode != 0:
            return (
                None,
                f"INCOMPARABLE_PREREQ_CONFLICT: prerequisite ref not found: {ref}",
            )

    if len(branches) == 1:
        return branches[0], None

    for candidate in branches:
        if all(_is_git_ancestor(repo, other, candidate) for other in branches):
            return candidate, None

    # Incomparable (diamond) prerequisite tips: synthesize epic/<child>-base in an isolated worktree.
    base_branch = f"epic/{child_norm}-base"
    identity_args = _merge_identity_args(repo)

    with tempfile.TemporaryDirectory(prefix="d3nexus-stacked-base-") as tmp_dir:
        tmp_wt = Path(tmp_dir) / "merge_wt"
        add_res = _git_run(
            repo, "worktree", "add", "--detach", str(tmp_wt), branches[0]
        )
        if add_res.returncode != 0:
            detail = (add_res.stderr or add_res.stdout).strip()
            return (
                None,
                f"INCOMPARABLE_PREREQ_CONFLICT: failed creating merge worktree: {detail}",
            )

        try:
            for other in branches[1:]:
                if _is_git_ancestor(tmp_wt, other, "HEAD"):
                    continue
                merge_res = _git_run(
                    tmp_wt,
                    *identity_args,
                    "merge",
                    "--no-edit",
                    "--no-ff",
                    other,
                )
                if merge_res.returncode != 0:
                    detail = (merge_res.stderr or merge_res.stdout).strip()
                    _git_run(tmp_wt, "merge", "--abort")
                    return (
                        None,
                        f"INCOMPARABLE_PREREQ_CONFLICT: merge conflict integrating "
                        f"{other} into {base_branch}: {detail}",
                    )

            head_res = _git_run(tmp_wt, "rev-parse", "HEAD")
            if head_res.returncode != 0 or not head_res.stdout.strip():
                return (
                    None,
                    f"INCOMPARABLE_PREREQ_CONFLICT: unable to read merged HEAD for {base_branch}",
                )
            merged_sha = head_res.stdout.strip()

            for ref in branches:
                if not _is_git_ancestor(repo, ref, merged_sha):
                    return (
                        None,
                        f"INCOMPARABLE_PREREQ_CONFLICT: ancestry verification failed for {ref}",
                    )

            branch_res = _git_run(repo, "branch", "-f", base_branch, merged_sha)
            if branch_res.returncode != 0:
                detail = (branch_res.stderr or branch_res.stdout).strip()
                return (
                    None,
                    f"INCOMPARABLE_PREREQ_CONFLICT: failed updating {base_branch}: {detail}",
                )
        finally:
            _git_run(repo, "worktree", "remove", "--force", str(tmp_wt))

    return base_branch, None


def record_pivot_attempt(root: Path, pivot_key: str) -> tuple[bool, int]:
    """Allow at most one Root-Cause Pivot per structural `pivot_key` under `.full_auto.lock`."""
    key = pivot_key.strip()
    if not key:
        raise ValueError("pivot_key must be non-empty")

    primary_root = resolve_primary_repo_root(root)
    with _full_auto_lock(primary_root):
        raw = _read_raw_state(primary_root)
        state = _default_state()
        state.update(raw)
        pivot_counts_raw = state.get("pivot_counts")
        pivot_counts: dict[str, int] = (
            {str(k): int(v) for k, v in pivot_counts_raw.items()}
            if isinstance(pivot_counts_raw, dict)
            else {}
        )
        current = pivot_counts.get(key, 0)
        if current >= MAX_PIVOTS_PER_KEY:
            return False, current
        pivot_counts[key] = current + 1
        state["pivot_counts"] = pivot_counts
        _write_json_atomic(_state_path(primary_root), state)
        return True, current + 1


def consume_arbiter_extra_round(root: Path, epic_slug: str) -> bool:
    """Allow at most one post-Round-2 Arbiter Convergence Pass per epic under `.full_auto.lock`."""
    norm_slug = _require_epic_slug(epic_slug)
    primary_root = resolve_primary_repo_root(root)

    with _full_auto_lock(primary_root):
        raw = _read_raw_state(primary_root)
        state = _default_state()
        state.update(raw)
        used_raw = state.get("arbiter_extra_round_used")
        used_map: dict[str, bool] = (
            {str(k): bool(v) for k, v in used_raw.items()}
            if isinstance(used_raw, dict)
            else {}
        )
        if used_map.get(norm_slug) is True:
            return False
        used_map[norm_slug] = True
        state["arbiter_extra_round_used"] = used_map
        _write_json_atomic(_state_path(primary_root), state)
        return True


def _validate_and_normalize_decision_payload(
    epic_slug: str,
    payload: Mapping[str, Any],
    *,
    commit_sha: str | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise TypeError(
            f"Decision payload must be a JSON object ({DECISION_SCHEMA_HINT})"
        )

    stage = _normalize_decision_stage(payload.get("stage"), include_hint=True)

    persona = str(payload.get("decided_by_persona") or "").strip()
    if persona != REQUIRED_ARBITER_PERSONA:
        raise ValueError(
            f"decided_by_persona must be {REQUIRED_ARBITER_PERSONA!r}, "
            f"got {persona!r} ({DECISION_SCHEMA_HINT})"
        )

    options_raw = payload.get("options")
    if not isinstance(options_raw, list) or not (
        MIN_OPTIONS <= len(options_raw) <= MAX_OPTIONS
    ):
        count = (
            len(options_raw)
            if isinstance(options_raw, list)
            else type(options_raw).__name__
        )
        raise ValueError(
            f"options must contain between {MIN_OPTIONS} and {MAX_OPTIONS} entries "
            f"(got {count}) ({DECISION_SCHEMA_HINT})"
        )

    normalized_options: list[dict[str, str]] = []
    option_ids: set[str] = set()
    for idx, opt in enumerate(options_raw):
        if not isinstance(opt, Mapping):
            raise TypeError(
                f"options[{idx}] must be an object ({DECISION_SCHEMA_HINT})"
            )
        opt_id = str(opt.get("id") or "").strip()
        summary = str(opt.get("summary") or "").strip()
        tradeoffs = str(opt.get("tradeoffs") or "").strip()
        if not opt_id or not summary:
            raise ValueError(
                f"options[{idx}] requires non-empty 'id' and 'summary' "
                f"({DECISION_SCHEMA_HINT})"
            )
        option_ids.add(opt_id)
        normalized_options.append(
            {"id": opt_id, "summary": summary, "tradeoffs": tradeoffs}
        )

    selected_option = str(payload.get("selected_option") or "").strip()
    if not selected_option:
        raise ValueError(
            f"selected_option must be non-empty ({DECISION_SCHEMA_HINT})"
        )
    if selected_option not in option_ids:
        raise ValueError(
            f"selected_option {selected_option!r} must match one of "
            f"{sorted(option_ids)} ({DECISION_SCHEMA_HINT})"
        )

    rationale_raw = payload.get("rationale")
    if not isinstance(rationale_raw, str) or not rationale_raw.strip():
        raise ValueError(
            f"rationale must be a non-empty string ({DECISION_SCHEMA_HINT})"
        )

    trigger = (
        str(payload.get("trigger") or "ARBITER_DECISION").strip() or "ARBITER_DECISION"
    )
    reported_location = str(payload.get("reported_location") or "").strip()
    symbol_raw = payload.get("symbol")
    symbol_val = (
        symbol_raw.strip()
        if isinstance(symbol_raw, str) and symbol_raw.strip()
        else None
    )
    category_raw = payload.get("category")
    category_val = (
        category_raw.strip()
        if isinstance(category_raw, str) and category_raw.strip()
        else None
    )
    _, embedded_symbol = _split_location_and_anchor(reported_location)

    if trigger.upper() == "FIX_LOOP" and not (
        symbol_val or embedded_symbol or category_val
    ):
        raise ValueError(
            "FIX_LOOP decisions require a non-empty 'symbol' (or #symbol anchor) or "
            f"'category' ({DECISION_SCHEMA_HINT})"
        )

    try:
        pivot_key = canonicalize_decision_pivot_key(
            epic_slug,
            stage,
            trigger=trigger,
            reported_location=reported_location,
            symbol=symbol_val,
            category=category_val,
            explicit_pivot=payload.get("pivot_key"),
        )
    except ValueError as exc:
        raise ValueError(f"{exc} ({DECISION_SCHEMA_HINT})") from exc

    round_raw = payload.get("round", 1)
    if isinstance(round_raw, bool):
        raise TypeError(
            f"round must be an integer, got {round_raw!r} ({DECISION_SCHEMA_HINT})"
        )
    if not isinstance(round_raw, int):
        try:
            round_num = int(round_raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"round must be an integer, got {round_raw!r} ({DECISION_SCHEMA_HINT})"
            ) from exc
    else:
        round_num = round_raw

    model_raw = payload.get("decided_by_model")
    model_val = (
        model_raw.strip() if isinstance(model_raw, str) and model_raw.strip() else None
    )

    sha_val: str | None = None
    if isinstance(commit_sha, str) and commit_sha.strip():
        sha_val = commit_sha.strip()
    elif (
        isinstance(payload.get("applied_commit_sha"), str)
        and payload["applied_commit_sha"].strip()
    ):
        sha_val = payload["applied_commit_sha"].strip()

    gap_raw = payload.get("contract_gap_note")
    gap_val = gap_raw.strip() if isinstance(gap_raw, str) and gap_raw.strip() else None

    return {
        "decision_id": "",
        "timestamp": _format_utc_iso(_utc_now(now_utc)),
        "epic_slug": epic_slug,
        "stage": stage,
        "round": round_num,
        "trigger": trigger,
        "reported_location": reported_location,
        "pivot_key": pivot_key,
        "decided_by_persona": REQUIRED_ARBITER_PERSONA,
        "decided_by_model": model_val,
        "options": normalized_options,
        "selected_option": selected_option,
        "rationale": rationale_raw.strip(),
        "contract_gap_note": gap_val,
        "applied_commit_sha": sha_val,
    }


def log_decision(
    root: Path,
    epic_slug: str,
    payload: Mapping[str, Any],
    *,
    commit_sha: str | None = None,
    now_utc: datetime | None = None,
    enforce_pivot_cap: bool = True,
) -> dict[str, Any]:
    """Validate and append a Role 2.1 decision with monotonic `FAD-<NN>` under `.full_auto.lock`."""
    norm_slug = _require_epic_slug(epic_slug)
    record = _validate_and_normalize_decision_payload(
        norm_slug, payload, commit_sha=commit_sha, now_utc=now_utc
    )

    primary_root = resolve_primary_repo_root(root)
    ledger_path = _decision_ledger_path(primary_root, norm_slug)

    with _full_auto_lock(primary_root):
        pending_state_update: dict[str, Any] | None = None
        if enforce_pivot_cap and record["trigger"].upper() == "FIX_LOOP":
            raw = _read_raw_state(primary_root)
            state = _default_state()
            state.update(raw)
            pivot_counts_raw = state.get("pivot_counts")
            pivot_counts: dict[str, int] = (
                {str(k): int(v) for k, v in pivot_counts_raw.items()}
                if isinstance(pivot_counts_raw, dict)
                else {}
            )
            pkey = str(record["pivot_key"])
            current = pivot_counts.get(pkey, 0)
            if current >= MAX_PIVOTS_PER_KEY:
                raise PivotExhaustedError(
                    f"PIVOT_EXHAUSTED_FIX_LOOP: structural pivot_key '{pkey}' already "
                    f"exhausted its +1 Root-Cause Pivot cap (count={current}); "
                    "disarm or escalate to Role 1.0"
                )
            pivot_counts[pkey] = current + 1
            state["pivot_counts"] = pivot_counts
            pending_state_update = state

        existing = _read_ledger_records(ledger_path)
        max_num = 0
        for row in existing:
            match = _DECISION_ID_RE.match(str(row.get("decision_id") or "").strip())
            if match:
                max_num = max(max_num, int(match.group(1)))
        record["decision_id"] = f"FAD-{max_num + 1:02d}"
        if pending_state_update is not None:
            _write_json_atomic(_state_path(primary_root), pending_state_update)
        _append_jsonl_synced(ledger_path, record)

    return record


def _matching_entry(
    records: Sequence[Mapping[str, Any]], trigger: str, reported_location: str
) -> dict[str, Any] | None:
    for row in records:
        if (
            row.get("trigger") == trigger
            and row.get("reported_location") == reported_location
        ):
            return dict(row)
    return None


def log_rule_entry(
    root: Path,
    epic_slug: str,
    *,
    trigger: str,
    rationale: str,
    reported_location: str,
    stage: str = "design_critic",
    round_num: int = 1,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Append a continuation decided by a rule as `FAD-<NN>`, or return the entry already logged for it."""
    norm_slug = _require_epic_slug(epic_slug)
    primary_root = resolve_primary_repo_root(root)
    ledger_path = _decision_ledger_path(primary_root, norm_slug)

    with _full_auto_lock(primary_root):
        existing = _read_ledger_records(ledger_path)
        logged = _matching_entry(existing, trigger, reported_location)
        if logged is not None:
            return logged
        max_num = 0
        for row in existing:
            match = _DECISION_ID_RE.match(str(row.get("decision_id") or "").strip())
            if match:
                max_num = max(max_num, int(match.group(1)))
        record: dict[str, Any] = {
            "decision_id": f"FAD-{max_num + 1:02d}",
            "timestamp": _format_utc_iso(_utc_now(now_utc)),
            "epic_slug": norm_slug,
            "stage": stage,
            "round": round_num,
            "trigger": trigger,
            "reported_location": reported_location,
            "pivot_key": compute_pivot_key(reported_location),
            "decided_by_persona": RULE_PERSONA,
            "decided_by_model": None,
            "options": [
                {
                    "id": "continue",
                    "summary": "Continue the run and keep the outcome on record",
                    "tradeoffs": "No human reads this design before tasks are written",
                },
                {
                    "id": "halt",
                    "summary": "Disarm Full Auto Mode and stop for Role 1.0",
                    "tradeoffs": "Stops the run for an outcome the rule lets pass",
                },
            ],
            "selected_option": "continue",
            "rationale": rationale.strip(),
            "contract_gap_note": None,
            "applied_commit_sha": None,
        }
        _append_jsonl_synced(ledger_path, record)

    return record


def has_rule_entry(
    root: Path, epic_slug: str, *, trigger: str, reported_location: str
) -> bool:
    """Report whether the epic's ledger holds an entry with this `trigger` and `reported_location`."""
    ledger_path = _decision_ledger_path(
        resolve_primary_repo_root(root), _require_epic_slug(epic_slug)
    )
    records = _read_ledger_records(ledger_path)
    return _matching_entry(records, trigger, reported_location) is not None


def apply_design_critic_outcome(
    root: Path,
    epic_slug: str,
    *,
    position: str | None,
    provider: str | None,
    design_sha: str,
    strongest_objection: str = "",
    overruled: bool = False,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Give the design critic's outcome its consequence: continue with an entry, or disarm and halt."""
    norm_slug = _require_epic_slug(epic_slug)
    location = f"design@{design_sha[:12]}"

    if position == "no-objection" or (position == "oppose" and overruled):
        return {"action": "continue", "decision_id": None}
    if position == "concerns":
        entry = log_rule_entry(
            root,
            norm_slug,
            trigger="DESIGN_CRITIC_CONCERNS",
            rationale=(
                f"The design critic ({provider}) has concerns about design {location}: "
                f"{strongest_objection} Continued by rule."
            ),
            reported_location=location,
            now_utc=now_utc,
        )
        return {"action": "continue", "decision_id": entry["decision_id"]}
    if position is None:
        entry = log_rule_entry(
            root,
            norm_slug,
            trigger="DESIGN_CRITIC_MISSING",
            rationale=(
                f"No design critic outcome is on record for design {location}. "
                "Continued by rule."
            ),
            reported_location=location,
            now_utc=now_utc,
        )
        return {"action": "continue", "decision_id": entry["decision_id"]}
    if position != "oppose":
        raise ValueError(f"Unknown design critic position: {position!r}")

    primary_root = resolve_primary_repo_root(root)
    disarmed = disarm_full_auto(root, reason="DESIGN_CRITIC_OPPOSE", now_utc=now_utc)
    message = (
        f"Full Auto Mode stopped: the design critic ({provider}) opposes design "
        f"{location} of epic '{norm_slug}'. Strongest objection: {strongest_objection} "
        'To overrule, run `run_external_review.py critic-decision --decision "<words>" '
        "--epic-dir <epic_dir>`, commit the record and re-arm with `/full-auto-on`."
    )
    if any(
        normalize_epic_slug(str(c)) for c in (disarmed.get("completed_epics") or [])
    ):
        report = render_decisions_report(primary_root, include_partial_recovery=True)
        message = f"{message}\n\n{report}"
    envelope = _load_state_envelope()
    envelope.update_epic_checkpoint(
        primary_root,
        norm_slug,
        {
            "event": "full_auto_design_critic_oppose",
            "persona": "orchestrator",
            "next_step": "DESIGN_CRITIC_OPPOSE",
        },
    )
    envelope.record_pending_decision(
        primary_root,
        norm_slug,
        message,
        kind="blocker",
        stage="full_auto_design_critic_oppose",
    )
    return {"action": "halt", "decision_id": None}


def apply_review_position_outcome(
    root: Path,
    epic_slug: str,
    *,
    kind: str,
    round_num: int,
    sha: str,
    position: str | None,
    critical_count: int,
    provider: str | None,
    strongest_objection: str = "",
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Enforce the ADR 0002 Anti-False-Oppose Guard on a merged Red-Team review round."""
    norm_slug = _require_epic_slug(epic_slug)
    sha_clean = (sha or "").strip()
    location = f"{kind}-round{round_num}@{sha_clean[:12]}"
    norm_pos = (position or "").strip().lower()

    if norm_pos in ("", "approve", "no-objection", "no objection"):
        return {"action": "continue", "decision_id": None}

    if norm_pos == "oppose" and critical_count >= 1:
        primary_root = resolve_primary_repo_root(root)
        disarmed = disarm_full_auto(
            root, reason="REVIEW_OPPOSE_CRITICAL", now_utc=now_utc
        )
        obj_text = strongest_objection.strip() or "none"
        message = (
            f"Full Auto Mode stopped: external Red-Team reviewer ({provider or 'unknown'}) "
            f"opposes {kind} round {round_num} ({location}) of epic '{norm_slug}' with "
            f"{critical_count} Critical finding(s). Strongest objection: {obj_text}. "
            "Resolve the Critical finding(s) and re-arm with `/full-auto-on`."
        )
        if any(
            normalize_epic_slug(str(c)) for c in (disarmed.get("completed_epics") or [])
        ):
            report = render_decisions_report(
                primary_root, include_partial_recovery=True
            )
            message = f"{message}\n\n{report}"
        envelope = _load_state_envelope()
        envelope.update_epic_checkpoint(
            primary_root,
            norm_slug,
            {
                "event": "full_auto_review_oppose_critical",
                "persona": "orchestrator",
                "next_step": "REVIEW_OPPOSE_CRITICAL",
            },
        )
        envelope.record_pending_decision(
            primary_root,
            norm_slug,
            message,
            kind="blocker",
            stage="full_auto_review_oppose_critical",
        )
        return {
            "action": "halt",
            "halt_code": "REVIEW_OPPOSE_CRITICAL",
            "decision_id": None,
        }

    if norm_pos in ("oppose", "concerns"):
        trigger = (
            "REVIEW_OPPOSE_NON_CRITICAL"
            if norm_pos == "oppose"
            else "REVIEW_CONCERNS_RECORDED"
        )
        stage_name = (
            "principal_review" if kind == "principal" else "cross_model_review"
        )
        obj_text = strongest_objection.strip() or "none"
        stance = "opposed with 0 Critical findings" if norm_pos == "oppose" else "recorded concerns"
        entry = log_rule_entry(
            root,
            norm_slug,
            trigger=trigger,
            rationale=(
                f"External Red-Team reviewer ({provider or 'unknown'}) {stance} on "
                f"{kind} round {round_num} ({location}): {obj_text} Continued by rule."
            ),
            reported_location=location,
            stage=stage_name,
            round_num=round_num,
            now_utc=now_utc,
        )
        return {"action": "continue", "decision_id": entry["decision_id"]}

    raise ValueError(f"Unknown review position: {position!r}")


def bind_decision_sha(
    root: Path,
    epic_slug: str,
    decision_id: str,
    commit_sha: str,
) -> dict[str, Any]:
    """Atomically bind `applied_commit_sha` onto an existing decision record under `.full_auto.lock`."""
    norm_slug = _require_epic_slug(epic_slug)
    dec_id = decision_id.strip()
    sha = commit_sha.strip()
    if not dec_id:
        raise ValueError("decision_id must be non-empty")
    if not sha:
        raise ValueError("commit_sha must be non-empty")

    primary_root = resolve_primary_repo_root(root)
    ledger_path = _decision_ledger_path(primary_root, norm_slug)

    with _full_auto_lock(primary_root):
        if not ledger_path.is_file():
            raise ValueError(
                f"Decision ledger not found for epic {norm_slug!r}: {ledger_path}"
            )
        records = _read_ledger_records(ledger_path)
        updated: dict[str, Any] | None = None
        for row in records:
            if str(row.get("decision_id") or "").strip() == dec_id:
                row["applied_commit_sha"] = sha
                updated = copy.deepcopy(row)
                break
        if updated is None:
            raise ValueError(f"Decision ID {dec_id!r} not found in {ledger_path.name}")
        _write_jsonl_atomic(ledger_path, records)

    return updated


def complete_epic(
    root: Path,
    epic_slug: str,
    *,
    stacked_child: str | None = None,
    stacked_base: str | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Record an epic as Gate-4-complete and auto-disarm once all `target_epics` finish."""
    norm_slug = _require_epic_slug(epic_slug)
    if (stacked_child is None) != (stacked_base is None):
        raise ValueError("stacked_child and stacked_base must be provided together")

    norm_child: str | None = None
    clean_stacked_base: str | None = None
    if stacked_child is not None and stacked_base is not None:
        norm_child = _require_epic_slug(stacked_child)
        clean_stacked_base = stacked_base.strip()
        if not clean_stacked_base:
            raise ValueError("stacked_base must be non-empty")

    now = _utc_now(now_utc)
    primary_root = resolve_primary_repo_root(root)

    with _full_auto_lock(primary_root):
        raw = _read_raw_state(primary_root)
        targets = _normalized_targets(raw)
        if not targets:
            raise ValueError(
                "Cannot complete epic while target_epics is empty "
                "(run bind-epic or arm with --epics first)"
            )
        if norm_slug not in set(targets):
            raise ValueError(f"Epic {norm_slug!r} is not in target_epics {targets!r}")
        if raw.get("armed") is not True:
            raise ValueError(
                "Full Auto Mode is not armed; cannot complete epic "
                f"(disarmed_reason={raw.get('disarmed_reason')!r})"
            )

        state = _default_state()
        state.update(raw)
        state["target_epics"] = targets

        completed_raw = state.get("completed_epics")
        completed: list[str] = []
        if isinstance(completed_raw, list):
            for item in completed_raw:
                norm_item = normalize_epic_slug(str(item))
                if norm_item and norm_item not in completed:
                    completed.append(norm_item)
        if norm_slug not in completed:
            completed.append(norm_slug)
        state["completed_epics"] = completed

        if norm_child is not None and clean_stacked_base is not None:
            stacked_raw = state.get("stacked_bases")
            stacked_bases: dict[str, str] = (
                {str(k): str(v) for k, v in stacked_raw.items()}
                if isinstance(stacked_raw, dict)
                else {}
            )
            stacked_bases[norm_child] = clean_stacked_base
            state["stacked_bases"] = stacked_bases

        if set(completed) >= set(targets):
            state["armed"] = False
            state["disarmed_at"] = _format_utc_iso(now)
            state["disarmed_reason"] = "gate5_reached"

        _write_json_atomic(_state_path(primary_root), state)
        return copy.deepcopy(state)


def _discover_ledger_epics(primary_root: Path) -> list[str]:
    state_dir = _state_dir(primary_root)
    if not state_dir.is_dir():
        return []
    found: list[str] = []
    for path in sorted(
        state_dir.glob(f"{DECISION_FILE_PREFIX}*{DECISION_FILE_SUFFIX}")
    ):
        name = path.name
        slug_part = name[len(DECISION_FILE_PREFIX) : -len(DECISION_FILE_SUFFIX)]
        norm = normalize_epic_slug(slug_part)
        if norm and norm not in found:
            found.append(norm)
    return found


def _inspect_gate4_receipt(
    primary_root: Path, epic_slug: str
) -> tuple[str | None, str | None]:
    """Read-only lookup of a completed epic's worktree path and Gate 4 receipt SHA."""
    variants = [epic_slug, epic_slug.replace("-", "_")]
    for variant in variants:
        wt_path = primary_root / ".worktrees" / variant
        receipt = wt_path / "build" / "quality" / "gate4_receipt.json"
        if not receipt.is_file():
            continue
        try:
            data = json.loads(receipt.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            sha = str(
                data.get("repository_sha") or data.get("candidate_sha") or ""
            ).strip()
            return str(wt_path), (sha or None)
    return None, None


def render_decisions_report(
    root: Path,
    *,
    epics: Sequence[str] | None = None,
    include_partial_recovery: bool = False,
) -> str:
    """Render Markdown audit sections for Role 2.1 decisions and optional partial queue recovery."""
    primary_root = resolve_primary_repo_root(root)
    raw = _read_raw_state(primary_root)

    selected_epics: list[str] = []
    if epics is not None:
        for raw_epic in epics:
            norm = normalize_epic_slug(str(raw_epic))
            if norm and norm not in selected_epics:
                selected_epics.append(norm)
    else:
        for bucket in (raw.get("target_epics") or [], raw.get("completed_epics") or []):
            if isinstance(bucket, list):
                for item in bucket:
                    norm = normalize_epic_slug(str(item))
                    if norm and norm not in selected_epics:
                        selected_epics.append(norm)
        if not selected_epics:
            selected_epics = _discover_ledger_epics(primary_root)

    lines: list[str] = ["## Autonomous Circuit-Breaker Decisions", ""]
    total_decisions = 0
    decisions_by_epic: dict[str, list[dict[str, Any]]] = {}

    for slug in selected_epics:
        records = _read_ledger_records(_decision_ledger_path(primary_root, slug))
        decisions_by_epic[slug] = records
        if not records:
            continue
        total_decisions += len(records)
        lines.append(f"### Epic: `{slug}`")
        lines.append("")
        for rec in records:
            dec_id = str(rec.get("decision_id") or "FAD-??")
            trigger = str(rec.get("trigger") or "UNSPECIFIED")
            stage = str(rec.get("stage") or "unknown")
            round_num = rec.get("round", "?")
            location = str(rec.get("reported_location") or "n/a")
            pivot_key = str(rec.get("pivot_key") or "n/a")
            persona = str(rec.get("decided_by_persona") or REQUIRED_ARBITER_PERSONA)
            model = str(rec.get("decided_by_model") or "unspecified")
            selected_opt = str(rec.get("selected_option") or "?")
            rationale = str(rec.get("rationale") or "")
            sha = str(rec.get("applied_commit_sha") or "pending")
            gap_note = rec.get("contract_gap_note")

            lines.append(
                f"- **{dec_id}** (`{trigger}`, stage `{stage}`, round `{round_num}`, "
                f"commit `{sha}`)"
            )
            lines.append(f"  - Location: `{location}` | Pivot key: `{pivot_key}`")
            lines.append(f"  - Arbiter: `{persona}` (`{model}`)")
            lines.append("  - Options evaluated:")
            for opt in rec.get("options") or []:
                if isinstance(opt, Mapping):
                    oid = str(opt.get("id") or "?")
                    summary = str(opt.get("summary") or "")
                    tradeoffs = str(opt.get("tradeoffs") or "")
                    suffix = f" — {tradeoffs}" if tradeoffs else ""
                    lines.append(f"    - **{oid}**: {summary}{suffix}")
            lines.append(f"  - Selected option: **{selected_opt}**")
            lines.append(f"  - Rationale: {rationale}")
            if gap_note:
                lines.append(f"  - Contract gap note: {gap_note}")
        lines.append("")

    if total_decisions == 0:
        lines.append("- None (no autonomous circuit-breaker rulings were recorded).")
        lines.append("")

    completed_raw = raw.get("completed_epics")
    completed_epics = (
        [
            normalize_epic_slug(str(c))
            for c in completed_raw
            if normalize_epic_slug(str(c))
        ]
        if isinstance(completed_raw, list)
        else []
    )
    if include_partial_recovery and completed_epics:
        base_branch = str(raw.get("base_branch") or DEFAULT_BASE_BRANCH)
        stacked_raw = raw.get("stacked_bases")
        stacked_bases: dict[str, Any] = (
            stacked_raw if isinstance(stacked_raw, dict) else {}
        )
        lines.append("## Ready-to-Land Completed Epics (Partial Queue Recovery)")
        lines.append("")
        lines.append(
            "The following parent epic(s) already passed Gate 4 and may be approved at "
            f"Gate 5 and landed independently onto `{base_branch}` immediately:"
        )
        lines.append("")
        for slug in completed_epics:
            epic_base = str(stacked_bases.get(slug) or base_branch)
            wt_path, receipt_sha = _inspect_gate4_receipt(primary_root, slug)
            epic_decisions = decisions_by_epic.get(slug)
            if epic_decisions is None:
                epic_decisions = _read_ledger_records(
                    _decision_ledger_path(primary_root, slug)
                )
            sha_label = receipt_sha or "unrecorded"
            wt_label = wt_path or f".worktrees/{slug}"
            lines.append(
                f"- **`{slug}`** (`epic/{slug}` -> `{epic_base}`): Gate 4 SHA `{sha_label}`, "
                f"worktree `{wt_label}`, autonomous decisions: {len(epic_decisions)}"
            )
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def get_full_auto_status(
    root: Path,
    *,
    epic_slug: str | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Build a read-only structured status snapshot for CLI and diagnostics."""
    primary_root = resolve_primary_repo_root(root)
    path = _state_path(primary_root)
    raw = _read_raw_state(primary_root)
    now = _utc_now(now_utc)

    raw_armed = raw.get("armed") is True
    expires_at = _parse_iso_utc(raw.get("expires_at"))
    ttl_expired = bool(raw_armed and (expires_at is None or now >= expires_at))
    effective_armed = bool(raw_armed and not ttl_expired)
    remaining_seconds = (
        max(0.0, (expires_at - now).total_seconds())
        if (effective_armed and expires_at)
        else 0.0
    )

    decision_counts: dict[str, int] = {}
    for slug in _discover_ledger_epics(primary_root):
        decision_counts[slug] = len(
            _read_ledger_records(_decision_ledger_path(primary_root, slug))
        )

    status: dict[str, Any] = {
        "primary_root": str(primary_root),
        "state_path": str(path),
        "exists": path.is_file(),
        "armed": effective_armed,
        "raw_armed": raw_armed,
        "ttl_expired": ttl_expired,
        "remaining_ttl_seconds": round(remaining_seconds, 2),
        "armed_at": raw.get("armed_at"),
        "expires_at": raw.get("expires_at"),
        "armed_by_profile": raw.get("armed_by_profile"),
        "base_branch": raw.get("base_branch"),
        "bootstrap_stage1_wildcard": bool(raw.get("bootstrap_stage1_wildcard", False)),
        "target_epics": _normalized_targets(raw),
        "completed_epics": list(raw.get("completed_epics") or []),
        "stacked_bases": dict(raw.get("stacked_bases") or {}),
        "pivot_counts": dict(raw.get("pivot_counts") or {}),
        "arbiter_extra_round_used": dict(raw.get("arbiter_extra_round_used") or {}),
        "disarmed_at": raw.get("disarmed_at"),
        "disarmed_reason": raw.get("disarmed_reason"),
        "decision_counts": decision_counts,
        "total_decisions": sum(decision_counts.values()),
    }
    if epic_slug is not None:
        status["queried_epic"] = normalize_epic_slug(epic_slug)
        status["armed_for_epic"] = is_full_auto_armed(
            primary_root, epic_slug, allow_stage1_wildcard=False, now_utc=now
        )
    return status


def _parse_csv_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [part.strip() for part in raw.split(",") if part.strip()]


def _build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--root",
        type=Path,
        default=None,
        help="Repository or worktree path (defaults to current working directory).",
    )

    parser = argparse.ArgumentParser(
        prog="d3nexus full-auto",
        description="Lock-safe Full Auto Mode state engine and Role 2.1 Decision Ledger CLI.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_on = sub.add_parser("on", parents=[common], help="Arm Full Auto Mode.")
    p_on.add_argument(
        "--epics",
        default=None,
        help="Comma-separated list of target epic slugs.",
    )
    p_on.add_argument(
        "--stage1-bootstrap",
        action="store_true",
        help="Arm Stage 1 wildcard mode until bind-epic locks the resolved slug.",
    )
    p_on.add_argument(
        "--base",
        dest="base_branch",
        default=None,
        help=(
            "Base branch for independent epics "
            f"(default: preserve existing on re-arm, else {DEFAULT_BASE_BRANCH})."
        ),
    )
    p_on.add_argument(
        "--for",
        dest="ttl_hours",
        type=float,
        default=DEFAULT_TTL_HOURS,
        help=f"TTL in hours before automatic TTL_EXPIRED Hard-Halt (default: {DEFAULT_TTL_HOURS}).",
    )
    p_on.add_argument(
        "--profile", default=None, help="Optional armed_by_profile label."
    )
    p_on.add_argument(
        "--json", dest="as_json", action="store_true", help="Emit JSON output."
    )

    p_bind = sub.add_parser(
        "bind-epic",
        parents=[common],
        help="Lock a Stage 1 wildcard session onto a concrete epic slug.",
    )
    p_bind.add_argument("--epic", required=True, help="Concrete epic slug to bind.")
    p_bind.add_argument(
        "--json", dest="as_json", action="store_true", help="Emit JSON output."
    )

    p_off = sub.add_parser(
        "off", parents=[common], help="Disarm Full Auto Mode immediately."
    )
    p_off.add_argument(
        "--reason",
        default="manual_off",
        help="Human or system reason recorded in disarmed_reason.",
    )
    p_off.add_argument(
        "--json", dest="as_json", action="store_true", help="Emit JSON output."
    )

    p_status = sub.add_parser(
        "status", parents=[common], help="Inspect Full Auto Mode state."
    )
    p_status.add_argument(
        "--epic", default=None, help="Optional epic slug to query armed status."
    )
    p_status.add_argument(
        "--json", dest="as_json", action="store_true", help="Emit JSON output."
    )

    p_log = sub.add_parser(
        "log-decision",
        parents=[common],
        help="Validate and append a Role 2.1 Circuit-Breaker decision.",
    )
    p_log.add_argument("--epic", required=True, help="Target epic slug.")
    p_log.add_argument(
        "--stage",
        default=None,
        help=(
            "Canonical lifecycle stage when omitted from JSON "
            f"(one of: {', '.join(ALLOWED_DECISION_STAGES)})."
        ),
    )
    p_log.add_argument(
        "--from-json",
        default="-",
        help="Path to JSON payload file, or '-' to read from stdin (default: '-').",
    )
    p_log.add_argument(
        "--commit-sha", default=None, help="Optional applied commit SHA."
    )

    p_sha = sub.add_parser(
        "bind-sha",
        parents=[common],
        help="Atomically bind a commit SHA onto a logged FAD-<NN> decision.",
    )
    p_sha.add_argument("--epic", required=True, help="Target epic slug.")
    p_sha.add_argument(
        "--decision-id", required=True, help="Decision ID (e.g., FAD-01)."
    )
    p_sha.add_argument("--commit-sha", required=True, help="Applied commit SHA.")

    p_comp = sub.add_parser(
        "complete-epic",
        parents=[common],
        help="Mark an epic Gate-4-complete and auto-disarm on queue completion.",
    )
    p_comp.add_argument("--epic", required=True, help="Completed epic slug.")
    p_comp.add_argument(
        "--stacked-child",
        default=None,
        help="Optional downstream stacked child epic slug.",
    )
    p_comp.add_argument(
        "--stacked-base",
        default=None,
        help="Optional stacked base branch ref for --stacked-child.",
    )

    p_rep = sub.add_parser(
        "render-report",
        parents=[common],
        help="Render Markdown Autonomous Circuit-Breaker Decisions report.",
    )
    p_rep.add_argument(
        "--epics",
        default=None,
        help="Optional comma-separated epic slugs to render.",
    )
    p_rep.add_argument(
        "--include-partial-recovery",
        action="store_true",
        help="Append Ready-to-Land Completed Epics section when completed_epics is non-empty.",
    )

    return parser


def _load_json_payload(source: str) -> dict[str, Any]:
    if source == "-":
        raw_text = sys.stdin.read()
    else:
        raw_text = Path(source).read_text(encoding="utf-8")
    data = json.loads(raw_text)
    if not isinstance(data, dict):
        raise TypeError(
            f"Decision JSON payload must be a JSON object ({DECISION_SCHEMA_HINT})"
        )
    return data


def _print_json(data: Mapping[str, Any]) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def cmd_log_decision(args: argparse.Namespace, root: Path) -> int:
    """Execute the `log-decision` CLI subcommand with canonical stage & pivot cap enforcement."""
    try:
        payload = _load_json_payload(args.from_json)
        cli_stage = getattr(args, "stage", None)
        if cli_stage is not None and not str(payload.get("stage") or "").strip():
            payload["stage"] = cli_stage
        record = log_decision(root, args.epic, payload, commit_sha=args.commit_sha)
    except PivotExhaustedError as exc:
        sys.stderr.write(f"full-auto error: {exc}\n")
        return 2
    except (ValueError, TypeError, json.JSONDecodeError, OSError) as exc:
        sys.stderr.write(f"full-auto error: {exc}\n")
        return 2
    _print_json(record)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    root = args.root if args.root is not None else Path.cwd()

    try:
        if args.command == "on":
            epics = _parse_csv_list(args.epics)
            state = arm_full_auto(
                root,
                epics=epics,
                stage1_bootstrap=args.stage1_bootstrap,
                base_branch=args.base_branch,
                ttl_hours=args.ttl_hours,
                armed_by_profile=args.profile,
            )
            if args.as_json:
                _print_json(state)
            else:
                mode_label = (
                    "stage1-bootstrap"
                    if state["bootstrap_stage1_wildcard"]
                    else ", ".join(state["target_epics"])
                )
                print(
                    f"[FULL-AUTO] ARMED ({mode_label}) | base={state['base_branch']} | "
                    f"expires_at={state['expires_at']}"
                )
            return 0

        if args.command == "bind-epic":
            state = bind_stage1_epic(root, args.epic)
            if args.as_json:
                _print_json(state)
            else:
                print(
                    f"[FULL-AUTO] Bound Stage 1 session to epic: {state['target_epics'][0]}"
                )
            return 0

        if args.command == "off":
            state = disarm_full_auto(root, reason=args.reason)
            if args.as_json:
                _print_json(state)
            else:
                print(
                    f"[FULL-AUTO] DISARMED | reason={state['disarmed_reason']} | "
                    f"disarmed_at={state['disarmed_at']}"
                )
            return 0

        if args.command == "status":
            status = get_full_auto_status(root, epic_slug=args.epic)
            if args.as_json:
                _print_json(status)
            else:
                state_word = "ARMED" if status["armed"] else "DISARMED"
                print(
                    f"[FULL-AUTO] {state_word} | targets={status['target_epics']} | "
                    f"completed={status['completed_epics']} | "
                    f"decisions={status['total_decisions']} | "
                    f"reason={status['disarmed_reason']}"
                )
            return 0

        if args.command == "log-decision":
            return cmd_log_decision(args, root)

        if args.command == "bind-sha":
            record = bind_decision_sha(
                root, args.epic, args.decision_id, args.commit_sha
            )
            _print_json(record)
            return 0

        if args.command == "complete-epic":
            state = complete_epic(
                root,
                args.epic,
                stacked_child=args.stacked_child,
                stacked_base=args.stacked_base,
            )
            _print_json(state)
            return 0

        if args.command == "render-report":
            epics_arg = _parse_csv_list(args.epics) if args.epics is not None else None
            report = render_decisions_report(
                root,
                epics=epics_arg,
                include_partial_recovery=args.include_partial_recovery,
            )
            sys.stdout.write(report)
            return 0

    except (ValueError, TypeError, json.JSONDecodeError, OSError) as exc:
        sys.stderr.write(f"full-auto error: {exc}\n")
        return 2

    return 2


if __name__ == "__main__":
    sys.exit(main())
