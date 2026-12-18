#!/usr/bin/env python3
"""Per-epic token report built from Claude Code transcripts and the dispatch ledger.

Reads `<projects dir>/<project dir>/<session id>.jsonl`, attributes each session to an epic by
the `cwd` of its first line, and writes counts (never transcript text) by role and persona to
`<root>/.devtool/epic/<epic>/token_report.json`.

A session whose tool inputs name two epics is attributed to both; the report does not split it
beyond the report window.
"""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
import json
import os
from pathlib import Path
import re
import statistics
import sys
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import _state_envelope  # noqa: E402

SCHEMA_VERSION = 1
UNATTRIBUTED = "unattributed"


@dataclass(frozen=True)
class _Call:
    when: datetime | None
    context: int
    cache_read: int
    cache_write: int
    uncached: int
    output: int


@dataclass
class _Session:
    session_id: str
    cwd: Path | None = None
    first_ts: datetime | None = None
    names_epic: bool = False
    skipped: int = 0
    calls: list[_Call] = field(default_factory=list)


@dataclass
class _Block:
    """Counters over the sessions added to it."""

    sessions: int = 0
    calls: int = 0
    cache_read: int = 0
    cache_write: int = 0
    uncached: int = 0
    output: int = 0
    context_sum: int = 0
    peak: int = 0
    first_contexts: list[int] = field(default_factory=list)

    def add(self, calls: Sequence[_Call]) -> None:
        self.sessions += 1
        self.calls += len(calls)
        for call in calls:
            self.cache_read += call.cache_read
            self.cache_write += call.cache_write
            self.uncached += call.uncached
            self.output += call.output
            self.context_sum += call.context
            self.peak = max(self.peak, call.context)
        if calls:
            self.first_contexts.append(calls[0].context)

    def as_dict(self) -> dict[str, int]:
        return {
            "sessions": self.sessions,
            "calls": self.calls,
            "cache_read_tokens": self.cache_read,
            "cache_write_tokens": self.cache_write,
            "input_tokens": self.uncached,
            "output_tokens": self.output,
            "mean_context": self.context_sum // self.calls if self.calls else 0,
            "peak_context": self.peak,
        }

    def first_call_context_median(self) -> int:
        return int(statistics.median(self.first_contexts)) if self.first_contexts else 0


def default_projects_dir() -> Path:
    """Return `$CLAUDE_CONFIG_DIR/projects` when the variable is set, else `~/.claude/projects`."""
    config = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(config) / "projects" if config else Path.home() / ".claude" / "projects"


def _normal_slug(slug: str) -> str:
    return slug.replace("-", "_")


def _ledger_window(root: Path, epic: str) -> tuple[datetime | None, datetime | None]:
    """Return the first and last gate ledger record of `epic`, or `(None, None)` without one."""
    try:
        text = (root / ".devtool" / "GATE_LEDGER.md").read_text(
            encoding="utf-8", errors="replace"
        )
    except OSError:
        return None, None
    wanted = _normal_slug(epic)
    stamps: list[datetime] = []
    for line in text.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 2 or _normal_slug(cells[1]) != wanted:
            continue
        stamp = _state_envelope._parse_iso_datetime(cells[0])
        if stamp is not None:
            stamps.append(stamp)
    return (min(stamps), max(stamps)) if stamps else (None, None)


def _read_dispatches(root: Path, epic: str) -> list[dict[str, Any]]:
    """Return the dispatch ledger records of `epic` that name a persona and a CLI."""
    slug = _state_envelope._sanitize_epic_slug(epic)
    path = root / ".devtool" / "logs" / f"dispatch_{slug}.jsonl"
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    records: list[dict[str, Any]] = []
    for line in text.splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if (
            isinstance(record, dict)
            and isinstance(record.get("cli"), str)
            and isinstance(record.get("persona"), str)
        ):
            records.append(record)
    return records


