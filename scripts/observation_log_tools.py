#!/usr/bin/env python3
"""Search, archival close, and schema validation tools for task-observer logs."""

from __future__ import annotations

import argparse
from collections.abc import Iterator, Sequence
import contextlib
from dataclasses import dataclass
from datetime import date
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

KIT_ROOT = Path(__file__).resolve().parent.parent

VALID_STATUSES: frozenset[str] = frozenset(
    {"open", "actioned", "declined", "superseded", "parked"}
)
ACTIVE_ROOT_STATUSES: frozenset[str] = frozenset({"open", "parked"})
RESOLVED_STATUSES: tuple[str, ...] = ("actioned", "declined", "superseded")
VALID_TYPES: frozenset[str] = frozenset({"open-source", "internal"})

FILENAME_RE = re.compile(
    r"^(?![0-9]{4}-[0-9]{2}-[0-9]{2}-)[0-9]{4}-[a-z0-9][a-z0-9-]*\.md$"
)
DATE_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
LEGACY_MONOLITHIC_ARCHIVE_RE = re.compile(r"^log-\d{4}-\d{2}-\d{2}\.md$")
FRONTMATTER_BLOCK_RE = re.compile(
    r"\A---\r?\n(.*?)\r?\n---(?:\r?\n(.*)|\Z)", flags=re.DOTALL
)
KEY_LINE_RE = re.compile(r"^([A-Za-z_][\w-]*):[ \t]*(.*)$")
LIST_ITEM_RE = re.compile(r"^[ \t]*-(?:[ \t]+(.*)|[ \t]*)$")

ADDRESSED_HEADING = "## Observations Addressed"
ADDRESSED_HEADER: tuple[str, ...] = ("Observation", "Outcome", "Still open")
ADDRESSED_BODY_ERROR = (
    "section body must be 'None.' or one table with the header "
    "'Observation | Outcome | Still open'"
)
ADDRESSED_ID_RE = re.compile(r"#?\d+")
TABLE_SEPARATOR_CELL_RE = re.compile(r":?-+:?")
HLD_STATUS_RE = re.compile(r"^- \*\*Status\*\*:\s*(.*)$")


@dataclass(frozen=True)
class FrontmatterField:
    """Parsed structural view of a single top-level YAML frontmatter key."""

    inline_raw: str
    inline_clean: str
    continuation: tuple[str, ...]
    is_inline_list: bool
    is_block_list: bool
    list_items: tuple[str, ...]
    scalar_value: str


@dataclass(frozen=True)
class ObservationRecord:
    """Parsed metadata and body of a single observation Markdown file."""

    path: Path
    obs_id: int | None
    title: str
    status: str
    obs_type: str
    skills: tuple[str, ...]
    area: str
    obs_date: str
    session_context: str
    body: str


@dataclass(frozen=True)
class ObservationsAddressed:
    """The `## Observations Addressed` section of an HLD, parsed."""

    declared: bool
    resolved: tuple[int, ...]
    partial: tuple[tuple[int, str], ...]
    errors: tuple[str, ...]


class EpicCloseRefused(Exception):
    """A reason to refuse `close-epic`; each line is written to stderr and nothing changes."""

    def __init__(self, *lines: str) -> None:
        super().__init__("; ".join(lines))
        self.lines = lines


def _git_common_dir_parent(cwd: Path | None = None) -> Path | None:
    work_cwd = cwd or Path.cwd()
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=work_cwd,
            capture_output=True,
            text=True,
            check=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        return None
    raw = proc.stdout.strip()
    if not raw:
        return None
    common_dir = Path(raw)
    if not common_dir.is_absolute():
        common_dir = (work_cwd / common_dir).resolve()
    else:
        common_dir = common_dir.resolve()
    return common_dir.parent


def _default_pinned_log_dir() -> Path:
    obs_dir_env = os.environ.get("D3NEXUS_OBS_DIR", "").strip()
    if obs_dir_env:
        return Path(obs_dir_env).expanduser() / "observation-log"
    kit_common = _git_common_dir_parent(KIT_ROOT)
    if kit_common is not None:
        kit_candidate = kit_common / "skill-observations" / "observation-log"
        if kit_candidate.is_dir():
            return kit_candidate
    real_home = Path(os.environ.get("REAL_HOME") or Path.home()).expanduser()
    return (
        real_home
        / "AllProjects"
        / "ai-agent-tools"
        / "skill-observations"
        / "observation-log"
    )


def _resolve_log_dir_with_source(
    explicit: str | Path | None = None,
    *,
    cwd: Path | None = None,
    allow_pinned_fallback: bool = True,
) -> tuple[Path | None, str]:
    """Resolve observation-log directory path and tag the winning precedence source."""
    if explicit is not None and str(explicit).strip():
        return Path(explicit).expanduser(), "explicit"
    env_val = os.environ.get("D3NEXUS_OBS_LOG", "").strip()
    if env_val:
        return Path(env_val).expanduser(), "env_obs_log"
    if allow_pinned_fallback:
        obs_dir_env = os.environ.get("D3NEXUS_OBS_DIR", "").strip()
        if obs_dir_env:
            return (
                Path(obs_dir_env).expanduser() / "observation-log",
                "env_obs_dir",
            )
    common_parent = _git_common_dir_parent(cwd)
    if common_parent is not None:
        candidate = common_parent / "skill-observations" / "observation-log"
        if not allow_pinned_fallback or candidate.is_dir():
            return candidate, "repo_local"
    if allow_pinned_fallback:
        return _default_pinned_log_dir(), "pinned_default"
    return None, "none"


def resolve_log_dir(
    explicit: str | Path | None = None,
    *,
    cwd: Path | None = None,
    allow_pinned_fallback: bool = True,
) -> Path | None:
    """Resolve observation-log directory path according to mode precedence."""
    resolved, _source = _resolve_log_dir_with_source(
        explicit,
        cwd=cwd,
        allow_pinned_fallback=allow_pinned_fallback,
    )
    return resolved


def validate_resolved_log_dir(
    log_dir: Path | None,
    *,
    source: str | None = None,
) -> Path:
    """Validate that `log_dir` exists as a directory with source-specific diagnostics."""
    if log_dir is None:
        raise FileNotFoundError("Observation log directory could not be resolved")
    if log_dir.is_dir():
        return log_dir

    effective_source = source
    if effective_source is None:
        obs_log_env = os.environ.get("D3NEXUS_OBS_LOG", "").strip()
        obs_dir_env = os.environ.get("D3NEXUS_OBS_DIR", "").strip()
        if (
            not obs_log_env
            and obs_dir_env
            and (Path(obs_dir_env).expanduser() / "observation-log") == log_dir
        ):
            effective_source = "env_obs_dir"

    if effective_source == "env_obs_dir":
        if not log_dir.parent.is_dir():
            raise FileNotFoundError(
                f"invalid D3NEXUS_OBS_DIR (root directory not found): "
                f"{log_dir.parent} (expected {log_dir})"
            )
        raise FileNotFoundError(
            f"invalid D3NEXUS_OBS_DIR (missing 'observation-log/' subdirectory): {log_dir}"
        )
    if effective_source == "explicit":
        raise FileNotFoundError(
            f"Observation log directory not found (--log-dir): {log_dir}"
        )
    if effective_source == "env_obs_log":
        raise FileNotFoundError(
            f"Observation log directory not found (D3NEXUS_OBS_LOG): {log_dir}"
        )
    raise FileNotFoundError(f"Observation log directory not found: {log_dir}")


