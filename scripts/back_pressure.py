#!/usr/bin/env python3
"""Count finished epics awaiting Role 1.0 review and enforce queue back-pressure.

Standard library only plus sibling modules in `scripts/`. Reads the primary checkout's
charter, gate ledger, HLD status lines, Full Auto state, and release log without ever
mutating the ledger or pending decisions.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

_KIT_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_KIT_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_KIT_SCRIPTS_DIR))

import full_auto_mode  # noqa: E402
import project_charter  # noqa: E402
import resume_context  # noqa: E402

_AMBIENT_GIT_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
_MD_SEPARATOR_RE = re.compile(r"^\|(?:\s*:?-+:?\s*\|)+$")
_GATE5_LANDED_RE = re.compile(
    r"\b(?:merge[sd]?|merging|land(?:ed|s|ing)?)\b", re.IGNORECASE
)
_GATE5_NON_LANDING_RE = re.compile(
    r"\b(?:"
    r"do\s+not\s+(?:merge|land)|"
    r"don't\s+(?:merge|land)|"
    r"not\s+(?:yet\s+)?(?:merged|landed)|"
    r"unmerged|unlanded|"
    r"no\s+merge|"
    r"without\s+merg(?:e|ing)|"
    r"keep(?:\s+branch)?|"
    r"defer(?:red|ring)?|"
    r"hold(?:ing)?|"
    r"park(?:ed)?|"
    r"pending|"
    r"abandon(?:ed)?|"
    r"reject(?:ed)?"
    r")\b",
    re.IGNORECASE,
)
_NO_HLD_REASON = "no HLD, no Gate 5 row"
_TaggedEntry = tuple[str, int, datetime, dict[str, object]]
_STATUS_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"^((?:>\s*)?(?:-\s*)?\*\*Status(?:\*\*:\s*|:\*\*\s*))(.*)$",
        re.MULTILINE | re.IGNORECASE,
    ),
    re.compile(
        r"^(\|\s*\*{0,2}Status\*{0,2}\s*\|\s*)([^|\n\r]+?)(\s*\|)\s*$",
        re.MULTILINE | re.IGNORECASE,
    ),
    re.compile(
        r"^(Status:\s*)([^\n\r]+)$",
        re.MULTILINE | re.IGNORECASE,
    ),
)


class _BackPressureError(Exception):
    """Internal validation or I/O error surfaced as a stop `Evaluation`."""


@dataclass(frozen=True)
class Evaluation:
    status: str
    awaiting: tuple[str, ...]
    limit: int
    tier: str
    released: bool
    error: str
    reasons: tuple[tuple[str, str], ...] = ()

    def line(self) -> str:
        if self.error:
            return (
                "BACK_PRESSURE: status=stop awaiting=? limit=? tier=? "
                "epics=? release=none"
            )
        epics = ",".join(self.awaiting) if self.awaiting else "none"
        release = "recorded" if self.released else "none"
        return (
            f"BACK_PRESSURE: status={self.status} "
            f"awaiting={len(self.awaiting)} "
            f"limit={self.limit} "
            f"tier={self.tier} "
            f"epics={epics} "
            f"release={release}"
        )

    def exit_code(self) -> int:
        return 2 if self.status == "stop" else 0


def _norm_slug(slug: str) -> str:
    return slug.replace("-", "_")


def _parse_gate_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isascii() and value.isdigit():
        return int(value)
    return None


def _entry_key(entry: Mapping[str, object]) -> tuple[str, str, str, str]:
    return (
        str(entry.get("timestamp")),
        str(entry.get("epic")),
        str(entry.get("gate")),
        str(entry.get("commit")),
    )


def _is_revoked(entry: Mapping[str, object]) -> bool:
    if str(entry.get("status", "")).strip().upper() == "REVOKED":
        return True
    return str(entry.get("approved", "")).strip().upper().startswith("REVOKED")


def _is_md_separator_row(stripped: str) -> bool:
    return _MD_SEPARATOR_RE.match(stripped) is not None


def _is_md_header_row(stripped: str) -> bool:
    if not (stripped.startswith("|") and stripped.endswith("|")):
        return False
    raw_cells = re.split(r"(?<!\\)\|", stripped[1:-1])
    if len(raw_cells) < 7:
        return False
    return raw_cells[0].strip().replace(r"\|", "|").lower() == "timestamp"


def _find_hld(primary_root: Path, slug: str) -> Path | None:
    epic_root = primary_root / ".devtool" / "epic"
    candidates = dict.fromkeys((slug, slug.replace("-", "_"), slug.replace("_", "-")))
    for dirname in candidates:
        epic_dir = epic_root / dirname
        for filename in (f"{dirname}.md", f"{dirname}.en.md"):
            candidate = epic_dir / filename
            if candidate.is_file():
                return candidate
    return None


def _is_gate5_landed(entry: Mapping[str, object]) -> bool:
    """Return True when an entry is an active Gate 5 row approving a merge or landing."""
    if _parse_gate_int(entry.get("gate")) != 5 or _is_revoked(entry):
        return False
    approved = str(entry.get("approved") or "").strip()
    if not approved or _GATE5_NON_LANDING_RE.search(approved):
        return False
    return _GATE5_LANDED_RE.search(approved) is not None


def _is_entry_after(candidate: _TaggedEntry, baseline: _TaggedEntry) -> bool:
    """Return True when `candidate` is strictly later in UTC, or later in the same ledger on a tie."""
    cand_src, cand_idx, cand_dt, _ = candidate
    base_src, base_idx, base_dt, _ = baseline
    if cand_dt > base_dt:
        return True
    if cand_dt < base_dt:
        return False
    return cand_src == base_src and cand_idx > base_idx


def _hld_is_done(primary_root: Path, slug: str) -> bool:
    hld_path = _find_hld(primary_root, slug)
    if hld_path is None:
        return False
    text = hld_path.read_text(encoding="utf-8")
    for pattern in _STATUS_PATTERNS:
        match = pattern.search(text)
        if match is not None:
            cleaned = match.group(2).strip(' \t\r\n`"')
            return cleaned.lower().startswith("done")
    return False


def _index_ledger_gates(
    merged: Sequence[_TaggedEntry],
) -> tuple[dict[str, _TaggedEntry], dict[str, _TaggedEntry], dict[str, _TaggedEntry]]:
    last_gate4: dict[str, _TaggedEntry] = {}
    last_active_gate4: dict[str, _TaggedEntry] = {}
    last_gate5: dict[str, _TaggedEntry] = {}
    for item in merged:
        entry = item[3]
        gate = _parse_gate_int(entry.get("gate"))
        group = _norm_slug(str(entry["epic"]))
        if gate == 4:
            last_gate4[group] = item
            if not _is_revoked(entry):
                last_active_gate4[group] = item
        elif gate == 5:
            last_gate5[group] = item
    return last_gate4, last_active_gate4, last_gate5


def _is_landed_from_ledger(
    slug: str,
    last_active_gate4: Mapping[str, _TaggedEntry],
    last_gate5: Mapping[str, _TaggedEntry],
) -> bool:
    group = _norm_slug(slug)
    g5 = last_gate5.get(group)
    if g5 is None or not _is_gate5_landed(g5[3]):
        return False
    g4 = last_active_gate4.get(group)
    return g4 is None or _is_entry_after(g5, g4)


def has_landed(primary_root: Path, slug: str) -> bool:
    """Return True when `slug` has HLD `Status: Done` or an active merge/landed Gate 5 row after its last active Gate 4 row."""
    if _hld_is_done(primary_root, slug):
        return True
    try:
        merged = _load_merged_ledger_tagged(primary_root)
    except _BackPressureError:
        return False
    _, last_active_gate4, last_gate5 = _index_ledger_gates(merged)
    return _is_landed_from_ledger(slug, last_active_gate4, last_gate5)


def _read_jsonl_ledger(jsonl_path: Path) -> list[dict[str, object]]:
    if not jsonl_path.exists():
        return []
    try:
        text = jsonl_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise _BackPressureError(f"gate ledger: {exc}") from exc

    entries: list[dict[str, object]] = []
    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            data = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise _BackPressureError(
                f"gate ledger: line {lineno} is not a JSON object"
            ) from exc
        if not isinstance(data, dict):
            raise _BackPressureError(f"gate ledger: line {lineno} is not a JSON object")
        epic = data.get("epic")
        gate = data.get("gate")
        if (
            not isinstance(epic, str)
            or not epic.strip()
            or _parse_gate_int(gate) is None
        ):
            raise _BackPressureError(
                f"gate ledger: line {lineno} lacks a valid epic or gate"
            )
        if resume_context.parse_gate_timestamp_utc(data.get("timestamp")) is None:
            raise _BackPressureError(
                f"gate ledger: line {lineno} lacks a valid ISO-8601 timestamp"
            )
        entries.append(data)
    return entries


def _read_markdown_ledger(md_path: Path) -> list[dict[str, object]]:
    if not md_path.exists():
        return []
    try:
        text = md_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise _BackPressureError(f"gate ledger: {exc}") from exc

    data_rows = 0
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped.startswith("|"):
            continue
        if _is_md_separator_row(stripped) or _is_md_header_row(stripped):
            continue
        data_rows += 1

    entries = resume_context.parse_gate_ledger_markdown(md_path)
    if len(entries) != data_rows or any(
        not isinstance(entry.get("epic"), str) or not str(entry.get("epic", "")).strip()
        for entry in entries
    ):
        raise _BackPressureError(
            "gate ledger: GATE_LEDGER.md holds a row that cannot be read"
        )
    if not all(
        resume_context.parse_gate_timestamp_utc(entry.get("timestamp")) is not None
        for entry in entries
    ):
        raise _BackPressureError(
            "gate ledger: GATE_LEDGER.md holds a row without a valid ISO-8601 timestamp"
        )
    return entries


def _load_merged_ledger_tagged(primary_root: Path) -> list[_TaggedEntry]:
    devtool_dir = primary_root / ".devtool"
    jsonl_entries = _read_jsonl_ledger(devtool_dir / "state" / "gate_ledger.jsonl")
    md_entries = _read_markdown_ledger(devtool_dir / "GATE_LEDGER.md")

    seen = {_entry_key(entry) for entry in jsonl_entries}
    merged: list[_TaggedEntry] = []
    for idx, entry in enumerate(jsonl_entries):
        parsed_dt = resume_context.parse_gate_timestamp_utc(entry.get("timestamp"))
        assert parsed_dt is not None
        merged.append(("jsonl", idx, parsed_dt, entry))
    for idx, entry in enumerate(md_entries):
        if _entry_key(entry) not in seen:
            parsed_dt = resume_context.parse_gate_timestamp_utc(entry.get("timestamp"))
            assert parsed_dt is not None
            merged.append(("md", idx, parsed_dt, entry))
    merged.sort(key=lambda item: resume_context.gate_entry_utc_sort_key(item[3]))
    return merged


def _awaiting_with_reasons(
    primary_root: Path, exclude: str
) -> tuple[list[str], tuple[tuple[str, str], ...]]:
    merged = _load_merged_ledger_tagged(primary_root)
    last_gate4, last_active_gate4, last_gate5 = _index_ledger_gates(merged)

    exclude_group = _norm_slug(exclude)
    result: list[str] = []
    reasons: list[tuple[str, str]] = []
    for group, g4_item in last_gate4.items():
        entry = g4_item[3]
        if group == exclude_group or _is_revoked(entry):
            continue
        slug = str(entry["epic"])
        if _hld_is_done(primary_root, slug) or _is_landed_from_ledger(
            slug, last_active_gate4, last_gate5
        ):
            continue
        result.append(slug)
        if _find_hld(primary_root, slug) is None:
            reasons.append((slug, _NO_HLD_REASON))
    result.sort()
    reasons.sort(key=lambda pair: pair[0])
    return result, tuple(reasons)


def awaiting_epics(primary_root: Path, exclude: str) -> list[str]:
    """Return sorted slugs of epics with an active, unlanded Gate 4 on `primary_root`."""
    return _awaiting_with_reasons(primary_root, exclude)[0]


def _read_releases(primary_root: Path) -> list[dict[str, object]]:
    releases_path = primary_root / ".devtool" / "state" / "back_pressure_releases.jsonl"
    if not releases_path.exists():
        return []
    try:
        text = releases_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise _BackPressureError(f"releases: {exc}") from exc

    releases: list[dict[str, object]] = []
    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            data = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise _BackPressureError(
                f"releases: line {lineno} is not a JSON object"
            ) from exc
        if not isinstance(data, dict):
            raise _BackPressureError(f"releases: line {lineno} is not a JSON object")
        releases.append(data)
    return releases


def _has_matching_release(
    releases: Sequence[Mapping[str, object]],
    epic: str,
    awaiting: Sequence[str],
) -> bool:
    target_group = _norm_slug(epic)
    current_groups = {_norm_slug(slug) for slug in awaiting}
    for entry in releases:
        rel_epic = entry.get("epic")
        rel_awaiting = entry.get("awaiting")
        if not isinstance(rel_epic, str) or _norm_slug(rel_epic) != target_group:
            continue
        if not isinstance(rel_awaiting, list) or not all(
            isinstance(item, str) for item in rel_awaiting
        ):
            continue
        recorded_groups = {_norm_slug(item) for item in rel_awaiting}
        if current_groups.issubset(recorded_groups):
            return True
    return False


def evaluate(primary_root: Path, epic: str) -> Evaluation:
    """Evaluate queue back-pressure for `epic` against `primary_root`'s charter and ledger."""
    try:
        charter = project_charter.load_charter(primary_root)
        awaiting_list, reasons = _awaiting_with_reasons(primary_root, epic)
        awaiting = tuple(awaiting_list)
        releases = _read_releases(primary_root)
    except (project_charter.CharterError, _BackPressureError) as exc:
        return Evaluation(
            status="stop",
            awaiting=(),
            limit=0,
            tier="",
            released=False,
            error=str(exc),
        )

    limit = (
        charter.max_epics_awaiting_finish
        if charter is not None
        else project_charter.DEFAULT_MAX_AWAITING
    )
    tier = charter.tier if charter is not None else "none"
    if len(awaiting) < limit:
        return Evaluation(
            status="ok",
            awaiting=awaiting,
            limit=limit,
            tier=tier,
            released=False,
            error="",
            reasons=reasons,
        )

    released = _has_matching_release(releases, epic, awaiting)
    strict = tier == project_charter.STRICT_TIER or full_auto_mode.is_full_auto_armed(
        primary_root, epic
    )
    status = "stop" if (strict and not released) else "warn"
    return Evaluation(
        status=status,
        awaiting=awaiting,
        limit=limit,
        tier=tier,
        released=released,
        error="",
        reasons=reasons,
    )