def _covering_persona(
    dispatches: Sequence[Mapping[str, Any]], session: _Session
) -> str:
    """Return the persona of the dispatch that was running in the session's cwd at its first timestamp."""
    if session.cwd is None or session.first_ts is None:
        return UNATTRIBUTED
    cwd = session.cwd.resolve()
    for record in dispatches:
        start = _state_envelope._parse_iso_datetime(record.get("ts_start"))
        end = _state_envelope._parse_iso_datetime(record.get("ts_end"))
        where = record.get("cwd")
        if start is None or end is None or not isinstance(where, str):
            continue
        if Path(where).resolve() == cwd and start <= session.first_ts <= end:
            return str(record["persona"])
    return UNATTRIBUTED


def _not_measured(dispatches: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Count the dispatches of CLIs whose tokens this report cannot read."""
    counts = Counter(
        (str(r["cli"]), str(r["persona"])) for r in dispatches if r["cli"] != "claude"
    )
    return [
        {"cli": cli, "persona": persona, "dispatches": number}
        for (cli, persona), number in sorted(counts.items())
    ]


def _safe_nonneg_float(value: object) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return max(0.0, float(value))
    return 0.0


def _dispatch_concurrency(dispatches: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Compute per-attempt execution concurrency and queue-wait metrics from dispatch ledger rows."""
    count = 0
    queued: list[float] = []
    intervals: list[tuple[float, float]] = []

    for row in dispatches:
        if "exec_intervals" in row and isinstance(row["exec_intervals"], list):
            count += 1
            queued.append(_safe_nonneg_float(row.get("queued_seconds")))
            for item in row["exec_intervals"]:
                if not isinstance(item, (list, tuple)) or len(item) != 2:
                    continue
                s_dt = _state_envelope._parse_iso_datetime(item[0])
                e_dt = _state_envelope._parse_iso_datetime(item[1])
                if s_dt is not None and e_dt is not None and e_dt >= s_dt:
                    intervals.append((s_dt.timestamp(), e_dt.timestamp()))
            continue
        raw_start = row.get("ts_exec_start") or row.get("ts_start")
        raw_end = row.get("ts_end")
        s_dt = _state_envelope._parse_iso_datetime(raw_start)
        e_dt = _state_envelope._parse_iso_datetime(raw_end)
        if s_dt is None or e_dt is None or e_dt < s_dt:
            continue
        count += 1
        queued.append(_safe_nonneg_float(row.get("queued_seconds")))
        intervals.append((s_dt.timestamp(), e_dt.timestamp()))

    q_total = round(sum(queued), 3)
    q_max = round(max(queued), 3) if queued else 0.0
    if not intervals:
        return {
            "dispatches": count,
            "queued_seconds_total": q_total,
            "queued_seconds_max": q_max,
            "peak_concurrency": 0,
            "time_weighted_concurrency": 0.0,
            "share_with_two_or_more": 0.0,
        }

    positive = [(s, e) for s, e in intervals if e > s]
    if not positive:
        return {
            "dispatches": count,
            "queued_seconds_total": q_total,
            "queued_seconds_max": q_max,
            "peak_concurrency": 1,
            "time_weighted_concurrency": 0.0,
            "share_with_two_or_more": 0.0,
        }

    events = sorted(
        [(s, 1) for s, _e in positive] + [(e, -1) for _s, e in positive],
        key=lambda ev: (ev[0], ev[1]),
    )
    first, last = events[0][0], events[-1][0]
    span = last - first
    two_or_more = 0.0
    peak = active = 0
    for (when, delta), (next_when, _d) in zip(events, events[1:], strict=False):
        active += delta
        peak = max(peak, active)
        length = next_when - when
        if active >= 2:
            two_or_more += length
    worker_sec = sum(e - s for s, e in positive)
    return {
        "dispatches": count,
        "queued_seconds_total": q_total,
        "queued_seconds_max": q_max,
        "peak_concurrency": peak,
        "time_weighted_concurrency": round(worker_sec / span, 4) if span > 0 else 0.0,
        "share_with_two_or_more": round(two_or_more / span, 4) if span > 0 else 0.0,
    }


def _strings(value: object) -> Iterator[str]:
    """Yield every string nested in a JSON value."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _names_epic(content: object, pattern: re.Pattern[str]) -> bool:
    """Return True when a tool call in message content carries an `--epic <slug>` argument."""
    if not isinstance(content, list):
        return False
    return any(
        isinstance(item, dict)
        and item.get("type") == "tool_use"
        and any(pattern.search(text) for text in _strings(item.get("input")))
        for item in content
    )


def _ingest_line(
    session: _Session, seen: set[str], pattern: re.Pattern[str], raw: str
) -> None:
    """Fold one transcript line into `session`: its cwd, first timestamp, epic mentions and call."""
    raw = raw.strip()
    if not raw:
        return
    try:
        entry = json.loads(raw)
    except ValueError:
        entry = None
    if not isinstance(entry, dict):
        session.skipped += 1
        return
    stamp = _state_envelope._parse_iso_datetime(entry.get("timestamp"))
    if session.first_ts is None:
        session.first_ts = stamp
    cwd = entry.get("cwd")
    if session.cwd is None and isinstance(cwd, str) and cwd:
        session.cwd = Path(cwd)
    message = entry.get("message")
    if not isinstance(message, dict):
        return
    if not session.names_epic:
        session.names_epic = _names_epic(message.get("content"), pattern)
    usage = message.get("usage")
    if message.get("role") != "assistant" or not isinstance(usage, dict):
        return
    message_id = message.get("id")
    if isinstance(message_id, str):
        if message_id in seen:
            return
        seen.add(message_id)
    uncached = _state_envelope._safe_int(usage.get("input_tokens"))
    cache_read = _state_envelope._safe_int(usage.get("cache_read_input_tokens"))
    cache_write = _state_envelope._safe_int(usage.get("cache_creation_input_tokens"))
    session.calls.append(
        _Call(
            when=stamp,
            context=uncached + cache_read + cache_write,
            cache_read=cache_read,
            cache_write=cache_write,
            uncached=uncached,
            output=_state_envelope._safe_int(usage.get("output_tokens")),
        )
    )


def _read_session(path: Path, pattern: re.Pattern[str]) -> _Session | None:
    """Read one transcript file; an unreadable file yields no session."""
    session = _Session(session_id=path.stem)
    seen: set[str] = set()
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            for raw in handle:
                _ingest_line(session, seen, pattern, raw)
    except OSError:
        return None
    return session


def _in_epic_worktree(cwd: Path, root: Path, epic: str) -> bool:
    """Return True when cwd is `<root>/.worktrees/<epic>` or one of its `-slot-<n>` mounts."""
    resolved = cwd.resolve()
    return resolved.parent == root / ".worktrees" and bool(
        re.fullmatch(re.escape(epic) + r"(?:-slot-\d+)?", resolved.name)
    )


def _role_of(session: _Session, root: Path, epic: str, explicit: bool) -> str | None:
    """Return `headless`, `orchestrator`, or None when the session belongs to no part of the epic."""
    cwd = session.cwd
    if cwd is not None and _in_epic_worktree(cwd, root, epic):
        return "headless"
    if explicit:
        return "orchestrator"
    if cwd is not None and cwd.resolve() == root and session.names_epic:
        return "orchestrator"
    return None


def _in_window(
    when: datetime | None, since: datetime | None, until: datetime | None
) -> bool:
    if since is None and until is None:
        return True
    if when is None:
        return False
    return (since is None or since <= when) and (until is None or when <= until)


def build_report(
    epic: str,
    root: Path,
    projects_dir: Path,
    sessions: Sequence[str],
    since: datetime | None,
    until: datetime | None,
) -> dict[str, Any]:
    """Build the report for `epic`; `since` and `until` override the gate ledger window bounds."""
    root = root.resolve()
    explicit_ids = set(sessions)
    ledger_since, ledger_until = _ledger_window(root, epic)
    window_since = since if since is not None else ledger_since
    window_until = until if until is not None else ledger_until
    pattern = re.compile(
        r"""--epic[ =]['"]?""" + re.escape(epic) + r"(?![A-Za-z0-9_-])"
    )
    dispatches = _read_dispatches(root, epic)

    roles = {"orchestrator": _Block(), "headless": _Block()}
    personas: dict[str, _Block] = {}
    totals = _Block()
    skipped_lines = 0
    paths = sorted(projects_dir.glob("*/*.jsonl")) if projects_dir.is_dir() else []
    for path in paths:
        session = _read_session(path, pattern)
        if session is None:
            continue
        explicit = session.session_id in explicit_ids
        role = _role_of(session, root, epic, explicit)
        if role is None:
            continue
        low, high = (since, until) if explicit else (window_since, window_until)
        calls = [call for call in session.calls if _in_window(call.when, low, high)]
        if not calls and not explicit:
            continue
        roles[role].add(calls)
        totals.add(calls)
        skipped_lines += session.skipped
        if role == "headless":
            persona = _covering_persona(dispatches, session)
            personas.setdefault(persona, _Block()).add(calls)

    headless = {
        **roles["headless"].as_dict(),
        "first_call_context_median": roles["headless"].first_call_context_median(),
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "epic": epic,
        "window": {
            "since": window_since.isoformat() if window_since else None,
            "until": window_until.isoformat() if window_until else None,
        },
        "totals": totals.as_dict(),
        "roles": {
            "orchestrator": roles["orchestrator"].as_dict(),
            "headless": headless,
        },
        "personas": {name: personas[name].as_dict() for name in sorted(personas)},
        "not_measured": _not_measured(dispatches),
        "dispatch_concurrency": _dispatch_concurrency(dispatches),
        "skipped_lines": skipped_lines,
        "reason": None if totals.sessions else "no_transcripts",
    }


def _iso_argument(value: str) -> datetime:
    parsed = _state_envelope._parse_iso_datetime(value)
    if parsed is None:
        raise argparse.ArgumentTypeError(f"not an ISO 8601 timestamp: {value!r}")
    return parsed


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Write a per-epic token report from Claude Code transcripts.",
        epilog=(
            "A session whose tool inputs name two epics is attributed to both; "
            "the report does not split it beyond the window."
        ),
    )
    parser.add_argument("--epic", required=True, help="epic slug")
    parser.add_argument("--root", type=Path, default=Path("."), help="repository root")
    parser.add_argument(
        "--projects-dir",
        type=Path,
        help="transcript store (default: $CLAUDE_CONFIG_DIR/projects, else ~/.claude/projects)",
    )
    parser.add_argument(
        "--session",
        action="append",
        default=[],
        help="session id to attribute wherever its file is found (repeatable)",
    )
    parser.add_argument("--since", type=_iso_argument, help="override the window start")
    parser.add_argument("--until", type=_iso_argument, help="override the window end")
    parser.add_argument(
        "--out",
        type=Path,
        help="report path (default: <root>/.devtool/epic/<epic>/token_report.json)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    for session_id in args.session:
        if not session_id or any(bad in session_id for bad in ("/", "\\", "..")):
            print(f"invalid session id: {session_id!r}", file=sys.stderr)
            return 2
    root = args.root.resolve()
    report = build_report(
        args.epic,
        root,
        args.projects_dir or default_projects_dir(),
        args.session,
        args.since,
        args.until,
    )
    out = args.out or root / ".devtool" / "epic" / args.epic / "token_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    totals = report["totals"]
    print(f"Report: {out}")
    print(
        f"Token report: sessions={totals['sessions']} calls={totals['calls']} "
        f"cache_read={totals['cache_read_tokens']} mean_context={totals['mean_context']} "
        f"peak_context={totals['peak_context']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