def strip_yaml_comment(value: str) -> str:
    """Strip an unquoted trailing YAML `# ...` comment from a single line."""
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(value):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or value[idx - 1] in (" ", "\t"):
                return value[:idx].rstrip()
    return value.strip()


def unquote_yaml_scalar(value: str) -> str:
    """Unquote a single-line YAML scalar, handling JSON/double and single quotes."""
    cleaned = strip_yaml_comment(value).strip()
    if len(cleaned) >= 2 and cleaned[0] == '"' and cleaned[-1] == '"':
        try:
            loaded = json.loads(cleaned)
            if isinstance(loaded, str):
                return loaded.strip()
        except ValueError:
            return cleaned[1:-1].strip()
    if len(cleaned) >= 2 and cleaned[0] == "'" and cleaned[-1] == "'":
        return cleaned[1:-1].replace("''", "'").strip()
    return cleaned


def _split_inline_yaml_list(inner: str) -> tuple[str, ...]:
    stripped = inner.strip()
    if not stripped:
        return ()
    items: list[str] = []
    buf: list[str] = []
    in_single = False
    in_double = False
    escaped = False
    for ch in stripped:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if ch == "\\" and in_double:
            buf.append(ch)
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            buf.append(ch)
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            buf.append(ch)
            continue
        if ch == "," and not in_single and not in_double:
            token = unquote_yaml_scalar("".join(buf))
            if token:
                items.append(token)
            buf = []
            continue
        buf.append(ch)
    tail = unquote_yaml_scalar("".join(buf))
    if tail:
        items.append(tail)
    return tuple(items)


def parse_frontmatter_fields(
    text: str,
) -> tuple[dict[str, FrontmatterField] | None, str]:
    """Parse top-level YAML frontmatter keys and return `(fields, body)`."""
    match = FRONTMATTER_BLOCK_RE.match(text)
    if match is None:
        return None, text
    fm_raw = match.group(1)
    body = match.group(2) or ""

    raw_map: dict[str, tuple[str, list[str]]] = {}
    current_key: str | None = None
    for line in fm_raw.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key_match = KEY_LINE_RE.match(line)
        if key_match is not None:
            current_key = key_match.group(1)
            raw_map[current_key] = (key_match.group(2), [])
        elif current_key is not None and line.startswith((" ", "\t", "- ")):
            raw_map[current_key][1].append(line)
        else:
            current_key = None

    parsed: dict[str, FrontmatterField] = {}
    for key, (inline_raw, cont_lines) in raw_map.items():
        inline_clean = strip_yaml_comment(inline_raw)
        is_inline_list = (
            inline_clean.startswith("[")
            and inline_clean.endswith("]")
            and len(cont_lines) == 0
        )
        block_matches = [LIST_ITEM_RE.match(c) for c in cont_lines]
        is_block_list = (
            inline_clean == ""
            and len(cont_lines) > 0
            and all(m is not None for m in block_matches)
        )
        list_items: tuple[str, ...] = ()
        if is_inline_list:
            list_items = _split_inline_yaml_list(inline_clean[1:-1])
        elif is_block_list:
            extracted: list[str] = []
            for m in block_matches:
                if m is not None and m.group(1) is not None:
                    item_val = unquote_yaml_scalar(m.group(1))
                    if item_val:
                        extracted.append(item_val)
            list_items = tuple(extracted)

        if cont_lines and not is_block_list:
            joined = " ".join(
                part
                for part in [inline_clean]
                + [strip_yaml_comment(c.strip()) for c in cont_lines]
                if part
            )
            scalar_val = unquote_yaml_scalar(joined)
        else:
            scalar_val = unquote_yaml_scalar(inline_raw)

        parsed[key] = FrontmatterField(
            inline_raw=inline_raw,
            inline_clean=inline_clean,
            continuation=tuple(cont_lines),
            is_inline_list=is_inline_list,
            is_block_list=is_block_list,
            list_items=list_items,
            scalar_value=scalar_val,
        )
    return parsed, body


def _is_empty_yaml_value(field: FrontmatterField | None) -> bool:
    if field is None:
        return True
    if field.is_inline_list or field.is_block_list:
        return len(field.list_items) == 0
    if field.inline_clean in ("", "null", "~", '""', "''") and not field.continuation:
        return True
    return field.scalar_value == ""


def _normalize_skill_name(name: str) -> str:
    cleaned = name.strip().lower()
    if cleaned.startswith("d3nexus:"):
        return cleaned[len("d3nexus:") :]
    return cleaned


def _parse_record(path: Path) -> ObservationRecord | None:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    fields, body = parse_frontmatter_fields(text)
    obs_id: int | None = None
    if fields is not None and "id" in fields:
        id_str = fields["id"].scalar_value
        if id_str.isdigit():
            obs_id = int(id_str)
    if (
        obs_id is None
        and len(path.name) >= 5
        and path.name[:4].isdigit()
        and path.name[4] == "-"
    ):
        if not re.match(r"^\d{4}-\d{2}-\d{2}-", path.name):
            obs_id = int(path.name[:4])

    if fields is None:
        return ObservationRecord(
            path=path,
            obs_id=obs_id,
            title=path.stem,
            status="open",
            obs_type="",
            skills=(),
            area="",
            obs_date="",
            session_context="",
            body=body,
        )

    title = fields["title"].scalar_value if "title" in fields else path.stem
    status = (fields["status"].scalar_value if "status" in fields else "open") or "open"
    obs_type = fields["type"].scalar_value if "type" in fields else ""
    skills: tuple[str, ...] = ()
    if "skill" in fields:
        sk_field = fields["skill"]
        if sk_field.is_inline_list or sk_field.is_block_list:
            skills = sk_field.list_items
        elif sk_field.scalar_value:
            skills = (sk_field.scalar_value,)
    area = fields["area"].scalar_value if "area" in fields else ""
    obs_date = fields["date"].scalar_value if "date" in fields else ""
    session_ctx = (
        fields["session_context"].scalar_value if "session_context" in fields else ""
    )
    return ObservationRecord(
        path=path,
        obs_id=obs_id,
        title=title,
        status=status,
        obs_type=obs_type,
        skills=skills,
        area=area,
        obs_date=obs_date,
        session_context=session_ctx,
        body=body,
    )


def _independent_md_count(target_dirs: Sequence[Path]) -> int:
    """Count `.md` files via `os.scandir` independently of the record glob/parser."""
    count = 0
    for d in target_dirs:
        if not d.is_dir():
            continue
        with os.scandir(str(d)) as it:
            for entry in it:
                if (
                    entry.is_file()
                    and entry.name.endswith(".md")
                    and not LEGACY_MONOLITHIC_ARCHIVE_RE.match(entry.name)
                ):
                    count += 1
    return count