def _in_git_repo(cwd: Path) -> bool:
    env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    res = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return res.returncode == 0 and bool(res.stdout.strip())


def _record_release(
    primary_root: Path,
    epic: str,
    awaiting: Sequence[str],
    confirm_text: str,
) -> None:
    devtool_dir = primary_root / ".devtool"
    releases_path = devtool_dir / "state" / "back_pressure_releases.jsonl"
    record = {
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "epic": epic,
        "awaiting": list(awaiting),
        "confirm_text": confirm_text,
    }
    with resume_context.file_lock(devtool_dir):
        releases_path.parent.mkdir(parents=True, exist_ok=True)
        with releases_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Check finished-epic back-pressure and optionally record a release."
    )
    parser.add_argument("--epic", required=True, help="Epic slug being opened.")
    parser.add_argument(
        "--release",
        action="store_true",
        help="Record a Role 1.0 release for the current awaiting queue.",
    )
    parser.add_argument(
        "--confirm-text",
        default=None,
        help="Role 1.0's confirmation text required with --release.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    cwd = Path.cwd()
    if not _in_git_repo(cwd):
        err = Evaluation(
            status="stop",
            awaiting=(),
            limit=0,
            tier="",
            released=False,
            error="not inside a git repository",
        )
        print(err.line())
        sys.stderr.write(f"{err.error}\n")
        return 2

    primary_root = full_auto_mode.resolve_primary_repo_root(cwd)
    result = evaluate(primary_root, args.epic)

    if not args.release:
        print(result.line())
        for epic_slug, reason in result.reasons:
            sys.stderr.write(f"awaiting {epic_slug} ({reason})\n")
        if result.error:
            sys.stderr.write(f"{result.error}\n")
        return result.exit_code()

    if result.error:
        print(result.line())
        sys.stderr.write(f"{result.error}\n")
        return 2

    confirm_text = (args.confirm_text or "").strip()
    if not confirm_text:
        print(result.line())
        sys.stderr.write("--release requires --confirm-text\n")
        return 2

    if result.status == "ok":
        print(result.line())
        sys.stderr.write("nothing to release\n")
        return 2

    _record_release(primary_root, args.epic, result.awaiting, confirm_text)
    updated = evaluate(primary_root, args.epic)
    print(updated.line())
    if updated.error:
        sys.stderr.write(f"{updated.error}\n")
    return updated.exit_code()


if __name__ == "__main__":
    sys.exit(main())