def search_observations(
    keywords: Sequence[str],
    *,
    log_dir: Path,
    status_filter: str | None = None,
    skill_filter: str | None = None,
    include_archive: bool = False,
    source: str | None = None,
) -> tuple[list[tuple[int, ObservationRecord]], int]:
    """Search observation files with an independent existence check and ranked scoring."""
    log_dir = validate_resolved_log_dir(log_dir, source=source)

    scan_dirs: list[Path] = [log_dir]
    if include_archive and (log_dir / "archive").is_dir():
        scan_dirs.append(log_dir / "archive")

    # Independent file-count existence check so an empty directory is never mistaken for 0 hits
    raw_count = _independent_md_count(scan_dirs)
    if raw_count == 0:
        raise RuntimeError(
            f"Observation log directory is empty (0 observation .md files): {log_dir}"
        )

    records: list[ObservationRecord] = []
    for d in scan_dirs:
        for md_path in sorted(d.glob("*.md")):
            if (
                not md_path.is_file()
                or md_path.name.lower().endswith(".vi.md")
                or LEGACY_MONOLITHIC_ARCHIVE_RE.match(md_path.name)
            ):
                continue
            rec = _parse_record(md_path)
            if rec is not None:
                records.append(rec)

    if raw_count > 0 and len(records) == 0:
        raise RuntimeError(
            f"SCAN COMMAND BROKEN — {raw_count} files present in {log_dir}, 0 parsed"
        )

    allowed_statuses: set[str] | None = None
    if status_filter:
        allowed_statuses = {
            s.strip().lower() for s in status_filter.split(",") if s.strip()
        }

    norm_skill_filter = _normalize_skill_name(skill_filter) if skill_filter else None
    norm_keywords = [kw.strip().lower() for kw in keywords if kw.strip()]
    if not norm_keywords:
        raise ValueError("At least one non-empty search keyword is required")

    scored: list[tuple[int, ObservationRecord]] = []
    for rec in records:
        if allowed_statuses is not None and rec.status.lower() not in allowed_statuses:
            continue
        if norm_skill_filter is not None:
            rec_skills = {_normalize_skill_name(s) for s in rec.skills}
            if norm_skill_filter not in rec_skills:
                continue

        id_tokens = (
            f"{rec.obs_id} #{rec.obs_id} {rec.obs_id:04d} #{rec.obs_id:04d}".lower()
            if rec.obs_id is not None
            else ""
        )
        title_l = rec.title.lower()
        skills_l = " ".join(rec.skills).lower()
        area_l = rec.area.lower()
        fname_l = rec.path.name.lower()
        body_l = f"{rec.session_context}\n{rec.body}".lower()
        combined = f"{id_tokens}\n{fname_l}\n{title_l}\n{skills_l}\n{area_l}\n{body_l}"

        if not all(kw in combined for kw in norm_keywords):
            continue

        score = 0
        for kw in norm_keywords:
            if id_tokens and kw in id_tokens.split():
                score += 25
            if kw in title_l:
                score += 10
            if kw in skills_l or kw in area_l:
                score += 5
            if kw in fname_l:
                score += 3
            if kw in body_l:
                score += 2
        scored.append((score, rec))

    scored.sort(key=lambda item: (-item[0], -(item[1].obs_id or 0), item[1].path.name))
    return scored, len(records)


def format_search_match(rec: ObservationRecord) -> str:
    """Format a single ranked match as `#NNNN [status] [skills] title — path`."""
    id_part = f"#{rec.obs_id:04d}" if rec.obs_id is not None else "#????"
    skills_part = ", ".join(rec.skills)
    return f"{id_part} [{rec.status}] [{skills_part}] {rec.title} — {rec.path}"


def parse_observation_ids(raw_values: Sequence[str]) -> list[int]:
    """Parse comma-separated observation IDs (`35,36` or `#0035,#0036`) into unique ints."""
    result: list[int] = []
    seen: set[int] = set()
    for raw in raw_values:
        for part in raw.split(","):
            token = part.strip()
            if not token:
                continue
            if token.startswith("#"):
                token = token[1:].strip()
            if not token.isdigit() or int(token) <= 0:
                raise ValueError(f"Invalid observation ID: {part.strip()!r}")
            obs_id = int(token)
            if obs_id not in seen:
                seen.add(obs_id)
                result.append(obs_id)
    if not result:
        raise ValueError("No observation IDs provided")
    return result


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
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
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            with contextlib.suppress(OSError):
                tmp_path.unlink()


def update_frontmatter_for_close(
    text: str,
    *,
    resolved_date: str,
    resolution: str,
    status: str = "actioned",
) -> str:
    """Surgically update `status`, `parked_until`, `resolved`, and `resolution` in frontmatter."""
    match = FRONTMATTER_BLOCK_RE.match(text)
    if match is None:
        raise ValueError("Observation file has no YAML frontmatter block")
    fm_lines = match.group(1).splitlines()
    rest = text[match.end(1) :]  # starts with `\n---` or `\r\n---`

    resolution_yaml = json.dumps(resolution.strip(), ensure_ascii=False)
    target_replacements: dict[str, str] = {
        "status": f"status: {status}",
        "parked_until": "parked_until:",
        "resolved": f"resolved: {resolved_date}",
        "resolution": f"resolution: {resolution_yaml}",
    }
    seen_keys: set[str] = set()
    out_lines: list[str] = []
    skipping_continuation = False

    for line in fm_lines:
        key_match = KEY_LINE_RE.match(line)
        if key_match is not None:
            key = key_match.group(1)
            if key in target_replacements:
                out_lines.append(target_replacements[key])
                seen_keys.add(key)
                skipping_continuation = True
            else:
                out_lines.append(line)
                skipping_continuation = False
        elif skipping_continuation and line.startswith((" ", "\t", "- ")):
            continue
        else:
            skipping_continuation = False
            out_lines.append(line)

    for req_key in ("status", "resolved", "resolution"):
        if req_key not in seen_keys:
            out_lines.append(target_replacements[req_key])

    return "---\n" + "\n".join(out_lines) + rest


@contextlib.contextmanager
def _obs_id_lock(log_dir: Path) -> Iterator[None]:
    """Serialize observation ID allocation and `.id-floor` updates across processes."""
    lock_path = log_dir / ".obs.lock"
    with lock_path.open("a+", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)


def _issue_next_id(log_dir: Path) -> int:
    """Issue the next ID and advance `archive/.id-floor`; the caller holds `.obs.lock`."""
    archive_dir = log_dir / "archive"
    floor_path = archive_dir / ".id-floor"
    found_ids: list[int] = []
    for scan_dir in (log_dir, archive_dir):
        for entry in scan_dir.iterdir():
            if (
                entry.is_file()
                and not entry.name.lower().endswith(".vi.md")
                and FILENAME_RE.match(entry.name)
            ):
                found_ids.append(int(entry.name.split("-", 1)[0]))
    if floor_path.is_file():
        floor_text = floor_path.read_text(encoding="utf-8").strip()
        if floor_text.isdigit():
            found_ids.append(int(floor_text))
    next_id = max(found_ids, default=0) + 1
    _atomic_write_text(floor_path, f"{next_id}\n")
    return next_id


def allocate_next_id(log_dir: Path, *, source: str | None = None) -> int:
    """Allocate the next sequential observation ID atomically under `.obs.lock`."""
    validated_dir = validate_resolved_log_dir(log_dir, source=source)
    (validated_dir / "archive").mkdir(exist_ok=True)

    with _obs_id_lock(validated_dir):
        return _issue_next_id(validated_dir)


def _new_observation_text(obs_id: int, slug: str) -> str:
    """Return a schema-valid observation for the author to fill in."""
    return (
        "---\n"
        f"id: {obs_id}\n"
        f"title: {json.dumps(slug.replace('-', ' '))}\n"
        "status: open\n"
        "type: internal\n"
        "skill: []\n"
        "proposes_skill: []\n"
        'siblings_checked: "TODO: not checked yet"\n'
        "area:\n"
        f"date: {date.today().isoformat()}\n"
        "session_context:\n"
        "parked_until:\n"
        "resolved:\n"
        "resolution:\n"
        "reference:\n"
        "---\n\n"
        "**Issue:**\n\n"
        "**Suggested improvement:**\n\n"
        "**Principle:**\n"
    )


def create_observation(log_dir: Path, slug: str, *, source: str | None = None) -> Path:
    """Create `NNNN-<slug>.md` under `.obs.lock` with a fresh ID; never overwrites."""
    if not FILENAME_RE.match(f"0000-{slug}.md"):
        raise ValueError(
            f"invalid slug {slug!r} (expected kebab-case [a-z0-9-] that does "
            "not start with NN-NN-, which reads as a date)"
        )
    validated_dir = validate_resolved_log_dir(log_dir, source=source)
    (validated_dir / "archive").mkdir(exist_ok=True)

    with _obs_id_lock(validated_dir):
        # Written whole before it gets its name, so `check` never reads a partial file.
        draft = validated_dir / f".obs-new-{os.getpid()}.tmp"
        try:
            while True:
                obs_id = _issue_next_id(validated_dir)
                path = validated_dir / f"{obs_id:04d}-{slug}.md"
                draft.write_text(_new_observation_text(obs_id, slug), encoding="utf-8")
                try:
                    os.link(draft, path)
                except FileExistsError:
                    # A writer outside the lock, or a non-regular entry, holds this name.
                    continue
                return path
        finally:
            draft.unlink(missing_ok=True)


def _parked_condition(text: str) -> str | None:
    """Return the `parked_until` condition of a `parked` observation, else None."""
    fields, _body = parse_frontmatter_fields(text)
    if fields is None or "status" not in fields:
        return None
    until = fields.get("parked_until")
    if (
        until is None
        or fields["status"].scalar_value != "parked"
        or _is_empty_yaml_value(until)
    ):
        return None
    return until.scalar_value


def close_observations(
    ids_raw: Sequence[str],
    *,
    resolution: str,
    log_dir: Path,
    resolved_date: str | None = None,
    source: str | None = None,
    status: str = "actioned",
) -> list[Path]:
    """Give observations a resolved `status`, archive them, and ensure `archive/.id-floor` >= max closed ID."""
    log_dir = validate_resolved_log_dir(log_dir, source=source)
    obs_ids = parse_observation_ids(ids_raw)
    clean_resolution = resolution.strip()
    if not clean_resolution:
        raise ValueError("Resolution text must not be empty")
    if status not in RESOLVED_STATUSES:
        raise ValueError(
            f"Invalid close status {status!r} (expected one of {list(RESOLVED_STATUSES)})"
        )

    effective_date = resolved_date or date.today().isoformat()
    if not DATE_ISO_RE.match(effective_date):
        raise ValueError(
            f"Invalid resolved date (expected YYYY-MM-DD): {effective_date!r}"
        )
    date.fromisoformat(effective_date)

    archive_dir = log_dir / "archive"
    archive_dir.mkdir(exist_ok=True)

    # Pre-validate the entire batch before mutating any file
    plan: list[tuple[int, Path, bool]] = []
    for obs_id in obs_ids:
        prefix = f"{obs_id:04d}-*.md"
        active_matches = sorted(
            p
            for p in log_dir.glob(prefix)
            if p.is_file() and not p.name.lower().endswith(".vi.md")
        )
        if len(active_matches) > 1:
            raise ValueError(
                f"observation id {obs_id:04d} is shared by "
                f"{', '.join(p.name for p in active_matches)}; "
                "renumber all but one before closing"
            )
        if active_matches:
            for src_path in active_matches:
                if (
                    FRONTMATTER_BLOCK_RE.match(src_path.read_text(encoding="utf-8"))
                    is None
                ):
                    raise ValueError(f"{src_path.name}: missing YAML frontmatter")
                plan.append((obs_id, src_path, False))
            continue

        archived_matches = sorted(
            p
            for p in archive_dir.glob(prefix)
            if p.is_file() and not p.name.lower().endswith(".vi.md")
        )
        if archived_matches:
            for arch_path in archived_matches:
                plan.append((obs_id, arch_path, True))
            continue
        raise FileNotFoundError(
            f"Observation #{obs_id:04d} not found in {log_dir} or {archive_dir}"
        )

    archived_paths: list[Path] = []
    for obs_id, path, already_archived in plan:
        if already_archived:
            archived_paths.append(path)
            continue
        current_text = path.read_text(encoding="utf-8")
        file_resolution = clean_resolution
        condition = _parked_condition(current_text)
        if condition is not None:
            print(f"note: #{obs_id:04d} was parked until: {condition}")
            file_resolution = f"{clean_resolution} (was parked until: {condition})"
        updated_text = update_frontmatter_for_close(
            current_text,
            resolved_date=effective_date,
            resolution=file_resolution,
            status=status,
        )
        _atomic_write_text(path, updated_text)
        dest_path = archive_dir / path.name
        os.replace(path, dest_path)
        archived_paths.append(dest_path)

    floor_path = archive_dir / ".id-floor"
    with _obs_id_lock(log_dir):
        current_floor = 0
        if floor_path.is_file():
            raw_floor = floor_path.read_text(encoding="utf-8").strip()
            if raw_floor.isdigit():
                current_floor = int(raw_floor)
        max_closed = max(obs_ids)
        if max_closed > current_floor or not floor_path.is_file():
            _atomic_write_text(floor_path, f"{max(current_floor, max_closed)}\n")

    return archived_paths


def validate_observation_file(path: Path, *, active_root: bool = True) -> list[str]:
    """Validate a single observation `.md` file against the 10-point filename and YAML schema."""
    errors: list[str] = []
    name = path.name

    # 1) Filename format (rejects YYYY-MM-DD-*.md date-prefixed names)
    filename_ok = bool(FILENAME_RE.match(name))
    if not filename_ok:
        errors.append(
            f"{name}: invalid filename (expected NNNN-kebab-slug.md, never YYYY-MM-DD-*.md)"
        )

    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        errors.append(f"{name}: unreadable file: {exc}")
        return errors

    # 2) Starts with --- YAML frontmatter block
    fields, _body = parse_frontmatter_fields(text)
    if fields is None:
        errors.append(f"{name}: missing YAML frontmatter block starting with ---")
        return errors

    # 3) id is an integer matching int(filename[:4])
    id_field = fields.get("id")
    if id_field is None or not re.fullmatch(r"\d+", id_field.inline_clean):
        errors.append(
            f"{name}: frontmatter 'id' must be an unquoted integer matching filename prefix"
        )
    elif filename_ok:
        expected_id = int(name[:4])
        actual_id = int(id_field.inline_clean)
        if actual_id != expected_id:
            errors.append(
                f"{name}: frontmatter id {actual_id} does not match filename prefix {expected_id}"
            )

    # 4) title is non-empty
    if _is_empty_yaml_value(fields.get("title")):
        errors.append(f"{name}: frontmatter 'title' must be non-empty")

    # 5) status enum + active root invariant
    status_field = fields.get("status")
    status_val = status_field.scalar_value if status_field is not None else ""
    if status_val not in VALID_STATUSES:
        errors.append(
            f"{name}: invalid status {status_val!r} "
            f"(expected one of {sorted(VALID_STATUSES)})"
        )
    elif active_root and status_val not in ACTIVE_ROOT_STATUSES:
        errors.append(
            f"{name}: resolved status {status_val!r} in active observation-log/ "
            "must be moved to archive/"
        )

    # 6) type in {"open-source", "internal"}
    type_field = fields.get("type")
    type_val = type_field.scalar_value if type_field is not None else ""
    if type_val not in VALID_TYPES:
        errors.append(
            f"{name}: invalid type {type_val!r} (expected 'open-source' or 'internal')"
        )

    # 7) skill formatted as YAML list (inline [...] or block - ...), never bare scalar
    skill_field = fields.get("skill")
    if skill_field is None:
        errors.append(f"{name}: missing required frontmatter 'skill' list")
    elif not (skill_field.is_inline_list or skill_field.is_block_list):
        errors.append(
            f"{name}: frontmatter 'skill' must be a YAML list ([...] or '- item'), "
            f"got scalar {skill_field.inline_clean!r}"
        )

    # 8) siblings_checked is present and non-empty
    if _is_empty_yaml_value(fields.get("siblings_checked")):
        errors.append(
            f"{name}: frontmatter 'siblings_checked' must be present and non-empty"
        )

    # 9) date matches YYYY-MM-DD
    date_field = fields.get("date")
    date_val = date_field.scalar_value if date_field is not None else ""
    if not DATE_ISO_RE.match(date_val):
        errors.append(f"{name}: frontmatter 'date' {date_val!r} must match YYYY-MM-DD")
    else:
        try:
            date.fromisoformat(date_val)
        except ValueError:
            errors.append(
                f"{name}: frontmatter 'date' {date_val!r} is not a valid calendar date"
            )

    # 10) parked_until is non-empty iff status == "parked"
    parked_empty = _is_empty_yaml_value(fields.get("parked_until"))
    if status_val == "parked" and parked_empty:
        errors.append(
            f"{name}: frontmatter 'parked_until' must be non-empty when status is 'parked'"
        )
    elif status_val in VALID_STATUSES and status_val != "parked" and not parked_empty:
        errors.append(
            f"{name}: frontmatter 'parked_until' must be empty when status is {status_val!r}"
        )

    return errors


def _extract_active_observation_id(path: Path) -> int | None:
    """Extract an active observation's integer ID from frontmatter or filename prefix."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        text = ""
    if text:
        fields, _body = parse_frontmatter_fields(text)
        if fields is not None:
            id_field = fields.get("id")
            if id_field is not None and re.fullmatch(r"\d+", id_field.inline_clean):
                parsed_id = int(id_field.inline_clean)
                if parsed_id > 0:
                    return parsed_id
    if FILENAME_RE.match(path.name):
        return int(path.name.split("-", 1)[0])
    return None


def check_observation_log(
    log_dir: Path | None, *, warn_only: bool = False
) -> tuple[int, list[str]]:
    """Validate all `.md` files in `log_dir` (excluding `archive/`).

    With `warn_only`, schema errors are printed as warnings and the result is 0.
    """
    if log_dir is None or not log_dir.is_dir():
        print("  ok   observation-log not present (skipped)")
        return 0, []

    active_files = sorted(
        p
        for p in log_dir.iterdir()
        if p.is_file() and p.suffix == ".md" and not p.name.lower().endswith(".vi.md")
    )
    all_errors: list[str] = []
    ids_to_files: dict[int, list[str]] = {}
    for md_file in active_files:
        all_errors.extend(validate_observation_file(md_file, active_root=True))
        obs_id = _extract_active_observation_id(md_file)
        if obs_id is not None:
            ids_to_files.setdefault(obs_id, []).append(md_file.name)

    # A shared ID is a warning: sessions write to this log in parallel, and another
    # session's collision must not fail this repository's gate.
    for obs_id in sorted(ids_to_files):
        files = ids_to_files[obs_id]
        if len(files) > 1:
            print(
                f"  WARN duplicate observation id {obs_id:04d}: "
                f"{', '.join(sorted(files))} (warning only; renumber all but one)"
            )

    if all_errors and not warn_only:
        for err in all_errors:
            print(f"  FAIL {err}")
        return 1, all_errors

    if all_errors:
        print(
            f"  WARN {len(all_errors)} schema errors in the observation log are "
            "reported as warnings; strict check: d3nexus obs-check"
        )
    for err in all_errors:
        print(f"  WARN {err}")
    print(f"  ok   checked {len(active_files)} active observation files")
    return 0, all_errors


def _section_lines(text: str, heading: str) -> list[str] | None:
    """Return the lines under `heading` up to the next `## ` line; fenced lines are never headings."""
    section: list[str] = []
    found = False
    fence = ""
    for line in text.splitlines():
        stripped = line.lstrip()
        if fence:
            if stripped.startswith(fence):
                fence = ""
        elif stripped.startswith(("```", "~~~")):
            fence = stripped[:3]
        elif line.startswith("## "):
            if found:
                break
            found = line == heading
            continue
        if found:
            section.append(line)
    return section if found else None


def _split_table_row(line: str) -> list[str]:
    return [
        cell.strip() for cell in line.removeprefix("|").removesuffix("|").split("|")
    ]


def _addressed_table_rows(body: Sequence[str]) -> list[list[str]] | None:
    """Return the data rows of one `Observation | Outcome | Still open` table, else None."""
    if len(body) < 3 or not all(line.startswith("|") for line in body):
        return None
    header, separator, *rows = (_split_table_row(line) for line in body)
    if header != list(ADDRESSED_HEADER) or len(separator) != len(ADDRESSED_HEADER):
        return None
    if not all(TABLE_SEPARATOR_CELL_RE.fullmatch(cell) for cell in separator):
        return None
    return rows


def _parse_addressed_rows(rows: Sequence[Sequence[str]]) -> ObservationsAddressed:
    resolved: list[int] = []
    partial: list[tuple[int, str]] = []
    errors: list[str] = []
    seen: set[int] = set()
    for number, cells in enumerate(rows, start=1):
        if len(cells) != len(ADDRESSED_HEADER):
            errors.append(f"row {number}: expected 3 cells")
            continue
        raw_id, outcome, still_open = cells
        obs_id: int | None = None
        if ADDRESSED_ID_RE.fullmatch(raw_id):
            obs_id = int(raw_id.removeprefix("#"))
            if obs_id in seen:
                errors.append(f"row {number}: observation #{obs_id} is listed twice")
            seen.add(obs_id)
        else:
            errors.append(f"row {number}: observation id '{raw_id}' is not a number")
        if outcome == "resolved":
            if still_open:
                errors.append(f"row {number}: resolved must leave 'Still open' empty")
            elif obs_id is not None:
                resolved.append(obs_id)
        elif outcome == "partial":
            if not still_open:
                errors.append(f"row {number}: partial needs text in 'Still open'")
            elif obs_id is not None:
                partial.append((obs_id, still_open))
        else:
            errors.append(
                f"row {number}: unknown outcome '{outcome}' "
                "(expected resolved or partial)"
            )
    if errors:
        return ObservationsAddressed(True, (), (), tuple(errors))
    return ObservationsAddressed(True, tuple(resolved), tuple(partial), ())


def parse_observations_addressed(text: str) -> ObservationsAddressed:
    """Parse the `## Observations Addressed` section: the line `None.` or one table."""
    section = _section_lines(text, ADDRESSED_HEADING)
    if section is None:
        return ObservationsAddressed(False, (), (), ())
    body = [line.strip() for line in section if line.strip()]
    if body == ["None."]:
        return ObservationsAddressed(True, (), (), ())
    rows = _addressed_table_rows(body)
    if rows is None:
        return ObservationsAddressed(True, (), (), (ADDRESSED_BODY_ERROR,))
    return _parse_addressed_rows(rows)


def hld_status(text: str) -> str:
    """Return the Meta Data `Status` value of an HLD without emphasis marks, else an empty string."""
    for line in text.splitlines():
        match = HLD_STATUS_RE.match(line)
        if match is not None:
            return re.sub(r"[*_`]+", "", match.group(1)).strip()
    return ""


def _id_files(directory: Path, obs_id: int) -> list[Path]:
    """Return the `NNNN-*.md` files of `directory` for `obs_id`, skipping Vietnamese mirrors."""
    return sorted(
        p
        for p in directory.glob(f"{obs_id:04d}-*.md")
        if p.is_file() and not p.name.lower().endswith(".vi.md")
    )


def observation_state(log_dir: Path, obs_id: int) -> str:
    """Return `active`, `archived` or `missing` for an observation id."""
    if _id_files(log_dir, obs_id):
        return "active"
    if _id_files(log_dir / "archive", obs_id):
        return "archived"
    return "missing"


def pinned_log_dir() -> Path | None:
    """Return the log directory as `obs-check` resolves it, or None when it is not a directory."""
    resolved, _source = _resolve_log_dir_with_source(None, allow_pinned_fallback=True)
    return resolved if resolved is not None and resolved.is_dir() else None


def _git_stdout(cwd: Path, *args: str) -> str | None:
    """Return the stdout of `git <args>` run in `cwd`, or None when git fails."""
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError:
        return None
    return proc.stdout if proc.returncode == 0 else None


def _landed_addressed(repo: Path, base: str, epic_dir: str) -> ObservationsAddressed:
    """Read the HLD of `epic_dir` on `base` and return its table; refuse what cannot be closed."""
    text: str | None = None
    for name in (f"{epic_dir}.md", f"{epic_dir}.en.md"):
        text = _git_stdout(repo, "show", f"{base}:.devtool/epic/{epic_dir}/{name}")
        if text is not None:
            break
    if text is None:
        raise EpicCloseRefused(f"no HLD for epic {epic_dir} on {base}")
    status = hld_status(text)
    if not status.lower().startswith("done"):
        raise EpicCloseRefused(
            f"Status of epic {epic_dir} on {base} is '{status}'; "
            f"the epic has not landed on {base}"
        )
    addressed = parse_observations_addressed(text)
    if not addressed.declared:
        raise EpicCloseRefused(
            f"the HLD of epic {epic_dir} on {base} has no '{ADDRESSED_HEADING}' section"
        )
    if addressed.errors:
        raise EpicCloseRefused(*addressed.errors)
    return addressed


def _active_entry_paths(log_dir: Path, obs_ids: Sequence[int]) -> dict[int, Path]:
    """Return the one file of each active id; refuse the batch when an id cannot be closed or noted."""
    paths: dict[int, Path] = {}
    problems: list[str] = []
    for obs_id in obs_ids:
        if obs_id <= 0:
            problems.append(f"Invalid observation ID: {obs_id}")
            continue
        state = observation_state(log_dir, obs_id)
        if state == "missing":
            problems.append(
                f"#{obs_id:04d} is in neither observation-log/ nor archive/"
            )
        elif state == "active":
            files = _id_files(log_dir, obs_id)
            if len(files) > 1:
                problems.append(
                    f"observation id {obs_id:04d} is shared by "
                    f"{', '.join(p.name for p in files)}; "
                    "renumber all but one before closing"
                )
            elif (
                FRONTMATTER_BLOCK_RE.match(files[0].read_text(encoding="utf-8")) is None
            ):
                problems.append(f"{files[0].name}: missing YAML frontmatter")
            else:
                paths[obs_id] = files[0]
    if problems:
        raise EpicCloseRefused(*problems)
    return paths


def _close_resolved_ids(
    resolved: Sequence[int],
    paths: dict[int, Path],
    *,
    resolution: str,
    log_dir: Path,
) -> None:
    for obs_id in resolved:
        if obs_id not in paths:
            print(f"#{obs_id:04d} is already archived")
    active = [obs_id for obs_id in resolved if obs_id in paths]
    if not active:
        return
    archived = close_observations(
        [str(obs_id) for obs_id in active],
        resolution=resolution,
        log_dir=log_dir,
        status="actioned",
    )
    for obs_id, archived_path in zip(active, archived, strict=True):
        print(f"closed #{obs_id:04d} -> {archived_path}")


def _note_partial_ids(
    partial: Sequence[tuple[int, str]],
    paths: dict[int, Path],
    *,
    epic_dir: str,
    short_sha: str,
) -> None:
    today = date.today().isoformat()
    for obs_id, still_open in partial:
        path = paths.get(obs_id)
        if path is None:
            print(f"#{obs_id:04d} is already archived")
            continue
        text = path.read_text(encoding="utf-8")
        if any(
            line.startswith("**Status note (") and f"epic {epic_dir}," in line
            for line in text.splitlines()
        ):
            print(f"#{obs_id:04d} already has a status note of epic {epic_dir}")
            continue
        note = (
            f"**Status note ({today}, epic {epic_dir}, {short_sha}):** "
            f"Partly delivered. Still open: {still_open}"
        )
        kept = text.rstrip("\n")
        _atomic_write_text(path, f"{kept}\n\n{note}\n")
        print(f"noted #{obs_id:04d}: partly delivered")


def _landing_base(base_arg: str | None) -> tuple[Path, str]:
    """Return the repository root and the branch the epic landed on; refuse an epic branch."""
    root = _git_stdout(Path.cwd(), "rev-parse", "--show-toplevel")
    if root is None:
        raise EpicCloseRefused("not inside a git repository")
    repo = Path(root.strip())
    base = base_arg
    if base is None:
        branch = _git_stdout(repo, "symbolic-ref", "--short", "HEAD")
        if branch is None:
            raise EpicCloseRefused("HEAD is detached; pass --base <branch>")
        base = branch.strip()
    if not base:
        raise EpicCloseRefused("base is empty; pass the branch the epic landed on")
    if base.startswith("-"):
        raise EpicCloseRefused(f"base '{base}' starts with '-'; pass a branch name")
    if base.startswith("epic/"):
        raise EpicCloseRefused(
            f"base '{base}' is an epic branch; pass the branch the epic landed on"
        )
    return repo, base


def _checked_log_dir(log_dir_arg: str | None) -> Path:
    log_dir, source = _resolve_log_dir_with_source(
        log_dir_arg, allow_pinned_fallback=True
    )
    try:
        return validate_resolved_log_dir(log_dir, source=source)
    except FileNotFoundError as exc:
        raise EpicCloseRefused(str(exc)) from exc


def _close_epic(
    epic_dir: str, base_arg: str | None, dry_run: bool, log_dir_arg: str | None
) -> int:
    repo, base = _landing_base(base_arg)
    addressed = _landed_addressed(repo, base, epic_dir)
    if not addressed.resolved and not addressed.partial:
        print(
            f"obs-close-epic: epic {epic_dir} declares no observations; "
            "nothing to close"
        )
        return 0

    log_dir = _checked_log_dir(log_dir_arg)
    partial_ids = [obs_id for obs_id, _still_open in addressed.partial]
    paths = _active_entry_paths(log_dir, [*addressed.resolved, *partial_ids])
    if dry_run:
        for obs_id in addressed.resolved:
            if obs_id in paths:
                print(f"would close #{obs_id:04d}")
        for obs_id in partial_ids:
            if obs_id in paths:
                print(f"would note #{obs_id:04d}")
        return 0

    sha_out = _git_stdout(repo, "rev-parse", "--short", base)
    if sha_out is None:
        raise EpicCloseRefused(f"cannot resolve base '{base}' to a commit")
    short_sha = sha_out.strip()
    _close_resolved_ids(
        addressed.resolved,
        paths,
        resolution=f"Resolved by epic {epic_dir}, on {base} at {short_sha}",
        log_dir=log_dir,
    )
    _note_partial_ids(addressed.partial, paths, epic_dir=epic_dir, short_sha=short_sha)
    return 0


def close_epic(
    epic_dir: str, *, base: str | None, dry_run: bool, log_dir: str | None
) -> int:
    """Close the `resolved` and note the `partial` observations an epic lists once it landed on `base`."""
    try:
        return _close_epic(epic_dir, base, dry_run, log_dir)
    except EpicCloseRefused as refusal:
        for line in refusal.lines:
            sys.stderr.write(f"obs-close-epic: {line}\n")
        return 2


def landed_epic_warnings(repo_root: Path | None, log_dir: Path) -> list[str]:
    """Return one warning for each open `resolved` id of a Done epic and one for each malformed table."""
    epics_dir = repo_root / ".devtool" / "epic" if repo_root is not None else None
    if epics_dir is None or not epics_dir.is_dir():
        return []
    warnings: list[str] = []
    for epic in sorted(p for p in epics_dir.iterdir() if p.is_dir()):
        hld = next(
            (
                p
                for p in (epic / f"{epic.name}.md", epic / f"{epic.name}.en.md")
                if p.is_file()
            ),
            None,
        )
        if hld is None:
            continue
        text = hld.read_text(encoding="utf-8", errors="replace")
        if not hld_status(text).lower().startswith("done"):
            continue
        addressed = parse_observations_addressed(text)
        if not addressed.declared:
            continue
        if addressed.errors:
            warnings.append(
                f"  WARN landed epic {epic.name}: malformed Observations Addressed table"
            )
            continue
        warnings.extend(
            f"  WARN landed epic {epic.name} lists #{obs_id:04d} as resolved "
            f"but it is open: run d3nexus obs-close-epic {epic.name}"
            for obs_id in sorted(addressed.resolved)
            if observation_state(log_dir, obs_id) == "active"
        )
    return warnings


def staged_batch_warnings(log_dir: Path, *, today: date) -> list[str]:
    """Return the age of each staged batch beside `log_dir` and each staged skill changed after staging."""
    staging = log_dir.parent / "skill-updates"
    if not staging.is_dir():
        return []
    top = _git_stdout(log_dir.parent, "rev-parse", "--show-toplevel")
    repo = Path(top.strip()) if top is not None else None
    warnings: list[str] = []
    for batch in sorted(p for p in staging.iterdir() if p.is_dir()):
        if not DATE_ISO_RE.match(batch.name):
            continue
        try:
            staged_on = date.fromisoformat(batch.name)
        except ValueError:
            continue
        warnings.append(
            f"  WARN staged batch {batch.name} is {(today - staged_on).days} days old"
        )
        if repo is None:
            continue
        for skill in sorted(p for p in batch.iterdir() if p.is_dir()):
            live = f"skills/{skill.name}"
            if not (repo / live).is_dir():
                continue
            days = _git_stdout(repo, "log", "--format=%cs", "--", live)
            if days is not None and max(days.splitlines(), default="") > batch.name:
                warnings.append(
                    f"  WARN staged batch {batch.name}: live {live} changed after staging"
                )
    return warnings


def build_parser() -> argparse.ArgumentParser:
    """Build CLI parser for `observation_log_tools.py`."""
    parser = argparse.ArgumentParser(
        description="Task-observer log search, archival close, and schema validation tools"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    search_p = sub.add_parser(
        "search",
        aliases=["obs-search"],
        help="Search observations by keywords with existence verification",
    )
    search_p.add_argument(
        "keywords", nargs="+", help="Keywords to match (AND semantics)"
    )
    search_p.add_argument("--status", type=str, default=None, help="Filter by status")
    search_p.add_argument(
        "--skill", type=str, default=None, help="Filter by skill name"
    )
    search_p.add_argument(
        "--include-archive",
        action="store_true",
        help="Include observation-log/archive/ entries",
    )
    search_p.add_argument(
        "--log-dir", type=str, default=None, help="Explicit observation-log directory"
    )

    close_p = sub.add_parser(
        "close",
        aliases=["obs-close"],
        help="Mark observations actioned and move them to observation-log/archive/",
    )
    close_p.add_argument(
        "ids",
        nargs="+",
        help="Comma-separated observation IDs (e.g. 35,36,2080 or #0035,#0036)",
    )
    close_p.add_argument(
        "--resolution",
        type=str,
        required=True,
        help="Resolution summary recorded in frontmatter",
    )
    close_p.add_argument(
        "--status",
        choices=RESOLVED_STATUSES,
        default="actioned",
        help="Resolved status written to frontmatter (default: actioned)",
    )
    close_p.add_argument(
        "--date",
        type=str,
        default=None,
        help="Override resolved date (YYYY-MM-DD; defaults to today)",
    )
    close_p.add_argument(
        "--log-dir", type=str, default=None, help="Explicit observation-log directory"
    )

    close_epic_p = sub.add_parser(
        "close-epic",
        aliases=["obs-close-epic"],
        help="Close the observations an epic lists in its HLD once it has landed on its base branch",
    )
    close_epic_p.add_argument(
        "epic_dir", help="Epic folder name under .devtool/epic/ (e.g. demo)"
    )
    close_epic_p.add_argument(
        "--base",
        type=str,
        default=None,
        help="Branch the epic landed on (default: the current branch)",
    )
    close_epic_p.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would be closed or noted and change nothing",
    )
    close_epic_p.add_argument(
        "--log-dir", type=str, default=None, help="Explicit observation-log directory"
    )

    obs_check_p = sub.add_parser(
        "obs-check",
        help="Strict schema check of the session's pinned observation log",
    )
    obs_check_p.add_argument(
        "--log-dir", type=str, default=None, help="Explicit observation-log directory"
    )

    check_p = sub.add_parser(
        "check",
        help="Validate the repo-local observation log (filenames and YAML frontmatter)",
    )
    check_p.add_argument(
        "--log-dir", type=str, default=None, help="Explicit observation-log directory"
    )
    check_p.add_argument(
        "--warn-only",
        action="store_true",
        help="Print schema errors as warnings and exit 0 (for a gate that reads a shared log)",
    )

    next_id_p = sub.add_parser(
        "next-id",
        aliases=["obs-next-id"],
        help="Allocate the next observation ID atomically under an exclusive file lock",
    )
    next_id_p.add_argument(
        "--log-dir", type=str, default=None, help="Explicit observation-log directory"
    )

    new_p = sub.add_parser(
        "new",
        aliases=["obs-new"],
        help="Create NNNN-<slug>.md with a fresh ID under an exclusive file lock",
    )
    new_p.add_argument(
        "--slug", type=str, required=True, help="Kebab-case slug for the filename"
    )
    new_p.add_argument(
        "--log-dir", type=str, default=None, help="Explicit observation-log directory"
    )

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))

    if args.command in ("search", "obs-search"):
        log_dir, source = _resolve_log_dir_with_source(
            args.log_dir, allow_pinned_fallback=True
        )
        try:
            validated_dir = validate_resolved_log_dir(log_dir, source=source)
            matches, total_scanned = search_observations(
                args.keywords,
                log_dir=validated_dir,
                status_filter=args.status,
                skill_filter=args.skill,
                include_archive=bool(args.include_archive),
                source=source,
            )
        except (FileNotFoundError, RuntimeError, ValueError) as exc:
            sys.stderr.write(f"obs-search: {exc}\n")
            return 2

        if not matches:
            print(
                f"No matching observations (scanned {total_scanned} files in {validated_dir})."
            )
            return 0
        for _score, rec in matches:
            print(format_search_match(rec))
        return 0

    if args.command in ("close", "obs-close"):
        log_dir, source = _resolve_log_dir_with_source(
            args.log_dir, allow_pinned_fallback=True
        )
        try:
            validated_dir = validate_resolved_log_dir(log_dir, source=source)
            archived = close_observations(
                args.ids,
                resolution=args.resolution,
                log_dir=validated_dir,
                resolved_date=args.date,
                source=source,
                status=args.status,
            )
        except (FileNotFoundError, RuntimeError, ValueError) as exc:
            sys.stderr.write(f"obs-close: {exc}\n")
            return 2
        for arch_path in archived:
            print(f"Archived {arch_path.name} -> {arch_path}")
        return 0

    if args.command in ("close-epic", "obs-close-epic"):
        return close_epic(
            args.epic_dir,
            base=args.base,
            dry_run=args.dry_run,
            log_dir=args.log_dir,
        )

    if args.command in ("next-id", "obs-next-id"):
        log_dir, source = _resolve_log_dir_with_source(
            args.log_dir, allow_pinned_fallback=True
        )
        try:
            validated_dir = validate_resolved_log_dir(log_dir, source=source)
            next_id = allocate_next_id(validated_dir, source=source)
        except (FileNotFoundError, RuntimeError, ValueError, OSError) as exc:
            sys.stderr.write(f"obs-next-id: {exc}\n")
            return 2
        print(f"{next_id:04d}")
        return 0

    if args.command in ("new", "obs-new"):
        log_dir, source = _resolve_log_dir_with_source(
            args.log_dir, allow_pinned_fallback=True
        )
        try:
            validated_dir = validate_resolved_log_dir(log_dir, source=source)
            created = create_observation(validated_dir, args.slug, source=source)
        except (FileNotFoundError, RuntimeError, ValueError, OSError) as exc:
            sys.stderr.write(f"obs-new: {exc}\n")
            return 2
        print(created.absolute())
        return 0

    if args.command in ("check", "obs-check"):
        # `obs-check` reads the session's pinned log; `check` stays repo-local so a
        # shell environment error never breaks a repository's static checks.
        pinned = args.command == "obs-check"
        log_dir, source = _resolve_log_dir_with_source(
            args.log_dir, allow_pinned_fallback=pinned
        )
        if (pinned or source in {"explicit", "env_obs_log"}) and (
            log_dir is None or not log_dir.is_dir()
        ):
            try:
                validate_resolved_log_dir(log_dir, source=source)
            except FileNotFoundError as exc:
                sys.stderr.write(f"{args.command}: {exc}\n")
                return 2
        if pinned and log_dir is not None:
            # Reminders only: they never change the exit code, and `check` never prints them.
            top = _git_stdout(Path.cwd(), "rev-parse", "--show-toplevel")
            repo_root = Path(top.strip()) if top is not None else None
            for line in landed_epic_warnings(repo_root, log_dir):
                print(line)
            for line in staged_batch_warnings(log_dir, today=date.today()):
                print(line)
        rc, _errors = check_observation_log(
            log_dir, warn_only=getattr(args, "warn_only", False)
        )
        return rc

    return 2


if __name__ == "__main__":
    sys.exit(main())
